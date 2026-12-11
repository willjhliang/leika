"""A download button, from the press to the file the browser saves;
``test_download_button.py`` and ``test_file_download.py`` cover the handle
and the wire."""

from __future__ import annotations

import threading
from pathlib import Path

from playwright.sync_api import expect


def test_a_press_downloads_bytes_or_a_streamed_file_under_its_name(
    leika_server, leika_page, tmp_path
):
    leika_server.gui.add_download_button("Export", b"time,signal\n0,0.5\n", filename="readings.csv")
    # Past one chunk, so the browser reassembles the parts.
    contents = bytes(range(256)) * 8192
    source = tmp_path / "capture.bin"
    source.write_bytes(contents)
    leika_server.gui.add_download_button("Save capture", source)

    for name, filename, expected in (
        ("Export", "readings.csv", b"time,signal\n0,0.5\n"),
        ("Save capture", "capture.bin", contents),
    ):
        with leika_page.expect_download() as download_info:
            leika_page.get_by_role("button", name=name).click()
        assert download_info.value.suggested_filename == filename
        assert Path(download_info.value.path()).read_bytes() == expected


def test_a_send_without_an_immediate_save_offers_the_file_as_a_link(leika_server, leika_page):
    # No button does this, but `send_file_download` does, and only a browser
    # shows its toast. The name rides on the anchor.
    send = leika_server.gui.add_button("Offer")
    send.on_click(
        lambda event: event.client.send_file_download(
            "report.csv", b"a,b\n", save_immediately=False
        )
    )
    leika_page.get_by_role("button", name="Offer").click()
    link = leika_page.locator('[data-slot="toast"] a[download]')
    expect(link).to_have_attribute("download", "report.csv")


def test_the_button_is_shut_until_the_file_is_out(leika_server, leika_page):
    # Held while the contents are made, so a second click never reaches them.
    release = threading.Event()

    def contents(event) -> bytes:
        release.wait(timeout=15.0)
        return b"done"

    leika_server.gui.add_download_button("Export", contents, filename="n.txt")
    button = leika_page.get_by_role("button", name="Export")
    button.click()
    expect(button).to_be_disabled()
    with leika_page.expect_download():
        release.set()
    expect(button).to_be_enabled()
