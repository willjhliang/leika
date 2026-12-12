"""Edits over a slow link, as through an SSH tunnel to a remote machine:
whoever writes a control last, every browser ends showing the value Python
holds."""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from .utils import open_leika, wait_until

DELAY_S = 0.08
"""One way, so a round trip takes 160 ms."""


class _DelayProxy:
    """Forward TCP connections to a port, each chunk DELAY_S late, in order."""

    def __init__(self, target_port: int) -> None:
        self._target_port = target_port
        self._loop = asyncio.new_event_loop()
        self._writers: list[asyncio.StreamWriter] = []
        started = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(started,), daemon=True)
        self._thread.start()
        started.wait(5)

    def _run(self, started: threading.Event) -> None:
        self._server = self._loop.run_until_complete(
            asyncio.start_server(self._connect, "127.0.0.1", 0)
        )
        self.port = self._server.sockets[0].getsockname()[1]
        started.set()
        self._loop.run_forever()

    async def _connect(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        target_reader, target_writer = await asyncio.open_connection("127.0.0.1", self._target_port)
        self._writers += [writer, target_writer]
        await asyncio.gather(self._pipe(reader, target_writer), self._pipe(target_reader, writer))

    async def _pipe(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        chunks: asyncio.Queue[tuple[float, bytes]] = asyncio.Queue()

        async def deliver() -> None:
            while True:
                due, data = await chunks.get()
                await asyncio.sleep(due - self._loop.time())
                if not data:
                    break
                writer.write(data)
                await writer.drain()
            writer.close()

        delivery = asyncio.ensure_future(deliver())
        with contextlib.suppress(ConnectionError):
            while data := await reader.read(65536):
                chunks.put_nowait((self._loop.time() + DELAY_S, data))
        chunks.put_nowait((self._loop.time() + DELAY_S, b""))
        with contextlib.suppress(ConnectionError):
            await delivery

    def stop(self) -> None:
        def close() -> None:
            self._server.close()
            for writer in self._writers:
                writer.close()
            self._loop.call_later(0.1, self._loop.stop)

        self._loop.call_soon_threadsafe(close)
        self._thread.join(5)


@pytest.fixture()
def slow_url(leika_server) -> Generator[str, None, None]:
    proxy = _DelayProxy(leika_server.port)
    try:
        yield f"http://127.0.0.1:{proxy.port}"
    finally:
        proxy.stop()


def _slider(page: Page):
    return page.get_by_role("slider", name="Gain")


def _settle(page: Page) -> None:
    """Let what is in flight land: a round trip, and a frame to apply it."""
    page.wait_for_timeout(3 * DELAY_S * 1000)


def test_an_edit_python_overtakes_ends_on_the_value_python_keeps(gui, slow_url, page):
    gain = gui.add_slider("Gain", min=0.0, max=1.0, step=0.01, initial_value=0.5)
    open_leika(page, slow_url)
    for _ in range(2):
        gain.value = 0.5
        expect(_slider(page)).to_have_attribute("aria-valuenow", "0.5")
        # Once the reset's window is acknowledged, Python's next write leaves
        # at once rather than wait and be coalesced.
        _settle(page)
        _slider(page).focus()
        page.keyboard.press("End")
        # Python writes while the viewer's edit is on its way, so the edit
        # lands last and Python keeps it.
        gain.value = 0.2
        wait_until(lambda: gain.value == 1.0, timeout=3.0)
        _settle(page)
        expect(_slider(page)).to_have_attribute("aria-valuenow", "1")


def test_typing_into_a_field_python_writes_back_is_not_garbled(gui, slow_url, page):
    name = gui.add_text("Name", "")

    @name.on_update
    def _(event) -> None:
        event.target.value = event.target.value.upper()

    open_leika(page, slow_url)
    field = page.get_by_label("Name", exact=True)
    field.press_sequentially("hello world", delay=60)
    expect(field).to_have_value("HELLO WORLD")
    wait_until(lambda: name.value == "HELLO WORLD")


def test_two_viewers_editing_one_control_end_on_the_value_python_keeps(
    leika_server, gui, slow_url, page, page_errors
):
    gain = gui.add_slider("Gain", min=0.0, max=1.0, step=0.01, initial_value=0.5)
    far = page.context.new_page()
    far.on("pageerror", lambda error: page_errors.append(str(error)))
    open_leika(page, leika_server.url)
    open_leika(far, slow_url)
    for near_key, far_key, kept in (("End", "Home", "0"), ("Home", "End", "1")):
        _slider(page).focus()
        _slider(far).focus()
        page.keyboard.press(near_key)
        far.keyboard.press(far_key)
        # The far viewer's edit reaches Python last.
        wait_until(lambda kept=kept: gain.value == float(kept), timeout=3.0)
        _settle(page)
        for each in (page, far):
            expect(_slider(each)).to_have_attribute("aria-valuenow", kept)
