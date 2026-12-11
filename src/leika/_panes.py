"""Image, video, Matplotlib, Plotly and Viser panes on a Leika page."""

from __future__ import annotations

import dataclasses
import io
import threading
import urllib.parse
import uuid
import warnings
import weakref
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, NamedTuple, NewType, cast

import numpy as np
from typing_extensions import TypeAlias

from . import _messages
from ._image_encoding import _validate_image_encoding_options, prepare_image
from ._plotly import plotly_config, plotly_figure, plotly_json, plotly_theme_templates
from ._validation import (
    validate_layout_id,
    validate_positive_integer,
    validate_positive_number,
    validate_unicode_string,
)

if TYPE_CHECKING:
    import plotly.graph_objects as go

    from ._server import Server


ImageFit: TypeAlias = Literal["fit", "fill", "stretch"]
"""How an image is sized in its pane: "fit" shows all of it, "fill" covers the
pane and crops (CSS ``cover``), and "stretch" distorts it to the pane's shape."""
Placement: TypeAlias = Literal["left", "right", "top", "bottom"]
PaneLoading: TypeAlias = bool | str
"""A pane's loading overlay: False hides it, True shows the loading indicator,
and a string shows that text beside the indicator."""
PaneId = NewType("PaneId", str)


def _validate_title(value: object) -> str:
    return validate_unicode_string(value, "pane title")


def _validate_visible(value: object) -> bool:
    if type(value) is not bool:
        raise TypeError("visible must be a bool")
    return value


def _validate_loading(value: object) -> PaneLoading:
    if type(value) is bool:
        return cast(bool, value)
    if type(value) is str:
        return validate_unicode_string(value, "pane loading message")
    raise TypeError("loading must be a bool or string")


def _validate_fit(value: object) -> ImageFit | None:
    if value is not None and (type(value) is not str or value not in ("fit", "fill", "stretch")):
        raise ValueError("fit must be 'fit', 'fill', 'stretch', or None.")
    return cast("ImageFit | None", value)


def _validate_placement(value: object) -> Placement:
    if value not in ("left", "right", "top", "bottom"):
        raise ValueError("placement must be 'left', 'right', 'top', or 'bottom'.")
    return cast(Placement, value)


def _validate_video_group(value: str | None) -> str | None:
    return None if value is None else validate_layout_id(value, "sync_group")


def _validate_video_fps(value: float | None) -> float | None:
    return None if value is None else float(validate_positive_number(value, "fps"))


def _video_url(panes: Panes, source: Path | str) -> str:
    if isinstance(source, Path):
        return panes._owner.register_http_asset(source)
    if not isinstance(source, str):
        raise TypeError("video source must be a Path or HTTP URL")
    parsed = urllib.parse.urlsplit(source)
    if (
        not (
            (parsed.scheme in ("http", "https") and parsed.netloc)
            or (source.startswith("/") and not source.startswith("//"))
        )
        or "\\" in source
        or any(ord(c) < 32 for c in source)
    ):
        raise ValueError("video URLs must be absolute HTTP(S) or root-relative URLs")
    return source


def _viser_embed_target(target: str | Any) -> str | tuple[str, int]:
    """Normalize a Viser target: an http(s) URL to embed, or a duck-typed
    ``ViserServer``'s ``(host, port)``, which Leika proxies."""
    if isinstance(target, str):
        target = validate_unicode_string(target, "Viser target URL")
        if target != target.strip() or any(
            ord(character) <= 32 or ord(character) == 127 for character in target
        ):
            raise ValueError(f"Viser target URL is malformed: {target!r}.")
        try:
            parts = urllib.parse.urlsplit(target)
            port = parts.port
        except ValueError as error:
            raise ValueError(f"Viser target URL is malformed: {target!r}.") from error
        if (
            parts.scheme not in ("http", "https")
            or not parts.netloc
            or parts.hostname is None
            or parts.username is not None
            or parts.password is not None
            or parts.fragment
        ):
            raise ValueError(f"Viser target URLs must be absolute http(s) URLs; got {target!r}.")
        if port is not None and not 1 <= port <= 65535:
            raise ValueError(f"Viser target URL has an invalid port: {target!r}.")
        host = parts.hostname.lower()
        if ":" in host:
            host = f"[{host}]"
        authority = host if port is None else f"{host}:{port}"
        return urllib.parse.urlunsplit(
            (parts.scheme.lower(), authority, parts.path, parts.query, "")
        )

    get_port = getattr(target, "get_port", None)
    get_host = getattr(target, "get_host", None)
    if callable(get_port) and callable(get_host):
        port = cast("Any", get_port())
        if type(port) is not int:
            raise TypeError(f"Viser server reported a non-integer port: {port!r}.")
        if port == 0:
            raise ValueError(
                "Viser server reported port 0: released viser versions do not report "
                "the bound port for ViserServer(port=0). Pass a concrete port; viser "
                "probes upward if it is taken."
            )
        if not 1 <= port <= 65535:
            raise ValueError(f"Viser server reported an invalid port: {port!r}.")
        return cast(str, get_host()), port

    raise TypeError(
        "target must be a viser ViserServer (an object with get_port() and "
        f"get_host() methods) or an absolute http(s) URL; got {target!r}."
    )


def _minimize_viser_gui(target: Any) -> None:
    """Dock Viser's control panel right and minimize it, so Leika's GUI leads.

    Viser replays these commands to later clients. Viser through 1.0.30 has no
    ``gui.main_panel``, and there this does nothing.
    """
    main_panel = getattr(getattr(target, "gui", None), "main_panel", None)
    dock_right = getattr(main_panel, "dock_right", None)
    minimize = getattr(main_panel, "minimize", None)
    if callable(dock_right) and callable(minimize):
        try:
            dock_right()
            minimize()
        except Exception as error:
            warnings.warn(
                f"Could not minimize viser's control panel: {error}",
                RuntimeWarning,
                stacklevel=4,
            )


