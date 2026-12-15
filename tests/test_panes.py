"""Panes: content, replacement, layout, validation and failure handling."""

from __future__ import annotations

import gc
import json
import threading
import weakref
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, cast

import numpy as np
import pytest

import leika
from leika import _messages, _panes
from leika._panes import _viser_embed_target

from .utils import queued_messages

FRAME = np.zeros((2, 3, 3), dtype=np.uint8)


def retained(server: leika.Server) -> tuple[_messages.Message, ...]:
    return tuple(queued_messages(server._websock_server.get_message_buffer()).values())


def of_type(server: leika.Server, kind: Any) -> list[Any]:
    return [m for m in retained(server) if isinstance(m, kind)]


def reject_queueing(server: leika.Server, monkeypatch: pytest.MonkeyPatch) -> None:
    def reject(*_: object) -> None:
        raise RuntimeError("publication failed")

    for name in ("queue_message_or_raise", "queue_messages_or_raise"):
        monkeypatch.setattr(server.panes._websock_interface, name, reject)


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

    pane.title, pane.visible, pane.fit = "Updated", False, None
    pane.update(FRAME + 127, loading=False)
    assert (pane.title, pane.visible, pane.fit, pane.loading) == ("Updated", False, None, False)
    np.testing.assert_array_equal(pane.image, FRAME + 127)
    assert server.panes.add_image(FRAME).fit is None  # Follows the viewer's setting.

    pane.remove()
    for use in (lambda: pane.image, lambda: pane.title, lambda: pane.update(FRAME)):
        with pytest.raises(RuntimeError, match="removed"):
            use()
    with pytest.warns(UserWarning, match="already removed"):
        pane.remove()
    assert pane._source is None
    assert server.panes.add_image(FRAME, pane_id="camera").pane_id == "camera"


@pytest.mark.parametrize(
    ("add", "sources", "keys"),
    [
        (
            lambda s: s.panes.add_image(FRAME, loading=True),
            (FRAME + 1, FRAME + 2),
            {"_data", "_format", "fit"},
        ),
        (lambda s: s.panes.add_video("/a.mp4", loading=True), ("/b.mp4", "/c.mp4"), {"_url"}),
    ],
    ids=["image", "video"],
)
def test_update_sends_content_and_loading_together_or_not_at_all(
    server: leika.Server,
    monkeypatch: pytest.MonkeyPatch,
    add: Callable[[leika.Server], Any],
    sources: tuple[Any, Any],
    keys: set[str],
) -> None:
    pane = add(server)
    buffer = server._websock_server.get_message_buffer()
    before = set(queued_messages(buffer))
    pane.update(sources[0], loading=False)
    (message,) = (m for i, m in queued_messages(buffer).items() if i not in before)
    assert isinstance(message, _messages.ViewportPaneUpdateMessage)
    assert message.updates.keys() == keys | {"loading"} and message.updates["loading"] is False
    assert message.updates.get("fit") is None
    props = pane._props
    with pytest.raises(TypeError, match="loading"):
        pane.update(sources[1], loading=1)
    reject_queueing(server, monkeypatch)
    with pytest.raises(RuntimeError, match="publication failed"):
        pane.update(sources[1])
    assert pane._props == props


def test_has_viewers_follows_visibility_and_viewed_pages(server: leika.Server) -> None:
    pane = server.panes.add_image(FRAME)
    viewed: list[str | None] = [None]
    connection = SimpleNamespace(viewed_page=lambda: viewed[0])
    server._connected_clients[1] = SimpleNamespace(_websock_connection=connection)  # type: ignore[assignment]
    seen = []
    for viewed[0], visible in (
        (None, True),
        ("other-page", True),
        ("default", True),
        ("default", False),
    ):
        pane.visible = visible
        seen.append(pane.has_viewers)
    del server._connected_clients[1]
    assert seen == [False, False, True, False]


