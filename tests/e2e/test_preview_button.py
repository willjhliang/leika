"""End-to-end tests of the file preview dialog."""

from __future__ import annotations

import re
import struct
import threading
import time
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import numpy as np
import pytest
from playwright.sync_api import Locator, Page, Route, expect

import leika

from .utils import (
    READY,
    RECORD_SOCKETS,
    assert_dialog_on_top,
    find_free_port,
    focus_from_keyboard,
    open_leika,
    record_frames,
    recorded_frames,
    set_visibility,
    wait_until,
)

# Scrolls the element's reading frame to put the element `offset` pixels below its top.
_SCROLL_TO = """(el, offset) => {
  const frame = el.closest('[data-slot="file-preview-reading-frame"]');
  frame.scrollTop += el.getBoundingClientRect().top - frame.getBoundingClientRect().top - offset;
  return frame.scrollTop;
}"""


def _png(width: int, height: int) -> bytes:
    """A real PNG, so the browser has something to decode."""

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload)
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    header = struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0)
    rows = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))
    chunks = chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + chunks


def _dialog(page: Page) -> Locator:
    return page.locator('[data-slot="dialog-content"]')


def _frame(page: Page) -> Locator:
    return _dialog(page).locator('[data-slot="file-preview-reading-frame"]')


def _download(dialog: Locator, filename: str) -> Locator:
    return dialog.get_by_role("link", name=f"Download {filename}")


def _press(page: Page, label: str) -> Locator:
    """Press a button by its label, and return the preview dialog."""
    page.get_by_role("button", name=label, exact=True).click()
    return _dialog(page)


def _close(page: Page, dialog: Locator | None = None) -> None:
    page.keyboard.press("Escape")
    expect(_dialog(page) if dialog is None else dialog).to_have_count(0)


def _settle(page: Page) -> None:
    """Wait out the dialog's finite animations, so rects and scrolls are final."""
    _dialog(page).evaluate(
        """async (el) => {
          await Promise.all(
            el.getAnimations({subtree: true})
              .filter((animation) => animation.effect?.getComputedTiming().iterations !== Infinity)
              .map((animation) => animation.finished.catch(() => {}))
          );
        }"""
    )


@contextmanager
def _hold(
    monkeypatch: pytest.MonkeyPatch, owner: object, name: str, timeout: float = 15, when=None
) -> Iterator[tuple[threading.Event, threading.Event]]:
    """Hold calls to `owner.name` that `when` accepts until released, at the latest on exit."""
    held, release = threading.Event(), threading.Event()
    original = getattr(owner, name)

    def call(*args, **kwargs):
        if when is None or when(*args, **kwargs):
            held.set()
            assert release.wait(timeout), f"test did not release {name}"
        return original(*args, **kwargs)

    monkeypatch.setattr(owner, name, call)
    try:
        yield held, release
    finally:
        release.set()


def test_each_kind_opens_in_its_viewer(gui, leika_page, tmp_path):
    """Each viewer, the download corner, and one Escape closing the dialog.
    Only documents are shown: media and data get the card offering a download."""
    readings = tmp_path / "readings.csv"
    readings.write_bytes(b"time,signal\n0,0.5\n")
    field = tmp_path / "field.png"
    field.write_bytes(_png(8, 6))
    # Hinted openers: a focused tooltip trigger would swallow the next Escape.
    notes = b"# Heading\n\nSome **bold** prose.\n"
    gui.add_preview_button("Show notes", notes, filename="notes.md", hint="Docs")
    gui.add_preview_button("Show log", b"step 1: done\n", filename="log.txt", hint="Log")
    page = b"<!doctype html><h1>A page</h1>"
    gui.add_preview_button("Show page", page, filename="page.html", hint="Page")
    gui.add_preview_button("Show paper", b"%PDF-1.4\n%%EOF\n", filename="paper.pdf", hint="Paper")
    gui.add_preview_button("Show field", field, hint="A picture")
    gui.add_preview_button("Show readings", readings, hint="A table")
    gui.add_preview_button("Show weights", bytes(range(4)), filename="weights.bin", hint="Weights")
    gui.add_button("Send it", hint="Sends").on_click(
        lambda event: event.client.send_file_preview("sent.md", b"# Sent\n")
    )
    dialog = _dialog(leika_page)

    def prose() -> None:
        expect(dialog.locator("pre")).to_have_text("step 1: done")

    def html() -> None:
        heading = dialog.frame_locator("iframe").get_by_role("heading", name="A page")
        expect(heading).to_be_visible()

    def card(size: str) -> Callable[[], None]:
        def check() -> None:
            expect(dialog).to_contain_text(
                "Leika cannot preview this kind of file. Download it to open it in another app."
            )
            expect(dialog).to_contain_text(size)
            expect(dialog.locator("img, pre, iframe")).to_have_count(0)

        return check

    def markdown() -> None:
        heading = dialog.get_by_role("heading", name="Heading")
        expect(heading).to_be_visible()
        expect(dialog.locator("strong")).to_have_text("bold")
        # Headings balance their lines; prose avoids a lone last word where
        # the browser can.
        wrap = "el => getComputedStyle(el).textWrapStyle"
        assert heading.evaluate(wrap) == "balance"
        pretty = leika_page.evaluate("CSS.supports('text-wrap-style', 'pretty')")
        assert dialog.locator(".typeset p").evaluate(wrap) == ("pretty" if pretty else "auto")

    def pdf() -> None:
        expect(dialog.locator("object")).to_have_attribute("aria-label", "paper.pdf")

    def sent() -> None:
        # A file a script sent has nothing to reload.
        expect(dialog.get_by_role("heading", name="Sent", exact=True)).to_be_visible()
        expect(dialog.get_by_role("button", name="Reload")).to_have_count(0)

    for label, filename, check in (
        ("Show notes", "notes.md", markdown),
        ("Show log", "log.txt", prose),
        ("Show page", "page.html", html),
        ("Show paper", "paper.pdf", pdf),
        ("Show field", "field.png", card(f"{len(_png(8, 6))} bytes")),
        ("Show readings", "readings.csv", card("18 bytes")),
        ("Show weights", "weights.bin", card("4 bytes")),
        ("Send it", "sent.md", sent),
    ):
        _press(leika_page, label)
        expect(dialog.locator('[data-slot="dialog-title"]')).to_have_text(filename)
        check()
        # The popup takes focus, not a tooltipped corner button.
        leika_page.wait_for_function(
            """() => document.activeElement ===
                 document.querySelector('[data-slot="dialog-content"]')"""
        )
        with leika_page.expect_download() as download:
            _download(dialog, filename).click()
        assert download.value.suggested_filename == filename
        _close(leika_page)
        # Escape hands focus back to the opener.
        expect(leika_page.get_by_role("button", name=label, exact=True)).to_be_focused()


def test_previews_work_on_an_http_hostname(browser_type):
    if browser_type.name != "chromium":
        pytest.skip("This test uses Chromium's local hostname mapping.")
    documents = [
        ("Markdown", "notes.md", b"# HTTP preview", "h1"),
        ("Plain text", "notes.txt", b"HTTP preview", "pre"),
    ]
    with leika.Server(
        host="127.0.0.1", port=find_free_port(), allowed_hosts=["preview.test"], verbose=False
    ) as server:
        for label, filename, content, _ in documents:
            server.gui.add_preview_button(label, content, filename=filename)
        args = ["--host-resolver-rules=MAP preview.test 127.0.0.1", "--no-proxy-server"]
        with browser_type.launch(args=args) as browser:
            page = browser.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(server.url.replace("127.0.0.1", "preview.test"))
            # Plain HTTP on a remote hostname lacks randomUUID; use the real restriction.
            assert page.evaluate("isSecureContext") is False
            assert page.evaluate("typeof crypto.randomUUID") == "undefined"
            for label, filename, _, selector in documents:
                dialog = _press(page, label)
                expect(dialog.locator(selector)).to_have_text("HTTP preview")
                expect(_download(dialog, filename)).to_be_visible()
                _close(page)
            assert errors == []


@pytest.mark.parametrize("password", [None, "open sesame"])
def test_the_markdown_worker_is_its_own_file_kept_across_reloads(page, monkeypatch, password):
    """The page leaves the streamed preview's worker out: the first preview
    fetches it from beside the page, behind the password when one is set, and
    a reloaded page takes it from the browser's cache, behind a password too."""
    from leika._transport._http import HttpRequestHandler

    fetched: list[str] = []
    respond = HttpRequestHandler.response_for

    async def record(self, request):
        # The page's own script and stylesheet load beside it too.
        if request.path.startswith("/assets/markdownPreviewWorker-"):
            fetched.append(request.path)
        return await respond(self, request)

    monkeypatch.setattr(HttpRequestHandler, "response_for", record)
    # The ending is past the first screen, which the page parses itself.
    report = b"# Report\n\n" + b"A readable paragraph. " * 600 + b"\n\n## Streamed ending\n"
    with leika.Server(
        host="127.0.0.1", port=find_free_port(), password=password, verbose=False
    ) as server:
        server.gui.add_preview_button("Read report", report, filename="report.md")
        page.goto(server.url)
        if password is not None:
            field = page.get_by_label("Password", exact=True)
            field.fill(password)
            field.press("Enter")
        for load in range(2):
            if load:
                page.reload()
            page.wait_for_selector(READY, timeout=15_000)
            assert len(fetched) == load
            dialog = _press(page, "Read report")
            expect(dialog.get_by_role("heading", name="Streamed ending")).to_be_visible()
            _close(page)
    assert len(fetched) == 1
    assert re.fullmatch(r"/assets/markdownPreviewWorker-[\w-]+\.js", fetched[0])


