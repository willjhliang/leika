"""End-to-end tests of the file preview dialog."""

from __future__ import annotations

import re
import struct
import threading
import time
import zlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import BrowserType, Locator, Page, Route, expect

import leika

from .utils import assert_dialog_on_top, find_free_port


def _png(width: int, height: int) -> bytes:
    """A real PNG, so the browser has something to decode."""

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload))
        )

    header = struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0)
    rows = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def _dialog(page: Page) -> Locator:
    return page.locator('[data-slot="dialog-content"]')


def _frame(page: Page) -> Locator:
    """The frame a document scrolls in."""
    return _dialog(page).locator('[data-slot="file-preview-reading-frame"]')


def _press(page: Page, text: str) -> None:
    page.get_by_role("button", name=text, exact=True).click()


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


def _next_frames(page: Page) -> None:
    page.evaluate(
        "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
    )


@pytest.fixture()
def preview_page(leika_page: Page, page_errors: list[str]) -> Iterator[Page]:
    """The app's page; the test fails if the page raised anything."""
    yield leika_page
    assert page_errors == []


def test_each_kind_opens_in_its_viewer(
    leika_server: leika.Server, preview_page: Page, tmp_path: Path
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
    gui.add_preview_button(
        "Show weights", b"\x00\x01\x02\x03", filename="weights.bin", hint="Weights"
    )
    dialog = _dialog(preview_page)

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
        _press(preview_page, label)
        expect(dialog.locator('[data-slot="dialog-title"]')).to_have_text(filename)
        check()
        # The popup takes focus, not a tooltipped corner button.
        preview_page.wait_for_function(
            """() => document.activeElement ===
                 document.querySelector('[data-slot="dialog-content"]')"""
        )
        with preview_page.expect_download() as download:
            dialog.get_by_role("link", name=f"Download {filename}").click()
        assert download.value.suggested_filename == filename
        preview_page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        # Focus is not returned to the opener, which would draw a ring and tooltip.
        assert preview_page.evaluate("document.activeElement === document.body")


def test_previews_work_on_an_http_hostname(browser_type: BrowserType) -> None:
    if browser_type.name != "chromium":
        pytest.skip("This test uses Chromium's local hostname mapping.")
    server = leika.Server(
        host="127.0.0.1", port=find_free_port(), allowed_hosts=["preview.test"], verbose=False
    )
    browser = None
    try:
        documents = [
            ("Markdown", "notes.md", b"# HTTP preview", "h1"),
            ("Plain text", "notes.txt", b"HTTP preview", "pre"),
            ("CSV", "notes.csv", b"HTTP preview", "pre"),
        ]
        for label, filename, content, _ in documents:
            server.gui.add_preview_button(label, content, filename=filename)
        browser = browser_type.launch(
            args=["--host-resolver-rules=MAP preview.test 127.0.0.1", "--no-proxy-server"]
        )
        page = browser.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(server.url.replace("127.0.0.1", "preview.test"))
        # Plain HTTP on a remote hostname lacks randomUUID; use the real restriction.
        assert page.evaluate("isSecureContext") is False
        assert page.evaluate("typeof crypto.randomUUID") == "undefined"
        for label, filename, _, selector in documents:
            _press(page, label)
            dialog = _dialog(page)
            expect(dialog.locator(selector)).to_have_text("HTTP preview")
            expect(dialog.get_by_role("link", name=f"Download {filename}")).to_be_visible()
            page.keyboard.press("Escape")
            expect(dialog).to_have_count(0)
        assert errors == []
    finally:
        if browser is not None:
            browser.close()
        server.stop()


def test_a_file_a_script_sent_has_nothing_to_reload(
    leika_server: leika.Server, preview_page: Page
) -> None:
    leika_server.gui.add_button("Send it").on_click(
        lambda event: event.client.send_file_preview("sent.md", b"# Sent\n")
    )

    _press(preview_page, "Send it")
    dialog = _dialog(preview_page)
    expect(dialog).to_contain_text("Sent")
    expect(dialog.get_by_role("button", name="Reload")).to_have_count(0)
    expect(dialog.get_by_role("link", name="Download sent.md")).to_be_visible()


def test_a_file_that_cannot_be_shown_closes_the_popup_with_a_notice(
    leika_server: leika.Server, preview_page: Page
) -> None:
    def fail(_: leika.GuiEvent) -> bytes:
        raise OSError("test source is unavailable")

    leika_server.gui.add_preview_button("Show unavailable", fail, filename="missing.md")
    leika_server.gui.add_preview_button(
        "Show capture", b"x" * 4096, filename="capture.bin", max_bytes=1024
    )
    toasts = preview_page.locator('[data-slot="toast"]')
    for label, notice in (
        ("Show unavailable", "Could not preview file"),
        ("Show capture", "Too large to preview"),
    ):
        _press(preview_page, label)
        expect(toasts.filter(has_text=notice)).to_be_visible()
        expect(_dialog(preview_page)).to_have_count(0)


def test_popup_opens_before_the_server_prepares_the_file(
    leika_server: leika.Server, preview_page: Page
) -> None:
    release = threading.Event()
    calls = 0

    def prepare(_: leika.GuiEvent) -> bytes:
        nonlocal calls
        calls += 1
        assert release.wait(timeout=10), "test did not release file preparation"
        return b"# Ready after preparation\n"

    leika_server.gui.add_preview_button("Prepare report", prepare, filename="report.md")
    dialog = _dialog(preview_page)
    reload = dialog.get_by_role("button", name="Reload", exact=True)
    try:
        _press(preview_page, "Prepare report")
        expect(dialog).to_be_visible(timeout=1_000)
        expect(dialog.get_by_role("status", name="Loading")).to_be_visible()
        # The filename is not known yet, only the button's label.
        download = dialog.get_by_role("button", name=re.compile(r"^Download "))
        # The corners are in place from the first paint, disabled until the file arrives.
        for control in (reload, download):
            expect(control).to_be_disabled()
            expect(control).to_have_css("opacity", "0.5")
            control.evaluate("element => element.click()")
        _settle(preview_page)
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
    preview_page: Page,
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
    release = threading.Event()
    preparing = threading.Event()
    # A callable is never warmed, so this is a cold first press.
    handle = leika_server.gui.add_preview_button("Read progressively", lambda _: report)
    original = handle._prepared

    def prepare(*args):
        preparing.set()
        assert release.wait(timeout=15), "test did not release full preparation"
        return original(*args)

    monkeypatch.setattr(handle, "_prepared", prepare)
    dialog = _dialog(preview_page)
    try:
        _press(preview_page, "Read progressively")
        expect(dialog.get_by_role("heading", name="Read this immediately")).to_be_visible(
            timeout=1000
        )
        assert preparing.wait(timeout=2)
        expect(dialog.get_by_role("status", name="Loading")).to_have_count(0)
        if size_bytes <= 1024 * 1024:
            # Within the render limit, the end streams in while preparation is held.
            expect(dialog.get_by_role("heading", name="Last streamed section")).to_have_count(
                1, timeout=10000
            )
            expect(dialog.get_by_role("link", name="Download progressive.md")).to_have_count(0)
        assert not release.is_set()
    finally:
        release.set()


def test_cached_first_screen_opens_without_waiting_for_the_server(
    leika_server: leika.Server,
    preview_page: Page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "cached.md"
    path.write_text("# Cached first screen\n\n" + "Paragraph.\n\n" * 2000)
    handle = leika_server.gui.add_preview_button("Read cached", path)
    dialog = _dialog(preview_page)
    _press(preview_page, "Read cached")
    expect(dialog.get_by_role("link", name="Download cached.md")).to_be_visible()
    preview_page.keyboard.press("Escape")
    release = threading.Event()
    original = handle._resolve

    def resolve(event):
        assert release.wait(timeout=15), "test did not release source resolution"
        return original(event)

    monkeypatch.setattr(handle, "_resolve", resolve)
    try:
        _press(preview_page, "Read cached")
        expect(dialog.get_by_role("heading", name="Cached first screen")).to_be_visible(
            timeout=1000
        )
        assert not release.is_set()
    finally:
        release.set()


def test_large_markdown_paints_the_popup_before_decoding(
    leika_server: leika.Server, preview_page: Page
) -> None:
    source = "# Large report\n\n" + ("A long paragraph. " * 180 + "\n\n") * 200
    assert 512 * 1024 < len(source.encode()) < 1024 * 1024
    # A provider cannot warm, so this is the first open of an uncached
    # document. Decoding resolves at once, to expose work racing the first paint.
    leika_server.gui.add_preview_button(
        "Show large report", lambda _: source.encode(), filename="large.md"
    )
    preview_page.evaluate(
        """source => {
          const nativeText = Blob.prototype.text;
          const sourceBytes = new TextEncoder().encode(source).length;
          window.previewPaint = {frames: 0, framesAtDecode: null};
          Blob.prototype.text = function () {
            if (this.size !== sourceBytes) return nativeText.call(this);
            window.previewPaint.framesAtDecode = window.previewPaint.frames;
            return Promise.resolve(source);
          };
          const sample = () => {
            const popup = document.querySelector('[data-slot="dialog-content"]');
            if (popup?.getBoundingClientRect().height > 0) {
              window.previewPaint.frames += 1;
            }
            if (window.previewPaint.framesAtDecode === null) {
              requestAnimationFrame(sample);
            }
          };
          requestAnimationFrame(sample);
        }""",
        source,
    )

    _press(preview_page, "Show large report")
    dialog = _dialog(preview_page)
    expect(dialog.get_by_role("heading", name="Large report", exact=True)).to_be_visible()
    expect(dialog.locator(".typeset > p")).to_have_count(200)
    # Animation callbacks run before paint, so a second visible frame proves a
    # paint before decoding began.
    assert preview_page.evaluate("window.previewPaint.framesAtDecode") >= 2


def test_a_link_within_a_document_scrolls_it_and_leaves_the_address(
    leika_server: leika.Server, preview_page: Page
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
    address = preview_page.url

    _press(preview_page, "Show long notes")
    dialog = _dialog(preview_page)
    blocks = dialog.locator(".typeset > p")
    expect(blocks).to_have_count(361)
    styles = blocks.nth(300).evaluate(
        """element => {
          const style = getComputedStyle(element);
          return {
            visibility: style.contentVisibility,
            intrinsicBlockSize: style.containIntrinsicBlockSize,
          };
        }"""
    )
    assert styles["visibility"] == "auto", styles
    assert styles["intrinsicBlockSize"].startswith("auto "), styles

    # A link the document cannot answer does nothing.
    frame = _frame(preview_page)
    dialog.get_by_role("link", name="elsewhere").click()
    assert frame.evaluate("element => element.scrollTop") == 0
    assert preview_page.url == address

    # The address belongs to the app, not the file: the frame scrolls the
    # heading to its top and focuses it instead.
    tail = dialog.get_by_role("heading", name="Tail", exact=True)
    dialog.get_by_role("link", name="Jump to the tail").click()
    expect(tail).to_be_focused()
    preview_page.wait_for_function(
        """heading => {
          const frame = heading.closest('[data-slot="file-preview-reading-frame"]');
          const offset = heading.getBoundingClientRect().top - frame.getBoundingClientRect().top;
          return offset >= 0 && offset < 40;
        }""",
        arg=tail.element_handle(),
    )
    assert preview_page.url == address


def test_a_link_to_a_heading_finishes_flush_after_deferred_blocks_expand(
    leika_server: leika.Server, preview_page: Page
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
    )
    leika_server.gui.add_preview_button(
        "Show shifting notes", source.encode(), filename="shifting.md"
    )
    address = preview_page.url

    _press(preview_page, "Show shifting notes")
    dialog = _dialog(preview_page)
    link = dialog.get_by_role("link", name="Jump to the tail", exact=True)
    tail = dialog.get_by_role("heading", name="Tail", exact=True)
    expect(link).to_be_visible()
    expect(tail).to_be_attached()

    # The animated carry, whose destination moves while content-visibility
    # replaces distant blocks' estimated sizes with real ones. The probe
    # proves the destination did move during the carry.
    preview_page.emulate_media(reduced_motion="no-preference")
    dialog.evaluate(
        """dialog => {
          const frame = dialog.querySelector('[data-slot="file-preview-reading-frame"]');
          const link = [...dialog.querySelectorAll("a")].find(
            element => element.textContent === "Jump to the tail"
          );
          const tail = [...dialog.querySelectorAll("h2")].find(
            element => element.textContent === "Tail"
          );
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
        }"""
    )

    link.click()
    preview_page.wait_for_function(
        "() => window.__leikaAnchorCarryProbe?.done === true", timeout=3_000
    )
    probe = preview_page.evaluate("() => window.__leikaAnchorCarryProbe")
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
    assert preview_page.url == address


def test_a_markdown_figure_keeps_its_box_and_expands_in_a_nested_viewer(
    leika_server: leika.Server, preview_page: Page, tmp_path: Path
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

    preview_page.route("**/leika-assets/**", hold)
    leika_server.gui.add_preview_button("Show report", report)
    _press(preview_page, "Show report")

    outer = preview_page.get_by_role("dialog", name="report.md", exact=True)
    expect(outer).to_be_visible()
    # A tall reader is centred by margins: a transform would raster the document.
    expect(outer).to_have_css("transform", "none")
    frame = _frame(preview_page)
    image = outer.get_by_role("img", name="Validation curve", exact=True)
    expand = outer.get_by_role("button", name="Expand image: Validation curve", exact=True)
    expect(expand).to_have_css("opacity", "0")

    geometry = """image => {
        const box = (element) => {
            const rect = element.getBoundingClientRect();
            return { width: rect.width, height: rect.height };
        };
        const paragraph = image.closest("p");
        return {
            image: box(image),
            surface: box(image.parentElement),
            paragraph: box(paragraph),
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
        preview_page.wait_for_timeout(10)
    assert held, "the figure request was supposed to still be in flight"
    _next_frames(preview_page)
    in_view = image.evaluate(geometry)

    # A route delivered to this handler stays owned by it: release each one,
    # and let any request racing the hand-off through.
    holding = False
    for route in held:
        route.continue_()
    preview_page.unroute("**/leika-assets/**", hold)
    expect(image).to_have_js_property("naturalWidth", 1200)
    preview_page.wait_for_timeout(100)
    assert image.evaluate(geometry) == in_view, "the figure moved when its pixels arrived"

    # A linked figure: the link and its expand control are sibling actions.
    address = preview_page.url
    link = outer.get_by_role("link", name="Linked diagram", exact=True)
    expect(link.locator(":scope > img")).to_have_count(1)
    expect(link.get_by_role("button")).to_have_count(0)
    link.locator("img").hover()
    start = frame.evaluate("element => element.scrollTop")
    linked_expand = outer.get_by_role("button", name="Expand image: Linked diagram", exact=True)
    expect(linked_expand).to_have_css("opacity", "1")
    linked_expand.click()
    linked = preview_page.get_by_role("dialog", name="Linked diagram", exact=True)
    expect(linked).to_be_visible()
    assert preview_page.url == address
    assert frame.evaluate("element => element.scrollTop") == start
    preview_page.keyboard.press("Escape")
    expect(linked).to_have_count(0)
    link.click()
    expect(preview_page.get_by_role("dialog")).to_have_count(1)
    assert preview_page.url == address
    assert frame.evaluate("element => element.scrollTop") > start

    # The figure opens larger, on top, and closing it keeps the reader's place.
    reading_scroll = image.evaluate(
        """image => {
            const frame = image.closest('[data-slot="file-preview-reading-frame"]');
            frame.scrollTop += image.getBoundingClientRect().top
                             - frame.getBoundingClientRect().top
                             - frame.clientHeight / 3;
            return frame.scrollTop;
        }"""
    )
    assert reading_scroll > 0
    image.hover()
    expect(expand).to_have_css("opacity", "1")
    inline_box = image.bounding_box()
    # Let the delayed tooltip mount before the click: combining the pointer
    # move and press races WebKit's tooltip mount under load.
    expand.hover()
    expect(preview_page.locator('[data-slot="tooltip-content"]')).to_be_visible()
    expand.click()
    inner = preview_page.get_by_role("dialog", name="Validation curve", exact=True)
    expect(inner).to_be_visible()
    assert_dialog_on_top(inner)
    expanded = inner.get_by_role("img", name="Validation curve", exact=True)
    expect(expanded).to_have_js_property("naturalWidth", 1200)
    expanded_box = expanded.bounding_box()
    viewport = preview_page.viewport_size
    assert inline_box is not None and expanded_box is not None and viewport is not None
    assert expanded_box["width"] > inline_box["width"] + 100
    assert expanded_box["x"] >= 0 and expanded_box["y"] >= 0
    assert expanded_box["x"] + expanded_box["width"] <= viewport["width"] + 1
    assert expanded_box["y"] + expanded_box["height"] <= viewport["height"] + 1
    assert preview_page.url == address

    preview_page.keyboard.press("Escape")
    expect(inner).to_have_count(0)
    expect(outer).to_be_visible()
    assert frame.evaluate("element => element.scrollTop") == pytest.approx(reading_scroll, abs=1)
    # A tooltip restored with focus must not consume the next Escape.
    preview_page.keyboard.press("Escape")
    expect(outer).to_have_count(0)


def test_a_preview_in_view_is_warmed_before_its_press(
    leika_server: leika.Server, preview_page: Page, tmp_path: Path
) -> None:
    """A path-backed document is sent ahead of its press, and the figures it
    names are fetched beside it rather than carried in the transfer."""
    docs = tmp_path / "docs"
    (docs / "figures").mkdir(parents=True)
    (docs / "figures" / "plot.png").write_bytes(_png(8, 6))
    (docs / "notes.md").write_text("# Warmed\n\n![plot](figures/plot.png)\n")
    leika_server.gui.add_preview_button("Show warmed", docs / "notes.md")

    preview_page.wait_for_function(
        "() => performance.getEntriesByType('resource')"
        ".some((entry) => entry.name.includes('/leika-assets/'))"
    )
    expect(_dialog(preview_page)).to_have_count(0)

    _press(preview_page, "Show warmed")
    dialog = _dialog(preview_page)
    expect(dialog).to_contain_text("Warmed")
    image = dialog.locator(".typeset img")
    expect(image).to_have_js_property("naturalWidth", 8)
    assert (image.get_attribute("src") or "").startswith("/leika-assets/")


def test_first_inline_image_loads_before_later_image_preparation_finishes(
    leika_server: leika.Server,
    preview_page: Page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "first plot é.png").write_bytes(_png(8, 6))
    (tmp_path / "later.png").write_bytes(_png(16, 12))
    document = tmp_path / "ordered.md"
    document.write_text(
        "# Ordered figures\n\n[![First figure](<first plot é.png>)](#end)\n\n"
        + "More report text. " * 33_000
        + "\n\n![Later figure](later.png)\n\n## End\n"
    )
    release = threading.Event()
    waiting = threading.Event()
    register = leika_server._websock_server.register_http_asset

    def held(path, **kwargs):
        if path.name == "later.png":
            waiting.set()
            assert release.wait(15), "test did not release later image"
        return register(path, **kwargs)

    monkeypatch.setattr(leika_server._websock_server, "register_http_asset", held)
    leika_server.gui.add_preview_button("Ordered report", lambda _: document)
    dialog = _dialog(preview_page)
    first = dialog.get_by_role("img", name="First figure", exact=True)
    try:
        _press(preview_page, "Ordered report")
        expect(first).to_have_js_property("naturalWidth", 8)
        assert waiting.wait(15)
        expect(dialog.get_by_role("button", name="Download ordered.md")).to_be_disabled()
        expect(dialog.get_by_role("button", name="Expand image: First figure")).to_be_visible()
        expect(
            dialog.get_by_role("link", name="First figure", exact=True).locator("button")
        ).to_have_count(0)
        release.set()
        expect(dialog.get_by_role("link", name="Download ordered.md")).to_be_visible()
        expect(first).to_have_js_property("naturalWidth", 8)
    finally:
        release.set()


def test_streamed_blocks_extend_the_reader_and_keep_its_scroll_anchor(
    leika_server: leika.Server,
    preview_page: Page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from leika import _gui_handles

    (tmp_path / "figure.png").write_bytes(_png(600, 400))
    paragraph = "A paragraph we can read while the rest arrives. " * 12 + "\n\n"
    source = "# Streamed report\n\n![Figure](figure.png)\n\n" + paragraph * 22
    source += "## Keep reading here\n\n" + paragraph * 300 + "## End of streamed report\n"
    report = tmp_path / "streamed.md"
    report.write_text(source)
    release_text = threading.Event()
    release_images = threading.Event()
    stream = _gui_handles.iter_preview_text

    def delayed_stream(*args):
        for part in stream(*args):
            yield part
            if part[2] == 1:
                assert release_text.wait(15), "test did not release remaining text"

    monkeypatch.setattr(_gui_handles, "iter_preview_text", delayed_stream)
    handle = leika_server.gui.add_preview_button("Stream report", lambda _: report)
    prepare = handle._prepared

    def delayed_images(*args):
        assert release_images.wait(15), "test did not release image preparation"
        return prepare(*args)

    monkeypatch.setattr(handle, "_prepared", delayed_images)
    dialog = _dialog(preview_page)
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

    try:
        _press(preview_page, "Stream report")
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
        preview_page.wait_for_timeout(300)
        anchored()
    finally:
        release_text.set()
        release_images.set()


@pytest.mark.parametrize("callable_source", [False, True])
def test_reopening_markdown_reuses_transfer_decode_and_parse_but_refreshes_changes(
    leika_server: leika.Server,
    page: Page,
    page_errors: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    callable_source: bool,
) -> None:
    from leika._client_handle import ClientHandle

    page.add_init_script(
        """(() => {
            const BrowserWorker = window.Worker;
            window.previewWorkerStarts = 0;
            window.previewDocumentsParsed = 0;
            window.Worker = class extends BrowserWorker {
                constructor(...args) {
                    super(...args);
                    window.previewWorkerStarts += 1;
                    this.addEventListener("message", ({ data }) => {
                        if (data.complete && data.source !== undefined) {
                            window.previewDocumentsParsed += 1;
                        }
                    });
                }
            };
            const read = Blob.prototype.text;
            window.previewBlobReads = 0;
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
    _press(page, "Cached report")
    dialog = _dialog(page)
    expect(dialog.locator("img")).to_have_count(1, timeout=15_000)
    expect(dialog.get_by_role("link", name="Download cached.md")).to_be_visible()
    button = page.get_by_role("button", name="Cached report", exact=True, include_hidden=True)
    expect(button).to_be_enabled()
    # Closing before the complete parse lands would leave nothing to reuse.
    page.wait_for_function("window.previewDocumentsParsed > 0")
    workers = page.evaluate("window.previewWorkerStarts")
    decodes = page.evaluate("window.previewBlobReads")
    assert len(transfers) == 1
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)

    # With the server's revalidation held, the whole cached document shows,
    # prepared images included, with no new decode or parse.
    release = threading.Event()
    checking = threading.Event()
    original_prepare = handle._prepared

    def delayed_prepare(*args):
        checking.set()
        assert release.wait(10), "test did not release preview revalidation"
        return original_prepare(*args)

    monkeypatch.setattr(handle, "_prepared", delayed_prepare)
    try:
        _press(page, "Cached report")
        expect(dialog.get_by_role("heading", name="Cached report")).to_be_visible(timeout=1_000)
        expect(dialog.locator("img")).to_have_count(1)
        expect(dialog.get_by_role("link", name="Download cached.md")).to_be_visible()
        assert checking.wait(2)
        assert page.evaluate("window.previewWorkerStarts") == workers
        assert page.evaluate("window.previewBlobReads") == decodes
    finally:
        release.set()
    expect(button).to_be_enabled()
    assert len(clicks) == 2
    if callable_source:
        assert len(provider_calls) == 2
    assert len(transfers) == 1
    assert page.evaluate("window.previewWorkerStarts") == workers
    assert page.evaluate("window.previewBlobReads") == decodes

    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    document.write_text("# Changed while closed\n" + tail)
    _press(page, "Cached report")
    expect(dialog.get_by_role("heading", name="Changed while closed")).to_be_visible()
    expect(dialog.locator("img")).to_have_count(1)
    expect(button).to_be_enabled()
    assert len(transfers) == 2

    if not callable_source:
        document.write_text("# Changed while open\n" + tail)
        expect(dialog.get_by_role("heading", name="Changed while open")).to_be_visible(
            timeout=5_000
        )
        expect(dialog.locator("img")).to_have_count(1)
        assert len(transfers) == 3

    # Reload still forces a reread, running a provider again.
    before_reload = len(transfers)
    dialog.get_by_role("button", name="Reload", exact=True).click()
    deadline = time.monotonic() + 5
    while len(transfers) == before_reload and time.monotonic() < deadline:
        page.wait_for_timeout(10)
    assert len(transfers) == before_reload + 1
    assert page_errors == []


def test_refreshing_a_cached_document_keeps_the_readers_scroll_range(
    leika_server: leika.Server, preview_page: Page, tmp_path: Path
) -> None:
    document = tmp_path / "cached-scroll.md"
    (tmp_path / "figure.png").write_bytes(_png(8, 6))
    body = "# Cached reading position\n\n" + ("A readable paragraph. " * 30 + "\n\n") * 200
    tail = "\n\n![Final figure](figure.png)\n"
    document.write_text(body + "## Original ending\n" + tail)
    leika_server.gui.add_preview_button("Read cached scroll", document)
    dialog = _dialog(preview_page)
    _press(preview_page, "Read cached scroll")
    expect(dialog.locator("img")).to_have_count(1)
    expect(dialog.get_by_role("link", name="Download cached-scroll.md")).to_be_visible()
    preview_page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)

    _press(preview_page, "Read cached scroll")
    expect(dialog.locator("img")).to_have_count(1)
    frame = _frame(preview_page)
    frame.evaluate("el => { el.scrollTop = el.scrollHeight / 2; }")
    _settle(preview_page)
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
    _settle(preview_page)
    minimum = preview_page.evaluate(
        "() => { window.sampleCachedScroll = false; return window.minimumCachedScroll; }"
    )
    assert minimum == pytest.approx(initial, abs=2)
    assert frame.evaluate("el => el.scrollTop") == pytest.approx(initial, abs=2)


def test_reopened_document_mounts_early_figures_before_the_tail_and_keeps_anchors(
    leika_server: leika.Server, page: Page, page_errors: list[str], tmp_path: Path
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
    _press(page, "Cached batches")
    dialog = _dialog(page)
    end = dialog.get_by_role("heading", name="End", exact=True)
    expect(end).to_have_count(1)
    expect(dialog.get_by_role("img", name="Early figure")).to_have_js_property("naturalWidth", 8)
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    page.evaluate("window.earlyFigureParagraphs = null")
    _press(page, "Cached batches")
    page.wait_for_function("window.earlyFigureParagraphs !== null")
    assert page.evaluate("window.earlyFigureParagraphs") < 1000
    dialog.get_by_role("link", name="Jump to the end").click()
    expect(end).to_be_in_viewport()
    assert page_errors == []


def _settled_rect(dialog: Locator) -> dict[str, int]:
    """The dialog's box once its body has loaded and its animations ended."""
    expect(dialog).to_be_visible()
    expect(dialog.locator('[data-slot="spinner"]')).to_have_count(0)
    return dialog.evaluate(
        """async (el) => {
          await Promise.all(
            el.getAnimations().map((animation) => animation.finished.catch(() => {}))
          );
          const box = el.getBoundingClientRect();
          return {
            x: Math.round(box.x), y: Math.round(box.y),
            width: Math.round(box.width), height: Math.round(box.height),
          };
        }"""
    )


def _opened_size(page: Page, label: str) -> tuple[int, int]:
    """The dialog's settled size when `label` is pressed."""
    _press(page, label)
    rect = _settled_rect(_dialog(page))
    page.keyboard.press("Escape")
    expect(_dialog(page)).to_have_count(0)
    return (rect["width"], rect["height"])


def test_media_opens_at_its_own_shape_and_can_fill_the_window(
    leika_server: leika.Server, preview_page: Page
) -> None:
    """Full window is remembered per preview, across closing and reopening."""
    gui = leika_server.gui
    gui.add_preview_button("Show wide", _png(600, 200), filename="wide.png")
    gui.add_preview_button("Show tall", _png(200, 600), filename="tall.png")
    gui.add_preview_button("Show notes", b"# Hi\n", filename="notes.md")
    dialog = _dialog(preview_page)
    viewport = preview_page.viewport_size
    assert viewport is not None

    # A picture opens at its own shape, not the fixed frame a document gets.
    wide = _opened_size(preview_page, "Show wide")
    tall = _opened_size(preview_page, "Show tall")
    document = _opened_size(preview_page, "Show notes")
    assert tall[0] < wide[0] and tall[1] > wide[1], (wide, tall)
    assert document[0] not in (wide[0], tall[0]), (wide, tall, document)
    assert tall[0] < viewport["width"]

    _press(preview_page, "Show tall")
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

    preview_page.get_by_role("button", name="Fill the window").click()
    expect(dialog).to_have_attribute("data-preview-fullscreen", "true")
    full = _settled_rect(dialog)
    assert full == {"x": 0, "y": 0, "width": viewport["width"], "height": viewport["height"]}
    # The picture is fitted to the window's shape, not cropped or overflowed.
    assert dialog.locator("img").evaluate(
        """el => {
          const box = el.getBoundingClientRect();
          return box.height <= window.innerHeight + 1 && box.width <= window.innerWidth + 1;
        }"""
    )

    # Another preview is untouched, and this one opens the way it was left.
    preview_page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    _press(preview_page, "Show notes")
    expect(dialog).to_be_visible()
    expect(dialog).not_to_have_attribute("data-preview-fullscreen", "true")
    preview_page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    _press(preview_page, "Show tall")
    expect(dialog).to_have_attribute("data-preview-fullscreen", "true")
    preview_page.get_by_role("button", name="Exit full window").click()
    expect(dialog).not_to_have_attribute("data-preview-fullscreen", "true")
    preview_page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    assert _opened_size(preview_page, "Show tall") == tall


def test_only_the_document_scrolls_not_the_dialog_around_it(
    leika_server: leika.Server, preview_page: Page
) -> None:
    # Layout sizes the frame, so the title (a long name wraps it) cannot make
    # the popup a second scroller, and overscroll containment keeps the end of
    # a document from scrolling the dialog.
    name = "a-report-with-a-name-long-enough-to-wrap-the-title-twice-over.md"
    body = "\n\n".join(f"Paragraph {index} of the report." for index in range(120))
    leika_server.gui.add_preview_button(
        "Show report", f"# Report\n\n{body}\n".encode(), filename=name
    )

    _press(preview_page, "Show report")
    dialog = _dialog(preview_page)
    expect(dialog).to_contain_text(name)
    # Measure the reading layout, not the spinner frame before the Blob is read.
    expect(dialog.get_by_text("Paragraph 119 of the report.", exact=True)).to_be_attached()
    frame = _frame(preview_page)
    overflow = "element => element.scrollHeight - element.clientHeight"
    assert frame.evaluate(overflow) > 0, "the document should have somewhere to scroll"
    assert dialog.evaluate(overflow) == 0, "the popup itself should not scroll"

    frame.hover()
    for _ in range(30):
        preview_page.mouse.wheel(0, 400)
    preview_page.wait_for_timeout(200)
    assert frame.evaluate("element => element.scrollTop") > 0
    assert dialog.evaluate("element => element.scrollTop") == 0
    for _ in range(30):
        preview_page.mouse.wheel(0, -400)
    preview_page.wait_for_timeout(200)
    assert dialog.evaluate("element => element.scrollTop") == 0


def test_a_watched_file_is_shown_again_in_place_when_rewritten(
    leika_server: leika.Server, preview_page: Page, tmp_path: Path
) -> None:
    """A preview follows its file with nothing pressed, in the same dialog and
    at the reader's place."""
    log = tmp_path / "log.txt"
    steps = "\n".join(f"step {index:04d}  loss=0.5" for index in range(400))
    log.write_text(f"status: running\n{steps}")
    leika_server.gui.add_preview_button("Show log", log)

    _press(preview_page, "Show log")
    dialog = _dialog(preview_page)
    expect(dialog).to_contain_text("step 0399")
    frame = _frame(preview_page)
    frame.evaluate("el => { el.scrollTop = 600; }")
    log.write_text(f"status: converged\n{steps}\nstep 0400  loss=0.4")

    expect(dialog).to_contain_text("status: converged")
    expect(dialog).not_to_contain_text("status: running")
    expect(dialog).to_contain_text("step 0400")
    expect(dialog).to_have_count(1)
    assert frame.evaluate("el => el.scrollTop") == 600


def test_reload_asks_the_button_again_and_waits_for_the_readers_scroll(
    leika_server: leika.Server, preview_page: Page
) -> None:
    """Computed contents cannot be watched, so the Reload corner is a press."""
    presses = 0

    def content(_: leika.GuiEvent) -> bytes:
        nonlocal presses
        presses += 1
        return f"# Reading {presses}\n".encode()

    leika_server.gui.add_preview_button("Show reading", content, filename="reading.md")
    _press(preview_page, "Show reading")
    dialog = _dialog(preview_page)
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
    frame = _frame(preview_page)
    assert frame.evaluate("element => 'onscrollend' in element")
    for displayed in (2, 3):
        # A synthetic scroll that moves nothing never ends by itself, which
        # holds the gesture open without racing a real one.
        frame.dispatch_event("scroll")
        reload.click()
        deadline = time.monotonic() + 5.0
        while presses <= displayed and time.monotonic() < deadline:
            preview_page.wait_for_timeout(10)
        assert presses == displayed + 1
        preview_page.wait_for_timeout(250)
        expect(dialog).to_contain_text(f"Reading {displayed}")
        expect(dialog).not_to_contain_text(f"Reading {displayed + 1}")

        frame.dispatch_event("scrollend")
        expect(dialog).to_contain_text(f"Reading {displayed + 1}")
        expect(dialog).not_to_contain_text(f"Reading {displayed}")


_FILLER = "Prose that is here to make the document longer than the frame.\n\n" * 12

CONTENTS_DOCUMENT = f"""# Training report

{_FILLER}
## Setup

{_FILLER}
### Seeds

Every configuration was given the same one.

## Results

{_FILLER}
##### An aside

Too deep for the list: it is four levels under the shallowest heading here.
""".encode()


def _contents(page: Page) -> Locator:
    return _dialog(page).locator("[data-leika-document-contents]")


def _show_contents(page: Page) -> Locator:
    """Open the contents list, which is closed by default, and return it."""
    _dialog(page).get_by_role("button", name="Show contents").click()
    return _contents(page)


def _marked(page: Page) -> list[str]:
    return _contents(page).locator("a[aria-current]").all_inner_texts()


def test_a_document_lists_its_contents_where_there_is_room(
    leika_server: leika.Server, preview_page: Page
) -> None:
    """The contents list: offered by headings, shown beside the document where
    there is room, marking the section at the top of the view."""
    preview_page.set_viewport_size({"width": 900, "height": 800})
    leika_server.gui.add_preview_button("Show notes", CONTENTS_DOCUMENT, filename="notes.md")
    address = preview_page.url

    _press(preview_page, "Show notes")
    dialog = _dialog(preview_page)
    expect(dialog).to_contain_text("Training report")
    expect(_contents(preview_page)).to_have_count(0)
    # Offered for the headings; whether there is room is a question CSS answers.
    contents = _show_contents(preview_page)
    expect(contents).to_be_hidden()
    preview_page.set_viewport_size({"width": 1400, "height": 800})
    expect(contents).to_be_visible()
    # Three levels down from the shallowest heading, and no further.
    expect(contents.get_by_role("link")).to_have_text(
        ["Training report", "Setup", "Seeds", "Results"]
    )
    _settle(preview_page)
    assert dialog.evaluate(
        """el => {
             const list = el.querySelector('[data-leika-document-contents]');
             const text = el.querySelector('.typeset > p');
             return list.getBoundingClientRect().left >= text.getBoundingClientRect().right;
           }"""
    ), "the list belongs in the right-hand margin"
    assert _marked(preview_page) == ["Training report"]

    frame = _frame(preview_page)
    frame.evaluate(
        """(el, heading) => {
             el.scrollTop += heading.getBoundingClientRect().top - el.getBoundingClientRect().top;
           }""",
        dialog.get_by_role("heading", name="Setup").element_handle(),
    )
    expect(contents.get_by_role("link", name="Setup")).to_have_attribute("aria-current", "true")
    assert _marked(preview_page) == ["Setup"]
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
    assert preview_page.url == address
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
    leika_server: leika.Server, preview_page: Page
) -> None:
    preview_page.set_viewport_size({"width": 1400, "height": 800})
    leika_server.gui.add_preview_button("Show notes", CONTENTS_DOCUMENT, filename="notes.md")
    leika_server.gui.add_preview_button("Show other", CONTENTS_DOCUMENT, filename="other.md")
    dialog = _dialog(preview_page)
    show = dialog.get_by_role("button", name="Show contents")
    hide = dialog.get_by_role("button", name="Hide contents")

    def close() -> None:
        preview_page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)

    _press(preview_page, "Show notes")
    expect(show).to_have_attribute("aria-pressed", "false")
    show.click()
    expect(hide).to_have_attribute("aria-pressed", "true")
    close()

    _press(preview_page, "Show notes")
    expect(_contents(preview_page)).to_be_visible()
    # A remembered list mounts with the popup. Its first heading measurement
    # must be settled and to scale: just above Seeds is still Setup.
    _settle(preview_page)
    frame = _frame(preview_page)
    seeds_top = frame.evaluate(
        """(el, heading) =>
             el.scrollTop + heading.getBoundingClientRect().top - el.getBoundingClientRect().top""",
        dialog.get_by_role("heading", name="Seeds").element_handle(),
    )
    # 40px: clear of the section line's 24px arrival slack whatever the fonts.
    frame.evaluate("(el, top) => { el.scrollTop = top - 40; }", seeds_top)
    expect(_contents(preview_page).get_by_role("link", name="Setup")).to_have_attribute(
        "aria-current", "true"
    )
    preview_page.get_by_role("button", name="Fill the window").click()
    close()

    _press(preview_page, "Show other")
    expect(dialog).to_contain_text("Training report")
    expect(_contents(preview_page)).to_have_count(0)
    expect(dialog).not_to_have_attribute("data-preview-fullscreen", "true")
    close()

    preview_page.reload()
    _press(preview_page, "Show notes")
    expect(dialog).to_have_attribute("data-preview-fullscreen", "true")
    expect(hide).to_have_attribute("aria-pressed", "true")
    expect(_contents(preview_page)).to_be_visible()
    # Turning both back off removes the file from the stored sets.
    preview_page.get_by_role("button", name="Exit full window").click()
    hide.click()
    close()

    preview_page.reload()
    _press(preview_page, "Show notes")
    expect(show).to_have_attribute("aria-pressed", "false")
    expect(dialog).not_to_have_attribute("data-preview-fullscreen", "true")
    expect(_contents(preview_page)).to_have_count(0)


def test_the_contents_mark_stays_on_screen_without_taking_the_lists_scroll(
    leika_server: leika.Server, preview_page: Page
) -> None:
    preview_page.set_viewport_size({"width": 1400, "height": 800})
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
    dialog = _dialog(preview_page)

    def close() -> None:
        preview_page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)

    # A list longer than the window has its own scroll, which the mark moves
    # only when the mark itself moves.
    _press(preview_page, "Show sections")
    contents = _show_contents(preview_page)
    expect(contents).to_be_visible()
    _settle(preview_page)
    frame = _frame(preview_page)
    contents.evaluate("el => { el.scrollTop = el.scrollHeight; }")
    parked = contents.evaluate("el => el.scrollTop")
    assert parked > 0, "the list should be long enough to scroll"
    frame.evaluate("el => { el.scrollTop += 40; }")
    # The mark is measured on an animation frame, a beat after the scroll.
    preview_page.wait_for_timeout(300)
    assert contents.evaluate("el => el.scrollTop") == parked
    assert _marked(preview_page) == ["Report"]

    # Short last sections never reach the top of the frame, so at the end the
    # mark is on the topmost heading on screen, and the list shows its entry.
    frame.evaluate("el => { el.scrollTop = el.scrollHeight; }")
    preview_page.wait_for_timeout(300)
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
    close()

    # A document that fits is at its scroll's end from the start, and its
    # reader is still in the first section.
    _press(preview_page, "Show short")
    expect(_show_contents(preview_page)).to_be_visible()
    _settle(preview_page)
    preview_page.wait_for_timeout(300)
    assert _marked(preview_page) == ["Report"]
    close()

    # With nothing to list, nothing is offered: no headings, or no writing.
    _press(preview_page, "Show flat")
    expect(dialog).to_contain_text("Training report")
    expect(dialog.get_by_role("button", name="Show contents")).to_have_count(0)
    close()
    _press(preview_page, "Show shot")
    expect(dialog.locator("img")).to_be_visible()
    expect(dialog.get_by_role("button", name="Show contents")).to_have_count(0)