class _ViserRoute(NamedTuple):
    """Leika's same-origin proxy route to one local Viser server."""

    path: str
    address: tuple[str, int]


def _release(panes: Panes, source: object) -> None:
    """Unregister a Viser proxy route; other renderer sources need no release."""
    if isinstance(source, _ViserRoute):
        panes._websock_interface._viser_proxy.unregister(source.path)


class PaneHandle:
    """A pane whose content can be replaced or cleared, keeping its ID and layout.

    ``set_*`` methods show a kind of content with its settings, and ``clear()``
    releases the content but keeps the title, visibility and refresh bindings.
    Handles returned by ``add_image``, ``add_video`` and the like also have that
    kind's ``update`` and properties; after ``clear()``, ``update`` restores the
    renderer with its previous settings.
    """

    # Each handle class also describes one renderer: this class the empty pane,
    # and each subclass its kind of content.
    _props_type: ClassVar[type[Any]] = _messages.ViewportEmptyProps
    _message_type: ClassVar[type[Any]] = _messages.ViewportEmptyMessage
    _update_fields: ClassVar[tuple[str, ...]] = ()
    """Content props that ``update()`` sends; a new renderer sends them all."""

    def __init__(
        self,
        panes: Panes,
        pane_id: str,
        renderer: type[PaneHandle],
        props: Any,
        settings: dict[str, Any],
        source: Any,
    ) -> None:
        self._panes = panes
        self._pane_id = pane_id
        self._renderer = renderer
        """Handle class describing the content shown now."""
        self._props = props
        """Current props, replaced rather than mutated once published."""
        self._settings = settings
        self._settings_renderer = renderer
        """The last renderer other than the empty one, with its settings."""
        self._source: Any = source
        """Renderer state: an image copy, a weak figure reference, or a Viser route."""
        self._generation = 0
        """Counts renderer replacements, so in-flight preparation can detect one."""
        self._removed = False
        self._refresh_controls: dict[str, weakref.ReferenceType[Any]] = {}
        self._refresh_requests: dict[int, str] = {}
        self._refresh_revision = 0

    @staticmethod
    def _prepare(
        panes: Panes, value: Any, settings: dict[str, Any], previous: Any
    ) -> tuple[dict[str, Any], Any]:
        """Return content props and source for ``value``, outside the lock.

        ``previous`` is the pane's current source, which a renderer may reuse.
        """
        return {}, None

    @staticmethod
    def _published(value: Any, settings: dict[str, Any]) -> None:
        """React once content prepared from ``value`` is published."""

    def _check_not_removed(self) -> None:
        if self._removed:
            raise RuntimeError(f"Cannot update a removed {type(self).__name__}.")

    def _require_kind(self) -> None:
        """Check that this typed handle's kind of content is shown. Lock held."""
        self._check_not_removed()
        if self._renderer is not type(self):
            raise RuntimeError(
                "This pane has different or empty content; use set_* to select its renderer."
            )

    def _update_message(self, updates: dict[str, Any]) -> _messages.ViewportPaneUpdateMessage:
        if self._refresh_controls:
            # The refresh barrier rides on the content itself, so coalescing
            # cannot drop a receipt or let an older image overtake it.
            updates = {
                **updates,
                "_refresh_revision": self._refresh_revision,
                "_refresh_controls": tuple(self._refresh_controls),
                "_refresh_requests": tuple(self._refresh_requests.values()),
            }
        return _messages.ViewportPaneUpdateMessage(
            page_id=self._panes._page_id, pane_id=self._pane_id, updates=updates
        )

    def _queue_update(self, updates: dict[str, Any]) -> None:
        self._panes._websock_interface.queue_message_or_raise(self._update_message(updates))

    def _set_prop(self, name: str, value: Any, *, setting: bool = False) -> None:
        """Publish one validated prop; a ``setting`` is also kept for ``update()``."""
        with self._panes._lock:
            if setting:
                self._require_kind()
            else:
                self._check_not_removed()
            if value == getattr(self._props, name):
                return
            self._queue_update({name: value})
            self._props = dataclasses.replace(self._props, **{name: value})
            if setting:
                self._settings[name] = value

    def _publish(
        self,
        renderer: type[PaneHandle],
        value: Any,
        settings: dict[str, Any] | None,
        loading: PaneLoading | None,
        frame: Mapping[str, Any] | None = None,
    ) -> None:
        """Prepare content outside the lock, then publish it unless the pane changed.

        ``settings`` None means ``update()``: new content for the renderer shown,
        or the cleared renderer restored with its settings. Otherwise the renderer
        is replaced. ``frame`` overrides settings for this content only, and
        ``loading`` None keeps the overlay.
        """
        panes = self._panes
        if loading is not None:
            loading = _validate_loading(loading)
        with panes._lock:
            self._check_not_removed()
            replace = settings is not None
            if settings is None:
                if self._renderer is renderer:
                    settings = self._settings
                elif self._renderer is PaneHandle and self._settings_renderer is renderer:
                    replace, settings = True, self._settings
                else:
                    raise RuntimeError(
                        "This pane has a different renderer; use set_* to switch back."
                    )
            generation, previous = self._generation, self._source
        fields, source = renderer._prepare(panes, value, {**settings, **(frame or {})}, previous)
        try:
            with panes._lock:
                self._check_not_removed()
                # A reused Viser route must still be the current one.
                if self._generation != generation or (
                    isinstance(source, _ViserRoute)
                    and source is previous
                    and source is not self._source
                ):
                    raise RuntimeError("Pane content changed during preparation.")
                props = self._props
                if replace:
                    props = renderer._props_type(
                        title=props.title,
                        visible=props.visible,
                        loading=props.loading if loading is None else loading,
                        **fields,
                    )
                    messages = [
                        renderer._message_type(
                            page_id=panes._page_id,
                            pane_id=self._pane_id,
                            placement="right",
                            relative_to=None,
                            equalize_group=(),
                            props=props,
                        )
                    ]
                    if self._refresh_controls:
                        messages.append(self._update_message({}))
                    panes._websock_interface.queue_messages_or_raise(messages)
                    self._generation += 1
                    self._renderer = renderer
                    if renderer is not PaneHandle:
                        self._settings, self._settings_renderer = settings, renderer
                else:
                    # A setting such as fit may have changed during preparation.
                    fields.update((k, v) for k, v in self._settings.items() if k in fields)
                    updates = {name: fields[name] for name in renderer._update_fields}
                    if loading is not None:
                        updates["loading"] = loading
                    self._queue_update(updates)
                    props = dataclasses.replace(
                        props, **fields, loading=props.loading if loading is None else loading
                    )
                replaced, self._props, self._source = self._source, props, source
        except BaseException:
            if source is not previous:
                _release(panes, source)
            raise
        if replaced is not source:
            _release(panes, replaced)
        renderer._published(value, settings)

    @property
    def pane_id(self) -> PaneId:
        """Stable identifier that keeps the pane's place in browser-saved layouts."""
        return PaneId(self._pane_id)

    @property
    def title(self) -> str:
        """Title in the pane's header."""
        self._check_not_removed()
        return self._props.title

    @title.setter
    def title(self, value: str) -> None:
        self._set_prop("title", _validate_title(value))

    @property
    def visible(self) -> bool:
        """Whether the pane is in its page's layout. A hidden pane keeps its renderer."""
        self._check_not_removed()
        return self._props.visible

    @visible.setter
    def visible(self, value: bool) -> None:
        self._set_prop("visible", _validate_visible(value))

    @property
    def loading(self) -> PaneLoading:
        """Loading overlay, which covers the content without unmounting it."""
        self._check_not_removed()
        return self._props.loading

    @loading.setter
    def loading(self, value: PaneLoading) -> None:
        self._set_prop("loading", _validate_loading(value))

    @property
    def has_viewers(self) -> bool:
        """Whether the pane is visible and a connected browser shows its page.

        Producers can skip routine work when False; content a viewer asked for
        should still be published.
        """
        page_id = self._panes._page_id
        return self.visible and any(
            client._websock_connection.delivery_scope() == page_id
            for client in self._panes._owner.clients.values()
        )

    def invalidate_on(self, *controls: Any) -> None:
        """Hide this pane in the browser as soon as a bound GUI input changes.

        The pane shows content again only once an update carries the receipt for
        the latest edit, so late results from an earlier selection never appear.
        The input's callback must clear stale content synchronously, and background
        work must drop obsolete results. Repeated calls add bindings.

        Args:
            controls: Live inputs of this server's shared GUI.
        """
        from ._gui_handles import GuiInputHandle

        owner = self._panes._owner
        for control in controls:
            if not isinstance(control, GuiInputHandle):
                raise TypeError("invalidate_on requires GUI input handles.")
            if control._impl.gui_api._owner is not owner or control._impl.removed:
                raise ValueError("refresh controls must be live shared inputs on this server.")
        with self._panes._lock:
            self._check_not_removed()
            bindings = {
                uuid: reference
                for uuid, reference in self._refresh_controls.items()
                if (bound := reference()) is not None and not bound._impl.removed
            }
            for control in controls:
                bindings[control._impl.uuid] = weakref.ref(control)
            previous, self._refresh_controls = self._refresh_controls, bindings
            try:
                self._queue_update({"_refresh_controls": tuple(bindings)})
            except BaseException:
                self._refresh_controls = previous
                raise

    def _ack_refresh(self, gui_uuid: str, request_id: str, client_id: int) -> None:
        with self._panes._lock:
            if self._removed or gui_uuid not in self._refresh_controls:
                return
            clients = self._panes._owner.clients
            if client_id not in clients:
                return
            # One receipt per connected client, so reconnects do not accumulate.
            self._refresh_requests = {
                key: value for key, value in self._refresh_requests.items() if key in clients
            }
            self._refresh_requests[client_id] = request_id
            self._refresh_revision += 1
            self._queue_update(dataclasses.asdict(self._props))

    def remove(self) -> None:
        """Remove this pane for good. Later reads and updates raise ``RuntimeError``."""
        panes = self._panes
        with panes._lock:
            if self._removed:
                warnings.warn(
                    f"Attempted to remove an already removed {type(self).__name__}.",
                    stacklevel=2,
                )
                return
            remaining = tuple(
                pane_id for pane_id in panes._handle_from_pane_id if pane_id != self._pane_id
            )
            panes._websock_interface.queue_messages_or_raise(
                (
                    _messages.ViewportPaneRemoveMessage(
                        page_id=panes._page_id, pane_id=self._pane_id
                    ),
                    panes._snapshot_message(remaining),
                )
            )
            self._removed = True
            del panes._handle_from_pane_id[self._pane_id]
            _release(panes, self._source)
            self._source = None

    def clear(self, *, loading: PaneLoading | None = None) -> None:
        """Release the content and show an empty pane.

        Releases image data, figures and Viser proxy routes, but not a Viser
        server you own. Preparation of earlier content can no longer publish.

        Args:
            loading: Loading overlay for the empty pane; None keeps the current one.
        """
        self._publish(PaneHandle, None, {}, loading)

    def set_image(
        self,
        image: np.ndarray,
        *,
        format: Literal["auto", "png", "jpeg"] = "auto",
        jpeg_quality: int | None = None,
        fit: ImageFit | None = None,
        loading: PaneLoading | None = None,
    ) -> None:
        """Show an image, replacing the pane's content.

        Args:
            image: RGB or RGBA array, as for :meth:`Panes.add_image`.
            format: Transport encoding, as for :meth:`Panes.add_image`.
            jpeg_quality: JPEG quality from 0 to 100; 85 by default.
            fit: How the image is sized; None follows the viewer's setting.
            loading: Loading overlay to show with it; None keeps the current one.
        """
        settings = ImagePaneHandle._validate(format, jpeg_quality, fit)
        self._publish(ImagePaneHandle, image, settings, loading)

    def set_video(
        self,
        source: Path | str,
        *,
        autoplay: bool = True,
        loop: bool = True,
        muted: bool = True,
        controls: bool = True,
        sync_group: str | None = None,
        fps: float | None = None,
        loading: PaneLoading | None = None,
    ) -> None:
        """Show a video, replacing the pane's content.

        Args:
            source: Local path or URL, as for :meth:`Panes.add_video`.
            autoplay: Start playing once loaded.
            loop: Restart at the end.
            muted: Mute the audio.
            controls: Show the playback bar.
            sync_group: Shared playback group, or None to play alone.
            fps: Source frame rate, which enables frame stepping.
            loading: Loading overlay to show with it; None keeps the current one.
        """
        settings = VideoPaneHandle._validate(autoplay, loop, muted, controls, sync_group, fps)
        self._publish(VideoPaneHandle, source, settings, loading)

    def set_matplotlib(self, figure: Any, *, loading: PaneLoading | None = None) -> None:
        """Show a Matplotlib figure, replacing the pane's content.

        Args:
            figure: Figure, as for :meth:`Panes.add_matplotlib`.
            loading: Loading overlay to show with it; None keeps the current one.
        """
        self._publish(MatplotlibPaneHandle, figure, {}, loading)

    def set_plotly(
        self,
        figure: go.Figure,
        *,
        config: Mapping[str, Any] | None = None,
        loading: PaneLoading | None = None,
    ) -> None:
        """Show a Plotly figure, replacing the pane's content.

        Args:
            figure: Figure, as for :meth:`Panes.add_plotly`.
            config: Plotly config, as for :meth:`Panes.add_plotly`.
            loading: Loading overlay to show with it; None keeps the current one.
        """
        self._publish(PlotlyPaneHandle, figure, PlotlyPaneHandle._validate(config), loading)

    def set_viser(
        self,
        target: str | Any,
        *,
        minimize_gui: bool = True,
        loading: PaneLoading | None = None,
    ) -> None:
        """Embed a Viser scene, replacing the pane's content.

        Args:
            target: Viser server or URL, as for :meth:`Panes.add_viser`.
            minimize_gui: Minimize a Viser server's own control panel.
            loading: Loading overlay to show with it; None keeps the current one.
        """
        self._publish(ViserPaneHandle, target, ViserPaneHandle._validate(minimize_gui), loading)


