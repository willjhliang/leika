"""Panes: content, replacement, layout, validation and failure handling."""

from __future__ import annotations

import gc
import json
import threading
import weakref
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import numpy as np
import pytest

import leika
from leika import _messages, _panes
from leika._panes import _viser_embed_target

from .utils import queued_messages

FRAME = np.zeros((2, 3, 3), dtype=np.uint8)


def retained(server: leika.Server) -> tuple[_messages.Message, ...]:
    return tuple(queued_messages(server._websock_server.get_message_buffer()).values())


def declarations(server: leika.Server) -> dict[str, tuple[Any, ...]]:
    return {
        m.pane_id: (m.placement, m.relative_to, m.equalize_group)
        for m in retained(server)
        if isinstance(m, _messages.ViewportPaneMessage)
    }


class Figure:
    """A Matplotlib stand-in: anything with ``savefig``."""

    def savefig(self, output: Any, *, format: str) -> None:
        assert format == "svg"
        output.write(b'<svg xmlns="http://www.w3.org/2000/svg"/>')


class NonWeakFigure:
    __slots__ = ()

    def savefig(self, output: Any, *, format: str) -> None:
        raise AssertionError("a figure without weak references was drawn")


def fake_viser(port: int = 8123) -> SimpleNamespace:
    """A Viser server stand-in that records the panel calls add_viser makes."""
    calls: list[str] = []
    panel = SimpleNamespace(
        dock_right=lambda: calls.append("dock_right"), minimize=lambda: calls.append("minimize")
    )
    return SimpleNamespace(
        get_port=lambda: port,
        get_host=lambda: "127.0.0.1",
        gui=SimpleNamespace(main_panel=panel),
        calls=calls,
    )


def test_image_pane_lifecycle(server: leika.Server) -> None:
    original = np.zeros((8, 12, 4), dtype=np.uint8)
    pane = server.panes.add_image(
        original, pane_id="camera", title="Camera", fit="fill", format="png", loading="Loading"
    )
    assert (pane.pane_id, pane.title, pane.visible) == ("camera", "Camera", True)
    assert (pane.loading, pane.fit, pane.format) == ("Loading", "fill", "png")
    # The pane keeps a copy, and hands out copies.
    original[:] = 255
    pane.image[:] = 255
    assert np.all(pane.image == 0)

    pane.title = "Updated"
    pane.visible = False
    pane.fit = "fit"
    pane.update(FRAME + 127, loading=False)
    assert (pane.title, pane.visible, pane.fit, pane.loading) == ("Updated", False, "fit", False)
    np.testing.assert_array_equal(pane.image, FRAME + 127)

    pane.remove()
    for use in (lambda: pane.image, lambda: pane.title, lambda: pane.update(FRAME)):
        with pytest.raises(RuntimeError, match="removed"):
            use()
    with pytest.warns(UserWarning, match="already removed"):
        pane.remove()
    assert pane._source is None
    assert server.panes.add_image(FRAME, pane_id="camera").pane_id == "camera"


def test_image_fit_follows_the_viewer_until_python_names_one(server: leika.Server) -> None:
    deferred = server.panes.add_image(FRAME)
    explicit = server.panes.add_image(FRAME, fit="fill")
    assert deferred.fit is None and explicit.fit == "fill"
    explicit.fit = None
    deferred.fit = "stretch"
    assert explicit.fit is None and deferred.fit == "stretch"


@pytest.mark.parametrize(
    ("add", "sources", "keys"),
    [
        pytest.param(
            lambda s: s.panes.add_image(FRAME, loading=True),
            (FRAME + 1, FRAME + 2),
            {"_data", "_format", "fit"},
            id="image",
        ),
        pytest.param(
            lambda s: s.panes.add_video("/a.mp4", loading=True),
            ("/b.mp4", "/c.mp4"),
            {"_url"},
            id="video",
        ),
    ],
)
def test_update_sends_content_and_loading_together_or_not_at_all(
    server: leika.Server,
    monkeypatch: pytest.MonkeyPatch,
    add: Callable[[leika.Server], Any],
    sources: tuple[Any, Any],
    keys: set[str],
) -> None:
    pane = add(server)
    before = set(queued_messages(server._websock_server.get_message_buffer()))
    pane.update(sources[0], loading=False)
    (message,) = (
        message
        for message_id, message in queued_messages(
            server._websock_server.get_message_buffer()
        ).items()
        if message_id not in before
    )
    assert isinstance(message, _messages.ViewportPaneUpdateMessage)
    assert message.updates.keys() == keys | {"loading"} and message.updates["loading"] is False
    assert message.updates.get("fit") is None
    props = pane._props
    with pytest.raises(TypeError, match="loading"):
        pane.update(sources[1], loading=1)

    def reject(*_: object) -> None:
        raise RuntimeError("publication failed")

    monkeypatch.setattr(server.panes._websock_interface, "queue_message_or_raise", reject)
    with pytest.raises(RuntimeError, match="publication failed"):
        pane.update(sources[1])
    assert pane._props == props


