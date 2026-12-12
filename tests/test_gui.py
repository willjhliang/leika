from __future__ import annotations

import asyncio
import gc
import json
import threading
import time
import weakref
from concurrent.futures import Future
from dataclasses import FrozenInstanceError
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

import leika
from leika import _messages
from leika._messages import GuiSliderMark
from leika._server import ClientHandle
from leika._transport._websocket import ClientId
from leika._validation import validate_layout_id

from .utils import queued_messages

RichStr = type("RichStr", (str,), {})
RichInt = type("RichInt", (int,), {})
RichFloat = type("RichFloat", (float,), {})
RichBytes = type("RichBytes", (bytes,), {})
PIXEL = np.zeros((1, 1, 3), np.uint8)
MAX_TIMER = 2_147_483.647


def _wait_for(predicate: Any, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert predicate()


def _record(monkeypatch: pytest.MonkeyPatch, server: leika.Server) -> list[Any]:
    """Record what the server queues for every browser."""
    sent: list[Any] = []
    monkeypatch.setattr(
        server.gui._websock_interface, "queue_message", lambda m: sent.append(m) or True
    )
    return sent


def _reject(monkeypatch: pytest.MonkeyPatch, server: leika.Server) -> None:
    """Make the server's queue raise, as a closed connection does."""

    def reject(_: Any) -> None:
        raise RuntimeError("queue rejected")

    for method in ("queue_message", "queue_messages_or_raise"):
        monkeypatch.setattr(server.gui._websock_interface, method, reject)


@pytest.fixture
def browser(server: leika.Server, monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Resolve every client ID to one stub browser; return what is sent to it."""
    messages: list[Any] = []
    client = SimpleNamespace(_websock_connection=SimpleNamespace(queue_message=messages.append))
    monkeypatch.setattr(server.gui, "_resolve_client", lambda _: client)
    return messages


def _queued(server: leika.Server) -> tuple[_messages.Message, ...]:
    """The messages the server retains for browsers that connect later."""
    return tuple(queued_messages(server._websock_server.get_message_buffer()).values())


def _client(server: leika.Server, client_id: int, queued: list[Any] | None = None) -> ClientHandle:
    """A ClientHandle over a minimal connection."""
    queued = [] if queued is None else queued
    connection = SimpleNamespace(
        client_id=ClientId(client_id),
        register_handler=lambda *_: None,
        queue_message=queued.append,
        queue_message_or_raise=queued.append,
        queue_messages_or_raise=queued.extend,
        get_message_buffer=lambda: SimpleNamespace(event_loop=server._event_loop),
    )
    return ClientHandle(connection, server)  # type: ignore[arg-type]


def _send(server: leika.Server, message: Any, client: int = 1) -> None:
    asyncio.run(server.gui._handle_message(ClientId(client), message))


def _edit(
    server: leika.Server, handle: Any, value: object, client: int = 1, edit: int | None = None
) -> None:
    """Send a browser's edit, named ``edit`` as a browser names its own."""
    updates = {"value": value} if edit is None else {"value": value, "_edit": edit}
    _send(server, _messages.GuiUpdateMessage(handle.id, updates), client)


def _slider(gui: leika.GuiApi) -> Any:
    return gui.add_slider("Range", 0.5, min=0.0, max=1.0, step=0.1)


def _whole_slider(gui: leika.GuiApi) -> Any:
    return gui.add_slider("Count", 2, min=0, max=10, step=1)


def _plane(gui: leika.GuiApi) -> Any:
    return gui.add_vector("Plane", (0.0, 0.0), min=(-1.0, -1.0), max=(1.0, 1.0))


def _notification(gui: leika.GuiApi) -> Any:
    return gui.add_notification("Working", auto_close_seconds=None)


def _frozen(mark: str) -> Any:
    return lambda gui: gui.add_list(
        "F", [("First", True), ("Second", False)], mark=mark, frozen=True
    )


ADD_ERRORS = [
    (lambda gui: gui.add_dropdown("D", []), ValueError, "at least one option"),
    (lambda gui: gui.add_dropdown("D", ("same", "same")), ValueError, "unique"),
    (lambda gui: gui.add_dropdown("D", ("valid", 1)), TypeError, "strings"),
    (lambda gui: gui.add_dropdown("D", "not a sequence"), ValueError, "not one string"),
    (lambda gui: gui.add_button([]), ValueError, "at least one option"),
    (lambda gui: gui.add_button(("same", "same")), ValueError, "unique"),
    (lambda gui: gui.add_button(("valid", None)), TypeError, "strings"),
    (lambda gui: gui.add_button(("a", "b", "c"), merge=(True,)), ValueError, "one flag per gap"),
    (lambda gui: gui.add_button(("a", "b"), merge=(1,)), TypeError, "entry must be a bool"),
    (lambda gui: gui.add_button(("a", "b"), color=("inverse",)), ValueError, "one role per option"),
    (
        lambda gui: gui.add_button(("a", "b"), color=("inverse", "blue")),
        ValueError,
        "'default' or 'inverse'",
    ),
    (lambda gui: gui.add_button(("a", "b"), icon=leika.Icon.PLAY), ValueError, "single button"),
    (lambda gui: gui.add_button("Solo", merge=(True,)), ValueError, "single button"),
    (lambda gui: gui.add_button("Solo", color=("inverse",)), ValueError, "single button"),
    (
        lambda gui: gui.add_button("Run", color=RichStr("default")),
        ValueError,
        "'default' or 'inverse'",
    ),
    (lambda gui: gui.add_toggle("Bookmark"), ValueError, "use add_checkbox"),
    (lambda gui: gui.add_toggle([]), ValueError, "at least one option"),
    (lambda gui: gui.add_toggle(("same", "same")), ValueError, "unique"),
    (lambda gui: gui.add_toggle(("A", "B"), color=("inverse",) * 3), ValueError, "one role per"),
    (lambda gui: gui.add_toggle(("A", "B"), initial_value="C"), ValueError, "Unknown toggle"),
    (lambda gui: gui.add_toggle(("A", "B"), initial_value=("A", "B")), ValueError, "one at a"),
    (lambda gui: gui.add_toggle(("A", "B"), initial_value=("A", "A")), ValueError, "repeat"),
    (lambda gui: gui.add_toggle(("A", "B"), initial_value=True), TypeError, "iterable"),
    (lambda gui: gui.add_toggle(("A", "B"), initial_value=()), ValueError, "cannot be empty"),
    (lambda gui: gui.add_list("L", ("fine", 3)), ValueError, "Rows are strings"),
    (lambda gui: gui.add_list("L", [("fine", True), 3], mark="check"), ValueError, "strings or"),
    (lambda gui: gui.add_list("L", [(3, True)], mark="check"), TypeError, "strings or"),
    (lambda gui: gui.add_list("L", mark="star"), ValueError, "mark must be"),
    (
        lambda gui: gui.add_list("L", [("a", True), ("b", True)], mark="radio"),
        ValueError,
        "one sel",
    ),
    (lambda gui: gui.add_color("C", (1, 2)), ValueError, r"3 \(RGB\) or 4"),
    (lambda gui: gui.add_vector("V", (1.0, 2.0, 3.0, 4.0), step=0.1), ValueError, "2 or 3"),
    (lambda gui: gui.add_vector("V", (True, False), step=0.1), TypeError, "real numbers"),
    (lambda gui: gui.add_vector("V", ("1", "2"), step=0.1), TypeError, "real numbers"),
    (lambda gui: gui.add_vector("V", (True, False, 0.0), step=0.1), TypeError, "real numbers"),
    (lambda gui: gui.add_progress_bar(float("nan")), ValueError, "finite"),
    (lambda gui: gui.add_slider("S", 1.0, min=2.0, max=1.0, step=0.1), ValueError, "at least min"),
    (
        lambda gui: gui.add_multi_slider("M", (0.8, 0.2), min=0, max=1, step=0.1),
        ValueError,
        "ascend",
    ),
    (lambda gui: gui.add_number("N", 1.0, step=0.0), ValueError, "greater than zero"),
    (lambda gui: gui.add_number("N", 10**1000), ValueError, "finite"),
    # A browser holds whole numbers exactly only within ±(2**53 - 1).
    (lambda gui: gui.add_number("N", 2**63 - 1), ValueError, "exactly"),
    (lambda gui: gui.add_number("N", -(2**53)), ValueError, "exactly"),
    (lambda gui: gui.add_number("N", 0, max=2**53), ValueError, "max .* exactly"),
    (lambda gui: gui.add_number("N", 0.5, min=-(2**60)), ValueError, "min .* exactly"),
    (lambda gui: gui.add_number("N", 0, step=2**53), ValueError, "step .* exactly"),
    (lambda gui: gui.add_slider("S", 0, min=0, max=2**53, step=1), ValueError, "max .* exactly"),
    (
        lambda gui: gui.add_multi_slider("M", (0, 2**53), min=0, max=2**54, step=1),
        ValueError,
        "exactly",
    ),
    (
        lambda gui: gui.add_multi_slider("M", (0, 1), min=0, max=2, step=1, min_range=2**53),
        ValueError,
        "min_range .* exactly",
    ),
    (lambda gui: gui.add_vector("V", (2**53, 0.0)), ValueError, "exactly"),
    (lambda gui: gui.add_vector("V", np.array([2**62, 0])), ValueError, "exactly"),
    (lambda gui: gui.add_vector("V", (0.0, 0.0), max=(2**53, 1)), ValueError, "max .* exactly"),
    (lambda gui: gui.add_number("N", RichFloat(1.0)), ValueError, "number"),
    (lambda gui: gui.add_text("T", "\ud800"), UnicodeEncodeError, "surrogates"),
    (
        lambda gui: gui.add_text("T", "", multiline=True, rows=RichInt(2)),
        ValueError,
        "positive int",
    ),
    (lambda gui: gui.add_text("T", "plain", image_root="not-a-path"), TypeError, "image_root"),
    (lambda gui: gui.add_folder(None, popup=True), ValueError, "needs a label"),
    (lambda gui: gui.add_folder(" ", popup=True), ValueError, "needs a label"),
    (lambda gui: gui.add_image(PIXEL, format=RichStr("png")), ValueError, "format"),
    (lambda gui: gui.add_image(PIXEL, jpeg_quality=RichInt(80)), ValueError, "jpeg_quality"),
    (
        lambda gui: gui.add_download_button("D", b"x", filename=RichStr("p.bin")),
        TypeError,
        "filename",
    ),
    (
        lambda gui: gui.add_download_button("D", RichBytes(b"x"), filename="p.bin"),
        TypeError,
        "content",
    ),
    (
        lambda gui: gui.add_preview_button("P", b"", filename="x", max_bytes=RichInt(1)),
        ValueError,
        "max_bytes",
    ),
    (lambda gui: gui.configure_theme(control_layout=RichStr("left")), ValueError, "control_layout"),
    (lambda gui: gui.configure_theme(control_layout="wide"), ValueError, "'floating', 'left', or"),
    (lambda gui: gui.configure_theme(theme=RichStr("auto")), ValueError, "theme"),
    (lambda gui: gui.configure_theme(theme=True), ValueError, "theme"),
    (lambda gui: gui.configure_theme(theme="Dark"), ValueError, "theme"),
    (lambda gui: gui.configure_theme(theme=""), ValueError, "theme"),
    (lambda gui: gui.configure_theme(dark_mode=True), TypeError, "dark_mode"),
    (lambda gui: gui.add_command("C", hotkey=RichStr("R")), TypeError, "hotkey"),
    (lambda gui: gui.add_command("C", modifier="shift"), ValueError, "modifier requires hotkey"),
    (
        lambda gui: gui.add_command("C", hotkey="K", modifier="cmd/ctrl"),
        ValueError,
        "Leika reserves",
    ),
    (
        lambda gui: gui.add_command("C", hotkey="E", modifier="cmd/ctrl"),
        ValueError,
        "Leika reserves",
    ),
    (lambda gui: gui.add_command("C", hotkey="escape"), ValueError, "Leika reserves"),
    (lambda gui: gui.add_command("C", hotkey="R", modifier="meta"), ValueError, "Unknown modifier"),
    (
        lambda gui: gui.add_notification("N", auto_close_seconds=MAX_TIMER + 0.001),
        ValueError,
        "2147483.647",
    ),
    (lambda gui: gui.add_playback(duration=-1), ValueError, "<= duration"),
    (lambda gui: gui.add_playback(duration=2, time=3), ValueError, "<= duration"),
    (lambda gui: gui.add_playback(duration=1, fps=0), ValueError, "fps"),
    (lambda gui: gui.add_playback(duration=1, speed=float("nan")), ValueError, "speed"),
    (lambda gui: gui.add_playback(duration=True), ValueError, "duration"),
    (lambda gui: gui.add_video_controls(sync_group=""), ValueError, "empty"),
    # Only documented options: the rest would set private props or internal state.
    (
        lambda gui: gui.add_text(None, "x", editable=False, markdown=True, _source="stale"),
        TypeError,
        "unexpected keyword argument '_source'",
    ),
    (lambda gui: gui.add_button("B", _icon_html="<img>"), TypeError, "'_icon_html'"),
    (lambda gui: gui.add_button("B", _hold_callback_freqs=(1e3,)), TypeError, "'_hold_callback"),
    (
        lambda gui: gui.add_download_button("D", b"x", filename="d.txt", _busy=True),
        TypeError,
        "'_busy'",
    ),
    (lambda gui: gui.add_html("x", attributes={"content": "y"}), TypeError, "'attributes'"),
    (lambda gui: gui.add_checkbox("C", True, icon=leika.Icon.PLAY), TypeError, "'icon'"),
    (lambda gui: gui.add_folder("F", icon=None), TypeError, "'icon'"),
    (lambda gui: gui.add_divider(hint="h"), TypeError, "'hint'"),
]


@pytest.mark.parametrize(("add", "error", "match"), ADD_ERRORS)
def test_invalid_controls_are_refused_before_publication(
    server: leika.Server, add: Any, error: Any, match: str
) -> None:
    queued = _queued(server)
    with pytest.raises(error, match=match):
        add(server.gui)
    assert (server.gui._handles, _queued(server)) == ({}, queued)


CREATED = [
    (lambda gui: gui.add_slider("Fixed", 1.0, min=1.0, max=1.0, step=0.1), {"step": 0.1}),
    (lambda gui: gui.add_slider("Narrow", 0, min=0, max=2, step=5), {"step": 2}),
    (lambda gui: gui.add_slider("Half", 0.0, min=0.0, max=0.5, step=1.0), {"step": 0.5}),
    # A step is inferred from the digits the browser shows, 15 significant.
    (lambda gui: gui.add_number("N", 0.25), {"step": 0.01}),
    (lambda gui: gui.add_number("N", 1e-8), {"step": 1e-8}),
    (lambda gui: gui.add_number("N", 0.1 + 0.2), {"step": 0.1}),
    (lambda gui: gui.add_number("N", 2**53 - 1), {"value": 2**53 - 1}),
    (lambda gui: gui.add_number("N", 2.0**63), {"value": 2.0**63}),
    (
        lambda gui: gui.add_slider("S", 0, min=-(2**53 - 1), max=2**53 - 1, step=1),
        {"min": -(2**53 - 1), "max": 2**53 - 1},
    ),
    (
        lambda gui: gui.add_vector("V", (2.0**60, -(2**53 - 1))),
        {"value": (2.0**60, -(2.0**53 - 1))},
    ),
    (lambda gui: gui.add_color("C", (0.0, 0.5, 1.0)), {"_initial_value": (0, 127, 255)}),
    (lambda gui: gui.add_vector("V", (0.0, 0.0), max=np.array([1.5, 1.0])), {"step": 0.1}),
    (
        lambda gui: gui.add_preview_button("E", b"", filename="e.txt", max_bytes=0),
        {"_max_bytes": 0},
    ),
    (lambda gui: gui.add_toggle(("A", "B"), initial_value="B"), {"value": ("B",)}),
    (lambda gui: gui.add_toggle(("A", "B")), {"value": ("A",)}),
    (lambda gui: gui.add_toggle(("A", "B"), required=False), {"value": ()}),
    (
        lambda gui: gui.add_toggle(("A", "B", "C"), multiple=True, initial_value=("C", "A")),
        {"value": ("A", "C")},
    ),
    (lambda gui: gui.add_toggle(("A", "B"), multiple=True), {"value": ()}),
    (lambda gui: gui.add_toggle(("A", "B"), multiple=True, required=True), {"value": ("A",)}),
    (lambda gui: gui.add_toggle(("A", "B", "C"), color="default"), {"color": "default"}),
    (
        lambda gui: gui.add_button(("R", "S"), color=("default", "inverse")),
        {"color": ("default", "inverse"), "merge": True},
    ),
    (lambda gui: gui.add_dropdown("Once", iter(("x", "y"))), {"options": ("x", "y"), "value": "x"}),
    (lambda gui: gui.add_list(), {"value": (), "marked": ()}),
    (lambda gui: gui.add_list(mark="radio"), {"value": (), "marked": ()}),
    (
        lambda gui: gui.add_list("P", ["F", ("D", True), "L"], mark="check"),
        {"value": (("F", False), ("D", True), ("L", False)), "marked": ("D",)},
    ),
    (
        lambda gui: gui.add_list("P", [("F", True), ("D", True)], mark="check"),
        {"marked": ("F", "D")},
    ),
    (
        lambda gui: gui.add_list("D", ["Default", ("Comfortable", True)], mark="radio"),
        {"value": (("Default", False), ("Comfortable", True)), "marked": ("Comfortable",)},
    ),
    (lambda gui: gui.add_text("Name", "Ada"), {"editable": True, "markdown": False, "_source": ""}),
    (
        lambda gui: gui.add_text(None, "**Hi**", editable=False, markdown=True),
        {
            "label": None,
            "editable": False,
            "markdown": True,
            "value": "**Hi**",
            "_source": "**Hi**",
        },
    ),
]


@pytest.mark.parametrize(("add", "expected"), CREATED)
def test_controls_start_normalized(server: leika.Server, add: Any, expected: dict) -> None:
    handle = add(server.gui)
    assert {name: getattr(handle, name) for name in expected} == expected


CHANGE_ERRORS = [
    (
        lambda gui: gui.add_text("T", "v"),
        {"_source": "x"},
        TypeError,
        "settable property '_source'",
    ),
    (lambda gui: gui.add_text("T", "v"), {"lable": "typo"}, TypeError, "settable property 'lable'"),
    (lambda gui: gui.add_folder("F"), {"value": 1}, TypeError, "no settable property 'value'"),
    (lambda gui: gui.add_folder("F", popup=True), {"label": None}, ValueError, "needs a label"),
    (lambda gui: gui.add_folder("F", popup=True), {"label": ""}, ValueError, "needs a label"),
    (lambda gui: gui.add_dropdown("D", ("a", "b")), {"options": []}, ValueError, "at least one"),
    (lambda gui: gui.add_dropdown("D", ("a", "b")), {"options": ("s", "s")}, ValueError, "unique"),
    (lambda gui: gui.add_dropdown("D", ("a", "b")), {"value": "missing"}, ValueError, "one of"),
    (lambda gui: gui.add_list("L", ("one",)), {"value": "one"}, ValueError, "not one string"),
    (lambda gui: gui.add_list("L", ("one",)), {"value": ("one", None)}, ValueError, "Rows are"),
    (
        lambda gui: gui.add_list("L", ["a"], mark="check"),
        {"value": [("a", "no")]},
        TypeError,
        "strings or",
    ),
    (
        lambda gui: gui.add_list("L", ["a"], mark="radio"),
        {"value": [("a", True)] * 2},
        ValueError,
        "at most one",
    ),
    (lambda gui: gui.add_toggle(("A", "B")), {"value": ("A", "B")}, ValueError, "one at a"),
    (lambda gui: gui.add_toggle(("A", "B")), {"value": ()}, ValueError, "cannot be empty"),
    (lambda gui: gui.add_color("C", (1, 2, 3)), {"value": (1, 2)}, ValueError, "3 components"),
    (lambda gui: gui.add_color("C", (1, 2, 3)), {"value": "abc"}, ValueError, "vector of 3"),
    (_plane, {"value": (0.0, 0.0, 0.0)}, ValueError, "2 components"),
    (_plane, {"value": (2.0, 0.0)}, ValueError, "above max"),
    (_plane, {"value": ("1", "2")}, TypeError, "real numbers"),
    (_plane, {"value": (True, False)}, TypeError, "real numbers"),
    (_plane, {"max": np.zeros((2, 1))}, ValueError, "vector of 2"),
    (lambda gui: gui.add_checkbox("C", True), {"value": "false"}, TypeError, "bool"),
    (lambda gui: gui.add_checkbox("C", True), {"disabled": "no"}, TypeError, "disabled"),
    (lambda gui: gui.add_checkbox("C", True), {"label": 3}, TypeError, "label"),
    (lambda gui: gui.add_text("T", "text"), {"value": 123}, TypeError, "string"),
    (
        lambda gui: gui.add_text("T", "", multiline=True),
        {"rows": 0},
        ValueError,
        "positive integer",
    ),
    (lambda gui: gui.add_text("T", ""), {"markdown": True}, ValueError, "read-only"),
    (lambda gui: gui.add_progress_bar(50), {"value": 101}, ValueError, r"\[0, 100\]"),
    (lambda gui: gui.add_number("N", 1.0), {"precision": 2}, TypeError, "property 'precision'"),
    (_whole_slider, {"value": 2.5}, ValueError, "whole number"),
    (lambda gui: gui.add_number("N", 1), {"value": 2**53}, ValueError, "exactly"),
    (lambda gui: gui.add_number("N", 1), {"value": 1e20}, ValueError, "exactly"),
    (lambda gui: gui.add_number("N", 1.0), {"value": -(2**60)}, ValueError, "exactly"),
    (lambda gui: gui.add_number("N", 1), {"max": 2**53}, ValueError, "exactly"),
    (_whole_slider, {"max": 2**53, "value": 2**53}, ValueError, "exactly"),
    (lambda gui: gui.add_number("N", 1), {"step": 2**60}, ValueError, "exactly"),
    (
        lambda gui: gui.add_multi_slider("M", (0, 4), min=0, max=10, step=1),
        {"value": (0, 2**53)},
        ValueError,
        "exactly",
    ),
    (_plane, {"value": (0, -(2**53))}, ValueError, "exactly"),
    (_plane, {"min": (-(2**53), 0)}, ValueError, "exactly"),
    (_whole_slider, {"step": 0.25}, ValueError, "whole number"),
    (_whole_slider, {"min": 0.5}, ValueError, "whole number"),
    (lambda gui: gui.add_number("N", 1), {"max": 10.5}, ValueError, "whole number"),
    (
        lambda gui: gui.add_multi_slider("M", (0, 4), min=0, max=10, step=1),
        {"value": (0, 2.5)},
        ValueError,
        "whole number",
    ),
    (_slider, {"value": 2.0}, ValueError, "outside"),
    (_slider, {"step": 0}, ValueError, "greater than zero"),
    (_slider, {"min": 0.6, "max": 0.5}, ValueError, "at least min"),
    (_slider, {"max": 0.4}, ValueError, "outside"),
    (_slider, {"marks": (float("inf"),)}, ValueError, "finite"),
    (_slider, {"marks": ((0.0, 1),)}, TypeError, "labels must be strings"),
    (_slider, {"marks": (object(),)}, ValueError, "number"),
    (lambda gui: gui.add_button("B"), {"color": "danger"}, ValueError, "'default' or 'inverse'"),
    (lambda gui: gui.add_form(), {"mini": True}, ValueError, "between mini and regular"),
    (
        lambda gui: gui.add_command("C", hotkey="R", modifier="shift"),
        {"hotkey": None},
        ValueError,
        "modifier requires hotkey",
    ),
    (lambda gui: gui.add_command("C"), {"modifier": "meta"}, ValueError, "Unknown modifier"),
    (_notification, {"title": ""}, ValueError, "must not be empty"),
    (_notification, {"title": "  "}, ValueError, "must not be empty"),
    (_notification, {"auto_close_seconds": -1}, ValueError, "within"),
    (_notification, {"auto_close_seconds": float("nan")}, ValueError, "within"),
    (_notification, {"auto_close_seconds": float("inf")}, ValueError, "within"),
    (_notification, {"auto_close_seconds": True}, TypeError, "number or None"),
    (_notification, {"auto_close_seconds": MAX_TIMER + 0.001}, ValueError, "within"),
    (lambda gui: gui.add_playback(duration=3, time=2), {"duration": 1}, ValueError, "<= duration"),
    (
        lambda gui: gui.add_video_controls(sync_group="g"),
        {"_timeline": True},
        TypeError,
        "settable",
    ),
    (
        lambda gui: gui.add_upload_button("U"),
        {"value": leika.UploadedFile("b", bytearray())},
        TypeError,
        "content must be bytes",
    ),
]


@pytest.mark.parametrize(("make", "change", "error", "match"), CHANGE_ERRORS)
def test_invalid_changes_raise_and_change_nothing(
    server: leika.Server,
    monkeypatch: pytest.MonkeyPatch,
    make: Any,
    change: Any,
    error: Any,
    match: str,
) -> None:
    handle = make(server.gui)
    props, value = handle._impl.props, handle._impl.value
    sent = _record(monkeypatch, server)
    with pytest.raises(error, match=match):
        handle.update(**change)
    if change.keys() == {"value"}:  # The setter takes the same path.
        with pytest.raises(error, match=match):
            handle.value = change["value"]
    assert handle._impl.props is props and handle._impl.value is value and sent == []


NORMALIZED = [
    (lambda gui: gui.add_toggle(("A", "B")), {"value": "B"}, {"value": ("B",)}),
    (
        lambda gui: gui.add_color("C", (1, 2, 3)),
        {"value": (0, 0.5, 300)},
        {"value": (0, 127, 255), "_initial_value": (1, 2, 3)},
    ),
    (_plane, {"value": np.array([0.5, -0.5])}, {"value": (0.5, -0.5)}),
    (_plane, {"min": np.array([-1.0, -2.0])}, {"min": (-1.0, -2.0)}),
    (
        lambda gui: gui.add_toggle(("A", "B", "C")),
        {"color": "inverse"},
        {"color": "inverse"},
    ),
    (
        lambda gui: gui.add_toggle(("A", "B")),
        {"color": ("inverse", "default")},
        {"color": ("inverse", "default")},
    ),
    (
        _slider,
        {"marks": (0.25, (0.75, "high"))},
        {"marks": (GuiSliderMark(0.25, None), GuiSliderMark(0.75, "high"))},
    ),
    (
        _slider,
        {"min": 0.25, "max": 0.75, "step": 0.05},
        {"min": 0.25, "max": 0.75, "step": 0.05},
    ),
    (
        lambda gui: gui.add_slider("S", 0.0, min=0.0, max=10.0, step=1.0),
        {"max": 0.5},
        {"step": 0.5},
    ),
    (
        lambda gui: gui.add_command("C"),
        {"hotkey": "K", "modifier": "shift+cmd/ctrl"},
        {"hotkey": "K", "modifier": "cmd/ctrl+shift"},
    ),
    (lambda gui: gui.add_dropdown("D", ("a", "b")), {"options": ("c", "d")}, {"value": "c"}),
    (
        lambda gui: gui.add_dropdown("D", ("a", "b"), initial_value="b"),
        {"options": ("b", "c")},
        {"value": "b"},
    ),
    (
        lambda gui: gui.add_folder("F", popup=True),
        {"label": "R", "visible": False, "order": 8.0},
        {"label": "R", "visible": False, "order": 8.0},
    ),
    (lambda gui: gui.add_list("L", ["read"], frozen=True), {"frozen": False}, {"frozen": False}),
    (
        lambda gui: gui.add_list("L", [("a", True), "b"], mark="check"),
        {"mark": None},
        {"value": ("a", "b"), "marked": ()},
    ),
    (
        lambda gui: gui.add_list("L", ["a"], mark="check"),
        {"value": [("a", True), "b"]},
        {"value": (("a", True), ("b", False)), "marked": ("a",)},
    ),
    (
        lambda gui: gui.add_list("L", ["a", "b"]),
        {"mark": "radio"},
        {"value": (("a", False), ("b", False))},
    ),
    (
        lambda gui: gui.add_list("L", ["a", ("b", True)], mark="radio"),
        {"value": [("a", True), "b"]},
        {"marked": ("a",)},
    ),
    (lambda gui: gui.add_progress_bar(10, animated=True), {"value": 40}, {"value": 40}),
]


@pytest.mark.parametrize(("make", "change", "expected"), NORMALIZED)
def test_changes_are_normalized_and_published_in_one_message(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch, make: Any, change: Any, expected: Any
) -> None:
    handle = make(server.gui)
    sent = _record(monkeypatch, server)
    handle.update(**change)
    assert {name: getattr(handle, name) for name in expected} == expected
    # Each published field is the normalized one, and only changes and what
    # they imply are published.
    [message] = sent
    assert isinstance(message, (_messages.GuiUpdateMessage, _messages.CommandUpdateMessage))
    assert set(change) <= set(message.updates) <= set(change) | set(expected)
    assert message.updates == {name: getattr(handle, name) for name in message.updates}


BROWSER_IGNORED = [
    (lambda gui: gui.add_color("C", (1, 2, 3)), [1, 2]),
    (lambda gui: gui.add_color("C", (1, 2, 3, 4)), [1, 2, 3]),
    (lambda gui: gui.add_color("C", (1, 2, 3)), [0.5, 0.5, 0.5]),
    (lambda gui: gui.add_color("C", (1, 2, 3)), [1, 2, 300]),
    (lambda gui: gui.add_number("N", 1.0), True),
    (lambda gui: gui.add_number("N", 1.0), "1"),
    (_slider, True),
    (_slider, "1"),
    (_whole_slider, 2.5),
    (lambda gui: gui.add_number("N", 2**53 - 1), 2.0**53),
    (_plane, [True, True]),
    (_plane, ["1", "1"]),
    (_plane, [2.0, 2.0]),
    (lambda gui: gui.add_vector("Space", (0.0, 0.0, 0.0)), []),
    (lambda gui: gui.add_vector("Space", (0.0, 0.0, 0.0)), [True] * 3),
    (lambda gui: gui.add_vector("Space", (0.0, 0.0, 0.0)), ["1"] * 3),
    # Array-valued controls take only an array, never a mapping's keys.
    (_plane, {"one": True}),
    (lambda gui: gui.add_list("L", ("one",)), {"one": True}),
    (lambda gui: gui.add_list("L", ("one",), mark="check"), {"one": True}),
    (lambda gui: gui.add_list("L", ("one",), mark="radio"), {"one": True}),
    (lambda gui: gui.add_toggle(("one", "two"), multiple=True), {"one": True}),
    (lambda gui: gui.add_multi_slider("M", (0.25, 0.75), min=0.0, max=1.0, step=0.1), {"a": 1}),
    (lambda gui: gui.add_progress_bar(10), 90),
    (lambda gui: gui.add_checkbox("C", False, disabled=True), True),
    (lambda gui: gui.add_checkbox("C", False, visible=False), True),
    (lambda gui: gui.add_text("T", "fixed", editable=False), "forged"),
    # A browser sends only presses.
    (lambda gui: gui.add_button("B"), False),
    (lambda gui: gui.add_button("B"), 1),
    (lambda gui: gui.add_download_button("B", lambda _: b"x", filename="x", disabled=True), True),
    # Frozen, a list keeps its count and order, and with a mark its text.
    (lambda gui: gui.add_list("F", ["one", "two"], frozen=True), ["one", "two", "three"]),
    *((_frozen(mark), [["Renamed", True], ["Second", False]]) for mark in ("check", "radio")),
    *((_frozen(mark), [["First", True]]) for mark in ("check", "radio")),
    *(
        (_frozen(mark), [["First", True], ["Second", False], ["Third", False]])
        for mark in ("check", "radio")
    ),
    *((_frozen(mark), [["Second", False], ["First", True]]) for mark in ("check", "radio")),
    (lambda gui: gui.add_list("R", [("D", True), "C"], mark="radio"), [["D", True], ["C", True]]),
]


@pytest.mark.parametrize(("make", "value"), BROWSER_IGNORED)
def test_browser_values_outside_the_rules_are_ignored(
    server: leika.Server,
    monkeypatch: pytest.MonkeyPatch,
    browser: list[Any],
    make: Any,
    value: Any,
) -> None:
    handle = make(server.gui)
    calls: list[Any] = []
    handle._add_callback(calls.append)
    before = (handle._impl.value, handle._impl.props, handle._impl.update_timestamp)
    sent = _record(monkeypatch, server)
    _edit(server, handle, value, client=7, edit=5)
    assert (handle._impl.value, handle._impl.props, handle._impl.update_timestamp) == before
    assert calls == []
    # The edit is answered with the value Python keeps, which the browser that
    # sent it shows again. Buttons show none.
    answers = isinstance(handle, leika.GuiInputHandle) and not handle._is_button
    assert [(m.uuid, m.updates) for m in sent] == (
        [(handle.id, {"value": handle._impl.value, "_edits": (5,)})] if answers else []
    )


BROWSER_ACCEPTED = [
    (lambda gui: gui.add_list("F", ["one", "two"], frozen=True), ["uno", "two"], ("uno", "two")),
    *(
        (_frozen(mark), [["First", False], ["Second", True]], (("First", False), ("Second", True)))
        for mark in ("check", "radio")
    ),
    (lambda gui: gui.add_button("B"), True, True),
    (lambda gui: gui.add_color("C", (1, 2, 3, 4)), [5, 6, 7, 8], (5, 6, 7, 8)),
]


@pytest.mark.parametrize(("make", "value", "expected"), BROWSER_ACCEPTED)
def test_browser_values_within_the_rules_are_applied_and_answered_to_every_browser(
    server: leika.Server,
    monkeypatch: pytest.MonkeyPatch,
    browser: list[Any],
    make: Any,
    value: Any,
    expected: Any,
) -> None:
    handle = make(server.gui)
    events: list[Any] = []
    handle._add_callback(events.append)
    sent = _record(monkeypatch, server)
    _edit(server, handle, value, client=7, edit=5)
    assert handle.value == expected and [event.value for event in events] == [expected]
    assert [m.updates for m in sent] == (
        [] if handle._is_button else [{"value": expected, "_edits": (5,)}]
    )


def test_answers_list_the_latest_edit_of_each_connected_browser(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    slider = _whole_slider(server.gui)
    connected = {7, 8}
    monkeypatch.setattr(
        server.gui,
        "_resolve_client",
        lambda client_id: object() if client_id in connected else None,
    )

    def retained() -> list[dict[str, Any]]:
        return [
            m.updates
            for m in _queued(server)
            if isinstance(m, _messages.GuiUpdateMessage) and m.uuid == slider.id
        ]

    _edit(server, slider, 3, client=7, edit=70)
    _edit(server, slider, 4, client=8, edit=80)
    # The newer answer replaces the older one queued for the same control, and
    # still answers the edit the older one did.
    assert retained() == [{"value": 4, "_edits": [70, 80]}]
    # Python's own change answers nothing and replaces no answer.
    slider.value = 5
    assert retained() == [{"value": 4, "_edits": [70, 80]}, {"value": 5}]
    # An edit that changes nothing is answered too, and a browser's newer edit
    # replaces its older one in the list.
    _edit(server, slider, 5, client=7, edit=71)
    assert retained() == [{"value": 5}, {"value": 5, "_edits": [71, 80]}]
    assert slider.value == 5
    # A browser that has gone drops out of the list.
    connected.discard(8)
    _edit(server, slider, 6, client=7, edit=72)
    assert retained() == [{"value": 5}, {"value": 6, "_edits": [72]}]
    # An edit without a name is applied and answers nothing.
    _edit(server, slider, 7, client=7)
    assert retained()[-1] == {"value": 7}


def test_props_are_attributes_and_only_public_ones_are_settable(server: leika.Server) -> None:
    text = server.gui.add_text("Text", "value")
    with pytest.raises(AttributeError, match="derived internal state"):
        text._source = "forged"
    with pytest.raises(TypeError, match="no settable property 'lable'"):
        text.lable = "typo"  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        _ = text.lable  # type: ignore[attr-defined]
    folder = server.gui.add_folder("Folder", order=7.0)
    assert (folder.label, folder.order, folder.expand_by_default) == ("Folder", 7.0, True)
    assert not isinstance(server.gui.add_progress_bar(10), leika.GuiInputHandle)


def test_equal_string_subclasses_become_the_declared_option(server: leika.Server) -> None:
    for handle in (
        server.gui.add_dropdown("Choice", ("A", "B")),
        server.gui.add_button(("A", "B")),
    ):
        handle.value = RichStr("B")
        assert handle.value is handle.options[1]


def test_assignments_report_the_value_they_leave(server: leika.Server) -> None:
    entries = server.gui.add_list("Tags", ("alpha", "beta"))
    dropdown = server.gui.add_dropdown("Mode", ("a", "b"))
    seen: list[Any] = []
    entries.on_update(lambda event: seen.append(event.value))
    dropdown.on_update(lambda event: seen.append(event.value))
    entries.value = ("alpha", "beta", "gamma")
    entries.value = ("gamma", "alpha")
    dropdown.options = ("c", "d")  # Without the value, the first option is selected.
    _wait_for(lambda: seen == [("alpha", "beta", "gamma"), ("gamma", "alpha"), "c"])
    dropdown.options = ("d", "c")
    assert dropdown.value == "c"


def test_rows_take_new_options_of_any_count(server: leika.Server) -> None:
    """A row's single color and merge answer for any number of options; per
    option ones must come with the options they describe."""
    buttons = server.gui.add_button(("a", "b"), color="inverse", merge=False)
    toggles = server.gui.add_toggle(("a", "b", "c"), multiple=True, initial_value=("a", "c"))
    picked = server.gui.add_toggle(("a", "b"))
    pressed: list[Any] = []
    buttons.on_click(lambda event: pressed.append(event.value))
    buttons.value = "b"
    _wait_for(lambda: pressed == ["b"])

    buttons.options = ("a", "b", "c")
    assert (buttons.color, buttons.merge, buttons.value) == ("inverse", False, "b")
    # Without the option last pressed, the row starts over on its first, unpressed.
    buttons.options = ("x", "y")
    assert buttons.value == "x"
    toggles.options = ("c", "d", "a", "e")
    assert toggles.value == ("c", "a")
    picked.options = ("x", "y", "z")
    assert picked.value == ("x",)
    picked.update(options=("x", "y"), color=("default", "inverse"), merge=(False,))
    with pytest.raises(ValueError, match="one role per option: 3"):
        picked.options = ("x", "y", "z")
    assert picked.options == ("x", "y")
    buttons.value = "y"
    _wait_for(lambda: pressed == ["b", "y"])


def test_controls_containers_and_programmatic_callbacks(server: leika.Server) -> None:
    seen: list[tuple[str, bool]] = []
    with server.gui.add_folder("Inputs"):
        enabled = server.gui.add_checkbox("Enabled", initial_value=True)
        mode = server.gui.add_dropdown("Mode", options=("fast", "accurate"))
        slider = server.gui.add_slider("Gain", 1.0, min=0.0, max=2.0, step=0.01)
        multi = server.gui.add_multi_slider("Range", (0.2, 0.8), min=0.0, max=1.0, step=0.05)
    enabled.on_update(lambda event: seen.append((event.target.label, event.value)))
    timestamp = enabled.update_timestamp
    enabled.value = False
    _wait_for(lambda: bool(seen))
    assert seen == [("Enabled", False)] and enabled.update_timestamp > timestamp
    assert (mode.value, slider.value, multi.value) == ("fast", 1.0, (0.2, 0.8))
    tabs = server.gui.add_tab_group()
    with tabs.add_tab("First"):
        server.gui.add_text(None, "**Hello**", editable=False, markdown=True)
    tabs.add_tab("Second").remove()


def test_implicit_order_is_shared_with_client_guis_but_isolated_between_servers(
    server: leika.Server,
) -> None:
    client = _client(server, 7)
    other = leika.Server(host="127.0.0.1", port=0, verbose=False)
    try:
        first = server.gui.add_text("First", "")
        client_first = client.gui.add_text("Client first", "")
        second = server.gui.add_text("Second", "")
        other_orders = [other.gui.add_text(name, "").order for name in ("A", "B")]
        assert (first.order, client_first.order, second.order, other_orders) == (1, 2, 3, [1, 2])
    finally:
        other.stop()


def test_client_local_gui_resolves_only_its_live_owner(server: leika.Server) -> None:
    client_id = ClientId(7)
    original, replacement = _client(server, 7), _client(server, 7)
    server._connected_clients[client_id] = original
    assert original.gui._resolve_client(client_id) is original
    assert original.gui._resolve_client(ClientId(8)) is None
    assert server.gui._resolve_client(client_id) is original
    # A stale handler on the previous connection reaches neither the dead
    # object nor a newer client that reused the ID.
    server._connected_clients[client_id] = replacement
    assert original.gui._resolve_client(client_id) is None
    assert replacement.gui._resolve_client(client_id) is replacement
    server._connected_clients.pop(client_id)
    assert replacement.gui._resolve_client(client_id) is None


def test_a_dismissed_modal_closes_for_everyone_unless_it_is_another_clients(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    shared = server.gui.add_modal("Shared")
    _send(server, _messages.GuiCloseModalMessage(shared.id), client=9)  # Gone since.
    assert shared._impl.removed

    owner, other = _client(server, 1), _client(server, 2)
    for client in (owner, other):
        monkeypatch.setitem(server._connected_clients, ClientId(client.client_id), client)
    local = owner.gui.add_modal("Local")
    for sender in (2, 1):
        close = _messages.GuiCloseModalMessage(local.id)
        asyncio.run(owner.gui._handle_message(ClientId(sender), close))
        assert local._impl.removed is (sender == 1)


def test_markdown_source_follows_what_is_rendered(server: leika.Server, tmp_path: Path) -> None:
    read = server.gui.add_text(None, "**Hello**", editable=False, markdown=True)
    read.value = "## Updated"
    assert read._source == "## Updated"
    # A field turned read-only after the viewer typed in it renders what they typed.
    written = server.gui.add_text("Name", "Ada")
    written.value = "# Typed"
    written.update(editable=False, markdown=True)
    assert written._source == "# Typed"

    # A form reset rebuilds the linked source for the current mode.
    Image = pytest.importorskip("PIL.Image")
    Image.new("RGB", (1, 1)).save(tmp_path / "dot.png")
    declared = "![dot](dot.png)"
    with server.gui.add_form(label="Profile") as form:
        field = server.gui.add_text("Body", declared, image_root=tmp_path)
    field.update(editable=False, markdown=True)
    field.value = "changed"
    form.reset_form()
    assert field.value == declared and "/leika-assets/" in field._source


def test_hold_callbacks_register_their_frequency(server: leika.Server) -> None:
    button = server.gui.add_button("Hold")
    for frequency in (0, -1, float("inf"), float("nan"), True, 61):
        with pytest.raises(ValueError, match="callback_hz"):
            button.on_hold(callback_hz=frequency)
    callback = button.on_hold(callback_hz=20)(lambda _: None)
    button.on_hold(lambda _: None)
    assert button._hold_callback_freqs == (20.0, 10.0)
    button.remove_hold_callback(callback, callback_hz=20.0)
    assert button._hold_callback_freqs == (10.0,)
    button.remove_hold_callback()
    assert (button._hold_callbacks, button._hold_callback_freqs) == ({}, ())


def test_gui_event_value_is_stable_across_interleaved_client_updates(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch, browser: list[Any]
) -> None:
    checkbox = server.gui.add_checkbox("Shared", True)
    _record(monkeypatch, server)
    first_entered, release_first = asyncio.Event(), asyncio.Event()
    observed: list[tuple[bool, bool]] = []

    @checkbox.on_update
    async def observe(event: leika.GuiEvent[Any]) -> None:
        if event.value is False:
            first_entered.set()
            await release_first.wait()
            observed.append((event.value, event.target.value))

    async def run() -> None:
        update = server.gui._handle_message
        first = asyncio.create_task(
            update(ClientId(1), _messages.GuiUpdateMessage(checkbox.id, {"value": False}))
        )
        await first_entered.wait()
        await update(ClientId(2), _messages.GuiUpdateMessage(checkbox.id, {"value": True}))
        release_first.set()
        await first

    asyncio.run(run())
    assert observed == [(False, True)]


def test_callbacks_await_whatever_awaitable_they_return(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch, browser: list[Any]
) -> None:
    _record(monkeypatch, server)
    seen: list[str] = []

    async def mark(name: str) -> None:
        await asyncio.sleep(0)
        seen.append(name)

    class AsyncCallable:
        async def __call__(self, _: Any) -> None:
            await mark("input")

    class CustomAwaitable:
        def __await__(self) -> Any:
            return mark("upload").__await__()

    def command_callback(_: Any) -> Future[None]:
        future: Future[None] = Future()
        seen.append("command")
        future.set_result(None)
        return future

    checkbox = server.gui.add_checkbox("Input", True)
    checkbox.on_update(AsyncCallable())
    form = server.gui.add_form(label="Form")
    form.on_submit(lambda _: mark("form"))
    command = server.gui.add_command("Command")
    command.on_trigger(command_callback)
    upload = server.gui.add_upload_button("Upload")
    upload_file = leika.UploadedFile("file.bin", b"contents")

    async def run() -> None:
        await server.gui._handle_message(
            ClientId(1), _messages.GuiUpdateMessage(checkbox.id, {"value": False})
        )
        await server.gui._handle_message(ClientId(1), _messages.GuiFormSubmitMessage(form.id))
        await server.gui._handle_message(ClientId(1), _messages.CommandTriggerMessage(command.id))
        callbacks = (lambda _: CustomAwaitable(),)
        await server.gui._run_upload_callbacks(ClientId(1), upload, upload_file, callbacks)

    asyncio.run(run())
    assert seen == ["input", "form", "command", "upload"]


def test_programmatic_callbacks_run_in_order_and_await_their_results(
    server: leika.Server,
) -> None:
    seen: list[str] = []

    def returning_awaitable(name: str) -> Any:
        async def finish() -> None:
            await asyncio.sleep(0)
            seen.append(name)

        return lambda _: finish()

    async def text_changed(_: Any) -> None:
        seen.append("text")

    checkbox = server.gui.add_checkbox("Checkbox", True)
    checkbox.on_update(returning_awaitable("input"))
    text = server.gui.add_text("Text", "before")
    text.on_update(text_changed)
    dropdown = server.gui.add_dropdown("Dropdown", ("a", "b"))
    dropdown.on_update(returning_awaitable("dropdown"))
    form = server.gui.add_form(label="Form")
    form.on_submit(returning_awaitable("form"))

    checkbox.value = False
    text.value = "after"
    dropdown.options = ("b", "c")
    form.submit_form()
    checkbox.value = True
    _wait_for(lambda: len(seen) == 5)
    assert seen == ["input", "text", "dropdown", "form", "input"]


def test_programmatic_callbacks_rejected_by_a_closed_loop_are_reported(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    closed_loop = asyncio.new_event_loop()
    closed_loop.close()
    monkeypatch.setattr(server.gui, "_event_loop", closed_loop)
    invoked: list[object] = []
    server.gui._schedule_callbacks((invoked.append,), SimpleNamespace(value="retained"))
    assert invoked == [] and not server.gui._callback_queue
    assert server.gui._callback_draining is False
    assert "RuntimeError: Event loop is closed" in capsys.readouterr().err


def test_a_raising_callback_skips_neither_its_peers_nor_publication(
    server: leika.Server,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    browser: list[Any],
) -> None:
    checkbox = server.gui.add_checkbox("Shared", True)
    form = server.gui.add_form(label="Shared form")
    button = server.gui.add_button("Hold")
    command = server.gui.add_command("Run")
    continued: list[str] = []

    async def fail(_: Any) -> None:
        raise RuntimeError("callback failed")

    def fail_in_thread(_: Any) -> None:
        raise RuntimeError("callback failed")

    checkbox.on_update(fail_in_thread)
    for register, name in (
        (checkbox.on_update, "update"),
        (form.on_submit, "submit"),
        (button.on_hold, "hold"),
        (command.on_trigger, "command"),
    ):
        register(fail)
        register(lambda _, name=name: continued.append(name))
    sent = _record(monkeypatch, server)
    for message in (
        _messages.GuiUpdateMessage(checkbox.id, {"value": False}),
        _messages.GuiFormSubmitMessage(form.id),
        _messages.GuiButtonHoldMessage(button.id, 10.0),
        _messages.CommandTriggerMessage(command.id),
    ):
        _send(server, message, client=7)
    assert continued == ["update", "submit", "hold", "command"]
    assert capsys.readouterr().err.count("RuntimeError: callback failed") == 5
    # The change reached the browsers, and the submit closed the popout.
    update, submit = sent
    assert update.updates == {"value": False}
    assert submit == _messages.GuiFormSubmitMessage(form.id)

    # A programmatic change runs the same way, off the caller's thread.
    checkbox.value = True
    _wait_for(lambda: len(continued) == 5 and continued[-1] == "update")
    output = ""
    deadline = time.monotonic() + 2.0
    while output.count("RuntimeError: callback failed") < 2 and time.monotonic() < deadline:
        output += capsys.readouterr().err
        time.sleep(0.01)
    assert output.count("RuntimeError: callback failed") == 2


def test_callbacks_run_from_a_snapshot(server: leika.Server) -> None:
    checkbox = server.gui.add_checkbox("Stable", False)
    calls: list[str] = []

    def first(_: Any) -> None:
        calls.append("first")
        checkbox.remove_update_callback(second)
        checkbox.on_update(lambda _: calls.append("late"))

    def second(_: Any) -> None:
        calls.append("second")

    checkbox.on_update(first)
    checkbox.on_update(second)
    checkbox.value = True
    _wait_for(lambda: calls == ["first", "second"])
    checkbox.value = False
    _wait_for(lambda: calls == ["first", "second", "first", "late"])
    checkbox.remove_update_callback()
    assert checkbox._impl.callbacks == []


def test_a_popup_folder_opens_its_children_from_one_row(server: leika.Server) -> None:
    with server.gui.add_folder("Display details", popup=True, order=7.0) as popup:
        enabled = server.gui.add_checkbox("Enabled", initial_value=True)
        with server.gui.add_folder("Advanced") as folder:
            gain = server.gui.add_number("Gain", initial_value=1.0)
    assert (popup.label, popup.popup, popup.order) == ("Display details", True, 7.0)
    parents = [h._impl.parent_container_id for h in (enabled, folder, gain)]
    assert parents == [popup.id, popup.id, folder.id]
    assert any(
        isinstance(m, _messages.GuiFolderMessage) and m.uuid == popup.id and m.props.popup
        for m in _queued(server)
    )
    popup.remove()
    assert all(handle._impl.removed for handle in (popup, enabled, folder, gain))
    with pytest.raises(RuntimeError, match="removed GuiFolderHandle"):
        with popup:
            pass


def test_form_submission_and_its_browser_reset(server: leika.Server, browser: list[Any]) -> None:
    with server.gui.add_form(label="Profile") as form:
        name = server.gui.add_text("Name", initial_value="Ada")
    # Reset and Submit are the browser's, not children of the form.
    assert list(form._impl.children.values()) == [name]
    submitted: list[str] = []
    form.on_submit(lambda _: submitted.append(name.value))
    form.submit_form()
    _wait_for(lambda: submitted == ["Ada"])
    name.value = "Grace"
    form.submit_form()
    _wait_for(lambda: submitted == ["Ada", "Grace"])

    _send(server, _messages.GuiFormResetMessage(form.id))
    assert name.value == "Ada" and submitted == ["Ada", "Grace"]
    # Only a visible regular form draws a Reset to press.
    name.value = "Grace"
    form.visible = False
    _send(server, _messages.GuiFormResetMessage(form.id))
    assert name.value == "Grace"
    # A submit still reaches a hidden form, as submit_form() does.
    _send(server, _messages.GuiFormSubmitMessage(form.id))
    assert submitted == ["Ada", "Grace", "Grace"]
    with server.gui.add_form(mini=True) as mini:
        query = server.gui.add_text("Query", "")
    query.value = "typed"
    _send(server, _messages.GuiFormResetMessage(mini.id))
    assert query.value == "typed"
    # A mini form's Send takes input only while its form shows and its field
    # takes input, as the browser draws and enables it.
    sent: list[str] = []
    mini.on_submit(lambda _: sent.append(query.value))
    for handle, change in (
        (query, {"visible": False}),
        (query, {"disabled": True}),
        (query, {"editable": False}),
        (mini, {"visible": False}),
    ):
        handle.update(**change)
        _send(server, _messages.GuiFormSubmitMessage(mini.id))
        handle.update(**{name: not value for name, value in change.items()})
    _send(server, _messages.GuiFormSubmitMessage(mini.id))
    assert sent == ["typed"]
    form.remove_submit_callback()
    assert form._impl.callbacks == []

    # Any order is a child's to use.
    with form:
        last = server.gui.add_text("Last", "", order=float.fromhex("0x1.fffffffffffffp+1023"))
    assert last.order > name.order
    with server.gui.add_form(label="Outer"):
        with pytest.raises(ValueError, match="Nested forms"):
            server.gui.add_form(label="Inner")
        with server.gui.add_folder("Inner folder"), pytest.raises(ValueError, match="Nested"):
            server.gui.add_form(label="Inner")


def test_a_mini_form_holds_one_field(server: leika.Server) -> None:
    with server.gui.add_form(mini=True) as mini:
        field = server.gui.add_text("Search", initial_value="")
    submitted: list[str] = []
    mini.on_submit(lambda _: submitted.append(field.value))
    field.value = "leika"
    mini.submit_form()
    _wait_for(lambda: submitted == ["leika"])
    mini.reset_form()
    assert field.value == ""

    with server.gui.add_form(mini=True) as strict:
        for add_incompatible in (
            lambda: server.gui.add_text(None, "Ask away", editable=False, markdown=True),
            lambda: server.gui.add_folder("Nested"),
            server.gui.add_tab_group,
            lambda: server.gui.add_html("<p>Sibling</p>"),
            lambda: server.gui.add_button("Sibling"),
        ):
            with pytest.raises(ValueError, match="direct editable field"):
                add_incompatible()
            assert strict._impl.children == {}
        server.gui.add_text("Query", initial_value="")
        with pytest.raises(ValueError, match="single field"):
            server.gui.add_text("Second", initial_value="")
    assert len(strict._impl.children) == 1


def test_form_reset_restores_what_the_fields_were_declared_with(server: leika.Server) -> None:
    with server.gui.add_form(label="Profile") as form:
        name = server.gui.add_text("Name", initial_value="Ada")
        with server.gui.add_folder("More"):
            age = server.gui.add_number("Age", initial_value=36)
            tags = server.gui.add_toggle(("A", "B"), label="Tags", multiple=True)
            choice = server.gui.add_dropdown("Choice", ("A", "B"), initial_value=RichStr("A"))
        name.value = "Changed before the context exits"
    with form:
        late = server.gui.add_text("Nickname", initial_value="Countess")
    updates: list[Any] = []
    name.on_update(lambda event: updates.append(event.value))
    name.value, age.value, tags.value, late.value, choice.value = "Grace", 45, ("A", "B"), "X", "B"

    form.reset_form()
    assert (name.value, age.value, tags.value, late.value) == ("Ada", 36, (), "Countess")
    # Equal str subclasses become the declared option itself.
    assert choice.value is choice.options[0] and type(choice.value) is str
    _wait_for(lambda: updates == ["Grace", "Ada"])
    late.remove()  # A removed field is skipped rather than resurrected.
    form.reset_form()


def test_a_rejected_form_reset_changes_no_field(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    with server.gui.add_form(label="Profile") as form:
        name = server.gui.add_text("Name", "Ada")
        age = server.gui.add_number("Age", 36)
    name.value, age.value = "Grace", 45
    updates: list[object] = []
    for field in (name, age):
        field.on_update(lambda event: updates.append(event.value))

    def reject(_: Any) -> None:
        raise RuntimeError("batch rejected")

    # Only the batch is refused, which queueing field by field would slip past.
    monkeypatch.setattr(server.gui._websock_interface, "queue_messages_or_raise", reject)
    with pytest.raises(RuntimeError, match="batch rejected"):
        form.reset_form()
    assert (name.value, age.value) == ("Grace", 45)
    time.sleep(0.05)
    assert updates == []


def test_failed_and_invalid_form_contexts_retire_the_whole_subtree(server: leika.Server) -> None:
    form = child = None
    with pytest.raises(RuntimeError, match="construction failed"):
        with server.gui.add_form(label="Broken") as form:
            child = server.gui.add_text("Partial", "")
            raise RuntimeError("construction failed")
    with pytest.raises(ValueError, match="single field"):
        with server.gui.add_form(mini=True) as empty:
            pass
    second = None
    with pytest.raises(ValueError, match="single field"):
        with server.gui.add_form(mini=True) as invalid:
            first = server.gui.add_text("One", "")
            second = server.gui.add_text("Two", "")
    assert all(handle._impl.removed for handle in (form, child, empty, invalid, first))
    assert second is None and server.gui._handles == {}


def test_removed_handles_keep_their_last_state_and_refuse_changes(server: leika.Server) -> None:
    frame = np.full((24, 32, 3), 127, dtype=np.uint8)
    image = server.gui.add_image(frame, label="Frame", format="png")
    download = server.gui.add_download_button("Save", b"payload", filename="capture.bin")
    command = server.gui.add_command("Run", lambda: None, icon=leika.Icon.PLAY)
    notification = server.gui.add_notification("Working", "body", auto_close_seconds=None)
    checkbox = server.gui.add_checkbox("Check", True)
    tabs = server.gui.add_tab_group()
    tab = tabs.add_tab("One")
    form = server.gui.add_form()
    modal = server.gui.add_modal("Modal")
    for handle in (image, download, command, notification, checkbox, tab, form):
        handle.remove()
    modal.close()

    np.testing.assert_array_equal(image.image, frame)
    assert (image.label, download.content) == ("Frame", b"payload")
    assert (command.label, command.icon) == ("Run", leika.Icon.PLAY)
    assert (notification.title, checkbox.value, modal._impl.removed) == ("Working", True, True)
    for change in (
        lambda: setattr(image, "image", frame),
        lambda: setattr(download, "content", b"other"),
        lambda: setattr(download, "filename", "other.bin"),
        lambda: setattr(command, "label", "Other"),
        lambda: setattr(notification, "title", "Other"),
        lambda: setattr(checkbox, "value", False),
        lambda: checkbox.on_update(lambda _: None),
        lambda: setattr(tab, "icon", leika.Icon.PLAY),
        form.submit_form,
        form.reset_form,
    ):
        with pytest.raises(RuntimeError, match="removed"):
            change()
    tabs.remove()
    with pytest.raises(RuntimeError, match="has been removed"):
        tabs.add_tab("Too late")
    with pytest.warns(UserWarning, match="already removed"):
        checkbox.remove()
    # Nothing in the server keeps a removed control alive.
    reference = weakref.ref(checkbox)
    del checkbox
    gc.collect()
    assert reference() is None


def test_a_rejected_queue_changes_nothing(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch, browser: list[Any]
) -> None:
    with server.gui.add_folder("Folder") as folder:
        child = server.gui.add_text("Child", "")
    with server.gui.add_form(label="Profile") as form:
        name = server.gui.add_text("Name", "Ada")
    name.value = "Grace"
    tabs = server.gui.add_tab_group()
    tab = tabs.add_tab("Tab")
    modal = server.gui.add_modal("Modal")
    button = server.gui.add_button("Button")
    upload = server.gui.add_upload_button("Upload")
    command = server.gui.add_command("Run", icon=leika.Icon.PLAY)
    notification = server.gui.add_notification("Working", auto_close_seconds=None)
    image = server.gui.add_image(np.full((8, 12, 3), 63, dtype=np.uint8), format="png")
    download = server.gui.add_download_button("Save", b"payload", filename="capture.bin")
    playback = server.gui.add_playback(duration=1)
    kept = button.on_hold(lambda _: None, callback_hz=20.0)
    changed: list[object] = []
    name.on_update(lambda event: changed.append(event.value))
    handles = (folder, child, form, name, tabs, tab, modal, button, upload, command)
    handles += (notification, image, download, playback)
    props = {handle: handle._impl.props for handle in handles}
    registered = (dict(server.gui._handles), dict(server.gui._root_children))
    timestamp = name.update_timestamp

    _reject(monkeypatch, server)
    for change in (
        lambda: server.gui.add_text("Rejected", ""),
        lambda: server.gui.add_folder("Rejected"),
        lambda: server.gui.add_modal("Rejected"),
        lambda: server.gui.add_playback(duration=1),
        lambda: setattr(playback, "time", 0.5),
        server.gui.configure_theme,
        lambda: tabs.add_tab("Rejected"),
        lambda: setattr(button, "icon", leika.Icon.PLAY),
        lambda: setattr(upload, "icon", leika.Icon.PLAY),
        lambda: setattr(tab, "icon", leika.Icon.PLAY),
        lambda: setattr(command, "icon", None),
        lambda: setattr(image, "format", "jpeg"),
        lambda: setattr(image, "image", np.zeros((8, 12, 3), dtype=np.uint8)),
        lambda: button.on_hold(lambda _: None, callback_hz=30.0),
        lambda: button.remove_hold_callback(kept, callback_hz=20.0),
        lambda: _edit(server, name, "Typed"),
        form.reset_form,
        form.submit_form,
        modal.close,
        server.gui.reset,
        *(handle.remove for handle in (folder, tabs, image, download, command, notification)),
    ):
        with pytest.raises(RuntimeError, match="queue rejected"):
            change()

    assert (dict(server.gui._handles), dict(server.gui._root_children)) == registered
    assert all(handle._impl.props is props[handle] for handle in handles)
    assert not any(handle._impl.removed for handle in handles)
    assert list(folder._impl.children) == [child.id] and list(tabs._impl.children) == [tab.id]
    assert (button.icon, upload.icon, tab.icon, command.icon) == (None, None, None, leika.Icon.PLAY)
    assert (image.format, button._hold_callbacks, playback.time) == ("png", {20.0: [kept]}, 0)
    assert np.all(image.image == 63)
    assert (name.value, name.update_timestamp) == ("Grace", timestamp)
    time.sleep(0.05)
    assert changed == []


def test_file_contents_resolve_at_press_time(server: leika.Server, tmp_path: Path) -> None:
    source = tmp_path / "payload.bin"
    source.write_bytes(b"payload")
    provider = server.gui.add_download_button("Provider", lambda _: source)
    assert provider._resolve(leika.GuiEvent(None, None, provider)) == (source.name, source)


def test_server_stop_retires_every_handle(server: leika.Server) -> None:
    with server.gui.add_form(label="Form") as form:
        field = server.gui.add_text("Field", "value")
    tabs = server.gui.add_tab_group()
    tab = tabs.add_tab("Tab", icon=leika.Icon.PLAY)
    with server.gui.add_modal("Modal") as modal:
        modal_text = server.gui.add_html("<strong>modal</strong>")
    command = server.gui.add_command("Command")
    notification = server.gui.add_notification("Notification", auto_close_seconds=None)
    preview = server.gui.add_preview_button("Preview", b"x", filename="x.txt")
    handles = (form, field, tabs, tab, modal, modal_text, command, notification, preview)

    server.stop()

    assert all(handle._impl.removed for handle in handles)
    assert server.gui._handles == {} and server.gui._root_children == {}
    assert field.value == "value" and tab.icon == leika.Icon.PLAY
    for late in (lambda: server.gui.add_text("Late", ""), server.gui.reset):
        with pytest.raises(RuntimeError, match="no longer active"):
            late()


def test_theme_is_the_viewers_and_docks_left_unless_configured(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = _record(monkeypatch, server)
    server.gui.configure_theme()
    server.gui.configure_theme(theme="auto")
    server.gui.configure_theme(theme="light")
    server.gui.configure_theme(theme="dark", control_layout="floating")
    server.gui.configure_theme(control_layout="right")
    assert [(message.theme, message.control_layout) for message in sent] == [
        (None, "left"),
        ("auto", "left"),
        ("light", "left"),
        ("dark", "floating"),
        (None, "right"),
    ]


def test_gui_image_state_is_private(server: leika.Server) -> None:
    frame = np.zeros((2, 3, 3), dtype=np.uint8)
    image = server.gui.add_image(frame, format="png")
    frame[:] = 255
    returned = image.image
    returned[:] = 255
    assert np.all(image.image == 0)
    data = image._data
    with pytest.raises(ValueError, match="format must be"):
        image.format = "gif"  # type: ignore[assignment]
    assert (image.format, image._data) == ("png", data)
    image.format = "jpeg"
    assert (image.format, image._format) == ("jpeg", "jpeg")
    with pytest.warns(UserWarning, match="alpha"):
        image.image = np.full((2, 3, 4), 9, dtype=np.uint8)
    image.format = "auto"
    assert image._format == "png"  # RGBA


def test_an_image_announces_its_pixel_size(server: leika.Server) -> None:
    image = server.gui.add_image(np.zeros((2, 3, 3), dtype=np.uint8))
    assert (image._width, image._height) == (3, 2)
    image.image = np.zeros((5, 7, 3), dtype=np.uint8)
    assert (image._width, image._height) == (7, 5)


def test_tabs_publish_before_their_children_and_remove_with_them(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    tabs = server.gui.add_tab_group()
    alpha = tabs.add_tab("Alpha")
    with alpha:
        alpha_child = server.gui.add_text("Alpha child", "a")
    alpha.icon = leika.Icon.PLAY
    beta = tabs.add_tab("Beta")
    with beta:
        beta_child = server.gui.add_text("Beta child", "b")

    messages = _queued(server)
    creations = (_messages.GuiTabMessage, _messages.GuiTextMessage)
    created = [m.uuid for m in messages if isinstance(m, creations)]
    assert created == [alpha.id, alpha_child.id, beta.id, beta_child.id]
    [alpha_update] = [m for m in messages if isinstance(m, _messages.GuiTabUpdateMessage)]
    assert alpha_update.uuid == alpha.id and alpha_update.props._icon_html is not None
    beta.label = "Renamed"
    assert beta.label == "Renamed" and list(tabs._impl.children) == [alpha.id, beta.id]

    alpha.remove()
    assert list(tabs._impl.children) == [beta.id] and alpha_child._impl.removed
    sent = _record(monkeypatch, server)
    tabs.remove()
    assert sent == [_messages.GuiRemoveMessage(tabs.id, (beta.id, beta_child.id))]


def test_container_removal_queues_once_and_retires_the_local_subtree(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    with server.gui.add_folder("Folder") as folder:
        child = server.gui.add_text("Child", "")
        with server.gui.add_folder("Inner") as inner:
            leaf = server.gui.add_checkbox("Leaf", True)
    sent = _record(monkeypatch, server)
    folder.remove()
    assert sent == [_messages.GuiRemoveMessage(folder.id, (child.id, inner.id, leaf.id))]
    assert all(handle._impl.removed for handle in (folder, child, inner, leaf))
    assert server.gui._handles == {} and server.gui._root_children == {}


def test_containers_nest_and_unwind_to_where_they_started(server: leika.Server) -> None:
    outer = server.gui.add_folder("Outer")
    with outer:
        inner = server.gui.add_folder("Inner")
        with outer:
            with inner:
                deep = server.gui.add_text("Deep", initial_value="")
            shallow = server.gui.add_text("Shallow", initial_value="")
        # Back inside `outer`, not stranded in `inner`.
        sibling = server.gui.add_text("Sibling", initial_value="")
    root = server.gui.add_text("Root", initial_value="")
    parents = [handle._impl.parent_container_id for handle in (deep, shallow, sibling, root)]
    assert parents == [inner.id, outer.id, outer.id, "page:default"]
    assert server.gui._container_stack.get() == ()


def test_container_targets_are_isolated_between_async_tasks(server: leika.Server) -> None:
    first, second = server.gui.add_folder("First"), server.gui.add_folder("Second")

    async def build() -> list[Any]:
        first_entered, second_entered = asyncio.Event(), asyncio.Event()

        async def build_first() -> Any:
            with first:
                first_entered.set()
                await second_entered.wait()
                return server.gui.add_checkbox("First child", True)

        async def build_second() -> Any:
            await first_entered.wait()
            with second:
                second_entered.set()
                await asyncio.sleep(0)
                return server.gui.add_checkbox("Second child", True)

        return await asyncio.gather(build_first(), build_second())

    children = asyncio.run(build())
    assert [child._impl.parent_container_id for child in children] == [first.id, second.id]
    assert server.gui._container_stack.get() == ()


def _start_upload(server: leika.Server, client: int, upload: Any, transfer: str, size: int) -> Any:
    message = _messages.FileTransferStartUpload(upload.id, transfer, f"client-{client}.bin", size)
    return server.gui._handle_file_transfer_start(ClientId(client), message)


def _upload_part(server: leika.Server, client: int, transfer: str, data: bytes) -> Any:
    part = _messages.FileTransferPart(transfer, 0, data)
    return server.gui._handle_file_transfer_part(ClientId(client), part)


def test_uploads_are_isolated_and_acknowledged_per_client(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = server.gui.add_upload_button("Upload", mime_type="image/*", icon=leika.Icon.PLAY)
    acknowledgements: dict[int, list[Any]] = {1: [], 2: []}
    clients = {
        client_id: SimpleNamespace(
            _websock_connection=SimpleNamespace(queue_message=lambda m, out=out: out.append(m))
        )
        for client_id, out in acknowledgements.items()
    }
    broadcast = _record(monkeypatch, server)
    monkeypatch.setattr(server.gui, "_resolve_client", clients.get)
    uploaded: list[tuple[str, bytes]] = []
    upload.on_upload(lambda event: uploaded.append((event.value.name, event.value.content)))

    _start_upload(server, 1, upload, "same", 1)
    _start_upload(server, 2, upload, "same", 1)
    assert len(server.gui._uploads) == 2
    # The value is committed before the callbacks run.
    completion = _upload_part(server, 1, "same", b"a")
    assert upload.value == leika.UploadedFile("client-1.bin", b"a")
    assert len(server.gui._uploads) == 1
    asyncio.run(completion)
    # The same transfer UUID from another client remains independent.
    asyncio.run(_upload_part(server, 2, "same", b"c"))
    assert uploaded == [("client-1.bin", b"a"), ("client-2.bin", b"c")]
    assert server.gui._uploads == {}
    assert broadcast == []  # Flow control goes to the uploader alone.
    assert [[m.transferred_bytes for m in acks] for acks in acknowledgements.values()] == [
        [0, 1],
        [0, 1],
    ]
    # Assignments from Python are validated like any other value.
    upload.value = leika.UploadedFile("python.bin", b"x")
    assert upload.value == leika.UploadedFile("python.bin", b"x")

    # Removing the button or disconnecting releases incomplete transfers.
    _start_upload(server, 1, upload, "pending", 1)
    server.gui._discard_client_work(ClientId(1))
    assert server.gui._uploads == {}
    _start_upload(server, 2, upload, "pending", 1)
    server.gui._handle_file_transfer_abort(ClientId(2), _messages.FileTransferAbort("pending", ""))
    _start_upload(server, 1, upload, "pending", 1)
    assert len(server.gui._uploads) == 1
    upload.remove()
    assert server.gui._uploads == {}


def test_malformed_or_unavailable_uploads_are_aborted(
    server: leika.Server, browser: list[Any]
) -> None:
    upload = server.gui.add_upload_button("Upload")
    assert _start_upload(server, 1, upload, "\x00bad", 1) is None and browser == []
    _start_upload(server, 1, upload, "negative", -1)
    _start_upload(server, 1, upload, "oversize", 64 * 1024 * 1024 + 1)
    _start_upload(server, 1, upload, "wrong-size", 1)
    _upload_part(server, 1, "wrong-size", b"too long")
    upload.disabled = True
    _start_upload(server, 1, upload, "disabled", 1)
    # A repeated start does not cancel the transfer already under way.
    upload.disabled = False
    for transfer in ("active", "active", "other"):
        _start_upload(server, 1, upload, transfer, 1)
    assert (ClientId(1), "active") in server.gui._uploads
    # Disabling the button aborts the transfer in flight.
    upload.disabled = True
    _upload_part(server, 1, "active", b"x")
    assert [message.reason for message in browser if hasattr(message, "reason")] == [
        "Invalid upload metadata.",
        "Upload exceeds the 64 MiB limit.",
        "Invalid upload part.",
        "The upload stopped because the button was disabled.",
        "An upload is already active for this control.",
        "An upload is already active for this control.",
        "The upload stopped because the button was disabled.",
    ]
    assert server.gui._uploads == {} and upload.value.content == b""


def test_upload_part_and_button_removal_are_serialized(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = server.gui.add_upload_button("Upload")
    ack_started, release_ack, removed = threading.Event(), threading.Event(), threading.Event()

    def queue_message(message: Any) -> None:
        if isinstance(message, _messages.FileTransferPartAck) and message.transferred_bytes > 0:
            ack_started.set()
            assert release_ack.wait(2.0)

    client = SimpleNamespace(_websock_connection=SimpleNamespace(queue_message=queue_message))
    monkeypatch.setattr(server.gui, "_resolve_client", lambda _: client)
    _start_upload(server, 1, upload, "race", 1)
    part_thread = threading.Thread(
        target=lambda: asyncio.run(_upload_part(server, 1, "race", b"a"))
    )
    part_thread.start()
    assert ack_started.wait(2.0)
    remove_thread = threading.Thread(target=lambda: (upload.remove(), removed.set()))
    remove_thread.start()
    assert not removed.wait(0.1)
    release_ack.set()
    part_thread.join(timeout=2.0)
    remove_thread.join(timeout=2.0)
    assert removed.is_set() and server.gui._uploads == {}


def test_elements_are_registered_as_they_are_published_complete(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    plotly = pytest.importorskip("plotly.graph_objects")
    sent = _record(monkeypatch, server)
    server.gui.add_text("Text", "")
    server.gui.add_folder("Folder")
    server.gui.add_tab_group()
    server.gui.add_modal("Modal")
    server.gui.add_image(np.zeros((4, 6, 3), dtype=np.uint8), label="Frame")
    server.gui.add_plotly(plotly.Figure(), aspect=2.0)
    created = [m for m in sent if not isinstance(m, _messages.PlotlyRuntimeMessage)]
    assert [m.uuid for m in created] == list(server.gui._handles)
    image, plot = created[-2:]
    assert (bool(image.props._data), image.props._format) == (True, "jpeg")
    assert (plot.props.aspect, plot.props._plotly_json_str[0]) == (2.0, "{")


def test_plotly_runtime_is_served_and_named_once_for_every_scope(server: leika.Server) -> None:
    plotly = pytest.importorskip("plotly.graph_objects")
    queued: list[Any] = []
    client = _client(server, 101, queued)

    def runtimes() -> list[Any]:
        return [m for m in _queued(server) if isinstance(m, _messages.PlotlyRuntimeMessage)]

    assert runtimes() == []
    client.gui.add_plotly(plotly.Figure())
    server.gui.add_plotly(plotly.Figure())
    server.panes.add_plotly(plotly.Figure(), pane_id="plotly-runtime-test")
    assert len(runtimes()) == 1
    assert not any(isinstance(m, _messages.PlotlyRuntimeMessage) for m in queued)
    # The URL names Plotly's script, pinned beyond the asset cache's evictions.
    registry = server._websock_server._http_asset_registry
    snapshot = registry.get(runtimes()[0].url.removeprefix("/leika-assets/"))
    assert snapshot is not None and b"plotly" in snapshot.content[:2000].lower()
    assert snapshot.gzipped is not None


@pytest.mark.parametrize(
    ("add", "change"),
    [
        (lambda gui: gui.add_checkbox("Concurrent", True), {"value": False}),
        (_notification, {"title": "X"}),
    ],
)
def test_remove_and_update_are_linearized(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch, add: Any, change: dict[str, Any]
) -> None:
    handle = add(server.gui)
    removal = type(handle._removal_message())
    before = handle._impl.props
    remove_queued, release_remove = threading.Event(), threading.Event()
    sent: list[Any] = []
    errors: list[BaseException] = []

    def queue(message: Any) -> bool:
        sent.append(message)
        if isinstance(message, removal):
            remove_queued.set()
            assert release_remove.wait(2.0)
        return True

    def update() -> None:
        try:
            handle.update(**change)
        except BaseException as error:
            errors.append(error)

    monkeypatch.setattr(server.gui._websock_interface, "queue_message", queue)
    remove_thread = threading.Thread(target=handle.remove)
    update_thread = threading.Thread(target=update)
    remove_thread.start()
    assert remove_queued.wait(2.0)
    update_thread.start()
    time.sleep(0.05)
    assert update_thread.is_alive()
    release_remove.set()
    remove_thread.join(2.0)
    update_thread.join(2.0)
    assert [type(error) for error in errors] == [RuntimeError]
    assert [type(message) for message in sent] == [removal]
    assert handle._impl.removed and handle._impl.props is before


def test_concurrent_double_remove_queues_one_lifecycle_message(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    handle = server.gui.add_checkbox("Concurrent", True)
    barrier = threading.Barrier(3)
    sent = _record(monkeypatch, server)

    def remove() -> None:
        barrier.wait()
        handle.remove()  # The later of the two warns and does nothing else.

    threads = [threading.Thread(target=remove) for _ in range(2)]
    for thread in threads:
        thread.start()
    barrier.wait()
    for thread in threads:
        thread.join(2.0)
    assert (
        sum(isinstance(m, _messages.GuiRemoveMessage) for m in sent) == 1 and handle._impl.removed
    )


class _FakeLoop:
    """Runs scheduled work on demand, so expiry can be stepped through."""

    def __init__(self) -> None:
        self.pending: list[Any] = []
        self.timers: list[tuple[float, Any, Any]] = []

    def call_soon_threadsafe(self, callback: Any) -> None:
        self.pending.append(callback)

    def call_later(self, delay: float, callback: Any) -> Any:
        timer = SimpleNamespace(cancelled=False)
        timer.cancel = lambda: setattr(timer, "cancelled", True)
        self.timers.append((delay, callback, timer))
        return timer

    def live(self) -> int:
        return sum(not timer.cancelled for _, _, timer in self.timers)

    def drain(self) -> None:
        while self.pending:
            self.pending.pop(0)()


def test_notification_expiry_mirrors_browser_updates(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    loop = _FakeLoop()
    monkeypatch.setattr(server.gui, "_event_loop", loop)
    sent = _record(monkeypatch, server)

    def removals() -> int:
        return sum(isinstance(m, _messages.RemoveNotificationMessage) for m in sent)

    handle = server.gui.add_notification("Working", auto_close_seconds=5.0)
    loop.drain()
    delay, initial, _ = loop.timers[-1]
    assert delay == 5.0
    # Every update restarts the deadline, even one that changes nothing, and
    # the replaced deadline is cancelled.
    handle.title = "Still working"
    initial()
    assert removals() == 0
    loop.drain()
    published = len(sent)
    handle.title = "Still working"
    loop.drain()
    assert len(sent) == published + 1 and loop.live() == 1
    restarted = loop.timers[-1][1]
    # Loading suppresses expiry; None and zero are persistent.
    for persistent in (
        {"loading": True},
        {"loading": False, "auto_close_seconds": None},
        {"auto_close_seconds": 0},
    ):
        timers = len(loop.timers)
        handle.update(**persistent)
        loop.drain()
        assert len(loop.timers) == timers and loop.live() == 0
    restarted()
    assert removals() == 0
    handle.auto_close_seconds = MAX_TIMER  # The longest browser timer is accepted.

    # The deadline removes the notification, once, and unregisters it.
    handle.auto_close_seconds = 1
    loop.drain()
    expire = loop.timers[-1][1]
    expire()
    assert handle._impl.removed and handle.id not in server.gui._handles
    expire()
    assert removals() == 1
    # A timer racing an explicit removal publishes nothing more.
    racing = server.gui.add_notification("Racing", auto_close_seconds=1)
    loop.drain()
    racing.remove()
    loop.drain()
    assert loop.live() == 0
    loop.timers[-1][1]()
    assert removals() == 2


def test_disabled_hidden_or_disconnected_controls_reject_stale_client_actions(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch, browser: list[Any]
) -> None:
    button = server.gui.add_button("Hold", disabled=True)
    holds: list[bool] = []
    button.on_hold(lambda event: holds.append(True))
    _send(server, _messages.GuiButtonHoldMessage(button.id, 10.0))
    assert holds == []

    calls: list[str] = []
    for preview in (
        server.gui.add_preview_button("Preview", b"x", filename="x.txt", disabled=True),
        server.gui.add_preview_button("Hidden preview", b"x", filename="x.txt", visible=False),
    ):
        for name in ("_send", "_send_path", "_watch"):
            monkeypatch.setattr(preview, name, lambda *_, name=name: calls.append(name))
        for message in (
            _messages.GuiPreviewWarmMessage(preview.id),
            _messages.GuiPreviewReloadMessage(preview.id),
            _messages.GuiPreviewWatchMessage(preview.id, "version"),
            _messages.GuiPreviewOpenMessage(preview.id, "request", None),
        ):
            _send(server, message)
        assert preview._queues == {}
    assert calls == []

    # An edit of a disabled control is answered with the value Python keeps.
    off = server.gui.add_checkbox("Off", True, disabled=True)
    sent = _record(monkeypatch, server)
    _edit(server, off, False, edit=4)
    assert (off.value, [m.updates for m in sent]) == (True, [{"value": True, "_edits": (4,)}])

    # A client gone between queueing and dispatch changes nothing and hears
    # no answer.
    live = server.gui.add_checkbox("Live", True)
    timestamp = live.update_timestamp
    monkeypatch.setattr(server.gui, "_resolve_client", lambda _: None)
    sent.clear()
    _edit(server, live, False, edit=5)
    _edit(server, off, False, edit=6)
    assert (live.value, live.update_timestamp, sent) == (True, timestamp, [])


def test_file_button_press_is_single_flight_and_preserves_manual_disable(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, release = threading.Event(), threading.Event()
    calls: list[int] = []

    def content(_: Any) -> bytes:
        calls.append(1)
        started.set()
        assert release.wait(2.0)
        return b"payload"

    client = SimpleNamespace(send_file_download=lambda *args, **kwargs: None)
    monkeypatch.setattr(server.gui, "_resolve_client", lambda _: client)
    handle = server.gui.add_download_button("Export", content, filename="payload.bin")
    errors: list[BaseException] = []

    def press() -> None:
        try:
            _edit(server, handle, True)
        except BaseException as error:
            errors.append(error)

    first = threading.Thread(target=press)
    first.start()
    assert started.wait(2.0) and handle._busy is True
    # A second browser cannot enter the producer while the first owns it.
    _edit(server, handle, True, client=2)
    assert calls == [1]
    # Busy is not `disabled`, so the caller's own setting survives the press.
    handle.disabled = True
    release.set()
    first.join(2.0)
    assert (errors, handle._busy, handle.disabled) == ([], False, True)


def test_gui_reset_is_one_admission_before_local_retirement(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    with server.gui.add_folder("Folder") as folder:
        child = server.gui.add_checkbox("Child", True)
    with server.gui.add_modal("Modal") as modal:
        modal_child = server.gui.add_text("Text", "value")
    command = server.gui.add_command("Command")
    notification = server.gui.add_notification("Notice", auto_close_seconds=None)
    batches: list[list[Any]] = []
    monkeypatch.setattr(
        server.gui._websock_interface, "queue_messages_or_raise", lambda m: batches.append(list(m))
    )
    server.gui.reset()
    assert batches == [
        [
            _messages.GuiRemoveMessage(folder.id, (child.id,)),
            _messages.GuiRemoveMessage(modal.id, (modal_child.id,)),
            _messages.RemoveCommandMessage(command.id),
            _messages.RemoveNotificationMessage(notification.id),
        ]
    ]
    assert all(h._impl.removed for h in (folder, child, modal, modal_child, command, notification))
    assert server.gui._handles == {} and server.gui._root_children == {}


def test_commands_trigger_unless_disabled_and_take_icons(
    server: leika.Server, browser: list[Any]
) -> None:
    ran = threading.Event()
    events: list[Any] = []
    command = server.gui.add_command("Run", ran.set, hotkey="R", icon=leika.Icon.PLAY)
    command.on_trigger(events.append)
    assert str(command) == command.id and command._icon_html is not None
    _send(server, _messages.CommandTriggerMessage(command.id))
    assert ran.wait(2.0) and [(e.client_id, e.target) for e in events] == [(1, command)]
    command.disabled = True
    ran.clear()
    _send(server, _messages.CommandTriggerMessage(command.id))
    assert not ran.is_set()
    command.icon = None
    assert command._icon_html is None
    with pytest.raises(TypeError, match="callable"):
        server.gui.add_command("Bad", callback="not callable")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Unknown icon"):
        command.icon = "no-such-icon"  # type: ignore[assignment]


@pytest.mark.plotly
def test_plotly_handles_retain_only_independent_json_snapshots(server: leika.Server) -> None:
    go = pytest.importorskip("plotly.graph_objects")
    pio = pytest.importorskip("plotly.io")
    gui_source = go.Figure(go.Scatter(y=[1, 2]))
    pane_source = go.Figure(go.Bar(y=[3, 4]))
    gui_source.layout.template = None
    pane_source.layout.template = None
    references = (weakref.ref(gui_source), weakref.ref(pane_source))
    config: dict[str, Any] = {"displayModeBar": False, "modeBarButtonsToRemove": ["zoom"]}
    gui = server.gui.add_plotly(gui_source, config=config)
    pane = server.panes.add_plotly(pane_source, config=config, pane_id="owned")
    handles = ((gui, lambda: gui._impl.props), (pane, lambda: pane._props))

    # Neither the caller's figure and config nor a getter's result reaches the
    # handle until it is assigned back.
    config["displayModeBar"] = True
    config["modeBarButtonsToRemove"].append("pan")
    gui_source.add_trace(go.Bar(y=[9]))
    pane_source.add_trace(go.Scatter(y=[8]))
    reads = [handle.figure for handle, _ in handles]
    assert reads[0] is not gui_source and reads[1] is not pane_source
    for read in reads:
        assert len(read.data) == 1
        read.add_trace(go.Bar(y=[7]))
    assert [len(handle.figure.data) for handle, _ in handles] == [1, 1]
    del reads, gui_source, pane_source
    gc.collect()
    assert [reference() for reference in references] == [None, None]

    def stored(props: Any) -> dict[str, Any]:
        return json.loads(props()._plotly_json_str)

    for _, props in handles:
        assert stored(props)["config"] == {
            "displayModeBar": False,
            "modeBarButtonsToRemove": ["zoom"],
        }
        assert "template" not in stored(props)["layout"]
    # A mutable global default template reaches neither a read nor a write.
    template_name = "leika_oversized_getter_default"
    old_default = pio.templates.default
    pio.templates[template_name] = go.layout.Template(layout={"title": {"text": "global" * 2_000}})
    pio.templates.default = template_name
    try:
        for handle, props in handles:
            read = handle.figure
            assert "template" not in read.to_dict()["layout"]
            read.data[0].y = [5, 6]
            handle.figure = read
            assert "template" not in stored(props)["layout"]
    finally:
        pio.templates.default = old_default
        del pio.templates[template_name]
    with pytest.raises(ValueError, match="aspect"):
        gui.aspect = 0


def test_refresh_bindings_acknowledge_same_value_and_bound_client_history(
    server: leika.Server,
) -> None:
    control = server.gui.add_slider("Frame", initial_value=0, min=0, max=10, step=1)
    pane = server.panes.add_image(np.full((8, 8, 3), 80, np.uint8))
    pane.invalidate_on(control)
    server._connected_clients[12] = _client(server, 12)
    seen = []

    @control.on_update
    def changed(event: Any) -> None:
        seen.append(event.value)
        pane.update(np.zeros((8, 8, 3), np.uint8), loading=True)

    def pane_updates() -> list[Any]:
        return [
            m
            for m in _queued(server)
            if isinstance(m, _messages.ViewportPaneUpdateMessage) and m.pane_id == pane.pane_id
        ]

    def request(value: Any, request_id: str) -> Any:
        message = _messages.GuiRefreshMessage(control.id, {"value": value}, request_id)
        asyncio.run(server.gui._handle_gui_refresh(ClientId(12), message))
        return pane_updates()[-1].updates

    first = request(1, "first")
    assert first["_refresh_controls"] == [control.id] and first["_refresh_requests"] == ["first"]
    assert first["loading"] is True and first["_data"] == pane._props._data
    second = request(1, "same-value")
    assert second["_refresh_revision"] > first["_refresh_revision"]
    assert second["_refresh_requests"] == ["same-value"] and seen == [1]
    for i in range(100):
        request(1, f"repeat-{i}")
    assert len(pane._refresh_requests) == 1 and len(pane_updates()) <= 3
    # An out-of-range request ID is ignored, unacknowledged.
    asyncio.run(
        server.gui._handle_gui_refresh(
            ClientId(12), _messages.GuiRefreshMessage(control.id, {"value": 2}, "x" * 129)
        )
    )
    assert control.value == 1
    server._connected_clients.clear()
    server._connected_clients[13] = _client(server, 13)
    pane._ack_refresh(control.id, "reconnected", 13)
    assert pane._refresh_requests == {13: "reconnected"}


def test_refresh_binding_rejects_removed_or_private_control_and_prunes_old(
    server: leika.Server,
) -> None:
    pane = server.panes.add_image(np.zeros((8, 8, 3), np.uint8))
    first = server.gui.add_button("First")
    pane.invalidate_on(first)
    first.remove()
    second = server.gui.add_button("Second")
    pane.invalidate_on(second)
    assert tuple(pane._refresh_controls) == (second.id,)
    private = _client(server, 1).gui.add_button("Private")
    for control, error in ((first, ValueError), (private, ValueError), (object(), TypeError)):
        with pytest.raises(error):
            pane.invalidate_on(control)


def test_per_frame_jpeg_quality_changes_only_display_encoding(server: leika.Server) -> None:
    image = np.random.default_rng(2).integers(0, 255, (240, 320, 3), dtype=np.uint8)
    pane = server.panes.add_image(image, format="jpeg", jpeg_quality=90)
    original_bytes = pane._props._data
    pane.update(image, jpeg_quality=30)
    assert len(pane._props._data) < len(original_bytes) / 2
    np.testing.assert_array_equal(pane.image, image)
    pane.update(image)
    assert pane._props._data == original_bytes
    with pytest.raises(ValueError):
        pane.update(image, jpeg_quality=101)


def test_dropdown_open_callbacks_follow_input_lifecycle(server: leika.Server) -> None:
    client_id = ClientId(17)
    client = server._connected_clients[client_id] = _client(server, client_id)
    dropdown = server.gui.add_dropdown("Files", ("a", "b"))
    seen = []

    def refresh(event: Any) -> None:
        seen.append((event.client, event.target, event.value))

    def open_menu(handle: Any = dropdown, sender: int = client_id) -> None:
        _send(server, _messages.GuiDropdownOpenMessage(handle.id), sender)

    dropdown.on_open(refresh)
    open_menu()
    assert seen == [(client, dropdown, "a")]
    dropdown.remove_open_callback(refresh)
    open_menu()
    dropdown.on_open(refresh)
    dropdown.disabled = True
    open_menu()
    dropdown.update(disabled=False, visible=False)
    open_menu()
    dropdown.visible = True
    open_menu(sender=999)
    open_menu(server.gui.add_text("Text", "a"))
    dropdown.remove_open_callback()
    open_menu()
    dropdown.on_open(refresh)
    dropdown.remove()
    open_menu()
    assert len(seen) == 1
    with pytest.raises(RuntimeError, match="removed"):
        dropdown.on_open(refresh)


def test_playback_clock_pause_loop_and_buffering(server: leika.Server) -> None:
    bar = server.gui.add_playback(duration=2, fps=20, loop=False)
    assert bar.advance(1).time == 0
    bar.update(playing=True, speed=2)
    assert bar.advance(0.25).time == 0.5
    bar.buffering = True
    assert bar.advance(10).time == 0.5
    bar.buffering = False
    final = bar.advance(2)
    assert final.time == 2 and not final.playing
    bar.update(playing=True, loop=True)
    assert bar.advance(2.25).time == 0.5
    bar.disabled = True
    assert bar.advance(1).time == 0.5
    with pytest.raises(FrozenInstanceError):
        final.time = 0  # type: ignore[misc]
    with pytest.raises(ValueError):
        bar.advance(-1)


def test_playback_commands_preserve_steps_and_snapshot_events(
    server: leika.Server, browser: list[Any]
) -> None:
    bar = server.gui.add_playback(duration=2, fps=20)
    events: list[leika.PlaybackEvent] = []
    bar.on_update(events.append)

    def command(action: Any, value: float = 0) -> None:
        _send(server, _messages.GuiPlaybackCommandMessage(bar.id, action, value))

    command("play")
    for _ in range(5):
        command("step", 1)
    command("step", 2)  # Not a direction: ignored.
    command("speed", 2)
    command("loop")
    command("seek", 1.026)
    assert [e.state.time for e in events[1:6]] == [0.05, 0.1, 0.15, 0.2, 0.25]
    assert all(not e.state.playing and e.value == 1 for e in events[1:6])
    assert (bar.time, bar.speed, bar.loop) == (1.05, 2, False)
    assert events[0].state.playing and events[0].state.time == 0 and events[0].value is None
    assert events[-1].value == 1.026  # Retain intent before frame quantization.
    bar.time = 0.7
    bar.advance(1)
    assert len(events) == 9  # Publishing progress never feeds back as user input.
    bar.update(time=2, playing=False)
    command("play")  # Restarts at the end.
    assert (bar.time, bar.playing) == (0, True)
    command("pause")
    assert (bar.time, bar.playing, len(events)) == (0, False, 11)
    for blocked in ({"disabled": True}, {"visible": False}, {"duration": 0, "time": 0}):
        bar.update(**blocked)
        command("seek", 1)
        bar.update(disabled=False, visible=True, duration=2)
    assert len(events) == 11
    bar.remove_update_callback(events.append)
    command("play")
    assert len(events) == 11
    bar.on_update(events.append)
    bar.remove()
    command("seek", 1)
    assert len(events) == 11


def test_playback_publishes_one_complete_state(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    with server.gui.add_folder("Playback") as folder:
        bar = server.gui.add_playback(duration=0)
    bar.update(duration=10, fps=10)
    bar._command("step", 1)
    bar.update(duration=0, time=0, buffering=True)
    bar.update(duration=0.85, time=0, buffering=False)
    bar.label = "Simulation"
    # Bounds and playhead are coupled, so updates coalesce into one full state.
    [updates] = [
        m.updates
        for m in _queued(server)
        if isinstance(m, _messages.GuiUpdateMessage) and m.uuid == bar.id
    ]
    assert (updates["time"], updates["duration"], updates["label"]) == (0, 0.85, "Simulation")
    assert not updates["buffering"]
    folder.remove()
    with pytest.raises(RuntimeError):
        bar.time = 0.25


def test_video_timeline_reports_only_while_a_callback_is_registered(
    server: leika.Server, browser: list[Any]
) -> None:
    controls = server.gui.add_video_controls(sync_group="episode", visible=False)
    events: list[leika.VideoTimelineEvent] = []

    def timeline(time: float, duration: float = 2.0, rate: float = 1.0) -> None:
        message = _messages.GuiVideoTimelineMessage(
            controls.id, time, duration, True, rate, False, time == 0.5
        )
        _send(server, message, client=3)

    assert not controls._timeline
    timeline(0.5)
    assert controls.on_timeline(events.append) == events.append and controls._timeline
    assert any(
        isinstance(m, _messages.GuiUpdateMessage)
        and m.uuid == controls.id
        and m.updates["_timeline"]
        for m in _queued(server)
    )
    timeline(0.5)
    # The decoder has already refused non-finite numbers.
    for invalid in ((-1, 2, 1), (0.5, -1, 1), (0.5, 2, 0)):
        timeline(*invalid)
    [event] = events
    assert (event.client_id, event.target, event.time, event.duration) == (3, controls, 0.5, 2.0)
    assert event.playing and event.rate == 1 and not event.loop and event.changed
    with pytest.raises(FrozenInstanceError):
        event.time = 0  # type: ignore[misc]
    controls.remove_timeline_callback(events.append)
    assert not controls._timeline
    timeline(1.0)
    controls.on_timeline(events.append)
    controls.remove()
    timeline(1.0)
    assert len(events) == 1
    with pytest.raises(RuntimeError):
        controls.on_timeline(events.append)


def test_layout_ids_follow_the_browsers_rules() -> None:
    """Page, pane, workspace and sync group IDs all pass this one check."""
    assert validate_layout_id("😀" * 512, "id") == "😀" * 512
    with pytest.raises(TypeError, match="id must be a string"):
        validate_layout_id(True, "id")
    for invalid, match in (
        ("", "must not be empty"),
        ("😀" * 512 + "x", "1024 UTF-16"),
        *((name, "reserved") for name in ("__proto__", "prototype", "constructor")),
        ("abc\ud800", "surrogate"),
        ("😀\udfffxyz", "surrogate"),
    ):
        with pytest.raises(ValueError, match=match):
            validate_layout_id(invalid, "id")