class ImagePaneHandle(PaneHandle):
    """An image pane."""

    _props_type = _messages.ViewportImageProps
    _message_type = _messages.ViewportImageMessage
    _update_fields = ("_data", "_format", "fit")

    @staticmethod
    def _validate(format: object, jpeg_quality: object, fit: object) -> dict[str, Any]:
        _validate_image_encoding_options(format, jpeg_quality)
        return {"format": format, "jpeg_quality": jpeg_quality, "fit": _validate_fit(fit)}

    @staticmethod
    def _prepare(
        panes: Panes, value: Any, settings: dict[str, Any], previous: Any
    ) -> tuple[dict[str, Any], Any]:
        snapshot, image_format, data = prepare_image(
            value, settings["format"], settings["jpeg_quality"]
        )
        return {"_data": data, "_format": image_format, "fit": settings["fit"]}, snapshot

    @property
    def image(self) -> np.ndarray:
        """A copy of the current image. Assigning calls :meth:`update`."""
        with self._panes._lock:
            self._require_kind()
            return self._source.copy()

    @image.setter
    def image(self, image: np.ndarray) -> None:
        self.update(image)

    @property
    def format(self) -> Literal["auto", "jpeg", "png"]:
        """Requested image encoding."""
        with self._panes._lock:
            self._require_kind()
            return self._settings["format"]

    @property
    def fit(self) -> ImageFit | None:
        """How the image is sized in its pane; None follows the viewer's own
        "Image fit" setting."""
        with self._panes._lock:
            self._require_kind()
            return self._props.fit

    @fit.setter
    def fit(self, value: ImageFit | None) -> None:
        self._set_prop("fit", _validate_fit(value), setting=True)

    def update(
        self,
        image: np.ndarray,
        *,
        loading: PaneLoading | None = None,
        jpeg_quality: int | None = None,
    ) -> None:
        """Replace the image, keeping the pane's settings.

        After :meth:`clear`, restores the image renderer with its previous settings.

        Args:
            image: RGB or RGBA array, as for :meth:`Panes.add_image`.
            loading: Loading overlay to show with the image; None keeps the
                current one, and False reveals the image in the same update.
            jpeg_quality: JPEG quality from 0 to 100 for this image only.
        """
        _validate_image_encoding_options("auto", jpeg_quality)
        frame = {} if jpeg_quality is None else {"jpeg_quality": jpeg_quality}
        self._publish(ImagePaneHandle, image, None, loading, frame)