def test_has_viewers_follows_visibility_and_page_subscriptions(server: leika.Server) -> None:
    pane = server.panes.add_image(FRAME)
    scope: list[str | None] = [None]
    connection = SimpleNamespace(delivery_scope=lambda: scope[0])
    server._connected_clients[1] = SimpleNamespace(_websock_connection=connection)  # type: ignore[assignment]
    try:
        assert not pane.has_viewers
        scope[0] = "another-page"
        assert not pane.has_viewers
        scope[0] = "default"
        assert pane.has_viewers
        pane.visible = False
        assert not pane.has_viewers
    finally:
        del server._connected_clients[1]


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda pane: setattr(pane, "title", "Updated"), id="title"),
        pytest.param(lambda pane: setattr(pane, "visible", False), id="visible"),
        pytest.param(lambda pane: setattr(pane, "loading", "Preparing"), id="loading"),
        pytest.param(lambda pane: setattr(pane, "fit", "stretch"), id="fit"),
        pytest.param(lambda pane: pane.update(FRAME + 1, loading=False), id="update"),
        pytest.param(lambda pane: pane.clear(), id="clear"),
        pytest.param(lambda pane: pane.set_viser("https://example.com/scene"), id="replace"),
        pytest.param(lambda pane: pane.remove(), id="remove"),
    ],
)
def test_a_failed_publication_changes_nothing(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch, change: Callable[[Any], None]
) -> None:
    pane = server.panes.add_image(FRAME, title="Original", loading="Waiting")
    renderer, source, props, messages = pane._renderer, pane._source, pane._props, retained(server)

    def reject(*_: object) -> None:
        raise RuntimeError("publication failed")

    monkeypatch.setattr(server.panes._websock_interface, "queue_message_or_raise", reject)
    monkeypatch.setattr(server.panes._websock_interface, "queue_messages_or_raise", reject)
    with pytest.raises(RuntimeError, match="publication failed"):
        change(pane)
    assert pane._renderer is renderer and pane._source is source and pane._props == props
    assert server.panes._handle_from_pane_id[pane.pane_id] is pane and not pane._removed
    assert retained(server) == messages