def test_a_file_that_cannot_be_shown_closes_the_popup_with_a_notice(gui, leika_page):
    def fail(_: leika.GuiEvent) -> bytes:
        raise OSError("test source is unavailable")

    gui.add_preview_button("Show unavailable", fail, filename="missing.md")
    gui.add_preview_button("Show capture", b"x" * 4096, filename="capture.bin", max_bytes=1024)
    toasts = leika_page.locator('[data-slot="toast"]')
    for label, notice in (
        ("Show unavailable", "Could not preview file"),
        ("Show capture", "Too large to preview"),
    ):
        _press(leika_page, label)
        expect(toasts.filter(has_text=notice)).to_be_visible()
        expect(_dialog(leika_page)).to_have_count(0)


def test_popup_opens_before_the_server_prepares_the_file(gui, leika_page):
    release = threading.Event()
    calls = 0

    def prepare(_: leika.GuiEvent) -> bytes:
        nonlocal calls
        calls += 1
        assert release.wait(timeout=10), "test did not release file preparation"
        return b"# Ready after preparation\n"

    gui.add_preview_button("Prepare report", prepare, filename="report.md")
    dialog = _dialog(leika_page)
    reload = dialog.get_by_role("button", name="Reload", exact=True)
    try:
        _press(leika_page, "Prepare report")
        expect(dialog).to_be_visible(timeout=1_000)
        expect(dialog.get_by_role("status", name="Loading")).to_be_visible()
        # The button announced its file's name, which the popup has from the start.
        expect(dialog.locator('[data-slot="dialog-title"]')).to_have_text("report.md")
        download = dialog.get_by_role("button", name="Download report.md")
        # The corners are in place from the first paint, disabled until the file arrives.
        for control in (reload, download):
            expect(control).to_be_disabled()
            expect(control).to_have_css("opacity", "0.5")
            control.evaluate("element => element.click()")
        _settle(leika_page)
        reload_box, download_box = reload.bounding_box(), download.bounding_box()
        dialog.evaluate("element => { window.loadingPopup = element; }")
    finally:
        release.set()

    expect(dialog.get_by_role("heading", name="Ready after preparation")).to_be_visible()
    expect(reload).to_be_enabled()
    expect(_download(dialog, "report.md")).to_be_enabled()
    assert reload.bounding_box() == reload_box
    assert _download(dialog, "report.md").bounding_box() == download_box
    assert calls == 1
    assert dialog.evaluate("element => element === window.loadingPopup")