class VideoPaneHandle(PaneHandle):
    """A browser-native video player. Media travels over HTTP, not the websocket."""

    _props_type = _messages.ViewportVideoProps
    _message_type = _messages.ViewportVideoMessage
    _update_fields = ("_url",)

    @staticmethod
    def _validate(
        autoplay: object,
        loop: object,
        muted: object,
        controls: object,
        sync_group: str | None,
        fps: float | None,
    ) -> dict[str, Any]:
        if any(type(value) is not bool for value in (autoplay, loop, muted, controls)):
            raise TypeError("autoplay, loop, muted and controls must be bools")
        return {
            "autoplay": autoplay,
            "loop": loop,
            "muted": muted,
            "controls": controls,
            "sync_group": _validate_video_group(sync_group),
            "fps": _validate_video_fps(fps),
        }

    @staticmethod
    def _prepare(
        panes: Panes, value: Any, settings: dict[str, Any], previous: Any
    ) -> tuple[dict[str, Any], Any]:
        return {"_url": _video_url(panes, value), **settings}, None

    @property
    def sync_group(self) -> str | None:
        """Shared playback group, or None for independent playback."""
        with self._panes._lock:
            self._require_kind()
            return self._props.sync_group

    @sync_group.setter
    def sync_group(self, value: str | None) -> None:
        self._set_prop("sync_group", _validate_video_group(value), setting=True)

    @property
    def fps(self) -> float | None:
        """Source frame rate for frame stepping; None disables frame stepping."""
        with self._panes._lock:
            self._require_kind()
            return self._props.fps

    @fps.setter
    def fps(self, value: float | None) -> None:
        self._set_prop("fps", _validate_video_fps(value), setting=True)

    def update(self, source: Path | str, *, loading: PaneLoading | None = None) -> None:
        """Replace the source, keeping the pane's settings.

        The same URL keeps the playback position; a different one starts a new
        player. After :meth:`clear`, restores the previous video settings.

        Args:
            source: Local path or URL, as for :meth:`Panes.add_video`.
            loading: Loading overlay to show with the video; None keeps the current one.
        """
        self._publish(VideoPaneHandle, source, None, loading)