def _image_pane(server: leika.Server) -> Any:
    return server.panes.add_image(FRAME, title="Original", loading="Waiting")


def _plotly_pane(server: leika.Server) -> Any:
    go = pytest.importorskip("plotly.graph_objects")
    return server.panes.add_plotly(go.Figure(go.Scatter(y=[1, 3, 2])))


@pytest.mark.parametrize(
    ("add", "change"),
    [
        *(
            (_image_pane, change)
            for change in (
                lambda pane: setattr(pane, "title", "Updated"),
                lambda pane: setattr(pane, "visible", False),
                lambda pane: setattr(pane, "loading", "Preparing"),
                lambda pane: setattr(pane, "fit", "stretch"),
                lambda pane: pane.update(FRAME + 1, loading=False),
                lambda pane: pane.clear(),
                lambda pane: pane.set_viser("https://example.com/scene"),
                lambda pane: pane.remove(),
            )
        ),
        pytest.param(_plotly_pane, lambda pane: pane.remove(), marks=pytest.mark.plotly),
        (lambda server: server.panes.add_matplotlib(Figure()), lambda pane: pane.remove()),
    ],
    ids=[
        *("title", "visible", "loading", "fit", "update", "clear", "replace", "remove"),
        *("plotly-remove", "matplotlib-remove"),
    ],
)
def test_a_failed_publication_changes_nothing(
    server: leika.Server,
    monkeypatch: pytest.MonkeyPatch,
    add: Callable[[leika.Server], Any],
    change: Callable[[Any], None],
) -> None:
    pane = add(server)
    state = (pane._renderer, pane._source, pane._props, retained(server))
    reject_queueing(server, monkeypatch)
    with pytest.raises(RuntimeError, match="publication failed"):
        change(pane)
    assert (pane._renderer, pane._source, pane._props, retained(server)) == state
    assert server.panes._handle_from_pane_id[pane.pane_id] is pane and not pane._removed


