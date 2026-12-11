"""End-to-end tests of the file preview dialog."""

from __future__ import annotations

import re
import struct
import threading
import time
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from playwright.sync_api import BrowserType, Locator, Page, Route, expect

import leika

from .utils import assert_dialog_on_top, find_free_port, wait_until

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


def test_each_kind_opens_in_its_viewer(
    leika_server: leika.Server, leika_page: Page, tmp_path: Path
) -> None:
    """Each viewer, the download corner, and one Escape closing the dialog."""
    readings = tmp_path / "readings.csv"
    readings.write_bytes(b"time,signal\n0,0.5\n")
    gui = leika_server.gui
    # Hinted openers: a focused tooltip trigger would swallow the next Escape.
    gui.add_preview_button("Show field", _png(8, 6), filename="field.png", hint="A picture")
    gui.add_preview_button("Show readings", readings, hint="A table")
    gui.add_preview_button(
        "Show notes", b"# Heading\n\nSome **bold** prose.\n", filename="notes.md", hint="Docs"
    )
    gui.add_preview_button("Show weights", bytes(range(4)), filename="weights.bin", hint="Weights")
    dialog = _dialog(leika_page)

    def image() -> None:
        image = dialog.locator("img")
        expect(image).to_have_attribute("width", "8")
        expect(image).to_have_attribute("height", "6")
        # Decoded: a broken object URL still renders an <img>.
        expect(image).to_have_js_property("naturalWidth", 8)

    def text() -> None:
        expect(dialog.locator("pre")).to_contain_text("time,signal")

    def markdown() -> None:
        expect(dialog.get_by_role("heading", name="Heading")).to_be_visible()
        expect(dialog.locator("strong")).to_have_text("bold")

    def unsupported() -> None:
        expect(dialog).to_contain_text("no viewer for this kind of file")
        expect(dialog).to_contain_text("4 B")

    for label, filename, check in (
        ("Show field", "field.png", image),
        ("Show readings", "readings.csv", text),
        ("Show notes", "notes.md", markdown),
        ("Show weights", "weights.bin", unsupported),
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
            dialog.get_by_role("link", name=f"Download {filename}").click()
        assert download.value.suggested_filename == filename
        _close(leika_page)
        # Focus is not returned to the opener, which would draw a ring and tooltip.
        assert leika_page.evaluate("document.activeElement === document.body")


def test_previews_work_on_an_http_hostname(browser_type: BrowserType) -> None:
    if browser_type.name != "chromium":
        pytest.skip("This test uses Chromium's local hostname mapping.")
    documents = [
        ("Markdown", "notes.md", b"# HTTP preview", "h1"),
        ("Plain text", "notes.txt", b"HTTP preview", "pre"),
        ("CSV", "notes.csv", b"HTTP preview", "pre"),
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
                expect(dialog.get_by_role("link", name=f"Download {filename}")).to_be_visible()
                _close(page)
            assert errors == []


def test_a_file_a_script_sent_has_nothing_to_reload(
    leika_server: leika.Server, leika_page: Page
) -> None:
    leika_server.gui.add_button("Send it").on_click(
        lambda event: event.client.send_file_preview("sent.md", b"# Sent\n")
    )
    dialog = _press(leika_page, "Send it")
    expect(dialog).to_contain_text("Sent")
    expect(dialog.get_by_role("button", name="Reload")).to_have_count(0)
    expect(dialog.get_by_role("link", name="Download sent.md")).to_be_visible()


def test_a_file_that_cannot_be_shown_closes_the_popup_with_a_notice(
    leika_server: leika.Server, leika_page: Page
) -> None:
    def fail(_: leika.GuiEvent) -> bytes:
        raise OSError("test source is unavailable")

    leika_server.gui.add_preview_button("Show unavailable", fail, filename="missing.md")
    leika_server.gui.add_preview_button(
        "Show capture", b"x" * 4096, filename="capture.bin", max_bytes=1024
    )
    toasts = leika_page.locator('[data-slot="toast"]')
    for label, notice in (
        ("Show unavailable", "Could not preview file"),
        ("Show capture", "Too large to preview"),
    ):
        _press(leika_page, label)
        expect(toasts.filter(has_text=notice)).to_be_visible()
        expect(_dialog(leika_page)).to_have_count(0)


def test_popup_opens_before_the_server_prepares_the_file(
    leika_server: leika.Server, leika_page: Page
) -> None:
    release = threading.Event()
    calls = 0

    def prepare(_: leika.GuiEvent) -> bytes:
        nonlocal calls
        calls += 1
        assert release.wait(timeout=10), "test did not release file preparation"
        return b"# Ready after preparation\n"

    leika_server.gui.add_preview_button("Prepare report", prepare, filename="report.md")
    dialog = _dialog(leika_page)
    reload = dialog.get_by_role("button", name="Reload", exact=True)
    try:
        _press(leika_page, "Prepare report")
        expect(dialog).to_be_visible(timeout=1_000)
        expect(dialog.get_by_role("status", name="Loading")).to_be_visible()
        # The filename is not known yet, only the button's label.
        download = dialog.get_by_role("button", name=re.compile(r"^Download "))
        # The corners are in place from the first paint, disabled until the file arrives.
        for control in (reload, download):
            expect(control).to_be_disabled()
            expect(control).to_have_css("opacity", "0.5")
            control.evaluate("element => element.click()")
        _settle(leika_page)
        reload_box = reload.bounding_box()
        download_box = download.bounding_box()
        dialog.evaluate("element => { window.loadingPopup = element; }")
    finally:
        release.set()

    expect(dialog.get_by_role("heading", name="Ready after preparation")).to_be_visible()
    expect(reload).to_be_enabled()
    download = dialog.get_by_role("link", name="Download report.md")
    expect(download).to_be_enabled()
    assert reload.bounding_box() == reload_box
    assert download.bounding_box() == download_box
    assert calls == 1
    assert dialog.evaluate("element => element === window.loadingPopup")


@pytest.mark.parametrize("size_bytes", [512 * 1024, 8 * 1024 * 1024])
def test_first_screen_is_readable_while_the_rest_is_still_preparing(
    leika_server: leika.Server,
    leika_page: Page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    size_bytes: int,
) -> None:
    report = tmp_path / "progressive.md"
    first = b"# Read this immediately\n\nThe first screen is ready.\n\n"
    paragraph = b"Later paragraph. " + b"More readable text. " * 50 + b"\n\n"
    report.write_bytes(
        first + paragraph * (size_bytes // len(paragraph)) + b"\n\n## Last streamed section\n"
    )
    # A callable is never warmed, so this is a cold first press.
    handle = leika_server.gui.add_preview_button("Read progressively", lambda _: report)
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
            expect(dialog.get_by_role("link", name="Download progressive.md")).to_have_count(0)
        else:
            # Past it, the first screen stays and says why the rest is not drawn.
            limit = "progressive.md is over the 1 MiB in-browser markdown render limit."
            expect(dialog.get_by_role("status").filter(has_text=limit)).to_be_visible()
        assert not release.is_set()


def test_cached_first_screen_opens_without_waiting_for_the_server(
    leika_server: leika.Server, leika_page: Page, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "cached.md"
    path.write_text("# Cached first screen\n\n" + "Paragraph.\n\n" * 2000)
    handle = leika_server.gui.add_preview_button("Read cached", path)
    dialog = _press(leika_page, "Read cached")
    expect(dialog.get_by_role("link", name="Download cached.md")).to_be_visible()
    leika_page.keyboard.press("Escape")
    with _hold(monkeypatch, handle, "_resolve") as (_, release):
        _press(leika_page, "Read cached")
        heading = dialog.get_by_role("heading", name="Cached first screen")
        expect(heading).to_be_visible(timeout=1000)
        assert not release.is_set()


def test_large_markdown_paints_the_popup_before_decoding(
    leika_server: leika.Server, leika_page: Page
) -> None:
    source = "# Large report\n\n" + ("A long paragraph. " * 180 + "\n\n") * 200
    assert 512 * 1024 < len(source.encode()) < 1024 * 1024
    # A provider cannot warm, so this is the first open of an uncached
    # document. Decoding resolves at once, to expose work racing the first paint.
    leika_server.gui.add_preview_button(
        "Show large report", lambda _: source.encode(), filename="large.md"
    )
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
    expect(dialog.locator(".typeset > p")).to_have_count(200)
    # Animation callbacks run before paint, so a second visible frame proves a
    # paint before decoding began.
    assert leika_page.evaluate("window.previewPaint.framesAtDecode") >= 2


def test_a_link_within_a_document_scrolls_it_and_leaves_the_address(
    leika_server: leika.Server, leika_page: Page
) -> None:
    """Distant blocks are deferred, not unmounted, so an anchor still finds them."""
    source = "\n\n".join(
        [
            "# Start",
            "[Jump to the tail](#tail) or [elsewhere](#nowhere)",
            *(f"Paragraph {index} of the report." for index in range(320)),
            "## Tail",
            *(f"Closing paragraph {index}." for index in range(40)),
        ]
    )
    leika_server.gui.add_preview_button("Show long notes", source.encode(), filename="long.md")
    address = leika_page.url

    dialog = _press(leika_page, "Show long notes")
    blocks = dialog.locator(".typeset > p")
    expect(blocks).to_have_count(361)
    styles = blocks.nth(300).evaluate(
        """el => {
          const style = getComputedStyle(el);
          return {visibility: style.contentVisibility, size: style.containIntrinsicBlockSize};
        }"""
    )
    assert styles["visibility"] == "auto", styles
    assert styles["size"].startswith("auto "), styles

    # A link the document cannot answer does nothing.
    frame = _frame(leika_page)
    dialog.get_by_role("link", name="elsewhere").click()
    assert frame.evaluate("el => el.scrollTop") == 0
    assert leika_page.url == address

    # The address belongs to the app, not the file: the frame scrolls the
    # heading to its top and focuses it instead.
    tail = dialog.get_by_role("heading", name="Tail", exact=True)
    dialog.get_by_role("link", name="Jump to the tail").click()
    expect(tail).to_be_focused()
    leika_page.wait_for_function(
        """heading => {
          const frame = heading.closest('[data-slot="file-preview-reading-frame"]');
          const offset = heading.getBoundingClientRect().top - frame.getBoundingClientRect().top;
          return offset >= 0 && offset < 40;
        }""",
        arg=tail.element_handle(),
    )
    assert leika_page.url == address


def test_a_link_to_a_heading_finishes_flush_after_deferred_blocks_expand(
    leika_server: leika.Server, leika_page: Page
) -> None:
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
    leika_server.gui.add_preview_button("Show shifting notes", source, filename="shifting.md")
    address = leika_page.url

    dialog = _press(leika_page, "Show shifting notes")
    link = dialog.get_by_role("link", name="Jump to the tail", exact=True)
    tail = dialog.get_by_role("heading", name="Tail", exact=True)
    expect(link).to_be_visible()
    expect(tail).to_be_attached()

    # The animated carry, whose destination moves as content-visibility replaces distant
    # blocks' estimated sizes with real ones; the probe proves it moved during the carry.
    leika_page.emulate_media(reduced_motion="no-preference")
    link.evaluate(
        """(link, tail) => {
          const frame = link.closest('[data-slot="file-preview-reading-frame"]');
          const coordinate = () => tail.getBoundingClientRect().top
            - frame.getBoundingClientRect().top + frame.scrollTop;
          link.addEventListener("click", () => {
            const started = performance.now();
            const initialCoordinate = coordinate();
            let previousScrollTop = frame.scrollTop;
            const probe = { done: false, largestShiftWhileScrolling: 0 };
            window.__leikaAnchorCarryProbe = probe;
            const sample = now => {
              const scrollTop = frame.scrollTop;
              if (Math.abs(scrollTop - previousScrollTop) > 0.25) {
                probe.largestShiftWhileScrolling = Math.max(
                  probe.largestShiftWhileScrolling,
                  Math.abs(coordinate() - initialCoordinate),
                );
              }
              previousScrollTop = scrollTop;
              if (now - started < 600) requestAnimationFrame(sample);
              else probe.done = true;
            };
            requestAnimationFrame(sample);
          }, { capture: true, once: true });
        }""",
        tail.element_handle(),
    )

    link.click()
    leika_page.wait_for_function(
        "() => window.__leikaAnchorCarryProbe?.done === true", timeout=3_000
    )
    probe = leika_page.evaluate("() => window.__leikaAnchorCarryProbe")
    assert probe["largestShiftWhileScrolling"] > 500, probe

    expect(tail).to_be_focused()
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


def test_a_markdown_figure_keeps_its_box_and_expands_in_a_nested_viewer(
    leika_server: leika.Server, leika_page: Page, tmp_path: Path
) -> None:
    (tmp_path / "figure.png").write_bytes(_png(1200, 600))
    before = "\n\n".join(
        f"Opening paragraph {index} keeps the figure below the first frame." for index in range(24)
    )
    after = "\n\n".join(
        f"Closing paragraph {index} keeps the report scrollable." for index in range(30)
    )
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
    leika_server.gui.add_preview_button("Show report", report)
    _press(leika_page, "Show report")

    outer = leika_page.get_by_role("dialog", name="report.md", exact=True)
    expect(outer).to_be_visible()
    # A tall reader is centred by margins: a transform would raster the document.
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

    # Bring the lazy figure into range while its request is held. That can
    # materialize deferred blocks, so compare only after layout settles.
    image.scroll_into_view_if_needed()
    deadline = time.monotonic() + 5.0
    while not held and time.monotonic() < deadline:
        leika_page.wait_for_timeout(10)
    assert held, "the figure request was supposed to still be in flight"
    leika_page.evaluate(
        "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
    )
    in_view = image.evaluate(geometry)

    # A route delivered to this handler stays owned by it: release each one,
    # and let any request racing the hand-off through.
    holding = False
    for route in held:
        route.continue_()
    leika_page.unroute("**/leika-assets/**", hold)
    expect(image).to_have_js_property("naturalWidth", 1200)
    leika_page.wait_for_timeout(100)
    assert image.evaluate(geometry) == in_view, "the figure moved when its pixels arrived"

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
    reading_scroll = image.evaluate(_SCROLL_TO, frame.evaluate("el => el.clientHeight / 3"))
    assert reading_scroll > 0
    image.hover()
    expect(expand).to_have_css("opacity", "1")
    inline_box = image.bounding_box()
    # Let the delayed tooltip mount before the click: combining the pointer
    # move and press races WebKit's tooltip mount under load.
    expand.hover()
    expect(leika_page.locator('[data-slot="tooltip-content"]')).to_be_visible()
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

    _close(leika_page, inner)
    expect(outer).to_be_visible()
    assert frame.evaluate("el => el.scrollTop") == pytest.approx(reading_scroll, abs=1)
    # A tooltip restored with focus must not consume the next Escape.
    _close(leika_page, outer)


def test_a_preview_in_view_is_warmed_before_its_press(
    leika_server: leika.Server, leika_page: Page, tmp_path: Path
) -> None:
    """A path-backed document is sent ahead of its press, and the figures it
    names are fetched beside it rather than carried in the transfer."""
    docs = tmp_path / "docs"
    (docs / "figures").mkdir(parents=True)
    (docs / "figures" / "plot.png").write_bytes(_png(8, 6))
    (docs / "notes.md").write_text("# Warmed\n\n![plot](figures/plot.png)\n")
    leika_server.gui.add_preview_button("Show warmed", docs / "notes.md")

    leika_page.wait_for_function(
        "() => performance.getEntriesByType('resource')"
        ".some((entry) => entry.name.includes('/leika-assets/'))"
    )
    expect(_dialog(leika_page)).to_have_count(0)

    dialog = _press(leika_page, "Show warmed")
    expect(dialog).to_contain_text("Warmed")
    image = dialog.locator(".typeset img")
    expect(image).to_have_js_property("naturalWidth", 8)
    assert (image.get_attribute("src") or "").startswith("/leika-assets/")


def test_first_inline_image_loads_before_later_image_preparation_finishes(
    leika_server: leika.Server, leika_page: Page, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
        expect(dialog.get_by_role("link", name="Download ordered.md")).to_be_visible()
        expect(first).to_have_js_property("naturalWidth", 8)


def test_streamed_blocks_extend_the_reader_and_keep_its_scroll_anchor(
    leika_server: leika.Server, leika_page: Page, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    handle = leika_server.gui.add_preview_button("Stream report", lambda _: report)
    dialog = _dialog(leika_page)
    first = dialog.get_by_role("heading", name="Streamed report", exact=True)
    middle = dialog.get_by_role("heading", name="Keep reading here", exact=True)
    end = dialog.get_by_role("heading", name="End of streamed report")
    download = dialog.get_by_role("link", name="Download streamed.md")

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
    leika_server: leika.Server,
    page: Page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    callable_source: bool,
) -> None:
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
    expect(dialog.get_by_role("link", name="Download cached.md")).to_be_visible()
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
        expect(dialog.get_by_role("link", name="Download cached.md")).to_be_visible()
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
    deadline = time.monotonic() + 5
    while len(transfers) == before_reload and time.monotonic() < deadline:
        page.wait_for_timeout(10)
    assert len(transfers) == before_reload + 1


def test_refreshing_a_cached_document_keeps_the_readers_scroll_range(
    leika_server: leika.Server, leika_page: Page, tmp_path: Path
) -> None:
    document = tmp_path / "cached-scroll.md"
    (tmp_path / "figure.png").write_bytes(_png(8, 6))
    body = "# Cached reading position\n\n" + ("A readable paragraph. " * 30 + "\n\n") * 200
    tail = "\n\n![Final figure](figure.png)\n"
    document.write_text(body + "## Original ending\n" + tail)
    leika_server.gui.add_preview_button("Read cached scroll", document)
    dialog = _press(leika_page, "Read cached scroll")
    expect(dialog.locator("img")).to_have_count(1)
    expect(dialog.get_by_role("link", name="Download cached-scroll.md")).to_be_visible()
    _close(leika_page)

    _press(leika_page, "Read cached scroll")
    expect(dialog.locator("img")).to_have_count(1)
    frame = _frame(leika_page)
    frame.evaluate("el => { el.scrollTop = el.scrollHeight / 2; }")
    _settle(leika_page)
    # Sample the lowest scroll position on every frame through the refresh.
    initial = frame.evaluate(
        """el => {
            window.minimumCachedScroll = el.scrollTop;
            window.sampleCachedScroll = true;
            const sample = () => {
                window.minimumCachedScroll = Math.min(window.minimumCachedScroll, el.scrollTop);
                if (window.sampleCachedScroll) requestAnimationFrame(sample);
            };
            requestAnimationFrame(sample);
            return el.scrollTop;
        }"""
    )
    assert initial > 1000
    document.write_text(body + "## Updated ending\n" + tail)
    expect(dialog.get_by_role("heading", name="Updated ending")).to_have_count(1, timeout=10_000)
    _settle(leika_page)
    minimum = leika_page.evaluate(
        "() => { window.sampleCachedScroll = false; return window.minimumCachedScroll; }"
    )
    assert minimum == pytest.approx(initial, abs=2)
    assert frame.evaluate("el => el.scrollTop") == pytest.approx(initial, abs=2)


def test_reopened_document_mounts_early_figures_before_the_tail_and_keeps_anchors(
    leika_server: leika.Server, page: Page, tmp_path: Path
) -> None:
    (tmp_path / "figure.png").write_bytes(_png(8, 6))
    document = tmp_path / "batches.md"
    document.write_text(
        "# Cached batches\n\n![Early figure](figure.png)\n\n[Jump to the end](#end)\n\n"
        + "A later paragraph.\n\n" * 2000
        + "## End\n\nFinal paragraph.\n"
    )
    page.add_init_script("""document.addEventListener('load', event => {
        if (event.target instanceof HTMLImageElement && event.target.alt === 'Early figure') {
            window.earlyFigureParagraphs = document.querySelectorAll('[role=dialog] .typeset p').length;
        }
    }, true);""")
    leika_server.gui.add_preview_button("Cached batches", lambda _: document)
    page.goto(leika_server.url)
    dialog = _press(page, "Cached batches")
    end = dialog.get_by_role("heading", name="End", exact=True)
    expect(end).to_have_count(1)
    expect(dialog.get_by_role("img", name="Early figure")).to_have_js_property("naturalWidth", 8)
    _close(page)
    page.evaluate("window.earlyFigureParagraphs = null")
    _press(page, "Cached batches")
    page.wait_for_function("window.earlyFigureParagraphs !== null")
    assert page.evaluate("window.earlyFigureParagraphs") < 1000
    dialog.get_by_role("link", name="Jump to the end").click()
    expect(end).to_be_in_viewport()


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


def test_media_opens_at_its_own_shape_and_can_fill_the_window(
    leika_server: leika.Server, leika_page: Page
) -> None:
    """Full window is remembered per preview, across closing and reopening."""
    gui = leika_server.gui
    gui.add_preview_button("Show wide", _png(600, 200), filename="wide.png")
    gui.add_preview_button("Show tall", _png(200, 600), filename="tall.png")
    gui.add_preview_button("Show notes", b"# Hi\n", filename="notes.md")
    dialog = _dialog(leika_page)
    viewport = leika_page.viewport_size
    assert viewport is not None

    # A picture opens at its own shape, not the fixed frame a document gets.
    wide = _opened_size(leika_page, "Show wide")
    tall = _opened_size(leika_page, "Show tall")
    document = _opened_size(leika_page, "Show notes")
    assert tall[0] < wide[0] and tall[1] > wide[1], (wide, tall)
    assert document[0] not in (wide[0], tall[0]), (wide, tall, document)
    assert tall[0] < viewport["width"]

    _press(leika_page, "Show tall")
    expect(dialog.locator("img")).to_be_visible()
    # Left to right: the two things to do with the file, the popup, then leaving.
    corners = dialog.evaluate(
        """el => [...el.querySelectorAll('a, button')].map(node => ({
             label: node.getAttribute('aria-label') ?? node.textContent.trim(),
             right: node.getBoundingClientRect().right,
           }))"""
    )
    right = {corner["label"]: corner["right"] for corner in corners}
    download = next(value for label, value in right.items() if label.startswith("Download"))
    assert right["Reload"] < download < right["Fill the window"] < right["Close"], right

    leika_page.get_by_role("button", name="Fill the window").click()
    expect(dialog).to_have_attribute("data-preview-fullscreen", "true")
    full = _settled_rect(leika_page)
    assert full == {"x": 0, "y": 0, "width": viewport["width"], "height": viewport["height"]}
    # The picture is fitted to the window's shape, not cropped or overflowed.
    assert dialog.locator("img").evaluate(
        """el => {
          const box = el.getBoundingClientRect();
          return box.height <= window.innerHeight + 1 && box.width <= window.innerWidth + 1;
        }"""
    )

    # Another preview is untouched, and this one opens the way it was left.
    _close(leika_page)
    _press(leika_page, "Show notes")
    expect(dialog).to_be_visible()
    expect(dialog).not_to_have_attribute("data-preview-fullscreen", "true")
    _close(leika_page)
    _press(leika_page, "Show tall")
    expect(dialog).to_have_attribute("data-preview-fullscreen", "true")
    leika_page.get_by_role("button", name="Exit full window").click()
    expect(dialog).not_to_have_attribute("data-preview-fullscreen", "true")
    _close(leika_page)
    assert _opened_size(leika_page, "Show tall") == tall


def test_only_the_document_scrolls_not_the_dialog_around_it(
    leika_server: leika.Server, leika_page: Page
) -> None:
    # Layout sizes the frame, so a title a long name wraps cannot make the popup a second
    # scroller, and overscroll containment keeps a document's end from scrolling the dialog.
    name = "a-report-with-a-name-long-enough-to-wrap-the-title-twice-over.md"
    body = "\n\n".join(f"Paragraph {index} of the report." for index in range(120))
    leika_server.gui.add_preview_button(
        "Show report", f"# Report\n\n{body}\n".encode(), filename=name
    )

    dialog = _press(leika_page, "Show report")
    expect(dialog).to_contain_text(name)
    # Measure the reading layout, not the spinner frame before the Blob is read.
    expect(dialog.get_by_text("Paragraph 119 of the report.", exact=True)).to_be_attached()
    frame = _frame(leika_page)
    overflow = "element => element.scrollHeight - element.clientHeight"
    assert frame.evaluate(overflow) > 0, "the document should have somewhere to scroll"
    assert dialog.evaluate(overflow) == 0, "the popup itself should not scroll"

    frame.hover()
    for _ in range(30):
        leika_page.mouse.wheel(0, 400)
    leika_page.wait_for_timeout(200)
    assert frame.evaluate("el => el.scrollTop") > 0
    assert dialog.evaluate("el => el.scrollTop") == 0
    for _ in range(30):
        leika_page.mouse.wheel(0, -400)
    leika_page.wait_for_timeout(200)
    assert dialog.evaluate("el => el.scrollTop") == 0


def test_a_watched_file_is_shown_again_in_place_when_rewritten(
    leika_server: leika.Server, leika_page: Page, tmp_path: Path
) -> None:
    """A preview follows its file unprompted, in the same dialog and at the reader's place."""
    log = tmp_path / "log.txt"
    steps = "\n".join(f"step {index:04d}  loss=0.5" for index in range(400))
    log.write_text(f"status: running\n{steps}")
    leika_server.gui.add_preview_button("Show log", log)

    dialog = _press(leika_page, "Show log")
    expect(dialog).to_contain_text("step 0399")
    frame = _frame(leika_page)
    frame.evaluate("el => { el.scrollTop = 600; }")
    log.write_text(f"status: converged\n{steps}\nstep 0400  loss=0.4")

    expect(dialog).to_contain_text("status: converged")
    expect(dialog).not_to_contain_text("status: running")
    expect(dialog).to_contain_text("step 0400")
    expect(dialog).to_have_count(1)
    assert frame.evaluate("el => el.scrollTop") == 600


def test_reload_asks_the_button_again_and_waits_for_the_readers_scroll(
    leika_server: leika.Server, leika_page: Page
) -> None:
    """Computed contents cannot be watched, so the Reload corner is a press."""
    presses = 0

    def content(_: leika.GuiEvent) -> bytes:
        nonlocal presses
        presses += 1
        return f"# Reading {presses}\n".encode()

    leika_server.gui.add_preview_button("Show reading", content, filename="reading.md")
    dialog = _press(leika_page, "Show reading")
    expect(dialog).to_contain_text("Reading 1")
    reload = dialog.get_by_role("button", name="Reload")

    # A local answer lands within a frame or two; the spin still finishes the
    # turn it started, since a twitch reads as the button failing.
    icon = dialog.locator("[data-leika-preview-reload] svg")
    spinning = re.compile(r"\banimate-spin\b")
    started = time.monotonic()
    reload.click()
    expect(icon).to_have_class(spinning)
    expect(dialog).to_contain_text("Reading 2")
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
        wait_until(lambda: presses == displayed + 1, timeout=5.0)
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


def _show_contents(page: Page) -> Locator:
    """Open the contents list, which is closed by default."""
    _dialog(page).get_by_role("button", name="Show contents").click()
    return _contents(page)


def _marked(page: Page) -> list[str]:
    return _contents(page).locator("a[aria-current]").all_inner_texts()


def test_a_document_lists_its_contents_where_there_is_room(
    leika_server: leika.Server, leika_page: Page
) -> None:
    """The contents list: offered by headings, shown beside the document where
    there is room, marking the section at the top of the view."""
    leika_page.set_viewport_size({"width": 900, "height": 800})
    leika_server.gui.add_preview_button("Show notes", CONTENTS_DOCUMENT, filename="notes.md")
    address = leika_page.url

    dialog = _press(leika_page, "Show notes")
    expect(dialog).to_contain_text("Training report")
    expect(_contents(leika_page)).to_have_count(0)
    # Offered for the headings; whether there is room is a question CSS answers.
    contents = _show_contents(leika_page)
    expect(contents).to_be_hidden()
    leika_page.set_viewport_size({"width": 1400, "height": 800})
    expect(contents).to_be_visible()
    # Three levels down from the shallowest heading, and no further.
    expect(contents.get_by_role("link")).to_have_text(
        ["Training report", "Setup", "Seeds", "Results"]
    )
    _settle(leika_page)
    assert contents.evaluate(
        "(list, text) => list.getBoundingClientRect().left >= text.getBoundingClientRect().right",
        dialog.locator(".typeset > p").first.element_handle(),
    ), "the list belongs in the right-hand margin"
    assert _marked(leika_page) == ["Training report"]

    frame = _frame(leika_page)
    dialog.get_by_role("heading", name="Setup").evaluate(_SCROLL_TO, 0)
    expect(contents.get_by_role("link", name="Setup")).to_have_attribute("aria-current", "true")
    assert _marked(leika_page) == ["Setup"]
    # Colour marks the section; entries have no left rule.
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
    expect(contents.get_by_role("link", name="Results")).to_have_attribute("aria-current", "true")
    assert leika_page.url == address
    sticky = (
        "el => Math.round(el.getBoundingClientRect().top - el.closest("
        "'[data-slot=\"file-preview-reading-frame\"]').getBoundingClientRect().top)"
    )
    assert contents.evaluate(sticky) == 0
    frame.evaluate("el => { el.scrollTop = 0; }")
    expect(contents.get_by_role("link", name="Training report")).to_have_attribute(
        "aria-current", "true"
    )


def test_contents_and_full_window_are_remembered_per_file_across_reloads(
    leika_server: leika.Server, leika_page: Page
) -> None:
    leika_page.set_viewport_size({"width": 1400, "height": 800})
    leika_server.gui.add_preview_button("Show notes", CONTENTS_DOCUMENT, filename="notes.md")
    leika_server.gui.add_preview_button("Show other", CONTENTS_DOCUMENT, filename="other.md")
    dialog = _dialog(leika_page)
    show = dialog.get_by_role("button", name="Show contents")
    hide = dialog.get_by_role("button", name="Hide contents")

    _press(leika_page, "Show notes")
    expect(show).to_have_attribute("aria-pressed", "false")
    show.click()
    expect(hide).to_have_attribute("aria-pressed", "true")
    _close(leika_page)

    _press(leika_page, "Show notes")
    expect(_contents(leika_page)).to_be_visible()
    # A remembered list mounts with the popup. Its first heading measurement
    # must be settled and to scale: just above Seeds is still Setup.
    _settle(leika_page)
    # 40px: clear of the section line's 24px arrival slack whatever the fonts.
    dialog.get_by_role("heading", name="Seeds").evaluate(_SCROLL_TO, 40)
    expect(_contents(leika_page).get_by_role("link", name="Setup")).to_have_attribute(
        "aria-current", "true"
    )
    leika_page.get_by_role("button", name="Fill the window").click()
    _close(leika_page)

    _press(leika_page, "Show other")
    expect(dialog).to_contain_text("Training report")
    expect(_contents(leika_page)).to_have_count(0)
    expect(dialog).not_to_have_attribute("data-preview-fullscreen", "true")
    _close(leika_page)

    leika_page.reload()
    _press(leika_page, "Show notes")
    expect(dialog).to_have_attribute("data-preview-fullscreen", "true")
    expect(hide).to_have_attribute("aria-pressed", "true")
    expect(_contents(leika_page)).to_be_visible()
    # Turning both back off removes the file from the stored sets.
    leika_page.get_by_role("button", name="Exit full window").click()
    hide.click()
    _close(leika_page)

    leika_page.reload()
    _press(leika_page, "Show notes")
    expect(show).to_have_attribute("aria-pressed", "false")
    expect(dialog).not_to_have_attribute("data-preview-fullscreen", "true")
    expect(_contents(leika_page)).to_have_count(0)


def test_the_contents_mark_stays_on_screen_without_taking_the_lists_scroll(
    leika_server: leika.Server, leika_page: Page
) -> None:
    leika_page.set_viewport_size({"width": 1400, "height": 800})
    sections = "".join(f"## Section {index}\n\nOne line about it.\n\n" for index in range(40))
    gui = leika_server.gui
    gui.add_preview_button(
        "Show sections", f"# Report\n\n{_FILLER}{sections}".encode(), filename="sections.md"
    )
    gui.add_preview_button(
        "Show short",
        b"# Report\n\nOne paragraph.\n\n## Files\n\nAnd one more.\n",
        filename="short.md",
    )
    gui.add_preview_button("Show flat", CONTENTS_DOCUMENT.replace(b"#", b""), filename="flat.md")
    gui.add_preview_button("Show shot", _png(200, 120), filename="shot.png")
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

    # With nothing to list, nothing is offered: no headings, or no writing.
    _press(leika_page, "Show flat")
    expect(dialog).to_contain_text("Training report")
    expect(dialog.get_by_role("button", name="Show contents")).to_have_count(0)
    _close(leika_page)
    _press(leika_page, "Show shot")
    expect(dialog.locator("img")).to_be_visible()
    expect(dialog.get_by_role("button", name="Show contents")).to_have_count(0)