class MatplotlibPaneHandle(PaneHandle):
    """A Matplotlib figure shown as SVG, exactly as ``savefig`` writes it.

    SVG rescales with the pane without a Python redraw. Leika holds the figure
    only weakly.
    """

    _props_type = _messages.ViewportMatplotlibProps
    _message_type = _messages.ViewportMatplotlibMessage
    _update_fields = ("_svg",)

    @staticmethod
    def _prepare(
        panes: Panes, value: Any, settings: dict[str, Any], previous: Any
    ) -> tuple[dict[str, Any], Any]:
        savefig = getattr(value, "savefig", None)
        if not callable(savefig):
            raise TypeError(
                "figure must be a matplotlib Figure (an object with a savefig method); "
                f"got {value!r}."
            )
        reference = weakref.ref(value)
        buffer = io.BytesIO()
        savefig(buffer, format="svg")
        return {"_svg": buffer.getvalue().decode("utf-8")}, reference

    @property
    def figure(self) -> Any:
        """The caller's figure, while it is alive. Assigning calls :meth:`update`."""
        with self._panes._lock:
            self._require_kind()
            figure = self._source()
        if figure is None:
            raise RuntimeError(
                "The caller-owned Matplotlib figure is no longer available; "
                "retain it or assign another figure."
            )
        return figure

    @figure.setter
    def figure(self, figure: Any) -> None:
        self.update(figure)

    def update(self, figure: Any, *, loading: PaneLoading | None = None) -> None:
        """Redraw the pane from a figure; passing the same, changed figure is normal.

        Args:
            figure: Figure, as for :meth:`Panes.add_matplotlib`.
            loading: Loading overlay to show with it; None keeps the current one.
        """
        self._publish(MatplotlibPaneHandle, figure, None, loading)


class PlotlyPaneHandle(PaneHandle):
    """An interactive Plotly pane, which keeps the figure's JSON, not the figure."""

    _props_type = _messages.ViewportPlotlyProps
    _message_type = _messages.ViewportPlotlyMessage
    _update_fields = ("_plotly_json_str",)

    @staticmethod
    def _validate(config: Mapping[str, Any] | None) -> dict[str, Any]:
        return {"config": plotly_config(config)}

    @staticmethod
    def _prepare(
        panes: Panes, value: Any, settings: dict[str, Any], previous: Any
    ) -> tuple[dict[str, Any], Any]:
        json_str = plotly_json(value, settings["config"])
        panes._owner._ensure_plotly_runtime()
        return {"_plotly_json_str": json_str, "_theme_templates": plotly_theme_templates()}, None

    @property
    def figure(self) -> go.Figure:
        """A new figure rebuilt from the one shown. Assigning calls :meth:`update`."""
        with self._panes._lock:
            self._require_kind()
            source = self._props._plotly_json_str
        return plotly_figure(source)

    @figure.setter
    def figure(self, figure: go.Figure) -> None:
        self.update(figure)

    def update(self, figure: go.Figure, *, loading: PaneLoading | None = None) -> None:
        """Replace the figure, keeping the pane's config.

        Args:
            figure: Figure, as for :meth:`Panes.add_plotly`.
            loading: Loading overlay to show with it; None keeps the current one.
        """
        self._publish(PlotlyPaneHandle, figure, None, loading)