@pytest.mark.parametrize("size_bytes", [32 * 1024, 512 * 1024, 8 * 1024 * 1024])
def test_first_screen_is_readable_while_the_rest_is_still_preparing(
    gui, leika_page, tmp_path, monkeypatch, size_bytes
):
    report = tmp_path / "progressive.md"
    first = b"# Read this immediately\n\nThe first screen is ready.\n\n"
    paragraph = b"Later paragraph. " + b"More readable text. " * 50 + b"\n\n"
    report.write_bytes(
        first + paragraph * (size_bytes // len(paragraph)) + b"\n\n## Last streamed section\n"
    )
    # A callable is never warmed, so this is a cold first press.
    handle = gui.add_preview_button("Read progressively", lambda _: report)
    with _hold(monkeypatch, handle, "_prepared") as (preparing, release):
        dialog = _press(leika_page, "Read progressively")
        heading = dialog.get_by_role("heading", name="Read this immediately")
        expect(heading).to_be_visible(timeout=1000)
        assert preparing.wait(timeout=2)
        expect(dialog.get_by_role("status", name="Loading")).to_have_count(0)
        if size_bytes <= 1024 * 1024:
            # Within the render limit, the end streams in while preparation is held.
            last = dialog.get_by_role("heading", name="Last streamed section")
            expect(last).to_have_count(1, timeout=10000)
            expect(_download(dialog, "progressive.md")).to_have_count(0)
        else:
            # Past it, the first screen stays and says why the rest is not drawn.
            limit = (
                "progressive.md is larger than 1 MiB, the most Leika renders as Markdown."
                " Download it to read the whole file."
            )
            expect(dialog.get_by_role("status").filter(has_text=limit)).to_be_visible()
        assert not release.is_set()


def test_a_cached_document_opens_at_once_and_refreshes_in_place(
    gui, leika_page, tmp_path, monkeypatch
):
    """A reopened document shows without waiting for the server, and a rewrite
    of its file never pulls the reader's scroll back, not even for a frame."""
    document = tmp_path / "cached-scroll.md"
    (tmp_path / "figure.png").write_bytes(_png(8, 6))
    body = "# Cached first screen\n\n" + ("A readable paragraph. " * 30 + "\n\n") * 200
    tail = "\n\n![Final figure](figure.png)\n"
    document.write_text(body + "## Original ending\n" + tail)
    handle = gui.add_preview_button("Read cached scroll", document)
    dialog = _press(leika_page, "Read cached scroll")
    expect(dialog.locator("img")).to_have_count(1)
    expect(_download(dialog, "cached-scroll.md")).to_be_visible()
    _close(leika_page)

    with _hold(monkeypatch, handle, "_resolve") as (_, release):
        _press(leika_page, "Read cached scroll")
        heading = dialog.get_by_role("heading", name="Cached first screen")
        expect(heading).to_be_visible(timeout=1000)
        assert not release.is_set()
    expect(dialog.locator("img")).to_have_count(1)
    frame = _frame(leika_page)
    frame.evaluate("el => { el.scrollTop = el.scrollHeight / 2; }")
    _settle(leika_page)
    initial = frame.evaluate("el => el.scrollTop")
    assert initial > 1000
    record_frames(leika_page, "frame => frame.scrollTop", frame.element_handle())
    document.write_text(body + "## Updated ending\n" + tail)
    expect(dialog.get_by_role("heading", name="Updated ending")).to_have_count(1, timeout=10_000)
    expect(dialog.get_by_role("heading", name="Original ending")).to_have_count(0)
    _settle(leika_page)
    assert min(recorded_frames(leika_page)) == pytest.approx(initial, abs=2)
    assert frame.evaluate("el => el.scrollTop") == pytest.approx(initial, abs=2)


def test_large_markdown_paints_the_popup_before_decoding(gui, leika_page):
    source = "# Large report\n\n" + ("A long paragraph. " * 180 + "\n\n") * 200
    assert 512 * 1024 < len(source.encode()) < 1024 * 1024
    # A provider cannot warm, so this is the first open of an uncached
    # document. Decoding resolves at once, to expose work racing the first paint.
    gui.add_preview_button("Show large report", lambda _: source.encode(), filename="large.md")
    leika_page.evaluate(
        """source => {
          const nativeText = Blob.prototype.text;
          const sourceBytes = new TextEncoder().encode(source).length;
          const paint = window.previewPaint = {frames: 0, framesAtDecode: null};
          Blob.prototype.text = function () {
            if (this.size !== sourceBytes) return nativeText.call(this);
            paint.framesAtDecode = paint.frames;
            return Promise.resolve(source);
          };
          const sample = () => {
            const popup = document.querySelector('[data-slot="dialog-content"]');
            if (popup?.getBoundingClientRect().height > 0) paint.frames += 1;
            if (paint.framesAtDecode === null) requestAnimationFrame(sample);
          };
          requestAnimationFrame(sample);
        }""",
        source,
    )

    dialog = _press(leika_page, "Show large report")
    expect(dialog.get_by_role("heading", name="Large report", exact=True)).to_be_visible()
    # Mounting them all takes a busy machine a while.
    expect(dialog.locator(".typeset > p")).to_have_count(200, timeout=15_000)
    # Animation callbacks run before paint, so a second visible frame proves a
    # paint before decoding began.
    assert leika_page.evaluate("window.previewPaint.framesAtDecode") >= 2


def test_links_within_a_document_scroll_it_and_a_reopened_one_mounts_early_figures_first(
    leika_server, gui, page, tmp_path
):
    """Distant blocks are deferred, not unmounted, so an anchor still finds
    them; the address belongs to the app, not the file."""
    (tmp_path / "figure.png").write_bytes(_png(8, 6))
    document = tmp_path / "batches.md"
    document.write_text(
        "\n\n".join(
            [
                "# Start",
                "![Early figure](figure.png)",
                "[Jump to the end](#end) or [elsewhere](#nowhere)",
                *(f"Paragraph {index} of the report." for index in range(2000)),
                "## End",
                *(f"Closing paragraph {index}." for index in range(40)),
            ]
        )
    )
    page.add_init_script("""document.addEventListener('load', event => {
        if (event.target instanceof HTMLImageElement && event.target.alt === 'Early figure') {
            window.earlyFigureParagraphs = document.querySelectorAll('[role=dialog] .typeset p').length;
        }
    }, true);""")
    gui.add_preview_button("Cached batches", lambda _: document)
    open_leika(page, leika_server.url)
    address = page.url

    dialog = _press(page, "Cached batches")
    blocks = dialog.locator(".typeset > p")
    # Mounting them all takes a busy machine a while.
    expect(blocks).to_have_count(2042, timeout=30_000)
    styles = blocks.nth(1500).evaluate(
        """el => {
          const style = getComputedStyle(el);
          return {visibility: style.contentVisibility, size: style.containIntrinsicBlockSize};
        }"""
    )
    assert styles["visibility"] == "auto", styles
    assert styles["size"].startswith("auto "), styles
    expect(dialog.get_by_role("img", name="Early figure")).to_have_js_property("naturalWidth", 8)

    # A link the document cannot answer does nothing.
    frame = _frame(page)
    dialog.get_by_role("link", name="elsewhere").click()
    assert frame.evaluate("el => el.scrollTop") == 0
    assert page.url == address

    # The frame scrolls the heading to its top and focuses it instead.
    end = dialog.get_by_role("heading", name="End", exact=True)
    dialog.get_by_role("link", name="Jump to the end").click()
    expect(end).to_be_focused()
    page.wait_for_function(
        """heading => {
          const frame = heading.closest('[data-slot="file-preview-reading-frame"]');
          const offset = heading.getBoundingClientRect().top - frame.getBoundingClientRect().top;
          return offset >= 0 && offset < 40;
        }""",
        arg=end.element_handle(),
    )
    assert page.url == address
    _close(page)

    page.evaluate("window.earlyFigureParagraphs = null")
    _press(page, "Cached batches")
    page.wait_for_function("window.earlyFigureParagraphs !== null")
    assert page.evaluate("window.earlyFigureParagraphs") < 1000
    dialog.get_by_role("link", name="Jump to the end").click()
    expect(end).to_be_in_viewport()


def test_a_link_out_of_a_document_opens_in_a_new_tab(gui, leika_page):
    """The live session keeps its tab: a link anywhere but within the
    document opens beside it, from a preview or the panel alike."""
    page = leika_page
    page.context.route(
        "https://example.com/**",
        lambda route: route.fulfill(body="Elsewhere", content_type="text/plain"),
    )
    notes = b"# Notes\n\nSee [the docs](https://example.com/docs).\n"
    gui.add_preview_button("Show notes", notes, filename="notes.md")
    gui.add_text(
        None, "Read [the paper](https://example.com/paper).", editable=False, markdown=True
    )
    address = page.url

    def follow(link: Locator, url: str) -> None:
        with page.context.expect_page() as opened:
            link.click()
        assert opened.value.url == url
        opened.value.close()
        assert page.url == address

    dialog = _press(page, "Show notes")
    follow(dialog.get_by_role("link", name="the docs"), "https://example.com/docs")
    expect(dialog).to_be_visible()
    _close(page)
    follow(page.get_by_role("link", name="the paper"), "https://example.com/paper")


_PAGE = """<!doctype html>
<title>Run report</title>
<h1>{heading}</h1>
<p id="checks"></p>
<p><a href="#results">Jump to results</a> or read <a href="https://example.com/docs">the docs</a>.</p>
<div style="height: 4000px"></div>
<h2 id="results">Results</h2>
<script>
  let reached = "reached";
  try {{ void window.parent.document.title; }} catch {{ reached = "kept out"; }}
  document.getElementById("checks").textContent = [document.compatMode, origin, reached].join(" ");
</script>
"""


def test_a_page_runs_sandboxed_and_follows_its_file(gui, leika_page, tmp_path):
    """An HTML file runs its scripts in a frame of its own origin, which cannot
    reach the Leika page, and keeps standards mode. A link within the page
    scrolls it, any other opens a new tab, and a rewrite of the file shows."""
    page = leika_page
    page.context.route(
        "https://example.com/**",
        lambda route: route.fulfill(body="Elsewhere", content_type="text/plain"),
    )
    report = tmp_path / "report.html"
    report.write_text(_PAGE.format(heading="First run"))
    gui.add_preview_button("Show report", report)
    address = page.url

    dialog = _press(page, "Show report")
    iframe = dialog.locator("iframe")
    sandbox = "allow-scripts allow-popups allow-popups-to-escape-sandbox"
    expect(iframe).to_have_attribute("sandbox", sandbox)
    frame = dialog.frame_locator("iframe")
    expect(frame.get_by_role("heading", name="First run")).to_be_visible()
    expect(frame.locator("#checks")).to_have_text("CSS1Compat null kept out")

    content = iframe.element_handle().content_frame()
    assert content is not None
    frame.get_by_role("link", name="Jump to results").click()
    content.wait_for_function("scrollY > 1000")
    assert page.url == address

    with page.context.expect_page() as opened:
        frame.get_by_role("link", name="the docs").click()
    opened.value.wait_for_url("https://example.com/docs")
    opened.value.close()
    assert page.url == address

    report.write_text(_PAGE.format(heading="Second run"))
    expect(frame.get_by_role("heading", name="Second run")).to_be_visible(timeout=5_000)
    expect(dialog).to_have_count(1)


def test_a_link_to_a_heading_finishes_flush_after_deferred_blocks_expand(gui, leika_page):
    def tall_code_block(section: str, index: int) -> str:
        rows = "\n".join(
            f"{section} block {index:02d}, row {row:02d}: deferred layout has real height"
            for row in range(40)
        )
        return f"```text\n{rows}\n```"

    source = "\n\n".join(
        [
            "# Start",
            "[Jump to the tail](#tail)",
            *(tall_code_block("opening", index) for index in range(32)),
            "## Tail",
            "The requested section starts here.",
            *(tall_code_block("closing", index) for index in range(16)),
        ]
    ).encode()
    gui.add_preview_button("Show shifting notes", source, filename="shifting.md")
    address = leika_page.url

    dialog = _press(leika_page, "Show shifting notes")
    link = dialog.get_by_role("link", name="Jump to the tail", exact=True)
    tail = dialog.get_by_role("heading", name="Tail", exact=True)
    expect(link).to_be_visible()
    expect(tail).to_be_attached()

    # The animated carry, whose destination moves as content-visibility replaces
    # distant blocks' estimated sizes with real ones: sample the reading frame's
    # scroll and the heading's place in it on every frame of the carry.
    leika_page.emulate_media(reduced_motion="no-preference")
    record_frames(
        leika_page,
        """tail => {
          const frame = tail.closest('[data-slot="file-preview-reading-frame"]');
          const top = tail.getBoundingClientRect().top - frame.getBoundingClientRect().top;
          return [frame.scrollTop, top + frame.scrollTop];
        }""",
        tail.element_handle(),
    )
    link.click()
    # Sampled until the carry arrives, however long a busy machine takes.
    leika_page.wait_for_function(
        """tail => Math.abs(tail.getBoundingClientRect().top - tail.closest(
          '[data-slot="file-preview-reading-frame"]').getBoundingClientRect().top) <= 1""",
        arg=tail.element_handle(),
    )
    samples = recorded_frames(leika_page)
    expect(tail).to_be_focused()
    # Painted mid-way, the carry moves the heading's place in the document as
    # the deferred blocks it passes take their real heights. A browser too busy
    # to paint it mid-way lays none of them out, so it still has to land flush.
    begun = next(
        index for index, (scroll, _) in enumerate(samples) if abs(scroll - samples[0][0]) > 0.25
    )
    mid_way = [scroll for scroll, _ in samples[begun:] if abs(scroll - samples[-1][0]) > 1]
    if len(mid_way) >= 3:
        assert abs(samples[-1][1] - samples[begun - 1][1]) > 500, samples

    settled = tail.evaluate(
        """tail => {
          const frame = tail.closest('[data-slot="file-preview-reading-frame"]');
          return {
            offset: tail.getBoundingClientRect().top - frame.getBoundingClientRect().top,
            runway: frame.scrollHeight - frame.clientHeight - frame.scrollTop,
            frameHeight: frame.clientHeight,
          };
        }"""
    )
    assert abs(settled["offset"]) <= 1, settled
    assert settled["runway"] > settled["frameHeight"], settled
    assert leika_page.url == address


def test_a_markdown_figure_keeps_its_box_and_expands_in_a_nested_viewer(gui, leika_page, tmp_path):
    (tmp_path / "figure.png").write_bytes(_png(1200, 600))
    before = "\n\n".join(
        f"Opening paragraph {index} keeps the figure below the first frame." for index in range(24)
    )
    closing = "\n\n".join(
        f"Closing paragraph {index} keeps the report scrollable." for index in range(10)
    )
    after = "\n\n".join(f"{closing}\n\n![Figure {index}](figure.png)" for index in range(3))
    report = tmp_path / "report.md"
    report.write_text(
        f"# Report\n\n{before}\n\n![Validation curve](figure.png)\n\n"
        f"[![Linked diagram](figure.png)](#destination)\n\n{after}\n\n"
        "## Destination\n\nArrived.\n"
    )

    # Hold the figure, so the box reserved from its measured header is
    # observed rather than raced against localhost.
    held: list[Route] = []
    holding = True

    def hold(route: Route) -> None:
        if holding:
            held.append(route)
        else:
            route.continue_()

    leika_page.route("**/leika-assets/**", hold)
    gui.add_preview_button("Show report", report)
    _press(leika_page, "Show report")

    outer = leika_page.get_by_role("dialog", name="report.md", exact=True)
    expect(outer).to_be_visible()
    # A tall reader is centered by margins: a transform would raster the document.
    expect(outer).to_have_css("transform", "none")
    frame = _frame(leika_page)
    image = outer.get_by_role("img", name="Validation curve", exact=True)
    expand = outer.get_by_role("button", name="Expand image: Validation curve", exact=True)
    expect(expand).to_have_css("opacity", "0")

    geometry = """image => {
        const box = (el) => {
            const { width, height } = el.getBoundingClientRect();
            return { width, height };
        };
        const paragraph = image.closest("p");
        return {
            image: box(image), surface: box(image.parentElement), paragraph: box(paragraph),
            expectedWidth: Math.min(
                image.closest(".typeset").getBoundingClientRect().width,
                Number.parseFloat(getComputedStyle(paragraph).maxWidth),
            ),
        };
    }"""
    reserved = image.evaluate(geometry)
    assert image.get_attribute("width") == "1200"
    assert image.get_attribute("height") == "600"
    assert image.evaluate("element => element.naturalWidth") == 0
    assert reserved["image"]["width"] == pytest.approx(reserved["expectedWidth"], abs=0.1)
    assert reserved["image"]["height"] == pytest.approx(reserved["image"]["width"] / 2, abs=0.1)
    assert reserved["surface"] == reserved["image"] == reserved["paragraph"]

    # Bring the lazy figures into range while their requests are held. That can
    # materialize deferred blocks, so compare only after layout settles.
    figures = outer.locator("img")
    expect(figures).to_have_count(5)
    for index in range(5):
        figures.nth(index).scroll_into_view_if_needed()
    deadline = time.monotonic() + 5.0
    while not held and time.monotonic() < deadline:
        leika_page.wait_for_timeout(10)
    assert held, "the figure requests were supposed to still be in flight"
    leika_page.evaluate(
        "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
    )
    in_view = image.evaluate(geometry)
    document_height = frame.evaluate("el => el.scrollHeight")
    assert figures.evaluate_all("images => images.every(image => image.naturalWidth === 0)")

    # A route delivered to this handler stays owned by it: release each one,
    # and let any request racing the hand-off through.
    holding = False
    for route in held:
        route.continue_()
    leika_page.unroute("**/leika-assets/**", hold)
    for index in range(5):
        figures.nth(index).scroll_into_view_if_needed()
        expect(figures.nth(index)).to_have_js_property("naturalWidth", 1200)
    leika_page.wait_for_timeout(100)
    assert image.evaluate(geometry) == in_view, "the figure moved when its pixels arrived"
    assert frame.evaluate("el => el.scrollHeight") == document_height, "the document reflowed"

    # A linked figure: the link and its expand control are sibling actions.
    address = leika_page.url
    link = outer.get_by_role("link", name="Linked diagram", exact=True)
    expect(link.locator(":scope > img")).to_have_count(1)
    expect(link.get_by_role("button")).to_have_count(0)
    link.locator("img").hover()
    start = frame.evaluate("el => el.scrollTop")
    linked_expand = outer.get_by_role("button", name="Expand image: Linked diagram", exact=True)
    expect(linked_expand).to_have_css("opacity", "1")
    linked_expand.click()
    linked = leika_page.get_by_role("dialog", name="Linked diagram", exact=True)
    expect(linked).to_be_visible()
    assert leika_page.url == address
    assert frame.evaluate("el => el.scrollTop") == start
    _close(leika_page, linked)
    link.click()
    expect(leika_page.get_by_role("dialog")).to_have_count(1)
    assert leika_page.url == address
    assert frame.evaluate("el => el.scrollTop") > start

    # The figure opens larger, on top, and closing it keeps the reader's place.
    assert image.evaluate(_SCROLL_TO, frame.evaluate("el => el.clientHeight / 3")) > 0
    image.hover()
    expect(expand).to_have_css("opacity", "1")
    inline_box = image.bounding_box()
    # Let the delayed tooltip mount before the click: combining the pointer
    # move and press races WebKit's tooltip mount under load.
    expand.hover()
    expect(leika_page.locator('[data-slot="tooltip-content"]')).to_be_visible()
    # The place as the viewer opens: Chromium can still move a long jump's
    # landing for a few frames while it re-renders the skipped blocks.
    reading_scroll = frame.evaluate("el => el.scrollTop")
    expand.click()
    inner = leika_page.get_by_role("dialog", name="Validation curve", exact=True)
    expect(inner).to_be_visible()
    assert_dialog_on_top(inner)
    expanded = inner.get_by_role("img", name="Validation curve", exact=True)
    expect(expanded).to_have_js_property("naturalWidth", 1200)
    expanded_box = expanded.bounding_box()
    viewport = leika_page.viewport_size
    assert inline_box is not None and expanded_box is not None and viewport is not None
    assert expanded_box["width"] > inline_box["width"] + 100
    assert expanded_box["x"] >= 0 and expanded_box["y"] >= 0
    assert expanded_box["x"] + expanded_box["width"] <= viewport["width"] + 1
    assert expanded_box["y"] + expanded_box["height"] <= viewport["height"] + 1
    assert leika_page.url == address

    # Off the expand control, a tooltip could only come from focus.
    leika_page.mouse.move(1, 1)
    _close(leika_page, inner)
    expect(outer).to_be_visible()
    assert frame.evaluate("el => el.scrollTop") == pytest.approx(reading_scroll, abs=1)
    # Escape hands focus back to the expand control without opening its
    # tooltip, so the next Escape closes the reader.
    expect(expand).to_be_focused()
    expect(leika_page.locator('[data-slot="tooltip-content"]')).to_have_count(0)
    leika_page.keyboard.press("Escape")
    expect(outer).to_have_count(0)


def test_a_preview_in_view_is_warmed_before_its_press(gui, leika_page, tmp_path):
    """A path-backed document is sent ahead of its press, and the figures it
    names are fetched beside it rather than carried in the transfer."""
    docs = tmp_path / "docs"
    (docs / "figures").mkdir(parents=True)
    (docs / "figures" / "plot.png").write_bytes(_png(8, 6))
    (docs / "notes.md").write_text("# Warmed\n\n![plot](figures/plot.png)\n")
    gui.add_preview_button("Show warmed", docs / "notes.md")

    leika_page.wait_for_function(
        "() => performance.getEntriesByType('resource')"
        ".some((entry) => entry.name.includes('/leika-assets/'))"
    )
    expect(_dialog(leika_page)).to_have_count(0)

    dialog = _press(leika_page, "Show warmed")
    expect(dialog).to_contain_text("Warmed")
    image = dialog.locator(".typeset img")
    expect(image).to_have_js_property("naturalWidth", 8)
    assert (image.get_attribute("src") or "").startswith(leika_page.url + "leika-assets/")


def test_first_inline_image_loads_before_later_image_preparation_finishes(
    leika_server, leika_page, tmp_path, monkeypatch
):
    (tmp_path / "first plot é.png").write_bytes(_png(8, 6))
    (tmp_path / "later.png").write_bytes(_png(16, 12))
    document = tmp_path / "ordered.md"
    document.write_text(
        "# Ordered figures\n\n[![First figure](<first plot é.png>)](#end)\n\n"
        + "More report text. " * 33_000
        + "\n\n![Later figure](later.png)\n\n## End\n"
    )
    assets = leika_server._websock_server
    with _hold(
        monkeypatch, assets, "register_http_asset", when=lambda path, **_: path.name == "later.png"
    ) as (waiting, release):
        leika_server.gui.add_preview_button("Ordered report", lambda _: document)
        dialog = _press(leika_page, "Ordered report")
        first = dialog.get_by_role("img", name="First figure", exact=True)
        expect(first).to_have_js_property("naturalWidth", 8)
        assert waiting.wait(15)
        expect(dialog.get_by_role("button", name="Download ordered.md")).to_be_disabled()
        expect(dialog.get_by_role("button", name="Expand image: First figure")).to_be_visible()
        first_link = dialog.get_by_role("link", name="First figure", exact=True)
        expect(first_link.locator("button")).to_have_count(0)
        release.set()
        expect(_download(dialog, "ordered.md")).to_be_visible()
        expect(first).to_have_js_property("naturalWidth", 8)


def test_streamed_blocks_extend_the_reader_and_keep_its_scroll_anchor(
    gui, leika_page, tmp_path, monkeypatch
):
    from leika import _gui_handles

    (tmp_path / "figure.png").write_bytes(_png(600, 400))
    paragraph = "A paragraph we can read while the rest arrives. " * 12 + "\n\n"
    source = "# Streamed report\n\n![Figure](figure.png)\n\n" + paragraph * 22
    source += "## Keep reading here\n\n" + paragraph * 300 + "## End of streamed report\n"
    report = tmp_path / "streamed.md"
    report.write_text(source)
    release_text = threading.Event()
    stream = _gui_handles.iter_preview_text

    def delayed_stream(*args):
        for part in stream(*args):
            yield part
            if part[2] == 1:
                assert release_text.wait(15), "test did not release remaining text"

    monkeypatch.setattr(_gui_handles, "iter_preview_text", delayed_stream)
    handle = gui.add_preview_button("Stream report", lambda _: report)
    dialog = _dialog(leika_page)
    first = dialog.get_by_role("heading", name="Streamed report", exact=True)
    middle = dialog.get_by_role("heading", name="Keep reading here", exact=True)
    end = dialog.get_by_role("heading", name="End of streamed report")
    download = _download(dialog, "streamed.md")

    def anchored() -> None:
        """Earlier blocks kept their nodes, and the reader's anchor did not move."""
        assert first.evaluate("node => node === window.firstStreamedHeading")
        assert middle.evaluate("node => node === window.streamAnchor")
        shift = "node => Math.abs(node.getBoundingClientRect().top - window.streamAnchorTop)"
        assert middle.evaluate(shift) < 3

    with _hold(monkeypatch, handle, "_prepared") as (_, release_images):
        try:
            _press(leika_page, "Stream report")
            expect(first).to_be_visible()
            first.evaluate("node => window.firstStreamedHeading = node")
            # Beyond the first 8 KiB, with the rest of the text still held.
            expect(middle).to_have_count(1)
            expect(end).to_have_count(0)
            middle.scroll_into_view_if_needed()
            # The blocks a jump brings into view render a frame later, at
            # their full size, which only Chromium's scroll anchoring makes up
            # for; the reader's place is where the view settles.
            leika_page.evaluate(
                "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
            )
            middle.evaluate(
                "node => { window.streamAnchor = node;"
                " window.streamAnchorTop = node.getBoundingClientRect().top; }"
            )
            release_text.set()
            expect(end).to_have_count(1, timeout=10000)
            anchored()
            expect(download).to_have_count(0)
            release_images.set()
            expect(dialog.locator("img")).to_have_count(1)
            expect(download).to_have_count(1)
            leika_page.wait_for_timeout(300)
            anchored()
        finally:
            release_text.set()


@pytest.mark.parametrize("callable_source", [False, True])
def test_reopening_markdown_reuses_transfer_decode_and_parse_but_refreshes_changes(
    leika_server, page, tmp_path, monkeypatch, callable_source
):
    from leika._client_handle import ClientHandle

    page.add_init_script(
        """(() => {
          window.previewWorkerStarts = window.previewDocumentsParsed = window.previewBlobReads = 0;
          const BrowserWorker = window.Worker;
          window.Worker = class extends BrowserWorker {
            constructor(...args) {
              super(...args);
              window.previewWorkerStarts += 1;
              this.addEventListener("message", ({ data }) => {
                if (data.complete && data.source !== undefined) window.previewDocumentsParsed += 1;
              });
            }
          };
          const read = Blob.prototype.text;
          Blob.prototype.text = function(...args) {
            window.previewBlobReads += 1;
            return read.apply(this, args);
          };
        })();"""
    )
    document = tmp_path / "cached.md"
    (tmp_path / "figure.png").write_bytes(_png(8, 6))
    tail = "\n\n![Final figure](figure.png)\n"
    # Larger than the old shared parse cache's per-document admission limit.
    document.write_text("# Cached report\n\n" + "A readable paragraph. " * 28_000 + tail)
    transfers = []
    original_send = ClientHandle._send_preview

    def record_send(self, *args, **kwargs):
        transfers.append(kwargs.get("disposition", "preview"))
        return original_send(self, *args, **kwargs)

    monkeypatch.setattr(ClientHandle, "_send_preview", record_send)
    provider_calls = []

    def provide(_):
        provider_calls.append(True)
        return document

    handle = leika_server.gui.add_preview_button(
        "Cached report", provide if callable_source else document
    )
    clicks = []
    handle.on_click(lambda _: clicks.append(True))
    page.goto(leika_server.url)
    dialog = _press(page, "Cached report")
    expect(dialog.locator("img")).to_have_count(1, timeout=15_000)
    expect(_download(dialog, "cached.md")).to_be_visible()
    button = page.get_by_role("button", name="Cached report", exact=True, include_hidden=True)
    expect(button).to_be_enabled()
    # Closing before the complete parse lands would leave nothing to reuse.
    page.wait_for_function("window.previewDocumentsParsed > 0")
    workers_and_decodes = "[window.previewWorkerStarts, window.previewBlobReads]"
    first_open = page.evaluate(workers_and_decodes)
    assert len(transfers) == 1
    _close(page)

    # With the server's revalidation held, the whole cached document shows,
    # prepared images included, with no new decode or parse.
    with _hold(monkeypatch, handle, "_prepared", timeout=10) as (checking, _):
        _press(page, "Cached report")
        expect(dialog.get_by_role("heading", name="Cached report")).to_be_visible(timeout=1_000)
        expect(dialog.locator("img")).to_have_count(1)
        expect(_download(dialog, "cached.md")).to_be_visible()
        assert checking.wait(2)
        assert page.evaluate(workers_and_decodes) == first_open
    expect(button).to_be_enabled()
    assert len(clicks) == 2
    if callable_source:
        assert len(provider_calls) == 2
    assert len(transfers) == 1
    assert page.evaluate(workers_and_decodes) == first_open

    _close(page)
    document.write_text("# Changed while closed\n" + tail)
    _press(page, "Cached report")
    expect(dialog.get_by_role("heading", name="Changed while closed")).to_be_visible()
    expect(dialog.locator("img")).to_have_count(1)
    expect(button).to_be_enabled()
    assert len(transfers) == 2

    if not callable_source:
        document.write_text("# Changed while open\n" + tail)
        changed = dialog.get_by_role("heading", name="Changed while open")
        expect(changed).to_be_visible(timeout=5_000)
        expect(dialog.locator("img")).to_have_count(1)
        assert len(transfers) == 3

    # Reload still forces a reread, running a provider again.
    before_reload = len(transfers)
    dialog.get_by_role("button", name="Reload", exact=True).click()
    wait_until(lambda: len(transfers) == before_reload + 1)


def _settled_rect(page: Page) -> dict[str, int]:
    """The dialog's box once its body has loaded and its animations ended."""
    dialog = _dialog(page)
    expect(dialog).to_be_visible()
    expect(dialog.locator('[data-slot="spinner"]')).to_have_count(0)
    _settle(page)
    return dialog.evaluate(
        """el => {
          const box = el.getBoundingClientRect();
          const rounded = (key) => [key, Math.round(box[key])];
          return Object.fromEntries(["x", "y", "width", "height"].map(rounded));
        }"""
    )


def _opened_size(page: Page, label: str) -> tuple[int, int]:
    _press(page, label)
    rect = _settled_rect(page)
    _close(page)
    return (rect["width"], rect["height"])


def test_every_file_opens_at_the_window_height(gui, leika_page):
    """A PDF, writing or a file Leika cannot show opens as tall as the window
    allows, so a browser's PDF viewer has as much room as writing."""
    gui.add_preview_button("Show paper", b"%PDF-1.4\n%%EOF\n", filename="paper.pdf")
    gui.add_preview_button("Show notes", b"# Hi\n", filename="notes.md")
    gui.add_preview_button("Show data", b"\x00\x01", filename="data.bin")
    viewport = leika_page.viewport_size
    assert viewport is not None
    labels = ("Show paper", "Show notes", "Show data")
    sizes = {label: _opened_size(leika_page, label) for label in labels}
    window = (viewport["width"] - 32, viewport["height"] - 32)
    assert sizes == dict.fromkeys(sizes, window), sizes


def test_a_preview_can_fill_the_window_and_remembers_it_per_file(gui, leika_page):
    """Full window is remembered per preview, across closing and reopening."""
    gui.add_preview_button("Show paper", b"%PDF-1.4\n%%EOF\n", filename="paper.pdf")
    gui.add_preview_button("Show notes", b"# Hi\n", filename="notes.md")
    dialog = _dialog(leika_page)
    viewport = leika_page.viewport_size
    assert viewport is not None
    paper = _opened_size(leika_page, "Show paper")

    _press(leika_page, "Show paper")
    expect(_download(dialog, "paper.pdf")).to_be_visible()
    # Left to right: the two things to do with the file, the popup, then leaving.
    corners = dialog.evaluate(
        """el => [...el.querySelectorAll('a, button')].map(node => ({
             label: node.getAttribute('aria-label') ?? node.textContent.trim(),
             right: node.getBoundingClientRect().right,
           }))"""
    )
    right = {corner["label"]: corner["right"] for corner in corners}
    download = next(value for label, value in right.items() if label.startswith("Download"))
    assert right["Reload"] < download < right["Full window"] < right["Close"], right

    full_window = dialog.get_by_role("button", name="Full window")
    expect(full_window).to_have_attribute("aria-pressed", "false")
    full_window.click()
    expect(dialog).to_have_attribute("data-leika-preview-fullscreen", "true")
    expect(full_window).to_have_attribute("aria-pressed", "true")
    full = _settled_rect(leika_page)
    assert full == {"x": 0, "y": 0, "width": viewport["width"], "height": viewport["height"]}
    # Square-cornered, where a windowed preview takes the floating panel's corners.
    expect(dialog).to_have_css("border-radius", "0px")

    # Another preview is untouched, and this one opens the way it was left.
    _close(leika_page)
    _press(leika_page, "Show notes")
    expect(dialog).to_be_visible()
    expect(dialog).not_to_have_attribute("data-leika-preview-fullscreen", "true")
    _close(leika_page)
    _press(leika_page, "Show paper")
    expect(dialog).to_have_attribute("data-leika-preview-fullscreen", "true")
    full_window.click()
    expect(dialog).not_to_have_attribute("data-leika-preview-fullscreen", "true")
    _close(leika_page)
    assert _opened_size(leika_page, "Show paper") == paper


def test_only_the_document_scrolls_not_the_dialog_around_it(gui, leika_page):
    # Layout sizes the frame, so a title a long name wraps cannot make the popup a second
    # scroller, and overscroll containment keeps a document's end from scrolling the dialog.
    name = "a-report-with-a-name-long-enough-to-wrap-the-title-twice-over.md"
    body = "\n\n".join(f"Paragraph {index} of the report." for index in range(120))
    gui.add_preview_button("Show report", f"# Report\n\n{body}\n".encode(), filename=name)

    dialog = _press(leika_page, "Show report")
    expect(dialog).to_contain_text(name)
    # Measure the reading layout, not the spinner frame before the Blob is read.
    expect(dialog.get_by_text("Paragraph 119 of the report.", exact=True)).to_be_attached()
    frame = _frame(leika_page)
    overflow = "element => element.scrollHeight - element.clientHeight"
    assert frame.evaluate(overflow) > 0, "the document should have somewhere to scroll"
    assert dialog.evaluate(overflow) == 0, "the popup itself should not scroll"

    frame.hover()
    for delta in (400, -400):
        for _ in range(30):
            leika_page.mouse.wheel(0, delta)
        leika_page.wait_for_timeout(200)
        if delta > 0:
            assert frame.evaluate("el => el.scrollTop") > 0
        assert dialog.evaluate("el => el.scrollTop") == 0


def test_a_keyboard_close_returns_focus_to_the_opener(gui, leika_page):
    """Escape hands focus back to the control that opened the preview, so
    the reader carries on from it; a pointer close leaves it unfocused, with
    no ring or tooltip."""
    page = leika_page
    gui.add_preview_button("Show notes", b"# Notes\n", filename="notes.md")
    gui.add_image(np.zeros((20, 30, 3), dtype=np.uint8), label="Frame")
    dialog = _dialog(page)
    for opener in (
        page.get_by_role("button", name="Show notes", exact=True),
        page.get_by_role("button", name="Expand image"),
    ):
        opener.focus()
        page.keyboard.press("Enter")
        expect(dialog).to_be_visible()
        _close(page)
        expect(opener).to_be_focused()

        opener.click()
        expect(dialog).to_be_visible()
        dialog.get_by_role("button", name="Close").click()
        expect(dialog).to_have_count(0)
        expect(opener).not_to_be_focused()


@pytest.mark.parametrize("style", ["comfortable", "compact"])
def test_the_file_sits_in_a_pane_below_the_title_row(leika_server, page, style):
    """Below the title row, the file sits as a pane does in the workspace: the
    popup is the window's chrome, and the body is filled, rounded and raised
    as the workspace's panes are in either style, with its contents clipped to
    its corners. The row sits as far below the popup's top as above the
    body."""
    if style == "compact":
        page.add_init_script(
            "localStorage.setItem('leika.settings.v4', JSON.stringify({style: 'compact'}))"
        )
    open_leika(page, leika_server.url)
    leika_server.panes.add_row().add_pane(pane_id="notes", title="Notes")
    leika_server.gui.add_preview_button("Show notes", b"# Notes\n", filename="notes.md")
    workspace_pane = page.locator('[data-viewport-pane="notes"]')
    expect(workspace_pane).to_be_visible()
    expect(page.locator("html")).to_have_attribute("data-leika-style", style)
    page.get_by_role("button", name="Show notes", exact=True).click()
    dialog = _dialog(page)
    body = dialog.locator('[data-slot="preview-body"]')
    expect(_frame(page)).to_be_visible()
    paint = body.evaluate(
        """(body, pane) => {
            // Tailwind composes empty shadow layers; only drawn ones count.
            const look = (element) => {
                const style = getComputedStyle(element);
                return {
                    fill: style.backgroundColor,
                    radius: style.borderTopLeftRadius,
                    shadow: style.boxShadow
                        .split(/,(?![^(]*\\))/)
                        .map((layer) => layer.trim())
                        .filter((layer) => layer !== "none" && !layer.endsWith(" 0px 0px 0px 0px")),
                };
            };
            return {
                body: look(body),
                pane: look(pane),
                popup: getComputedStyle(body.closest('[data-slot="dialog-content"]')).backgroundColor,
                chrome: getComputedStyle(document.body).backgroundColor,
                overflow: getComputedStyle(body).overflow,
            };
        }""",
        workspace_pane.element_handle(),
    )
    assert paint["body"] == paint["pane"], paint
    assert paint["popup"] == paint["chrome"] != paint["body"]["fill"], paint
    assert paint["overflow"] == "clip", paint
    if style == "compact":
        assert paint["body"]["radius"] == "0px" and paint["body"]["shadow"] == [], paint
    else:
        assert paint["body"]["radius"] != "0px" and paint["body"]["shadow"] != [], paint
    title = dialog.locator('[data-slot="dialog-title"], h2').first
    row = title.locator("xpath=..").bounding_box()
    popup = dialog.bounding_box()
    outline = body.bounding_box()
    assert row is not None and popup is not None and outline is not None
    above, below = row["y"] - popup["y"], outline["y"] - (row["y"] + row["height"])
    assert below > 0 and abs(above - below) < 0.5, (above, below)


def test_the_title_row_keeps_the_controls_together_in_reading_order(gui, leika_page):
    """The title truncates beside the controls, which close up whichever are
    offered (a sent file has no Reload) and are tabbed through as they are
    read, ending with Close."""
    leika_page.set_viewport_size({"width": 1400, "height": 800})
    name = "a-report-" + "with-a-name-long-enough-to-reach-the-controls-" * 4 + "end.md"
    gui.add_button("Send report").on_click(
        lambda event: event.client.send_file_preview(name, CONTENTS_DOCUMENT)
    )
    dialog = _press(leika_page, "Send report")
    expect(_download(dialog, name)).to_be_visible()
    expect(_contents_toggle(leika_page)).to_be_visible()

    title = dialog.locator('[data-slot="dialog-title"]')
    expect(title).to_have_attribute("title", name)
    assert title.evaluate("el => el.scrollWidth > el.clientWidth"), "the title should truncate"
    controls = dialog.evaluate(
        """el => [...el.querySelectorAll('a, button')]
             .filter(node => !node.closest('.typeset, [data-leika-document-contents]'))
             .map(node => {
               const box = node.getBoundingClientRect();
               return {label: node.getAttribute('aria-label') ?? node.textContent.trim(),
                       left: box.left, right: box.right, top: box.top};
             })"""
    )
    labels = [control["label"] for control in controls]
    assert labels == ["Table of contents", f"Download {name}", "Full window", "Close"], labels
    assert title.evaluate("el => el.getBoundingClientRect().right") <= controls[0]["left"]
    gaps = {round(b["left"] - a["right"]) for a, b in zip(controls, controls[1:])}
    assert gaps == {4}, gaps
    assert len({round(control["top"]) for control in controls}) == 1

    # Focus starts on the popup itself, once it has opened, which WebKit
    # takes a few frames longer to reach; Tab then walks the row left to right.
    expect(dialog).to_be_focused()
    reached = []
    for _ in labels:
        leika_page.keyboard.press("Tab")
        reached.append(
            leika_page.evaluate(
                "() => document.activeElement.getAttribute('aria-label')"
                " ?? document.activeElement.textContent.trim()"
            )
        )
    assert reached == labels, reached


def test_long_lines_stay_inside_a_narrow_popup(gui, leika_page):
    """Nothing widens the popup past the window: an unbroken line in prose or
    a file name on the download card wraps, and a contents list turned on in a
    wide window leaves a narrow one's document a single column."""
    page = leika_page
    # No space, hyphen or slash to break at.
    path = "/mnt/runs/" + "checkpoint_with_a_long_name_" * 8 + "model.safetensors"
    gui.add_preview_button("Show notes", f"Saved to {path}\n".encode(), filename="notes.txt")
    gui.add_preview_button("Show weights", b"\0" * 8, filename=path.rsplit("/", 1)[1])
    heading = path.replace("/", "_")
    report = f"# {heading}\n\n{_FILLER}## Results\n\n{_FILLER}".encode()
    gui.add_preview_button("Show report", report, filename="report.md")
    dialog = _dialog(page)
    fits = "el => el.scrollWidth <= el.clientWidth"

    page.set_viewport_size({"width": 1400, "height": 800})
    _press(page, "Show report")
    expect(_show_contents(page)).to_be_visible()
    _close(page)

    page.set_viewport_size({"width": 390, "height": 800})
    for label, text in (
        ("Show notes", "Saved to"),
        ("Show weights", "Leika cannot preview this kind of file."),
        ("Show report", "Results"),
    ):
        _press(page, label)
        expect(dialog).to_contain_text(text)
        _settle(page)
        assert dialog.evaluate(fits), label
        assert _frame(page).evaluate(fits), label
        _close(page)
    _press(page, "Show report")
    expect(dialog).to_contain_text("Results")
    expect(_contents(page)).to_be_hidden()
    expect(_contents_toggle(page)).to_be_hidden()


def test_a_wide_table_or_code_block_shows_its_scrollbar(gui, leika_page):
    """A clipped column is not mistaken for the end of the table."""
    columns = range(30)
    table = "| " + " | ".join(f"column_{index}" for index in columns) + " |\n"
    table += "|" + "---|" * len(columns) + "\n| " + " | ".join("0.0" for _ in columns) + " |\n"
    code = "```\n" + "a_long_line_of_code_" * 40 + "\n```\n"
    gui.add_preview_button("Show wide", f"# Wide\n\n{table}\n{code}".encode(), filename="wide.md")
    dialog = _press(leika_page, "Show wide")
    # Headless browsers draw no scrollbars, so the style is what is checked,
    # as this browser computes a thin one: Playwright's Firefox hides them all.
    thin = leika_page.evaluate(
        """() => {
          const probe = document.body.appendChild(document.createElement("div"));
          probe.style.scrollbarWidth = "thin";
          const width = getComputedStyle(probe).scrollbarWidth;
          probe.remove();
          return width;
        }"""
    )
    for scroller in (dialog.locator(".typeset-scroll"), dialog.locator(".typeset pre")):
        expect(scroller).to_be_visible()
        # A block below the first screen is laid out once it mounts.
        wait_until(
            lambda scroller=scroller: scroller.evaluate(
                """(el, thin) => el.scrollWidth > el.clientWidth
                     && getComputedStyle(el).scrollbarWidth === thin""",
                thin,
            ),
            timeout=5,
        )


def test_a_watched_file_is_shown_again_in_place_when_rewritten(gui, leika_page, tmp_path):
    """A preview follows its file unprompted, in the same dialog and at the
    reader's place, which outlasts a watch that finds the file mid-rewrite."""
    log = tmp_path / "log.txt"
    steps = "\n".join(f"step {index:04d}  loss=0.5" for index in range(400))
    log.write_text(f"status: running\n{steps}")
    gui.add_preview_button("Show log", log)

    dialog = _press(leika_page, "Show log")
    expect(dialog).to_contain_text("step 0399")
    frame = _frame(leika_page)
    frame.evaluate("el => { el.scrollTop = 600; }")
    log.write_text(f"status: converged\n{steps}\nstep 0400  loss=0.4")

    expect(dialog).to_contain_text("status: converged")
    expect(dialog).not_to_contain_text("status: running")
    expect(dialog).to_contain_text("step 0400")
    expect(dialog).to_have_count(1)
    expect(frame).to_have_js_property("scrollTop", 600)

    # Rewriting in place empties the file first. Held empty, a watch shows it
    # so, which pulls the frame to the top; the whole file restores the place.
    with log.open("w") as rewriting:
        expect(dialog).not_to_contain_text("step 0399")
        expect(frame).to_have_js_property("scrollTop", 0)
        rewriting.write(f"status: finished\n{steps}")
    expect(dialog).to_contain_text("status: finished")
    expect(frame).to_have_js_property("scrollTop", 600)


def test_reload_asks_the_button_again_and_waits_for_the_readers_scroll(gui, leika_page):
    """Computed contents cannot be watched, so the Reload corner is a press."""
    presses = 0

    def content(_: leika.GuiEvent) -> bytes:
        nonlocal presses
        presses += 1
        # The first reload answers with the contents already shown.
        return f"# Reading {max(presses - 1, 1)}\n".encode()

    gui.add_preview_button("Show reading", content, filename="reading.md")
    dialog = _press(leika_page, "Show reading")
    expect(dialog).to_contain_text("Reading 1")
    reload = dialog.get_by_role("button", name="Reload")

    # A local answer lands within a frame or two; the spin still finishes the
    # turn it started, since a twitch reads as the button failing. An
    # unchanged answer stops it too, well before the 10 s give-up.
    icon = dialog.locator("[data-leika-preview-reload] svg")
    spinning = re.compile(r"\banimate-spin\b")
    for shown in ("Reading 1", "Reading 2"):
        started = time.monotonic()
        reload.click()
        expect(icon).to_have_class(spinning)
        expect(dialog).to_contain_text(shown)
        expect(icon).not_to_have_class(spinning)
        # One turn of `animate-spin` is 1s; a slow machine can only lengthen it.
        assert time.monotonic() - started >= 0.9
    expect(dialog).to_have_count(1)

    # A reload that lands mid-scroll waits for the reading frame's scrollend.
    frame = _frame(leika_page)
    assert frame.evaluate("element => 'onscrollend' in element")
    for displayed in (2, 3):
        # A synthetic scroll that moves nothing never ends by itself, which
        # holds the gesture open without racing a real one.
        frame.dispatch_event("scroll")
        reload.click()
        wait_until(lambda: presses == displayed + 2)
        leika_page.wait_for_timeout(250)
        expect(dialog).to_contain_text(f"Reading {displayed}")
        expect(dialog).not_to_contain_text(f"Reading {displayed + 1}")

        frame.dispatch_event("scrollend")
        expect(dialog).to_contain_text(f"Reading {displayed + 1}")
        expect(dialog).not_to_contain_text(f"Reading {displayed}")


_FILLER = "Prose that is here to make the document longer than the frame.\n\n" * 12
CONTENTS_DOCUMENT = (
    f"# Training report\n\n{_FILLER}\n## Setup\n\n{_FILLER}\n### Seeds\n\n"
    "Every configuration was given the same one.\n\n"
    f"## Results\n\n{_FILLER}\n##### An aside\n\n"
    "Too deep for the list: it is four levels under the shallowest heading here.\n"
).encode()


def _contents(page: Page) -> Locator:
    return _dialog(page).locator("[data-leika-document-contents]")


def _contents_toggle(page: Page) -> Locator:
    return _dialog(page).get_by_role("button", name="Table of contents")


def _show_contents(page: Page) -> Locator:
    """Open the contents list, which is closed by default."""
    _contents_toggle(page).click()
    return _contents(page)


def _marked(page: Page) -> list[str]:
    return _contents(page).locator("a[aria-current]").all_inner_texts()


def test_a_document_lists_its_contents_where_there_is_room_and_remembers_it_per_file(
    gui, leika_page
):
    """The contents list: offered by headings, shown beside the document where
    there is room, marking the section at the top of the view. It and full
    window are remembered per file across reloads."""
    page = leika_page
    page.set_viewport_size({"width": 900, "height": 800})
    gui.add_preview_button("Show notes", CONTENTS_DOCUMENT, filename="notes.md")
    gui.add_preview_button("Show other", CONTENTS_DOCUMENT, filename="other.md")
    address = page.url
    dialog = _dialog(page)
    contents = _contents(page)
    toggle = _contents_toggle(page)

    _press(page, "Show notes")
    expect(dialog).to_contain_text("Training report")
    expect(contents).to_have_count(0)
    # Offered for the headings, where the list has room beside the document.
    expect(toggle).to_be_hidden()
    page.set_viewport_size({"width": 1400, "height": 800})
    expect(toggle).to_have_attribute("aria-pressed", "false")
    toggle.click()
    expect(toggle).to_have_attribute("aria-pressed", "true")
    expect(contents).to_be_visible()
    # Three levels down from the shallowest heading, and no further.
    expect(contents.get_by_role("link")).to_have_text(
        ["Training report", "Setup", "Seeds", "Results"]
    )
    _settle(page)
    assert contents.evaluate(
        "(list, text) => list.getBoundingClientRect().left >= text.getBoundingClientRect().right",
        dialog.locator(".typeset > p").first.element_handle(),
    ), "the list belongs in the right-hand margin"
    assert _marked(page) == ["Training report"]

    frame = _frame(page)
    dialog.get_by_role("heading", name="Setup").evaluate(_SCROLL_TO, 0)
    expect(contents.get_by_role("link", name="Setup")).to_have_attribute("aria-current", "location")
    assert _marked(page) == ["Setup"]
    # Color marks the section; entries have no left rule.
    styles = contents.evaluate(
        """el => ({
             marked: getComputedStyle(el.querySelector('a[aria-current]')).color,
             rest: getComputedStyle(el.querySelector('a:not([aria-current])')).color,
             borderless: [...el.querySelectorAll('li')].every(
               row => getComputedStyle(row).borderLeftWidth === '0px'),
           })"""
    )
    assert styles["marked"] != styles["rest"], styles
    assert styles["borderless"], styles

    # An entry is followed like a link in the file, and the list stays put.
    contents.get_by_role("link", name="Results").click()
    expect(contents.get_by_role("link", name="Results")).to_have_attribute(
        "aria-current", "location"
    )
    assert page.url == address
    sticky = (
        "el => Math.round(el.getBoundingClientRect().top - el.closest("
        "'[data-slot=\"file-preview-reading-frame\"]').getBoundingClientRect().top)"
    )
    assert contents.evaluate(sticky) == 0
    frame.evaluate("el => { el.scrollTop = 0; }")
    first_entry = contents.get_by_role("link", name="Training report")
    expect(first_entry).to_have_attribute("aria-current", "location")
    _close(page)

    _press(page, "Show notes")
    expect(contents).to_be_visible()
    # A remembered list mounts with the popup. Its first heading measurement
    # must be settled and to scale: just above Seeds is still Setup.
    _settle(page)
    # 40px: clear of the section line's 24px arrival slack whatever the fonts.
    dialog.get_by_role("heading", name="Seeds").evaluate(_SCROLL_TO, 40)
    expect(contents.get_by_role("link", name="Setup")).to_have_attribute("aria-current", "location")
    page.get_by_role("button", name="Full window").click()
    _close(page)

    _press(page, "Show other")
    expect(dialog).to_contain_text("Training report")
    expect(contents).to_have_count(0)
    expect(dialog).not_to_have_attribute("data-leika-preview-fullscreen", "true")
    _close(page)

    page.reload()
    _press(page, "Show notes")
    expect(dialog).to_have_attribute("data-leika-preview-fullscreen", "true")
    expect(toggle).to_have_attribute("aria-pressed", "true")
    expect(contents).to_be_visible()
    # Turning both back off removes the file from the stored sets.
    page.get_by_role("button", name="Full window").click()
    toggle.click()
    _close(page)

    page.reload()
    _press(page, "Show notes")
    expect(toggle).to_have_attribute("aria-pressed", "false")
    expect(dialog).not_to_have_attribute("data-leika-preview-fullscreen", "true")
    expect(contents).to_have_count(0)


def test_contents_entries_wrap_and_show_keyboard_focus(gui, leika_page):
    """A long heading wraps within the list, and an entry focused from the
    keyboard is ringed as a link in the document is, inside the list's edges."""
    page = leika_page
    page.set_viewport_size({"width": 1400, "height": 800})
    heading = "torch_nn_functional_scaled_dot_product_attention_" * 3
    document = f"# Report\n\n{_FILLER}## {heading}\n\n{_FILLER}".encode()
    gui.add_preview_button("Show report", document, filename="report.md")
    _press(page, "Show report")
    contents = _show_contents(page)
    expect(contents).to_be_visible()
    assert contents.evaluate("el => el.scrollWidth <= el.clientWidth")

    entry = contents.get_by_role("link", name="Report")
    focus_from_keyboard(entry)
    ring = entry.evaluate(
        """el => {
          const style = getComputedStyle(el);
          return [style.outlineStyle, style.outlineWidth, style.outlineOffset];
        }"""
    )
    assert ring == ["solid", "2px", "-2px"], ring


def test_the_contents_mark_stays_on_screen_without_taking_the_lists_scroll(gui, leika_page):
    leika_page.set_viewport_size({"width": 1400, "height": 800})
    sections = "".join(f"## Section {index}\n\nOne line about it.\n\n" for index in range(40))
    sections_document = f"# Report\n\n{_FILLER}{sections}".encode()
    gui.add_preview_button("Show sections", sections_document, filename="sections.md")
    short = b"# Report\n\nOne paragraph.\n\n## Files\n\nAnd one more.\n"
    gui.add_preview_button("Show short", short, filename="short.md")
    gui.add_preview_button("Show flat", CONTENTS_DOCUMENT.replace(b"#", b""), filename="flat.md")
    gui.add_preview_button("Show plain", CONTENTS_DOCUMENT, filename="plain.txt")
    dialog = _dialog(leika_page)

    # A list longer than the window has its own scroll, which the mark moves
    # only when the mark itself moves.
    _press(leika_page, "Show sections")
    contents = _show_contents(leika_page)
    expect(contents).to_be_visible()
    _settle(leika_page)
    frame = _frame(leika_page)
    contents.evaluate("el => { el.scrollTop = el.scrollHeight; }")
    parked = contents.evaluate("el => el.scrollTop")
    assert parked > 0, "the list should be long enough to scroll"
    frame.evaluate("el => { el.scrollTop += 40; }")
    # The mark is measured on an animation frame, a beat after the scroll.
    leika_page.wait_for_timeout(300)
    assert contents.evaluate("el => el.scrollTop") == parked
    assert _marked(leika_page) == ["Report"]

    # Short last sections never reach the top of the frame, so at the end the
    # mark is on the topmost heading on screen, and the list shows its entry.
    frame.evaluate("el => { el.scrollTop = el.scrollHeight; }")
    leika_page.wait_for_timeout(300)
    marked = contents.locator("a[aria-current]")
    expect(marked).to_have_count(1)
    assert marked.evaluate(
        """el => {
             const frame = el.closest('[data-slot="file-preview-reading-frame"]')
               .getBoundingClientRect();
             const list = el.closest('[data-leika-document-contents]').getBoundingClientRect();
             const entry = el.getBoundingClientRect();
             const id = 'user-content-' + el.getAttribute('href').slice(1);
             const heading = document.getElementById(id).getBoundingClientRect();
             return heading.top >= frame.top - 1 && heading.top < frame.bottom
               && entry.top >= list.top - 1 && entry.bottom <= list.bottom + 1;
           }"""
    ), marked.inner_text()
    _close(leika_page)

    # A document that fits is at its scroll's end from the start, and its
    # reader is still in the first section.
    _press(leika_page, "Show short")
    expect(_show_contents(leika_page)).to_be_visible()
    _settle(leika_page)
    leika_page.wait_for_timeout(300)
    assert _marked(leika_page) == ["Report"]
    _close(leika_page)

    # With nothing to list, nothing is offered: no headings, or no Markdown.
    _press(leika_page, "Show flat")
    expect(dialog).to_contain_text("Training report")
    expect(_contents_toggle(leika_page)).to_have_count(0)
    _close(leika_page)
    _press(leika_page, "Show plain")
    expect(dialog.locator("pre")).to_contain_text("# Training report")
    expect(_contents_toggle(leika_page)).to_have_count(0)


def _long_log(status: str) -> str:
    steps = "\n".join(f"step {index:04d}  loss=0.5" for index in range(400))
    return f"status: {status}\n{steps}"


def test_a_reconnect_keeps_the_preview_at_the_readers_place_and_watching(
    leika_server, page, tmp_path
):
    """A dropped connection, as a phone's backgrounded tab has, leaves the
    preview as it was, the same dialog at the same place, and the next
    connection watches its file."""
    log = tmp_path / "log.txt"
    log.write_text(_long_log("running"))
    leika_server.gui.add_preview_button("Show log", log)
    page.add_init_script(RECORD_SOCKETS)
    open_leika(page, leika_server.url)
    dialog = _press(page, "Show log")
    expect(dialog).to_contain_text("step 0399")
    frame = _frame(page)
    frame.evaluate("el => { el.scrollTop = 600; window.keptFrame = el; }")

    # Dropped while hidden, the page waits to reconnect until it is shown.
    set_visibility(page, "hidden")
    page.evaluate("() => window.connectionTestSockets.at(-1).close()")
    wait_until(lambda: not leika_server.clients)
    log.write_text(_long_log("converged"))
    set_visibility(page, "visible")
    expect(page.locator(READY)).to_be_visible()
    expect(dialog).to_contain_text("status: converged")
    assert frame.evaluate("el => el === window.keptFrame")
    expect(frame).to_have_js_property("scrollTop", 600)


def test_a_press_a_dropped_connection_cut_off_gets_its_file_from_the_next(leika_server, page):
    """The next connection asks for the file as Reload does, so the press's
    callbacks run once."""
    presses, calls = [], []

    def content(_: leika.GuiEvent) -> bytes:
        calls.append(1)
        return b"# Notes\n"

    button = leika_server.gui.add_preview_button("Show notes", content, filename="notes.md")
    button.on_click(lambda _: presses.append(1))
    page.add_init_script(RECORD_SOCKETS)
    open_leika(page, leika_server.url)
    # The press's answer is held, then dropped with its connection.
    page.evaluate("() => { window.heldFrames = []; }")
    dialog = _press(page, "Show notes")
    wait_until(lambda: calls and presses)
    page.evaluate(
        "() => { window.heldFrames = null; window.connectionTestSockets.at(-1).close(); }"
    )
    expect(dialog).to_contain_text("Notes")
    expect(dialog).to_have_count(1)
    assert len(presses) == 1 and len(calls) == 2


def _saved_place(page: Page) -> float | None:
    return page.evaluate(
        "() => JSON.parse(sessionStorage.getItem('leika.open-preview') ?? 'null')?.place ?? null"
    )


def test_a_page_reload_reopens_the_preview_at_the_readers_place(gui, leika_page):
    """A phone discards a backgrounded tab and loads it again: the tab opens
    the preview it showed, asking its button as Reload does, where its reader
    was. One the reader closed, or whose button is gone, stays closed, and
    another tab opens none."""
    presses, calls = [], []

    def content(_: leika.GuiEvent) -> bytes:
        calls.append(1)
        return f"# Notes\n\n{_FILLER * 4}".encode()

    button = gui.add_preview_button("Show notes", content, filename="notes.md")
    button.on_click(lambda _: presses.append(1))
    dialog = _press(leika_page, "Show notes")
    expect(dialog).to_contain_text("Prose that is here")
    frame = _frame(leika_page)
    frame.evaluate("el => { el.scrollTop = 600; }")
    wait_until(lambda: _saved_place(leika_page) == 600)

    leika_page.reload()
    expect(dialog).to_contain_text("Prose that is here")
    expect(frame).to_have_js_property("scrollTop", 600)
    assert len(presses) == 1 and len(calls) == 2
    other = open_leika(leika_page.context.new_page(), leika_page.url)
    expect(_dialog(other)).to_have_count(0)
    other.close()

    _close(leika_page)
    open_leika(leika_page, leika_page.url)
    expect(dialog).to_have_count(0)

    _press(leika_page, "Show notes")
    expect(dialog).to_contain_text("Prose that is here")
    button.remove()
    leika_page.reload()
    expect(leika_page.locator(READY)).to_be_visible()
    expect(dialog).to_have_count(0)