def test_a_failed_creation_leaves_no_pane_or_route(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    def reject(*_: object) -> None:
        raise RuntimeError("batch failed")

    monkeypatch.setattr(server.panes._websock_interface, "queue_messages_or_raise", reject)
    target = fake_viser()
    for add in (
        lambda: server.panes.add_image(FRAME),
        lambda: server.panes.add_video("/a.mp4"),
        lambda: server.panes.add_viser(target),
    ):
        with pytest.raises(RuntimeError, match="batch failed"):
            add()
    assert server.panes._handle_from_pane_id == {}
    assert server._websock_server._viser_proxy._endpoints == {}
    assert target.calls == []


class _Str(str):
    pass


class _Int(int):
    pass


def _invalid(call: Callable[[leika.Server, Any], object], error: Any, match: str, id: str) -> Any:
    return pytest.param(call, error, match, id=id)


_UNSAFE_VIDEO_URLS = (
    "javascript:alert(1)",
    "//example.org/a.mp4",
    "/\\example.org/a",
    "/a\nb",
    "local.mp4",
)
_BAD_GROUPS: tuple[Any, ...] = ("", "__proto__", "a" * 1025, 3)
_BAD_FPS: tuple[Any, ...] = (0, -1, float("inf"), float("nan"), True, "30")


@pytest.mark.parametrize(
    ("call", "error", "match"),
    [
        _invalid(
            lambda s, h: s.panes.add_image(FRAME, title=1), TypeError, "title must be", "title"
        ),
        _invalid(
            lambda s, h: s.panes.add_row().add_image(FRAME, visible="no"),
            TypeError,
            "visible must be",
            "visible",
        ),
        _invalid(
            lambda s, h: s.panes.add_grid(columns=1).add_image(FRAME, loading=1),
            TypeError,
            "loading must be",
            "loading",
        ),
        _invalid(lambda s, h: setattr(h.image, "title", 1), TypeError, "title must", "set-title"),
        _invalid(
            lambda s, h: setattr(h.image, "visible", "no"), TypeError, "visible", "set-visible"
        ),
        _invalid(lambda s, h: setattr(h.image, "loading", 1), TypeError, "loading", "set-loading"),
        _invalid(lambda s, h: h.image.update(FRAME, loading=1), TypeError, "loading", "update"),
        _invalid(
            lambda s, h: s.panes.add_image(FRAME, format=_Str("png")),
            ValueError,
            "format",
            "format",
        ),
        _invalid(
            lambda s, h: s.panes.add_image(FRAME, jpeg_quality=_Int(85)),
            ValueError,
            "jpeg_quality",
            "quality",
        ),
        _invalid(lambda s, h: s.panes.add_image(FRAME, fit="cover"), ValueError, "fit must", "fit"),
        _invalid(
            lambda s, h: setattr(h.image, "fit", _Str("fit")), ValueError, "fit must", "set-fit"
        ),
        _invalid(lambda s, h: s.panes.add_image(FRAME[..., 0]), ValueError, "shape", "shape"),
        _invalid(lambda s, h: s.panes.add_image(FRAME, pane_id=4), TypeError, "Pane ID", "id-type"),
        _invalid(
            lambda s, h: s.panes.add_image(FRAME, pane_id="image"), ValueError, "exists", "id-taken"
        ),
        _invalid(
            lambda s, h: s.panes.add_image(FRAME, pane_id="constructor"),
            ValueError,
            "reserved browser",
            "id-reserved",
        ),
        _invalid(
            lambda s, h: s.panes.add_row(relative_to=_Str("image")),
            TypeError,
            "relative_to must be a string",
            "relative-type",
        ),
        _invalid(
            lambda s, h: s.panes.add_column(relative_to="missing"),
            ValueError,
            "Unknown or hidden relative",
            "relative-missing",
        ),
        _invalid(lambda s, h: s.panes.add_row(placement="below"), ValueError, "placement", "row"),
        _invalid(
            lambda s, h: s.panes.add_column(placement="below"), ValueError, "placement", "column"
        ),
        _invalid(lambda s, h: s.panes.add_grid(columns=_Int(2)), ValueError, "positive", "columns"),
        _invalid(lambda s, h: s.panes.add_grid(columns=0), ValueError, "positive", "columns-zero"),
        _invalid(
            lambda s, h: s.panes.add_grid(columns=True), ValueError, "positive", "columns-bool"
        ),
        _invalid(
            lambda s, h: s.panes.add_grid(columns=1.5), ValueError, "positive", "columns-float"
        ),
        _invalid(lambda s, h: s.panes.add_matplotlib(object()), TypeError, "savefig", "figure"),
        _invalid(
            lambda s, h: s.panes.add_matplotlib(NonWeakFigure()),
            TypeError,
            "weak reference",
            "figure-weak",
        ),
        _invalid(
            lambda s, h: setattr(h.figure, "figure", NonWeakFigure()),
            TypeError,
            "weak reference",
            "set-figure-weak",
        ),
        _invalid(lambda s, h: s.panes.add_viser(object()), TypeError, "ViserServer", "viser"),
        _invalid(
            lambda s, h: s.panes.add_viser("http://127.0.0.1:8080", minimize_gui="no"),
            TypeError,
            "minimize_gui",
            "minimize-gui",
        ),
        _invalid(lambda s, h: s.panes.add_video({"a": "/a.mp4"}), TypeError, "source", "video"),
        _invalid(
            lambda s, h: s.panes.add_video("/a.mp4", loop=1), TypeError, "bools", "video-loop"
        ),
        *(
            _invalid(lambda s, h, url=url: s.panes.add_video(url), ValueError, "URLs", f"url-{i}")
            for i, url in enumerate(_UNSAFE_VIDEO_URLS)
        ),
        *(
            _invalid(
                lambda s, h, group=group: s.panes.add_video("/a.mp4", sync_group=group),
                (TypeError, ValueError),
                "sync_group",
                f"group-{i}",
            )
            for i, group in enumerate(_BAD_GROUPS)
        ),
        *(
            _invalid(
                lambda s, h, group=group: setattr(h.clip, "sync_group", group),
                (TypeError, ValueError),
                "sync_group",
                f"set-group-{i}",
            )
            for i, group in enumerate(_BAD_GROUPS)
        ),
        *(
            _invalid(
                lambda s, h, fps=fps: s.panes.add_video("/a.mp4", fps=fps),
                ValueError,
                "fps",
                f"fps-{i}",
            )
            for i, fps in enumerate(_BAD_FPS)
        ),
        *(
            _invalid(
                lambda s, h, fps=fps: setattr(h.clip, "fps", fps), ValueError, "fps", f"set-fps-{i}"
            )
            for i, fps in enumerate(_BAD_FPS)
        ),
    ],
)
def test_invalid_arguments_change_nothing(
    server: leika.Server, call: Callable[[leika.Server, Any], object], error: Any, match: str
) -> None:
    figure = Figure()
    handles = SimpleNamespace(
        image=server.panes.add_image(FRAME, pane_id="image", fit="fill"),
        clip=server.panes.add_video("/clip.mp4", sync_group="valid", fps=30),
        figure=server.panes.add_matplotlib(figure),
    )
    panes = dict(server.panes._handle_from_pane_id)
    props = [handle._props for handle in vars(handles).values()]
    messages = retained(server)
    with pytest.raises(error, match=match):
        call(server, handles)
    assert server.panes._handle_from_pane_id == panes
    assert [handle._props for handle in vars(handles).values()] == props
    assert retained(server) == messages
    assert handles.figure.figure is figure


def test_layout_helpers_divide_space_equally(server: leika.Server) -> None:
    row = server.panes.add_row()
    row.add_pane(pane_id="row-a")
    row.add_pane(pane_id="row-b")
    server.panes.add_column(relative_to="row-b").add_pane(pane_id="column-a")
    grid = server.panes.add_grid(columns=2, relative_to="column-a")
    for pane_id in ("grid-a", "grid-b", "grid-c"):
        grid.add_pane(pane_id=pane_id)
    below = server.panes.add_row(relative_to="row-a", placement="bottom")
    for pane_id in ("a", "b", "c"):
        below.add_pane(pane_id=pane_id)
    left = server.panes.add_column(relative_to="row-a", placement="left")
    for pane_id in ("d", "e"):
        left.add_pane(pane_id=pane_id)
    assert declarations(server) == {
        "row-a": ("right", None, ()),
        "row-b": ("right", "row-a", ("row-a",)),
        "column-a": ("bottom", "row-b", ()),
        "grid-a": ("right", "column-a", ()),
        "grid-b": ("right", "grid-a", ("grid-a",)),
        "grid-c": ("bottom", "grid-a", ("grid-a",)),
        "a": ("bottom", "row-a", ()),
        "b": ("right", "a", ("a",)),
        "c": ("right", "b", ("a", "b")),
        "d": ("left", "row-a", ()),
        "e": ("bottom", "d", ("d",)),
    }


@pytest.mark.parametrize("retire", ["hide", "remove"])
def test_grid_wrap_falls_back_when_its_column_top_is_gone(
    server: leika.Server, retire: str
) -> None:
    server.panes.add_pane(pane_id="fallback")
    grid = server.panes.add_grid(columns=1, relative_to="fallback")
    top = grid.add_pane(pane_id="top")
    if retire == "hide":
        top.visible = False
    else:
        top.remove()
    grid.add_pane(pane_id="wrapped")
    assert declarations(server)["wrapped"] == ("bottom", "fallback", ())


def test_a_pane_replaces_content_without_changing_identity(server: leika.Server) -> None:
    grid = server.panes.add_grid(columns=2)
    panes = [grid.add_pane(pane_id=f"slot-{i}", title=f"Slot {i}") for i in range(4)]
    pane = panes[0]
    pane.set_image(FRAME)
    assert pane._source.shape == FRAME.shape
    pane.set_video("/camera.mp4", sync_group="episode", fps=10)
    assert pane._source is None and pane._renderer is _panes.VideoPaneHandle
    figure = Figure()
    pane.set_matplotlib(figure)
    assert pane._source() is figure
    pane.clear(loading="Waiting")
    assert (pane.title, pane.loading) == ("Slot 0", "Waiting")
    assert server.panes._handle_from_pane_id["slot-0"] is pane

    messages = retained(server)
    placed = [m.pane_id for m in messages if isinstance(m, _messages.ViewportPaneMessage)]
    assert placed == [p.pane_id for p in panes]
    content = (
        _messages.ViewportImageMessage,
        _messages.ViewportVideoMessage,
        _messages.ViewportMatplotlibMessage,
    )
    assert not any(isinstance(m, content) for m in messages)
    pane.remove()
    assert not any(getattr(m, "pane_id", None) == pane.pane_id for m in retained(server))


def test_typed_update_restores_its_settings_after_clear(server: leika.Server) -> None:
    pane = server.panes.add_video("/a.mp4", sync_group="episode", fps=30, loop=False)
    pane.clear()
    pane.update("/b.mp4", loading=False)
    assert (pane.sync_group, pane.fps, pane._props._url, pane._props.loop) == (
        "episode",
        30,
        "/b.mp4",
        False,
    )
    pane.set_image(FRAME)
    for use in (lambda: pane.update("/c.mp4"), lambda: pane.sync_group):
        with pytest.raises(RuntimeError, match="different"):
            use()
    pane.clear()
    with pytest.raises(RuntimeError, match="different"):
        pane.update("/c.mp4")
    pane.set_video("/d.mp4")
    pane.update("/e.mp4")
    assert pane._props._url == "/e.mp4"


def test_a_cleared_image_keeps_its_quality_after_a_one_frame_override(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    pane = server.panes.add_image(FRAME, format="jpeg", jpeg_quality=70, fit="fill")
    pane.clear()
    qualities = []
    prepare = _panes.prepare_image

    def record(image: Any, format: Any, jpeg_quality: Any) -> Any:
        qualities.append(jpeg_quality)
        return prepare(image, format, jpeg_quality)

    monkeypatch.setattr(_panes, "prepare_image", record)
    pane.update(FRAME, jpeg_quality=20)
    pane.update(FRAME)
    assert qualities == [20, 70]
    assert pane.format == "jpeg" and pane.fit == "fill"


def _block_preparation(monkeypatch: pytest.MonkeyPatch) -> tuple[threading.Event, threading.Event]:
    started, release = threading.Event(), threading.Event()
    prepare = _panes.prepare_image

    def blocked(*args: Any) -> Any:
        started.set()
        assert release.wait(5)
        return prepare(*args)

    monkeypatch.setattr(_panes, "prepare_image", blocked)
    return started, release


@pytest.mark.parametrize("operation", ["update", "set_image"])
def test_clear_rejects_inflight_image_work(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    pane = server.panes.add_image(FRAME)
    started, release = _block_preparation(monkeypatch)
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(getattr(pane, operation), FRAME + 1)
        assert started.wait(5)
        try:
            pane.clear()
        finally:
            release.set()
        with pytest.raises(RuntimeError, match="changed"):
            result.result(timeout=5)
    assert pane._source is None
    assert not any(isinstance(m, _messages.ViewportImageMessage) for m in retained(server))


def test_inflight_update_keeps_a_setting_changed_meanwhile(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    pane = server.panes.add_image(FRAME, fit="fit")
    started, release = _block_preparation(monkeypatch)
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(pane.update, FRAME + 1)
        assert started.wait(5)
        pane.fit = "fill"
        release.set()
        result.result(timeout=5)
    assert pane.fit == "fill" and pane._settings["fit"] == "fill"
    updates = [m for m in retained(server) if isinstance(m, _messages.ViewportPaneUpdateMessage)]
    assert updates[-1].updates["fit"] == "fill"


def test_replacement_keeps_refresh_bindings_and_the_latest_metadata(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    control = server.gui.add_checkbox("Selection", initial_value=False)
    pane = server.panes.add_pane(title="Original")
    pane.invalidate_on(control)
    video_url = _panes._video_url

    def rename_during_preparation(*args: Any) -> str:
        pane.title = "Latest"
        pane.visible = False
        pane.loading = "Preparing"
        return video_url(*args)

    monkeypatch.setattr(_panes, "_video_url", rename_during_preparation)
    pane.set_video("/movie.mp4")
    assert (pane.title, pane.visible, pane.loading) == ("Latest", False, "Preparing")
    updates = [m for m in retained(server) if isinstance(m, _messages.ViewportPaneUpdateMessage)]
    assert updates[-1].updates["_refresh_controls"] == [control._impl.uuid]
    pane.clear(loading=False)
    assert pane.loading is False and pane.title == "Latest"


def test_video_sources_and_group_settings(server: leika.Server, tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"immutable media")
    pane = server.panes.add_video(clip, sync_group="episode", fps=30)
    assert pane._props._url.startswith("/leika-assets/")
    pane.update("/media/other.mp4")
    assert (pane._props._url, pane.sync_group, pane.fps) == ("/media/other.mp4", "episode", 30)
    pane.sync_group = None
    pane.fps = 7.5
    assert (pane.sync_group, pane.fps) == (None, 7.5)
    pane.fps = None
    assert pane.fps is None


def test_video_controls_labels_groups_and_removal(server: leika.Server) -> None:
    controls = server.gui.add_video_controls(sync_group="episode")
    with server.gui.add_folder("Nested") as folder:
        nested = server.gui.add_video_controls("Other", sync_group="episode")
    assert controls.label is None
    controls.label = "Timeline"
    assert controls.label == "Timeline"
    controls.label = None
    assert controls.label is None
    nested.sync_group = "other"
    for group in _BAD_GROUPS:
        with pytest.raises((TypeError, ValueError)):
            server.gui.add_video_controls("Playback", sync_group=group)
        with pytest.raises((TypeError, ValueError)):
            controls.sync_group = group
    assert controls.sync_group == "episode"
    creates = [m for m in retained(server) if isinstance(m, _messages.GuiVideoControlsMessage)]
    assert {m.props.sync_group for m in creates} == {"episode"}  # Updates replay separately.
    folder.remove()
    controls.remove()
    assert controls._impl.removed and nested._impl.removed


@pytest.mark.matplotlib
def test_matplotlib_pane_shows_the_figure_as_svg(server: leika.Server) -> None:
    plt = pytest.importorskip("matplotlib.pyplot")
    figure, axes = plt.subplots()
    axes.plot([0, 1, 2], [1, 3, 2])
    try:
        pane = server.panes.add_matplotlib(figure, loading=True)
        assert pane.figure is figure
        assert "<svg" in pane._props._svg
        axes.set_title("Updated")
        pane.update(figure, loading="Drawing figure")
        assert "Updated" in pane._props._svg and pane.loading == "Drawing figure"
    finally:
        plt.close(figure)


def test_matplotlib_pane_holds_the_figure_weakly(server: leika.Server) -> None:
    figure = Figure()
    reference = weakref.ref(figure)
    pane = server.panes.add_matplotlib(figure)
    assert pane.figure is figure
    del figure
    gc.collect()
    assert reference() is None
    with pytest.raises(RuntimeError, match="no longer available"):
        _ = pane.figure
    assert pane._props._svg


@pytest.mark.plotly
def test_plotly_pane_keeps_json_and_config(server: leika.Server) -> None:
    go = pytest.importorskip("plotly.graph_objects")
    figure = go.Figure(go.Scatter(y=[1, 2, 1]))
    pane = server.panes.add_plotly(figure, config={"displayModeBar": False}, loading=True)
    assert pane.figure is not figure and tuple(pane.figure.data[0].y) == (1, 2, 1)
    pane.update(go.Figure(go.Bar(y=[3, 1])), loading="Drawing chart")
    assert tuple(pane.figure.data[0].y) == (3, 1) and pane.loading == "Drawing chart"
    pane.clear(loading=False)
    assert pane._props == _messages.ViewportEmptyProps(title="Plotly", visible=True, loading=False)
    pane.update(go.Figure(go.Scatter(y=[3, 4])))
    assert json.loads(pane._props._plotly_json_str)["config"] == {"displayModeBar": False}
    assert list(pane.figure.data[0].y) == [3, 4]

    general = server.panes.add_pane()
    general.set_plotly(figure)
    assert general._renderer is _panes.PlotlyPaneHandle


@pytest.mark.plotly
def test_gui_plots_and_panes_share_theme_template_handling(server: leika.Server) -> None:
    go = pytest.importorskip("plotly.graph_objects")
    themed = go.Figure(go.Scatter(y=[1, 2]))
    explicit = go.Figure(go.Scatter(y=[1, 2]), layout={"template": "plotly_dark"})
    gui_themed = server.gui.add_plotly(themed)._impl.props
    gui_explicit = server.gui.add_plotly(explicit)._impl.props
    pane_themed = server.panes.add_plotly(themed)._props
    pane_explicit = server.panes.add_plotly(explicit)._props

    for props in (gui_themed, pane_themed):
        assert "template" not in json.loads(props._plotly_json_str)["layout"]
        templates = json.loads(props._theme_templates)
        assert set(templates) == {"light", "dark"}
        for template in templates.values():
            # Figures sit on the surface of whatever shows them.
            assert template["layout"]["paper_bgcolor"] == "rgba(0,0,0,0)"
            assert template["layout"]["plot_bgcolor"] == "rgba(0,0,0,0)"
    for props in (gui_explicit, pane_explicit):
        assert "template" in json.loads(props._plotly_json_str)["layout"]
    assert gui_themed._plotly_json_str == pane_themed._plotly_json_str


def test_viser_target_normalization() -> None:
    assert _viser_embed_target("http://viser.example.com:8080") == "http://viser.example.com:8080"
    assert _viser_embed_target("HTTPS://Tunnel.example.com/s") == "https://tunnel.example.com/s"
    assert _viser_embed_target(fake_viser(8080)) == ("127.0.0.1", 8080)

    for url in ("localhost:8080", "ftp://viser.example.com", ""):
        with pytest.raises(ValueError, match="absolute http"):
            _viser_embed_target(url)
    for url in ("http://v.example.com/a b", "http://v.example.com/a\tb", "http://v.example/\x7f"):
        with pytest.raises(ValueError, match="malformed"):
            _viser_embed_target(url)
    # Released viser reports 0 for ViserServer(port=0); the error explains it.
    for port, error, match in (
        (0, ValueError, "port 0"),
        (70_000, ValueError, "invalid port"),
        ("8080", TypeError, "non-integer port"),
    ):
        with pytest.raises(error, match=match):
            _viser_embed_target(SimpleNamespace(get_port=lambda port=port: port, get_host=str))
    for target in (object(), SimpleNamespace(get_port=8080, get_host=str)):
        with pytest.raises(TypeError, match="ViserServer"):
            _viser_embed_target(target)


def test_viser_pane_owns_its_proxy_route(server: leika.Server) -> None:
    proxy = server._websock_server._viser_proxy
    target = fake_viser(9876)
    pane = server.panes.add_viser(target, minimize_gui=False, loading=True)
    route = pane.url
    assert route.startswith("/_leika/viser/") and route in proxy._endpoints
    assert pane.port == 9876
    pane.update(target)  # The same server keeps its route, so its client stays loaded.
    assert pane.url == route
    pane.update("http://viser.example.com:9000", loading="Connecting")
    assert (pane.url, pane.port, pane.loading) == (
        "http://viser.example.com:9000",
        None,
        "Connecting",
    )
    assert proxy._endpoints == {}
    pane.update(target)
    pane.clear()
    assert proxy._endpoints == {}
    pane.update(target)
    assert pane.port == 9876 and pane._settings == {"minimize_gui": False}
    assert target.calls == []
    pane.remove()
    assert proxy._endpoints == {}


def test_viser_panel_is_minimized_unless_opted_out(server: leika.Server) -> None:
    target = fake_viser()
    pane = server.panes.add_viser(target)
    assert target.calls == ["dock_right", "minimize"]
    pane.update(target)  # Re-minimizes a panel the viewer expanded.
    pane.update("http://viser.example.com:9000")  # A URL is out of Python's reach.
    assert target.calls == ["dock_right", "minimize"] * 2

    untouched = fake_viser(8200)
    server.panes.add_viser(untouched, minimize_gui=False).update(untouched)
    assert untouched.calls == []
    # Viser through 1.0.30 has no panel API.
    server.panes.add_viser(SimpleNamespace(get_port=lambda: 8300, get_host=lambda: "127.0.0.1"))

    def fail() -> None:
        raise RuntimeError("viser panel unavailable")

    broken = fake_viser(8500)
    broken.gui.main_panel.dock_right = fail
    with pytest.warns(RuntimeWarning, match="viser panel unavailable"):
        pane = server.panes.add_viser(broken)
    with pytest.warns(RuntimeWarning, match="viser panel unavailable"):
        pane.update(broken)
    assert pane.port == 8500 and server.panes._handle_from_pane_id[pane.pane_id] is pane