class ViserPaneHandle(PaneHandle):
    """A pane embedding a Viser client."""

    _props_type = _messages.ViewportViserProps
    _message_type = _messages.ViewportViserMessage
    _update_fields = ("_url",)

    @staticmethod
    def _validate(minimize_gui: object) -> dict[str, Any]:
        if type(minimize_gui) is not bool:
            raise TypeError("minimize_gui must be a bool")
        return {"minimize_gui": minimize_gui}

    @staticmethod
    def _prepare(
        panes: Panes, value: Any, settings: dict[str, Any], previous: Any
    ) -> tuple[dict[str, Any], Any]:
        address = _viser_embed_target(value)
        if isinstance(address, str):
            return {"_url": address}, None
        if isinstance(previous, _ViserRoute) and previous.address == address:
            # The same server keeps its route, so the embedded client stays loaded.
            route = previous
        else:
            route = _ViserRoute(panes._websock_interface._viser_proxy.register(*address), address)
        return {"_url": route.path}, route

    @staticmethod
    def _published(value: Any, settings: dict[str, Any]) -> None:
        if settings["minimize_gui"] and not isinstance(value, str):
            _minimize_viser_gui(value)

    @property
    def url(self) -> str:
        """Same-origin proxy path for a Viser server, or the caller's URL, shown in the pane."""
        with self._panes._lock:
            self._require_kind()
            return self._props._url

    @property
    def port(self) -> int | None:
        """The Viser server's port, or None for a URL target."""
        with self._panes._lock:
            self._require_kind()
            source = self._source
        return source.address[1] if isinstance(source, _ViserRoute) else None

    def update(self, target: str | Any, *, loading: PaneLoading | None = None) -> None:
        """Point the pane at a Viser server or URL.

        Re-applies ``minimize_gui`` to a server, so passing the same server again
        minimizes a panel the viewer expanded.

        Args:
            target: Viser server or URL, as for :meth:`Panes.add_viser`.
            loading: Loading overlay to show with it; None keeps the current one.
        """
        self._publish(ViserPaneHandle, target, None, loading)


