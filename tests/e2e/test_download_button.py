"""A download button, from the press to the file the browser saves;
``test_download_button.py`` and ``test_file_download.py`` cover the handle
and the wire."""

from __future__ import annotations

import threading
from pathlib import Path

from playwright.sync_api import expect


def test_a_press_downloads_bytes_or_a_streamed_file_under_its_name(gui, leika_page, tmp_path):
    gui.add_download_button("Export", b"time,signal\n0,0.5\n", filename="readings.csv")
    # Past one chunk, so the browser reassembles the parts.
    contents = bytes(range(256)) * 8192
    source = tmp_path / "capture.bin"
    source.write_bytes(contents)
    gui.add_download_button("Save capture", source)
    # Held while the contents are made, so a second click never reaches them.
    release = threading.Event()

    def held_contents(_) -> bytes:
        release.wait(timeout=15.0)
        return b"done"

    gui.add_download_button("Export later", held_contents, filename="n.txt")
    # No button sends without an immediate save, but `send_file_download` does,
    # and only a browser shows its toast. The name rides on the anchor.
    gui.add_button("Offer").on_click(
        lambda event: event.client.send_file_download(
            "report.csv", b"a,b\n", save_immediately=False
        )
    )

    for name, filename, expected in (
        ("Export", "readings.csv", b"time,signal\n0,0.5\n"),
        ("Save capture", "capture.bin", contents),
    ):
        with leika_page.expect_download() as download_info:
            leika_page.get_by_role("button", name=name, exact=True).click()
        assert download_info.value.suggested_filename == filename
        assert Path(download_info.value.path()).read_bytes() == expected

    # Pressed from the keyboard, it keeps focus while it is busy.
    later = leika_page.get_by_role("button", name="Export later")
    later.focus()
    leika_page.keyboard.press("Enter")
    expect(later).to_be_disabled()
    expect(later).to_be_focused()
    with leika_page.expect_download():
        release.set()
    expect(later).to_be_enabled()
    expect(later).to_be_focused()

    leika_page.get_by_role("button", name="Offer").click()
    link = leika_page.locator('[data-slot="toast"] a[download]')
    expect(link).to_have_attribute("download", "report.csv")