def test_a_failed_creation_leaves_no_pane_or_route(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    reject_queueing(server, monkeypatch)
    target = fake_viser()
    for add in (
        lambda: server.panes.add_image(FRAME),
        lambda: server.panes.add_video("/a.mp4"),
        lambda: server.panes.add_viser(target),
    ):
        with pytest.raises(RuntimeError, match="publication failed"):
            add()
    assert server.panes._handle_from_pane_id == {}
    assert server._websock_server._viser_proxy._endpoints == {}
    assert target.calls == []


class _Str(str):
    pass


class _Int(int):
    pass


Call = Callable[[leika.Server, Any], object]


def add(kind: str, *args: Any, on: str = "panes", **kwargs: Any) -> Call:
    """A call of ``server.<on>.add_<kind>(*args, **kwargs)``; ``on`` may chain calls."""

    def call(server: leika.Server, handles: Any) -> object:
        adder: Any = server
        for name in on.split("."):
            adder = getattr(adder, name)() if name.startswith("add_") else getattr(adder, name)
        return getattr(adder, f"add_{kind}")(*args, **kwargs)

    return call


def assign(handle: str, name: str, value: Any) -> Call:
    return lambda server, handles: setattr(getattr(handles, handle), name, value)


_BAD_FPS = (0, -1, float("inf"), float("nan"), True, "30")
_BAD_URLS = ("javascript:alert(1)", "//example.org/a.mp4", "/\\example.org/a", "/a\nb", "local.mp4")
_INVALID: dict[str, tuple[Call, Any, str]] = {
    "title": (add("image", FRAME, title=1), TypeError, "title must be"),
    "visible": (add("image", FRAME, on="panes.add_row", visible="no"), TypeError, "visible must"),
    "loading": (add("image", FRAME, on="panes.add_grid", loading=1), TypeError, "loading must"),
    "unknown-option": (add("image", FRAME, tilte="x"), TypeError, "tilte"),
    "set-title": (assign("image", "title", 1), TypeError, "title must"),
    "title-surrogate": (add("image", FRAME, title="x\ud800"), UnicodeEncodeError, "surrogates"),
    "set-loading-surrogate": (assign("image", "loading", "\udfff"), UnicodeEncodeError, "surr"),
    "set-visible": (assign("image", "visible", "no"), TypeError, "visible"),
    "set-loading": (assign("image", "loading", 1), TypeError, "loading"),
    "update": (lambda s, h: h.image.update(FRAME, loading=1), TypeError, "loading"),
    "format": (add("image", FRAME, format=_Str("png")), ValueError, "format"),
    "quality": (add("image", FRAME, jpeg_quality=_Int(85)), ValueError, "jpeg_quality"),
    "fit": (add("image", FRAME, fit="cover"), ValueError, "fit must"),
    "set-fit": (assign("image", "fit", _Str("fit")), ValueError, "fit must"),
    "shape": (add("image", FRAME[..., 0]), ValueError, "shape"),
    "id-type": (add("image", FRAME, pane_id=4), TypeError, "Pane ID"),
    "id-taken": (add("image", FRAME, pane_id="image"), ValueError, "exists"),
    "id-reserved": (add("image", FRAME, pane_id="constructor"), ValueError, "reserved"),
    "relative-type": (add("row", relative_to=_Str("image")), TypeError, "relative_to must"),
    "relative-missing": (add("column", relative_to="gone"), ValueError, "Unknown or hidden"),
    "row": (add("row", placement="below"), ValueError, "placement"),
    "column": (add("column", placement="below"), ValueError, "placement"),
    **{
        f"columns-{c!r}": (add("grid", columns=c), ValueError, "positive")
        for c in (_Int(2), 0, True, 1.5)
    },
    "figure": (add("matplotlib", object()), TypeError, "savefig"),
    "figure-weak": (add("matplotlib", NonWeakFigure()), TypeError, "weak reference"),
    "set-figure-weak": (assign("figure", "figure", NonWeakFigure()), TypeError, "weak reference"),
    "viser": (add("viser", object()), TypeError, "ViserServer"),
    "minimize-gui": (
        add("viser", "http://v.example", minimize_gui="no"),
        TypeError,
        "minimize_gui",
    ),
    "video": (add("video", {"a": "/a.mp4"}), TypeError, "source"),
    "video-loop": (add("video", "/a.mp4", loop=1), TypeError, "loop must"),
    "video-fit": (add("video", "/a.mp4", fit="cover"), ValueError, "fit must"),
    "set-video-fit": (assign("clip", "fit", "contain"), ValueError, "fit must"),
    **{f"url-{url!r}": (add("video", url), ValueError, "URLs") for url in _BAD_URLS},
    "group": (add("video", "/a.mp4", sync_group="__proto__"), ValueError, "sync_group"),
    "set-group": (assign("clip", "sync_group", "__proto__"), ValueError, "sync_group"),
    **{f"fps-{fps!r}": (add("video", "/a.mp4", fps=fps), ValueError, "fps") for fps in _BAD_FPS},
    **{f"set-fps-{fps!r}": (assign("clip", "fps", fps), ValueError, "fps") for fps in _BAD_FPS},
}


@pytest.mark.parametrize(("call", "error", "match"), _INVALID.values(), ids=_INVALID.keys())
def test_invalid_arguments_change_nothing(
    server: leika.Server, call: Callable[[leika.Server, Any], object], error: Any, match: str
) -> None:
    figure = Figure()
    handles = SimpleNamespace(
        image=server.panes.add_image(FRAME, pane_id="image", fit="fill"),
        clip=server.panes.add_video("/clip.mp4", sync_group="valid", fps=30),
        figure=server.panes.add_matplotlib(figure),
    )

    def state() -> Any:
        props = [handle._props for handle in vars(handles).values()]
        return dict(server.panes._handle_from_pane_id), props, retained(server)

    before = state()
    with pytest.raises(error, match=match):
        call(server, handles)
    assert state() == before
    assert handles.figure.figure is figure


def declarations(server: leika.Server) -> dict[str, tuple[Any, ...]]:
    return {
        m.pane_id: (m.placement, m.relative_to, m.equalize_group)
        for m in of_type(server, _messages.ViewportPaneMessage)
    }


def test_layout_helpers_divide_space_equally(server: leika.Server) -> None:
    def add(adder: Any, *pane_ids: str) -> None:
        for pane_id in pane_ids:
            adder.add_pane(pane_id=pane_id)

    add(server.panes.add_row(), "row-a", "row-b")
    add(server.panes.add_column(relative_to="row-b"), "column-a")
    add(server.panes.add_grid(columns=2, relative_to="column-a"), "grid-a", "grid-b", "grid-c")
    add(server.panes.add_row(relative_to="row-a", placement="bottom"), "a", "b", "c")
    add(server.panes.add_column(relative_to="row-a", placement="left"), "d", "e")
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
    assert cast(Any, pane._source)() is figure
    pane.clear(loading="Waiting")
    assert (pane.title, pane.loading) == ("Slot 0", "Waiting")
    assert server.panes._handle_from_pane_id["slot-0"] is pane

    placed = [m.pane_id for m in of_type(server, _messages.ViewportPaneMessage)]
    assert placed == [p.pane_id for p in panes]
    content = (
        _messages.ViewportImageMessage,
        _messages.ViewportVideoMessage,
        _messages.ViewportMatplotlibMessage,
    )
    assert not of_type(server, content)
    pane.remove()
    assert not any(getattr(m, "pane_id", None) == pane.pane_id for m in retained(server))


def test_typed_update_restores_its_settings_after_clear(server: leika.Server) -> None:
    pane = server.panes.add_video("/a.mp4", sync_group="episode", fps=30, loop=False)
    pane.clear()
    pane.update("/b.mp4", loading=False)
    props = pane._props
    assert (pane.sync_group, pane.fps, props._url, props.loop) == ("episode", 30, "/b.mp4", False)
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


def _hook_preparation(monkeypatch: pytest.MonkeyPatch, during: Callable[[], object]) -> list[Any]:
    """Run ``during`` as each image is prepared, and record its JPEG quality."""
    qualities: list[Any] = []
    prepare = _panes.prepare_image

    def hooked(image: Any, format: Any, jpeg_quality: Any) -> Any:
        qualities.append(jpeg_quality)
        during()
        return prepare(image, format, jpeg_quality)

    monkeypatch.setattr(_panes, "prepare_image", hooked)
    return qualities


def test_a_cleared_image_keeps_its_quality_after_a_one_frame_override(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    pane = server.panes.add_image(FRAME, format="jpeg", jpeg_quality=70, fit="fill")
    pane.clear()
    qualities = _hook_preparation(monkeypatch, lambda: None)
    pane.update(FRAME, jpeg_quality=20)
    pane.update(FRAME)
    assert qualities == [20, 70]
    assert pane.format == "jpeg" and pane.fit == "fill"


@pytest.mark.parametrize("operation", ["update", "set_image"])
def test_clear_rejects_inflight_image_work(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    pane = server.panes.add_image(FRAME)
    _hook_preparation(monkeypatch, pane.clear)
    with pytest.raises(RuntimeError, match="changed"):
        getattr(pane, operation)(FRAME + 1)
    assert pane._source is None and not of_type(server, _messages.ViewportImageMessage)


def test_inflight_update_keeps_a_setting_changed_meanwhile(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    pane = server.panes.add_image(FRAME, fit="fit")
    started, release = threading.Event(), threading.Event()
    _hook_preparation(monkeypatch, lambda: (started.set(), release.wait(5)))
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(pane.update, FRAME + 1)
        assert started.wait(5)
        pane.fit = "fill"
        release.set()
        result.result(timeout=5)
    assert pane.fit == "fill" and pane._settings["fit"] == "fill"
    assert of_type(server, _messages.ViewportPaneUpdateMessage)[-1].updates["fit"] == "fill"


def test_replacement_keeps_refresh_bindings_and_the_latest_metadata(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    control = server.gui.add_checkbox("Selection", initial_value=False)
    pane = server.panes.add_pane(title="Original")
    pane.invalidate_on(control)
    video_url = _panes._video_url

    def rename_during_preparation(*args: Any) -> str:
        pane.title, pane.visible, pane.loading = "Latest", False, "Preparing"
        return video_url(*args)

    monkeypatch.setattr(_panes, "_video_url", rename_during_preparation)
    pane.set_video("/movie.mp4")
    assert (pane.title, pane.visible, pane.loading) == ("Latest", False, "Preparing")
    updates = of_type(server, _messages.ViewportPaneUpdateMessage)
    assert updates[-1].updates["_refresh_controls"] == [control._impl.uuid]
    pane.clear(loading=False)
    assert pane.loading is False and pane.title == "Latest"


def test_video_sources_and_group_settings(server: leika.Server, tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"immutable media")
    pane = server.panes.add_video(clip, sync_group="episode", fps=30, fit="fill")
    assert pane._props._url.startswith("/leika-assets/")
    pane.update("/media/other.mp4")
    assert (pane._props._url, pane.sync_group, pane.fps, pane.fit) == (
        "/media/other.mp4",
        "episode",
        30,
        "fill",
    )
    pane.sync_group, pane.fps, pane.fit = None, 7.5, None
    assert (pane.sync_group, pane.fps, pane.fit) == (None, 7.5, None)
    pane.fps = None
    assert pane.fps is None


def test_video_bar_defaults_to_lone_videos_and_a_member_can_carry_its_groups(
    server: leika.Server,
) -> None:
    assert server.panes.add_video("/a.mp4")._props.controls is None
    member = server.panes.add_video("/a.mp4", sync_group="episode", controls=True)
    assert member._props.controls is True
    member.set_video("/b.mp4", sync_group="episode", controls=False)
    assert member._props.controls is False
    # It moves live, and a new source keeps it.
    member.controls = True
    member.update("/c.mp4")
    assert member.controls is True
    with pytest.raises(TypeError, match="controls must be a bool"):
        server.panes.add_video("/a.mp4", controls=1)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="controls must be a bool"):
        member.controls = 1  # type: ignore[assignment]
    assert member.controls is True


def test_video_controls_labels_groups_and_removal(server: leika.Server) -> None:
    controls = server.gui.add_video_controls(sync_group="episode")
    with server.gui.add_folder("Nested") as folder:
        nested = server.gui.add_video_controls("Other", sync_group="episode")
    labels = [controls.label]
    for label in ("Timeline", None):
        controls.label = label
        labels.append(controls.label)
    assert labels == [None, "Timeline", None]
    nested.sync_group = "other"
    with pytest.raises(ValueError, match="sync_group"):
        controls.sync_group = "__proto__"
    assert controls.sync_group == "episode"
    creates = of_type(server, _messages.GuiVideoControlsMessage)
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
        assert pane.figure is figure and "<svg" in pane._props._svg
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
    gui_themed, gui_explicit = (server.gui.add_plotly(f)._impl.props for f in (themed, explicit))
    pane_themed, pane_explicit = (server.panes.add_plotly(f)._props for f in (themed, explicit))
    for props in (gui_themed, pane_themed):
        assert "template" not in json.loads(props._plotly_json_str)["layout"]
        assert not hasattr(props, "_theme_templates")
    # The viewer's templates ride once beside the runtime, not in each plot.
    (runtime,) = of_type(server, _messages.PlotlyRuntimeMessage)
    templates = json.loads(runtime.theme_templates)
    assert set(templates) == {"light", "dark"}
    for template in templates.values():
        # Figures sit on the surface of whatever shows them.
        assert template["layout"]["paper_bgcolor"] == "rgba(0,0,0,0)"
        assert template["layout"]["plot_bgcolor"] == "rgba(0,0,0,0)"
    for props in (gui_explicit, pane_explicit):
        assert "template" in json.loads(props._plotly_json_str)["layout"]
    assert gui_themed._plotly_json_str == pane_themed._plotly_json_str


@pytest.mark.plotly
def test_plotly_json_is_what_plotlys_encoder_writes() -> None:
    go = pytest.importorskip("plotly.graph_objects")
    from plotly.utils import PlotlyJSONEncoder

    from leika._plotly import plotly_json

    # Bytes whose base64 spells "NaN", and real non-finite numbers, written as null.
    spelled = go.Figure(go.Scatter(y=np.array([0x35, 0xA3, 0x40], np.uint8)))
    nonfinite = go.Figure(go.Scatter(y=[1.0, float("nan"), -float("inf")]))
    for figure in (spelled, nonfinite):
        plot = figure.to_dict()
        del plot["layout"]["template"]
        expected = json.dumps(plot, cls=PlotlyJSONEncoder, separators=(",", ":"))
        assert plotly_json(figure, None) == expected
    assert '"bdata":"NaNA"' in plotly_json(spelled, None)
    assert json.loads(plotly_json(nonfinite, None))["data"][0]["y"] == [1.0, None, None]


def _server_at(port: Any) -> SimpleNamespace:
    return SimpleNamespace(get_port=lambda: port, get_host=str)


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("http://viser.example.com:8080", "http://viser.example.com:8080"),
        ("HTTPS://Tunnel.example.com/s", "https://tunnel.example.com/s"),
        (fake_viser(8080), ("127.0.0.1", 8080)),
        *((url, ValueError("absolute http")) for url in ("localhost:8080", "ftp://v.example", "")),
        *(
            (url, ValueError("malformed"))
            for url in ("http://v.ex/a b", "http://v.ex/a\tb", "http://v.ex/\x7f")
        ),
        # Released viser reports 0 for ViserServer(port=0); the error explains it.
        (_server_at(0), ValueError("port 0")),
        (_server_at(70_000), ValueError("invalid port")),
        (_server_at("8080"), TypeError("non-integer port")),
        (object(), TypeError("ViserServer")),
        (SimpleNamespace(get_port=8080, get_host=str), TypeError("ViserServer")),
    ],
)
def test_viser_target_normalization(target: Any, expected: Any) -> None:
    if isinstance(expected, Exception):
        with pytest.raises(type(expected), match=str(expected)):
            _viser_embed_target(target)
    else:
        assert _viser_embed_target(target) == expected


def test_viser_pane_owns_its_proxy_route(server: leika.Server) -> None:
    proxy = server._websock_server._viser_proxy
    target = fake_viser(9876)
    pane = server.panes.add_viser(target, minimize_gui=False, loading=True)
    route = pane.url
    assert route.startswith("/_leika/viser/") and route in proxy._endpoints
    assert (pane.port, pane.title) == (9876, "Viser")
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
    other = fake_viser(9877)  # Another server gets its own route in place of the old one.
    pane.update(other)
    assert pane.port == 9877 and pane.url != route and list(proxy._endpoints) == [pane.url]
    pane.remove()
    assert proxy._endpoints == {}


def test_viser_panel_is_minimized_unless_opted_out(server: leika.Server) -> None:
    target = fake_viser()
    pane = server.panes.add_viser(target)
    assert target.calls == ["dock_right", "minimize"]
    # A failed add leaves the user's Viser panel alone.
    rejected = fake_viser(8400)
    with pytest.raises(ValueError, match="already exists"):
        server.panes.add_viser(rejected, pane_id=pane.pane_id)
    assert rejected.calls == []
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