class _PaneAdder:
    """The ``add_*`` methods shared by a page's panes and its layout groups."""

    _panes: Panes

    def _place(self) -> tuple[Placement, str | None, tuple[str, ...]]:
        """Edge, anchor pane, and equally divided siblings for the next pane. Lock held."""
        raise NotImplementedError

    def _placed(self, handle: PaneHandle) -> None:
        """Track a pane this adder placed. Lock held."""

    def _add(
        self,
        handle_type: type[PaneHandle],
        value: Any,
        settings: dict[str, Any],
        pane_id: str | None,
        title: str,
        visible: bool,
        loading: PaneLoading,
    ) -> Any:
        panes = self._panes
        title = _validate_title(title)
        visible = _validate_visible(visible)
        loading = _validate_loading(loading)
        pane_id = str(uuid.uuid4()) if pane_id is None else validate_layout_id(pane_id, "Pane ID")
        fields, source = handle_type._prepare(panes, value, settings, None)
        try:
            with panes._lock:
                if pane_id in panes._handle_from_pane_id:
                    raise ValueError(f"Pane ID {pane_id!r} already exists.")
                edge, anchor, equalize_group = self._place()
                props = handle_type._props_type(
                    title=title, visible=visible, loading=loading, **fields
                )
                declaration: dict[str, Any] = dict(
                    page_id=panes._page_id,
                    pane_id=pane_id,
                    placement=edge,
                    relative_to=anchor,
                    equalize_group=equalize_group,
                )
                # Placement and content have separate lifecycles, so replacing
                # content never changes a new browser's placement order.
                panes._websock_interface.queue_messages_or_raise(
                    (
                        _messages.ViewportPaneMessage(
                            **declaration,
                            props=_messages.ViewportEmptyProps(title, visible, loading),
                        ),
                        handle_type._message_type(**declaration, props=props),
                        panes._snapshot_message((*panes._handle_from_pane_id, pane_id)),
                    )
                )
                handle = handle_type(panes, pane_id, handle_type, props, settings, source)
                panes._handle_from_pane_id[pane_id] = handle
                self._placed(handle)
        except BaseException:
            _release(panes, source)
            raise
        handle_type._published(value, settings)
        return handle

    def add_pane(
        self,
        *,
        pane_id: str | None = None,
        title: str = "",
        visible: bool = True,
        loading: PaneLoading = False,
    ) -> PaneHandle:
        """Add an empty pane, to fill later with the handle's ``set_*`` methods.

        Args:
            pane_id: Stable layout ID; a UUID by default.
            title: Header title.
            visible: Initial visibility.
            loading: Initial loading overlay.

        Returns:
            The pane's handle.
        """
        return self._add(PaneHandle, None, {}, pane_id, title, visible, loading)

    def add_image(
        self,
        image: np.ndarray,
        *,
        pane_id: str | None = None,
        title: str = "Image",
        format: Literal["auto", "png", "jpeg"] = "auto",
        jpeg_quality: int | None = None,
        fit: ImageFit | None = None,
        visible: bool = True,
        loading: PaneLoading = False,
    ) -> ImagePaneHandle:
        """Add an image pane.

        Args:
            image: RGB or RGBA array of shape (height, width, 3|4). Floats are read
                as 0 to 1 and integers as 0 to 255. The pane keeps a copy.
            pane_id: Stable layout ID; a UUID by default.
            title: Header title.
            format: Transport encoding; "auto" sends RGB as JPEG and RGBA as PNG.
            jpeg_quality: JPEG quality from 0 to 100; 85 by default.
            fit: How the image is sized in its pane; None follows the viewer's own
                "Image fit" setting.
            visible: Initial visibility.
            loading: Initial loading overlay.

        Returns:
            The pane's handle.
        """
        settings = ImagePaneHandle._validate(format, jpeg_quality, fit)
        return self._add(ImagePaneHandle, image, settings, pane_id, title, visible, loading)

    def add_matplotlib(
        self,
        figure: Any,
        *,
        pane_id: str | None = None,
        title: str = "Figure",
        visible: bool = True,
        loading: PaneLoading = False,
    ) -> MatplotlibPaneHandle:
        """Add a Matplotlib figure, shown as SVG.

        The SVG rescales crisply with the pane but has no hover, zoom or pan; use
        :meth:`add_plotly` for those. A figure with very many marks is better sent
        to :meth:`add_plotly` or rasterized into :meth:`add_image`.

        Args:
            figure: Figure to show, or any object with ``savefig``. Leika keeps only
                a weak reference, so keep your own to update it.
            pane_id: Stable layout ID; a UUID by default.
            title: Header title.
            visible: Initial visibility.
            loading: Initial loading overlay.

        Returns:
            The pane's handle.
        """
        return self._add(MatplotlibPaneHandle, figure, {}, pane_id, title, visible, loading)

    def add_plotly(
        self,
        figure: go.Figure,
        *,
        config: Mapping[str, Any] | None = None,
        pane_id: str | None = None,
        title: str = "Plotly",
        visible: bool = True,
        loading: PaneLoading = False,
    ) -> PlotlyPaneHandle:
        """Add an interactive Plotly figure that fills its pane. Requires ``plotly``.

        A figure without a template, or with Plotly's stock default, follows each
        viewer's light or dark theme; any other template is kept.

        Args:
            figure: Figure to show. The pane keeps its JSON, not the figure, so
                later edits need another :meth:`PlotlyPaneHandle.update`.
            config: Plotly config, such as ``{"displayModeBar": False}``; must be
                JSON-serializable.
            pane_id: Stable layout ID; a UUID by default.
            title: Header title.
            visible: Initial visibility.
            loading: Initial loading overlay.

        Returns:
            The pane's handle.
        """
        settings = PlotlyPaneHandle._validate(config)
        return self._add(PlotlyPaneHandle, figure, settings, pane_id, title, visible, loading)

    def add_video(
        self,
        source: Path | str,
        *,
        autoplay: bool = True,
        loop: bool = True,
        muted: bool = True,
        controls: bool = True,
        sync_group: str | None = None,
        fps: float | None = None,
        pane_id: str | None = None,
        title: str = "Video",
        visible: bool = True,
        loading: PaneLoading = False,
    ) -> VideoPaneHandle:
        """Add a browser-native video player.

        Autoplay needs muted audio, and offscreen players pause. Videos sharing a
        ``sync_group`` on the shown page play on one timeline per browser, which
        :meth:`GuiApi.add_video_controls` controls: the first member sets autoplay
        and looping, and the longest clip sets the duration.

        Args:
            source: Local ``Path``, served through :meth:`Server.register_http_asset`
                (64 MiB per file, 128 MiB in all), or an absolute HTTP(S) or
                root-relative URL.
            autoplay: Start playing once loaded.
            loop: Restart at the end.
            muted: Mute the audio.
            controls: Show the playback bar.
            sync_group: Shared playback group, or None to play alone.
            fps: Source frame rate, which enables frame stepping; give every member
                of a group the same rate.
            pane_id: Stable layout ID; a UUID by default.
            title: Header title.
            visible: Initial visibility.
            loading: Initial loading overlay.

        Returns:
            The pane's handle.
        """
        settings = VideoPaneHandle._validate(autoplay, loop, muted, controls, sync_group, fps)
        return self._add(VideoPaneHandle, source, settings, pane_id, title, visible, loading)

    def add_viser(
        self,
        target: str | Any,
        *,
        pane_id: str | None = None,
        title: str = "viser",
        visible: bool = True,
        loading: PaneLoading = False,
        minimize_gui: bool = True,
    ) -> ViserPaneHandle:
        """Add a pane embedding a live Viser scene, which follows Leika's theme.

        Leika proxies a Viser server through its own origin and password, so a
        tunnel or SSH forward needs only Leika's port; bind Viser to
        ``127.0.0.1``, since password-protected workspaces refuse one listening
        elsewhere. Viser's own share requests are blocked, and you still own and
        stop the Viser server. A URL target is embedded directly, under its own
        access policy; browsers block ``http://`` embeds in an ``https://`` page.
        Build controls with ``server.gui`` and change the scene in their callbacks::

            viser_server = viser.ViserServer(host="127.0.0.1")
            server.panes.add_viser(viser_server)

        Args:
            target: A ``viser.ViserServer``, or any object with ``get_port()`` and
                ``get_host()``, or an absolute http(s) URL of a Viser client.
            pane_id: Stable layout ID; a UUID by default.
            title: Header title.
            visible: Initial visibility.
            loading: Initial loading overlay.
            minimize_gui: Dock a Viser server's own control panel to the right edge
                and minimize it, on Viser versions with ``gui.main_panel``.

        Returns:
            The pane's handle.
        """
        settings = ViserPaneHandle._validate(minimize_gui)
        return self._add(ViserPaneHandle, target, settings, pane_id, title, visible, loading)


class PaneGroup(_PaneAdder):
    """Adds panes along a row or column that it divides equally.

    Returned by :meth:`Panes.add_row` and :meth:`Panes.add_column`. It shapes
    only where its panes first appear: a browser's saved layout still wins.
    """

    def __init__(
        self,
        panes: Panes,
        axis: Literal["row", "column"],
        placement: Placement,
        relative_to: str | None,
    ) -> None:
        self._panes = panes
        self._axis = axis
        self._placement: Placement = placement
        self._relative_to = relative_to
        self._members: list[weakref.ReferenceType[PaneHandle]] = []

    def _place(self) -> tuple[Placement, str | None, tuple[str, ...]]:
        panes = self._panes
        # By identity, so a new pane reusing a removed member's ID is not adopted.
        members = [
            handle
            for reference in self._members
            if (handle := reference()) is not None
            and panes._handle_from_pane_id.get(handle.pane_id) is handle
        ]
        self._members = [weakref.ref(handle) for handle in members]
        visible = [handle.pane_id for handle in members if handle._props.visible]
        if visible:
            return ("right" if self._axis == "row" else "bottom"), visible[-1], tuple(visible)
        # With no visible member, place like a first pane. The group's own anchor
        # may be gone too, such as a grid column's top pane.
        if panes._is_visible(self._relative_to):
            return self._placement, self._relative_to, ()
        return self._placement, panes._latest_visible_pane_id(), ()

    def _placed(self, handle: PaneHandle) -> None:
        self._members.append(weakref.ref(handle))


class PaneGrid(_PaneAdder):
    """Adds panes left to right and top to bottom into an equally divided grid.

    Returned by :meth:`Panes.add_grid`. Like :class:`PaneGroup`, it shapes only
    where its panes first appear.
    """

    def __init__(self, panes: Panes, columns: int, relative_to: str | None) -> None:
        self._panes = panes
        self._columns = columns
        self._row = PaneGroup(panes, "row", "right", relative_to)
        self._column_groups: list[PaneGroup] = []
        self._count = 0

    def _next_group(self) -> PaneGroup:
        """The top row while it fills, then the column the next pane wraps onto."""
        if self._count < self._columns:
            return self._row
        return self._column_groups[self._count % self._columns]

    def _place(self) -> tuple[Placement, str | None, tuple[str, ...]]:
        return self._next_group()._place()

    def _placed(self, handle: PaneHandle) -> None:
        group = self._next_group()
        group._placed(handle)
        if group is self._row:
            # A top-row pane seeds its column, so panes beneath it divide the
            # column equally with it.
            column = PaneGroup(self._panes, "column", "bottom", handle.pane_id)
            column._placed(handle)
            self._column_groups.append(column)
        self._count += 1
        if self._count >= 2 * self._columns:
            self._count = self._columns


class Panes(_PaneAdder):
    """Adds image, Matplotlib, Plotly, video and Viser panes to one page.

    Each new pane splits off the right of the latest visible one, unless the
    browser has a saved layout for it. :meth:`add_row`, :meth:`add_column` and
    :meth:`add_grid` divide space equally instead. ``pane_id`` gives a pane a
    stable place in the browser's saved layout across restarts, and ``loading``
    an overlay: True shows the indicator, and a string adds status text.
    """

    def __init__(self, owner: Server, page_id: str) -> None:
        self._owner = owner
        self._page_id = page_id
        self._panes = self
        self._lock = threading.RLock()
        self._websock_interface = owner._websock_server
        self._handle_from_pane_id: dict[str, PaneHandle] = {}

    def _place(self) -> tuple[Placement, str | None, tuple[str, ...]]:
        return "right", self._latest_visible_pane_id(), ()

    def _is_visible(self, pane_id: str | None) -> bool:
        handle = None if pane_id is None else self._handle_from_pane_id.get(pane_id)
        return handle is not None and handle._props.visible

    def _anchor(self, relative_to: str | None) -> str | None:
        """A group's anchor: None, or a visible pane on this page."""
        if relative_to is None:
            return None
        relative_to = validate_layout_id(relative_to, "relative_to")
        with self._lock:
            if not self._is_visible(relative_to):
                raise ValueError(f"Unknown or hidden relative pane ID: {relative_to!r}.")
        return relative_to

    def _latest_visible_pane_id(self) -> str | None:
        """The pane a new pane splits off by default. Lock held."""
        for pane_id, handle in reversed(self._handle_from_pane_id.items()):
            if handle._props.visible:
                return pane_id
        return None

    def _ack_refresh(self, gui_uuid: str, request_id: str, client_id: int) -> None:
        """Settle a browser's refresh edit on every pane bound to that input."""
        with self._lock:
            for handle in tuple(self._handle_from_pane_id.values()):
                handle._ack_refresh(gui_uuid, request_id, client_id)

    def _snapshot_message(
        self, pane_ids: tuple[str, ...] | None = None
    ) -> _messages.ViewportPaneSnapshotMessage:
        """The page's authoritative pane IDs, which browsers reconcile layouts with."""
        return _messages.ViewportPaneSnapshotMessage(
            page_id=self._page_id,
            pane_ids=tuple(self._handle_from_pane_id) if pane_ids is None else pane_ids,
        )

    def add_row(
        self, *, relative_to: str | None = None, placement: Placement = "right"
    ) -> PaneGroup:
        """Return a group that places its panes side by side with equal widths.

        Args:
            relative_to: Visible pane on this page that the group's first pane
                splits off; the latest visible pane by default.
            placement: Edge of ``relative_to`` that the first pane takes, so
                ``"bottom"`` builds the row beneath it.

        Returns:
            The group, whose ``add_*`` methods add its panes.
        """
        return PaneGroup(self, "row", _validate_placement(placement), self._anchor(relative_to))

    def add_column(
        self, *, relative_to: str | None = None, placement: Placement = "bottom"
    ) -> PaneGroup:
        """Return a group that stacks its panes with equal heights.

        Args:
            relative_to: Visible pane on this page that the group's first pane
                splits off; the latest visible pane by default.
            placement: Edge of ``relative_to`` that the first pane takes.

        Returns:
            The group, whose ``add_*`` methods add its panes.
        """
        return PaneGroup(self, "column", _validate_placement(placement), self._anchor(relative_to))

    def add_grid(self, *, columns: int = 2, relative_to: str | None = None) -> PaneGrid:
        """Return a grid that fills rows of ``columns`` equal panes, top to bottom.

        Args:
            columns: Panes per row.
            relative_to: Visible pane on this page that the grid's first pane
                splits off to the right of; the latest visible pane by default.

        Returns:
            The grid, whose ``add_*`` methods add its panes.
        """
        validate_positive_integer(columns, "columns")
        return PaneGrid(self, columns, self._anchor(relative_to))
