"""Wire messages: the one Message base, its codec, and every message type.

The browser's TypeScript types are generated from these dataclasses; see
``_transport/_typescript.py``.
"""

from __future__ import annotations

import dataclasses
import functools
import math
from types import UnionType
from typing import Any, Callable, ClassVar, Dict, Iterator, Optional, Tuple, Union, cast

import msgspec.msgpack
import numpy as np
from typing_extensions import Literal, TypeAlias, get_args, get_origin, get_type_hints, override

KeyModifier = Literal[
    "cmd/ctrl",
    "alt",
    "shift",
    "cmd/ctrl+alt",
    "cmd/ctrl+shift",
    "alt+shift",
    "cmd/ctrl+alt+shift",
]
"""Modifiers held with a hotkey, joined by ``"+"`` in the order ``cmd/ctrl``,
``alt``, ``shift``; the runtime also accepts other orders. ``cmd/ctrl`` is Cmd
on macOS and Ctrl elsewhere."""

_KEY_MODIFIER_CANONICAL_ORDER: Tuple[str, ...] = ("cmd/ctrl", "alt", "shift")


def _normalize_key_modifier(modifier: Optional[str]) -> Optional[KeyModifier]:
    """Validate a :data:`KeyModifier` in any order and return it in canonical
    order; ``None`` and ``""`` mean no modifier."""
    if modifier in (None, ""):
        return None
    parts = modifier.split("+")
    unknown = set(parts).difference(_KEY_MODIFIER_CANONICAL_ORDER)
    if unknown:
        raise ValueError(
            f"Unknown modifier(s) in {modifier!r}: {sorted(unknown)!r}. "
            f"Valid modifiers: {sorted(_KEY_MODIFIER_CANONICAL_ORDER)!r}."
        )
    if len(parts) != len(set(parts)):
        duplicates = sorted({part for part in parts if parts.count(part) > 1})
        raise ValueError(f"Duplicate modifier(s) in {modifier!r}: {duplicates!r}.")
    return cast(KeyModifier, "+".join(m for m in _KEY_MODIFIER_CANONICAL_ORDER if m in parts))


HotkeyKey = Literal[
    # Letters.
    "A",
    "B",
    "C",
    "D",
    "E",
    "F",
    "G",
    "H",
    "I",
    "J",
    "K",
    "L",
    "M",
    "N",
    "O",
    "P",
    "Q",
    "R",
    "S",
    "T",
    "U",
    "V",
    "W",
    "X",
    "Y",
    "Z",
    # Digits.
    "0",
    "1",
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "8",
    "9",
    # Special keys.
    "space",
    "enter",
    "escape",
    "tab",
    "backspace",
    "delete",
    "insert",
    "home",
    "end",
    "pageup",
    "pagedown",
    "arrowup",
    "arrowdown",
    "arrowleft",
    "arrowright",
]
"""A key for hotkey bindings."""


@dataclasses.dataclass(frozen=True)
class GuiSliderMark:
    value: float
    label: Optional[str]


TagLiteral = Literal["GuiComponentMessage"]

EntityType: TypeAlias = Literal[
    "gui", "command", "notification", "page", "viewport", "viewport-content"
]
"""Kinds of removable entities in the protocol."""

LifecyclePhase: TypeAlias = Literal["create", "update_dict", "update_simple", "remove"]
"""Phase of an entity message; :meth:`Message.redundancy_key` says how each
coalesces. Removing an entity purges its updates."""

EntityIdField: TypeAlias = Literal["uuid", "page_id", "pane_id"]
"""Dataclass field carrying all or part of an entity ID."""

FileDisposition: TypeAlias = Literal["save", "link", "preview", "warm", "reload"]
"""What the browser does with a received file: ``save`` it, offer a ``link``
in a notification, ``preview`` it in a dialog, hold it (``warm``) for a preview
button's coming press, or ``reload`` it into the dialog already showing it,
dropping it if that dialog has closed."""


@dataclasses.dataclass(frozen=True)
class EntityLifecycle:
    """Where a message class sits in an entity's lifecycle, which drives
    coalescing and garbage collection; given as the ``entity=`` class argument."""

    type: EntityType
    phase: LifecyclePhase
    id_field: EntityIdField | Tuple[EntityIdField, ...]
    """Field, or fields for page-scoped entities, that identify the entity."""


class Message:
    """Base of every wire message. Concrete messages are dataclasses whose
    fields are the wire schema; the class name is the ``type`` discriminant."""

    _tags: ClassVar[Tuple[TagLiteral, ...]] = ()
    _entity: ClassVar[Optional[EntityLifecycle]] = None
    lifecycle_phase: ClassVar[Optional[LifecyclePhase]] = None

    def __init_subclass__(
        cls,
        tag: Optional[TagLiteral] = None,
        entity: Optional[EntityLifecycle] = None,
    ) -> None:
        """Add ``tag`` to the generated TypeScript tag unions, and place the
        class in ``entity``'s lifecycle."""
        super().__init_subclass__()
        if tag is not None:
            cls._tags = (*cls._tags, tag)
        if entity is not None:
            cls._entity, cls.lifecycle_phase = entity, entity.phase

    def lifecycle_entity(self) -> tuple[str, object] | None:
        """The ``(entity type, identity)`` this message creates, updates or removes."""
        entity = self._entity
        if entity is None:
            return None
        if isinstance(entity.id_field, str):
            return entity.type, getattr(self, entity.id_field)
        return entity.type, tuple(getattr(self, field) for field in entity.id_field)

    def redundancy_key(self) -> str | None:
        """Key under which a newer queued message replaces an older one.

        ``create`` and ``remove`` share a key, so either supersedes the other;
        ``update_dict`` coalesces per set of updated properties, and
        ``update_simple`` per message type. Other messages never coalesce
        unless they override this.
        """
        entity = self.lifecycle_entity()
        if entity is None:
            return None
        entity_type, entity_id = entity
        entity_key = repr(entity_id) if isinstance(entity_id, tuple) else str(entity_id)
        if self.lifecycle_phase in ("create", "remove"):
            return f"{entity_type}:{entity_key}:create-or-remove"
        if self.lifecycle_phase == "update_dict":
            updates = cast(Dict[str, Any], getattr(self, "updates"))
            return f"{entity_type}:{entity_key}:update:{','.join(sorted(updates))}"
        return f"{entity_type}:{entity_key}:update:{type(self).__name__}"

    def purge_entities(self) -> tuple[tuple[str, object], ...]:
        """Entities whose queued and retained messages this one makes obsolete."""
        entity = self.lifecycle_entity()
        return (entity,) if entity is not None and self.lifecycle_phase == "remove" else ()

    def delivery_scope(self) -> str | None:
        """Retained scope, such as a page, whose subscribers alone receive this
        message; None sends it to every client."""
        return None

    def encode(self) -> bytes:
        """Check every field against its annotation and encode the message."""
        check_wire_types(self)
        return _ENCODER.encode(
            {
                "type": type(self).__name__,
                **{name: getattr(self, name) for name, _ in _wire_fields(type(self))},
            }
        )


def _encode_numpy_scalar(value: object) -> object:
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"unsupported protocol value: {type(value).__name__}")


_ENCODER = msgspec.msgpack.Encoder(enc_hook=_encode_numpy_scalar)


@functools.cache
def _wire_fields(cls: type) -> tuple[tuple[str, Any], ...]:
    """A dataclass's wire fields with their resolved annotations, in order."""
    hints = get_type_hints(cls)
    return tuple((field.name, hints[field.name]) for field in dataclasses.fields(cls))


def check_wire_types(record: object, checked: object = None) -> None:
    """Check each field of a wire dataclass against its annotation, except a
    field holding the very object it holds in ``checked``, an already checked
    record of the same type."""
    if type(checked) is not type(record):
        checked = None
    for name, check in _field_checks(type(record), False).items():
        value = getattr(record, name)
        if checked is not None and value is getattr(checked, name):
            continue
        try:
            check(value)
        except TypeError as error:
            raise TypeError(f"{type(record).__name__}.{name}: {error}") from None


def _record_from_wire(cls: type, mapping: dict[str, Any]) -> Any:
    return _wire_check(cls, True)(mapping)


@functools.cache
def _field_checks(cls: type, inbound: bool) -> dict[str, Callable[[Any], Any]]:
    """A wire dataclass's field checks, by field name, in order."""
    return {name: _wire_check(annotation, inbound) for name, annotation in _wire_fields(cls)}


def _type_error(annotation: object, value: object) -> TypeError:
    return TypeError(f"expected {annotation!r}, got {type(value).__name__}")


@functools.cache
def _wire_check(annotation: Any, inbound: bool) -> Callable[[Any], Any]:
    """The check of one value against its wire annotation, which returns the
    value; inbound, it also rebuilds the value from decoded MessagePack, whose
    arrays become tuples. Built once per annotation, as messages are checked
    on every update.

    Scalars are exact: a bool is not an int. Outbound, numpy scalars stand in
    for Python numbers; inbound, an integer fills a float field. ``Any`` values
    stay dynamic: handlers validate each property update.
    """

    def fail(value: Any) -> Any:
        raise _type_error(annotation, value)

    if annotation is Any:
        return lambda value: value
    if annotation is int or annotation is float:
        exact = (int,) if annotation is int else (int, float)
        if inbound:
            convert = float if annotation is float else int
            # An int is already exact, so int() returns it unchanged.
            return lambda value: convert(value) if type(value) in exact else fail(value)
        numbers = (int, np.integer) if annotation is int else (int, float, np.integer, np.floating)
        return lambda value: (
            value
            if type(value) in exact or (isinstance(value, numbers) and not isinstance(value, bool))
            else fail(value)
        )
    if annotation in (type(None), bool, str, bytes):
        return lambda value: value if type(value) is annotation else fail(value)
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is Union or origin is UnionType:
        # An exact type, such as None in an Optional, is checked first and
        # without raising: no other option accepts or converts its values.
        exact = tuple(option for option in args if option in (type(None), bool, str, bytes))
        options = tuple(_wire_check(option, inbound) for option in args if option not in exact)

        def check_union(value: Any) -> Any:
            if type(value) in exact:
                return value
            for option in options:
                try:
                    return option(value)
                except TypeError:
                    pass
            return fail(value)

        return check_union
    if origin is Literal:
        allowed = frozenset((type(option), option) for option in args)

        def check_literal(value: Any) -> Any:
            try:
                known = (type(value), value) in allowed
            except TypeError:  # Unhashable, so no option.
                known = False
            return value if known else fail(value)

        return check_literal
    if origin is tuple:
        sequence = list if inbound else tuple
        if len(args) == 2 and args[1] is Ellipsis:
            check_item = _wire_check(args[0], inbound)
            return lambda value: (
                tuple(map(check_item, value)) if type(value) is sequence else fail(value)
            )
        checks = tuple(_wire_check(arg, inbound) for arg in args)

        def check_items(value: Any) -> Any:
            if type(value) is not sequence:
                return fail(value)
            if len(value) != len(checks):
                raise TypeError(f"expected {annotation!r} with {len(args)} items, got {len(value)}")
            return tuple(check(item) for check, item in zip(checks, value))

        return check_items
    if origin is dict:
        check_key, check_value = _wire_check(args[0], inbound), _wire_check(args[1], inbound)
        return lambda value: (
            {check_key(key): check_value(item) for key, item in value.items()}
            if type(value) is dict
            else fail(value)
        )
    if dataclasses.is_dataclass(annotation):
        cls = cast(type, annotation)

        def check_record(value: Any) -> Any:
            if type(value) is not cls:
                return fail(value)
            check_wire_types(value)
            return value

        def build(value: Any) -> Any:
            if type(value) is not dict:
                return fail(value)
            fields = _field_checks(cls, True)
            unknown = value.keys() - fields.keys()
            if unknown:
                raise TypeError(f"unexpected field(s) for {cls.__name__}: {sorted(unknown)!r}")
            return cls(**{key: fields[key](item) for key, item in value.items()})

        return build if inbound else check_record

    def unsupported(value: Any) -> Any:
        raise TypeError(f"unsupported protocol annotation: {annotation!r}")

    return unsupported


# Bounds on what one decoded browser message may contain, beyond the
# transport's 4 MiB frame limit.
_DECODED_NODE_LIMIT = 100_000
_DECODED_DEPTH_LIMIT = 64
_DECODED_PAYLOAD_BYTES_LIMIT = 4 * 1024 * 1024
_JAVASCRIPT_SAFE_INTEGER_MAX = (1 << 53) - 1


def _check_decoded_shape(value: object) -> None:
    """Bound decoded amplification and reject values outside JSON plus bytes."""
    nodes = 1
    payload_bytes = 0
    stack: list[tuple[object, int]] = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        if depth > _DECODED_DEPTH_LIMIT:
            raise ValueError("decoded protocol message is nested too deeply")
        if type(item) is dict or type(item) is list:
            # Children count before they are stacked, so a container too large
            # is refused before it costs memory.
            nodes += len(item) * (2 if type(item) is dict else 1)
            if nodes > _DECODED_NODE_LIMIT:
                raise ValueError("decoded protocol message contains too many values")
        if item is None or type(item) is bool:
            pass
        elif type(item) is str:
            payload_bytes += len(item.encode("utf-8"))
        elif type(item) is int:
            if abs(item) > _JAVASCRIPT_SAFE_INTEGER_MAX:
                raise ValueError("protocol integers must be JavaScript-safe")
        elif type(item) is float:
            if not math.isfinite(item):
                raise ValueError("protocol numbers must be finite")
        elif type(item) is bytes:
            payload_bytes += len(item)
        elif type(item) is dict:
            if any(type(key) is not str for key in item):
                raise TypeError("decoded protocol mapping keys must be strings")
            stack.extend((key, depth + 1) for key in item)
            stack.extend((child, depth + 1) for child in item.values())
        elif type(item) is list:
            stack.extend((child, depth + 1) for child in item)
        else:
            raise TypeError(f"unsupported decoded protocol value: {type(item).__name__}")
        if payload_bytes > _DECODED_PAYLOAD_BYTES_LIMIT:
            raise ValueError("decoded protocol string and binary payload is too large")


def decode_message(data: bytes) -> Message:
    """Decode and validate one message sent by a browser."""
    mapping = msgspec.msgpack.decode(data)
    _check_decoded_shape(mapping)
    if type(mapping) is not dict:
        raise TypeError("protocol message must decode to a mapping")
    name = mapping.pop("type", None)
    message_type = MESSAGE_TYPES.get(name) if type(name) is str else None
    if message_type is None:
        raise TypeError(f"unknown protocol message type: {name!r}")
    return _record_from_wire(message_type, mapping)


@dataclasses.dataclass
class _CreateGuiComponentMessage(
    Message,
    tag="GuiComponentMessage",
    entity=EntityLifecycle("gui", "create", "uuid"),
):
    uuid: str


GUI_COMPONENT_MESSAGES: Dict[type, Any] = {}
"""Each panel control's creation message, by the control's props type."""


def _component_message(props: type, value: Any = None) -> Any:
    """Declare the message that creates a panel control in its container:
    ``Gui<Name>Message`` for ``Gui<Name>Props``, with a ``value`` field when
    the control's value is synchronized."""
    fields: list[tuple[str, Any]] = [("container_uuid", str), ("props", props)]
    if value is not None:
        fields.insert(0, ("value", value))
    name = props.__name__.removesuffix("Props") + "Message"
    message = dataclasses.make_dataclass(
        name, fields, bases=(_CreateGuiComponentMessage,), namespace={"__module__": __name__}
    )
    message.__doc__ = None  # Not the generated signature, in the TypeScript.
    GUI_COMPONENT_MESSAGES[props] = message
    return message


@dataclasses.dataclass
class GuiRemoveMessage(
    Message,
    entity=EntityLifecycle("gui", "remove", "uuid"),
):
    """Remove one GUI element or tab, and every descendant it lists, atomically."""

    uuid: str
    removed_uuids: Tuple[str, ...] = ()
    """Every descendant, tabs included, so the browser needs no tree walk."""

    @override
    def purge_entities(self) -> tuple[tuple[str, object], ...]:
        return (("gui", self.uuid), *(("gui", uuid) for uuid in self.removed_uuids))


@dataclasses.dataclass
class PlotlyRuntimeMessage(Message):
    """Where the server serves Plotly's browser runtime, which a client loads
    when it first draws a plot."""

    url: str


@dataclasses.dataclass
class NotificationShowMessage(Message, entity=EntityLifecycle("notification", "create", "uuid")):
    """Show a notification."""

    uuid: str
    props: NotificationProps


@dataclasses.dataclass
class NotificationUpdateMessage(
    Message, entity=EntityLifecycle("notification", "update_simple", "uuid")
):
    """Update a notification, with its full props."""

    uuid: str
    props: NotificationProps


@dataclasses.dataclass
class NotificationProps:
    title: str
    body: str
    loading: bool
    with_close_button: bool
    auto_close_seconds: Union[float, None]
    """Seconds until it closes itself, or None to stay until closed."""


@dataclasses.dataclass
class RemoveNotificationMessage(Message, entity=EntityLifecycle("notification", "remove", "uuid")):
    """Remove a specific notification."""

    uuid: str


def _default(value: Any) -> Any:
    """A GUI props default that leaves no class attribute behind: handles
    subclass their props for typing, and a class attribute would shadow the
    live props they read."""
    return dataclasses.field(default_factory=lambda: value)


ButtonColor = Literal["default", "inverse"]
"""The two roles a button or toggle can take."""


@dataclasses.dataclass(kw_only=True)
class GuiLayoutProps:
    """Props every panel control has. Controls are built by name, and their
    options default as the ``add_*`` methods document."""

    order: float
    visible: bool = _default(True)


@dataclasses.dataclass(kw_only=True)
class GuiBaseProps(GuiLayoutProps):
    """Props shared by GUI inputs."""

    label: Optional[str] = _default(None)
    """Row label, or None for a control, such as a button, that fills its row."""
    hint: Optional[str] = _default(None)
    disabled: bool = _default(False)


@dataclasses.dataclass
class GuiFolderProps(GuiLayoutProps):
    label: Optional[str]
    """Title of the folder's toggle pill, or None for rows grouped without
    pill or outline."""
    expand_by_default: bool
    """Whether the folder is open; a change opens or closes it in every open
    browser, and a viewer can still toggle it."""
    popup: bool
    """Whether the folder is one row whose children open in a popout."""


GuiFolderMessage = _component_message(GuiFolderProps)


@dataclasses.dataclass
class GuiFormProps(GuiLayoutProps):
    label: Optional[str]
    """Row label, or None for a row the trigger fills. Ignored when ``mini``."""
    mini: bool
    """Whether the form wraps one field, drawn as that field's row with a send
    button, instead of opening a popout."""


GuiFormMessage = _component_message(GuiFormProps)


@dataclasses.dataclass
class GuiFormResetMessage(Message):
    """Sent client->server when the user presses a form's Reset."""

    uuid: str


@dataclasses.dataclass
class GuiFormSubmitMessage(Message, entity=EntityLifecycle("gui", "update_simple", "uuid")):
    """A form submission, in both directions.

    A browser sends it on submit; the server runs ``on_submit`` and broadcasts
    it, as it does after :meth:`GuiFormHandle.submit_form`, and browsers then
    close the form's popout."""

    uuid: str


@dataclasses.dataclass
class GuiHtmlProps(GuiLayoutProps):
    content: str


GuiHtmlMessage = _component_message(GuiHtmlProps)

PlaybackAction = Literal["play", "pause", "seek", "step", "speed", "loop"]


@dataclasses.dataclass
class GuiPlaybackProps(GuiLayoutProps):
    label: str | None
    disabled: bool
    time: float
    """Current time in seconds, published by the application."""
    duration: float
    """Timeline extent in seconds; zero disables transport controls."""
    playing: bool
    speed: float
    loop: bool
    fps: float | None
    """Optional frame rate for frame-sized seeking and stepping."""
    buffering: bool
    """Application is preparing content; controls remain responsive."""


GuiPlaybackMessage = _component_message(GuiPlaybackProps)


@dataclasses.dataclass
class GuiPlaybackCommandMessage(Message):
    uuid: str
    action: PlaybackAction
    value: float


@dataclasses.dataclass
class GuiVideoControlsProps(GuiLayoutProps):
    label: str | None
    """Row label; labeled controls use the compact layout."""
    sync_group: str
    """Playback group driven, in each browser independently."""
    _timeline: bool = _default(False)
    """(Private) Whether browsers report their timeline, as they do while the
    handle has a timeline callback."""


GuiVideoControlsMessage = _component_message(GuiVideoControlsProps)


@dataclasses.dataclass
class GuiVideoTimelineMessage(Message):
    """Sent client -> server: one browser's timeline for a video group."""

    uuid: str
    time: float
    """Media time in seconds of the frame the group's leading video presented."""
    duration: float
    playing: bool
    rate: float
    loop: bool
    changed: bool
    """Whether the browser's timeline changed, rather than playback presenting
    its next frame."""


@dataclasses.dataclass
class GuiDividerProps(GuiLayoutProps):
    pass


GuiDividerMessage = _component_message(GuiDividerProps)


@dataclasses.dataclass
class GuiProgressBarProps(GuiLayoutProps):
    value: float
    """Percentage, from 0 to 100."""
    animated: bool


GuiProgressBarMessage = _component_message(GuiProgressBarProps)


@dataclasses.dataclass
class GuiPlotlyProps(GuiLayoutProps):
    _plotly_json_str: str
    """(Private) The figure as JSON."""
    _theme_templates: str
    """JSON "light" and "dark" templates for a figure without its own."""
    aspect: float
    """Width over height."""


GuiPlotlyMessage = _component_message(GuiPlotlyProps)


@dataclasses.dataclass
class GuiImageProps(GuiLayoutProps):
    label: Optional[str]
    _data: bytes
    """(Private) Encoded image bytes, in ``_format``."""
    _format: Literal["jpeg", "png"]
    _width: int
    """(Private) Pixel width, which with ``_height`` reserves the image's
    shape before the browser decodes it."""
    _height: int
    """(Private) Pixel height."""


GuiImageMessage = _component_message(GuiImageProps)


@dataclasses.dataclass
class GuiTabGroupProps(GuiLayoutProps):
    pass


GuiTabGroupMessage = _component_message(GuiTabGroupProps)


@dataclasses.dataclass
class GuiTabProps:
    label: str
    _icon_html: Optional[str] = _default(None)
    """(Private) Icon HTML."""


@dataclasses.dataclass
class GuiTabMessage(
    Message,
    entity=EntityLifecycle("gui", "create", "uuid"),
):
    """Declare one tab of a group, before any of its children.

    Tabs have a lifecycle of their own, so every replay prefix is valid and
    tabs keep their order."""

    uuid: str
    group_uuid: str
    props: GuiTabProps


@dataclasses.dataclass
class GuiTabUpdateMessage(
    Message,
    entity=EntityLifecycle("gui", "update_simple", "uuid"),
):
    """Update a declared tab's props."""

    uuid: str
    group_uuid: str
    props: GuiTabProps


@dataclasses.dataclass
class GuiModalMessage(
    Message,
    entity=EntityLifecycle("gui", "create", "uuid"),
):
    """A modal, which closes through ``GuiRemoveMessage`` like any container."""

    order: float
    uuid: str
    title: str


@dataclasses.dataclass
class GuiCloseModalMessage(Message):
    """Sent client -> server when a viewer dismisses a modal."""

    uuid: str


@dataclasses.dataclass
class GuiButtonProps(GuiBaseProps):
    text: str
    """Text on the button's face; ``label`` names its row."""
    color: ButtonColor = _default("default")
    _icon_html: Optional[str] = _default(None)
    """(Private) Icon HTML."""
    _hold_callback_freqs: Tuple[float, ...] = _default(())
    """(Private) Frequencies, in Hz, of hold callbacks."""
    _prefetch: bool = _default(False)
    """(Private) Whether a file button asks for its file when it scrolls into
    view (``GuiPreviewWarmMessage``)."""
    _busy: bool = _default(False)
    """(Private) Whether a file button is producing its file; drawn as disabled."""
    _preview_filename: Optional[str] = _default(None)
    """(Private) A preview button's file name, when known before a press, so
    the dialog a press opens has the file's viewer before the file arrives."""
    _preview_mime_type: Optional[str] = _default(None)
    """(Private) The MIME type guessed from ``_preview_filename``."""


GuiButtonMessage = _component_message(GuiButtonProps)


@dataclasses.dataclass
class GuiButtonHoldMessage(Message):
    """Sent client -> server at a hold callback's frequency while a button is held."""

    uuid: str
    frequency: float
    """The hold callback's frequency, in Hz."""


@dataclasses.dataclass
class GuiPreviewOpenMessage(Message):
    """A preview-button press with the digest of its retained document, if any."""

    uuid: str
    request_uuid: str
    cached_key: str | None


@dataclasses.dataclass
class GuiPreviewReadyMessage(Message):
    """The prepared document's identity, or confirmation of retained contents."""

    uuid: str
    request_uuid: str | None
    cache_key: str | None
    source_version: str | None
    reused: bool


@dataclasses.dataclass
class GuiPreviewWarmMessage(Message):
    """Sent client -> server when a preview button scrolls into view.

    The server starts the transfer a press would, with disposition ``warm``, so
    the file is already in the browser if the press comes."""

    uuid: str


@dataclasses.dataclass
class GuiPreviewTextMessage(Message):
    """Server->client: ordered text chunks, independent of image preparation.

    Also sent while warming. A stream has one source revision and grows until
    ``done``; clients keep existing document blocks while appending new ones.
    """

    uuid: str
    filename: str
    mime_type: str
    size_bytes: int
    text: str
    stream_uuid: str
    source_version: str | None
    part_index: int
    done: bool

    @override
    def redundancy_key(self) -> str:
        return f"{type(self).__name__}:{self.stream_uuid}:{self.part_index}"


@dataclasses.dataclass
class GuiPreviewImageMessage(Message):
    """Server->client: where one image a streamed Markdown file links is served.

    ``source`` is the destination as the document writes it and ``url`` the
    asset it was registered as. Published in document order as each image is
    registered, before later ones finish. The final file transfer still owns
    complete, downloadable contents.
    """

    uuid: str
    stream_uuid: str
    source: str
    url: str

    @override
    def redundancy_key(self) -> str:
        return f"{type(self).__name__}:{self.stream_uuid}:{self.source}"


@dataclasses.dataclass
class GuiPreviewCancelMessage(Message):
    """Server->client: a preview button could not produce its requested file.

    Closes only a still-pending local popup for this source. The accompanying
    notification explains the failure; completed previews remain in place.
    """

    uuid: str


@dataclasses.dataclass
class GuiPreviewReloadMessage(Message):
    """Sent client -> server when a preview's reload is pressed.

    Resolved like a press of the button, running its content function if it
    has one, and sent back with disposition ``reload``."""

    uuid: str


@dataclasses.dataclass
class GuiPreviewWatchMessage(Message):
    """Sent client -> server each second while a preview is open.

    The server resends the file only when the file on disk no longer matches
    ``version``. Watching is not a press, so it never runs a content function."""

    uuid: str
    version: Optional[str]
    """``source_version`` of the transfer the dialog shows."""


@dataclasses.dataclass
class GuiUploadButtonProps(GuiBaseProps):
    text: str
    mime_type: str
    """MIME type of the files that can be uploaded."""
    color: ButtonColor = _default("default")
    _icon_html: Optional[str] = _default(None)


GuiUploadButtonMessage = _component_message(GuiUploadButtonProps)


@dataclasses.dataclass
class GuiSliderProps(GuiBaseProps):
    min: float
    max: float
    step: float
    show_value: bool
    """Whether to show the editable number box beside the slider."""
    marks: Optional[Tuple[GuiSliderMark, ...]]


GuiSliderMessage = _component_message(GuiSliderProps, float)


@dataclasses.dataclass
class GuiMultiSliderProps(GuiBaseProps):
    min: float
    max: float
    step: float
    min_range: Optional[float]
    """Smallest allowed gap between handles."""
    fixed_endpoints: bool
    """Whether the first and last handles are fixed."""
    marks: Optional[Tuple[GuiSliderMark, ...]]


GuiMultiSliderMessage = _component_message(GuiMultiSliderProps, Tuple[float, ...])


@dataclasses.dataclass
class GuiNumberProps(GuiBaseProps):
    step: float
    min: Optional[float]
    max: Optional[float]


GuiNumberMessage = _component_message(GuiNumberProps, float)


@dataclasses.dataclass
class GuiToggleGroupProps(GuiBaseProps):
    color: Union[ButtonColor, Tuple[ButtonColor, ...]]
    """One colorway for every toggle, or one per toggle."""
    options: Tuple[str, ...]
    multiple: bool
    """Whether several options may be on; otherwise turning one on turns the
    rest off."""
    required: bool
    """Whether one option must stay on."""
    merge: Union[bool, Tuple[bool, ...]]
    """One flag for every gap between toggles, or one per gap; see
    ``GuiButtonGroupProps.merge``."""


# The options on, in declaration order.
GuiToggleGroupMessage = _component_message(GuiToggleGroupProps, Tuple[str, ...])


ColorChannels: TypeAlias = Union[Tuple[int, int, int], Tuple[int, int, int, int]]
"""RGB or RGBA channels in [0, 255]."""


@dataclasses.dataclass
class GuiColorProps(GuiBaseProps):
    _initial_value: ColorChannels
    """(Private) The value the row was added with, which its reset restores."""


GuiColorMessage = _component_message(GuiColorProps, ColorChannels)


@dataclasses.dataclass
class GuiCheckboxProps(GuiBaseProps):
    pass


GuiCheckboxMessage = _component_message(GuiCheckboxProps, bool)


@dataclasses.dataclass
class GuiVectorProps(GuiBaseProps):
    min: Optional[Tuple[float, ...]]
    max: Optional[Tuple[float, ...]]
    step: float


# Two or three components.
GuiVectorMessage = _component_message(GuiVectorProps, Tuple[float, ...])


@dataclasses.dataclass
class GuiTextProps(GuiBaseProps):
    multiline: bool
    rows: Optional[int]
    """A multiline box's height in lines. None means three lines when
    editable, or fitted to the text when read-only."""
    editable: bool
    markdown: bool
    """Whether a read-only value is drawn as Markdown."""
    _source: str = _default("")
    """(Private) The Markdown to render, with relative image paths pointed at
    server URLs. Empty unless ``markdown``."""


GuiTextMessage = _component_message(GuiTextProps, str)


@dataclasses.dataclass
class GuiListProps(GuiBaseProps):
    mark: Optional[Literal["check", "radio"]]
    """What each row carries beside its text: nothing, a checkbox, or a radio."""
    frozen: bool
    """Whether rows cannot be added, removed or moved; a marked list's rows
    also keep their text."""


# The entries, or with a mark, (text, marked) pairs.
GuiListMessage = _component_message(
    GuiListProps, Union[Tuple[str, ...], Tuple[Tuple[str, bool], ...]]
)


@dataclasses.dataclass
class GuiDropdownProps(GuiBaseProps):
    options: Tuple[str, ...]
    searchable: bool
    """Whether the open dropdown has a search box. A list of more than 100
    options always has one, and shows its first 100 matches."""


GuiDropdownMessage = _component_message(GuiDropdownProps, str)


@dataclasses.dataclass
class GuiButtonGroupProps(GuiBaseProps):
    color: Union[ButtonColor, Tuple[ButtonColor, ...]]
    """One colorway for every button, or one per button, so a row can put its
    accent on one action."""
    options: Tuple[str, ...]
    merge: Union[bool, Tuple[bool, ...]]
    """One flag for every gap between buttons, or one per gap: True joins the
    pair into one block."""


GuiButtonGroupMessage = _component_message(GuiButtonGroupProps)


@dataclasses.dataclass
class GuiUpdateMessage(
    Message,
    entity=EntityLifecycle("gui", "update_dict", "uuid"),
):
    """Sent client <-> server when properties of a GUI component change.

    A browser shows its own edit of a value at once and names it with a
    random integer, ``updates["_edit"]``. Python answers each named edit with
    an update to every browser that states the value it keeps and lists, in
    ``updates["_edits"]``, the latest edit it has answered from each connected
    browser. Until an update lists its latest edit of a control, a browser
    keeps showing its own value there."""

    uuid: str
    updates: Dict[str, Any]


@dataclasses.dataclass
class GuiDropdownOpenMessage(Message):
    """Sent client -> server when a dropdown menu opens."""

    uuid: str


@dataclasses.dataclass
class GuiRefreshMessage(Message):
    """A GUI input edit whose dependent panes the browser has already hidden."""

    uuid: str
    updates: Dict[str, Any]
    request_id: str


@dataclasses.dataclass
class ViewportEmptyProps:
    """Props every pane has, and all an empty pane has."""

    title: str
    visible: bool
    loading: bool | str
    """False hides the overlay, True shows it, and a string adds that text."""


@dataclasses.dataclass
class ViewportImageProps(ViewportEmptyProps):
    """An image pane's props."""

    _data: bytes
    _format: Literal["jpeg", "png"]
    fit: Optional[Literal["fit", "fill", "stretch"]]
    """How the image is sized; None follows the viewer's "Content fit" setting."""


class _PageScopedMessage(Message):
    """Retained payload delivered only while its page is subscribed."""

    @override
    def delivery_scope(self) -> str:
        return self.page_id

    page_id: str


@dataclasses.dataclass
class _ViewportContentMessage(
    _PageScopedMessage,
    entity=EntityLifecycle("viewport-content", "create", ("page_id", "pane_id")),
):
    page_id: str
    pane_id: str


@dataclasses.dataclass
class ViewportEmptyMessage(_ViewportContentMessage):
    """An empty pane's content, which also clears a pane."""

    props: ViewportEmptyProps


@dataclasses.dataclass
class ViewportImageMessage(_ViewportContentMessage):
    """An image pane's content."""

    props: ViewportImageProps


@dataclasses.dataclass
class ViewportPaneMessage(
    _PageScopedMessage,
    entity=EntityLifecycle("viewport", "create", ("page_id", "pane_id")),
):
    """A pane's placement, retained in creation order. Content messages have
    their own lifecycle, so replacing content never reorders placement; content
    for a visible pane missing from the layout goes right of its last pane."""

    page_id: str
    pane_id: str
    placement: Literal["left", "right", "top", "bottom"]
    relative_to: Optional[str]
    """Pane to split beside; None, or a pane the browser no longer shows, means
    its last pane, and a pane added to an empty workspace fills it."""
    equalize_group: Tuple[str, ...]
    """Sibling pane IDs whose combined share, including this pane's, is
    redistributed equally on insertion. Empty for standalone panes."""
    props: ViewportEmptyProps


@dataclasses.dataclass
class ViewportPlotlyProps(ViewportEmptyProps):
    """A Plotly pane's props."""

    _plotly_json_str: str
    _theme_templates: str
    """JSON "light" and "dark" templates for a figure without its own."""


@dataclasses.dataclass
class ViewportMatplotlibProps(ViewportEmptyProps):
    """A Matplotlib pane's props."""

    _svg: str
    """The figure as SVG source, rendered as is."""


@dataclasses.dataclass
class ViewportVideoProps(ViewportEmptyProps):
    """A video pane's props; the media itself travels over HTTP."""

    _url: str
    autoplay: bool
    loop: bool
    muted: bool
    controls: bool
    sync_group: str | None
    fps: float | None
    fit: Optional[Literal["fit", "fill", "stretch"]]
    """How the video is sized; None follows the viewer's "Content fit" setting."""


@dataclasses.dataclass
class ViewportViserProps(ViewportEmptyProps):
    """A Viser pane's props."""

    _url: str
    """Leika's same-origin proxy path for a Viser server, or the caller's URL."""


@dataclasses.dataclass
class ViewportMatplotlibMessage(_ViewportContentMessage):
    """A Matplotlib pane's content."""

    props: ViewportMatplotlibProps


@dataclasses.dataclass
class ViewportPlotlyMessage(_ViewportContentMessage):
    """A Plotly pane's content."""

    props: ViewportPlotlyProps


@dataclasses.dataclass
class ViewportVideoMessage(_ViewportContentMessage):
    """A video pane's content."""

    props: ViewportVideoProps


@dataclasses.dataclass
class ViewportViserMessage(_ViewportContentMessage):
    """A Viser pane's content."""

    props: ViewportViserProps


@dataclasses.dataclass
class ViewportPaneUpdateMessage(
    _PageScopedMessage,
    entity=EntityLifecycle("viewport-content", "update_dict", ("page_id", "pane_id")),
):
    """Update properties of a pane."""

    page_id: str
    pane_id: str
    updates: Dict[str, Any]


@dataclasses.dataclass
class ViewportPaneRemoveMessage(
    _PageScopedMessage,
    entity=EntityLifecycle("viewport", "remove", ("page_id", "pane_id")),
):
    """Remove a pane."""

    page_id: str
    pane_id: str

    @override
    def purge_entities(self) -> tuple[tuple[str, object], ...]:
        key = (self.page_id, self.pane_id)
        return (("viewport", key), ("viewport-content", key))


@dataclasses.dataclass
class ViewportPaneSnapshotMessage(_PageScopedMessage):
    """A page's authoritative pane IDs, which browsers reconcile saved layouts with."""

    page_id: str
    pane_ids: Tuple[str, ...]

    @override
    def redundancy_key(self) -> str:
        return f"{type(self).__name__}:{self.page_id}"


@dataclasses.dataclass
class WorkspaceConfigurationMessage(Message):
    """Identify the workspace for browser layout persistence."""

    workspace_id: str


@dataclasses.dataclass
class PageCreateMessage(
    Message,
    entity=EntityLifecycle("page", "create", "page_id"),
):
    """Declare one page before publishing any panes that belong to it."""

    page_id: str
    name: str
    is_default: bool


@dataclasses.dataclass
class PageCatalogMessage(Message):
    """Authoritative page IDs after the declarations in this stream."""

    page_ids: Tuple[str, ...]

    @override
    def redundancy_key(self) -> str:
        return type(self).__name__


@dataclasses.dataclass
class PageSubscribeMessage(Message):
    """Select the one page whose retained payload this browser receives."""

    page_id: str
    generation: int


@dataclasses.dataclass
class PageStreamBeginMessage(Message):
    """Open a generation before its retained page replay."""

    page_id: str
    generation: int


@dataclasses.dataclass
class PageStreamReadyMessage(Message):
    """Mark one page generation complete enough to render."""

    page_id: str
    generation: int


@dataclasses.dataclass
class PageUpdateMessage(
    Message,
    entity=EntityLifecycle("page", "update_simple", "page_id"),
):
    """Update a page's display name without changing its stable identity."""

    page_id: str
    name: str


@dataclasses.dataclass
class ThemeConfigurationMessage(Message):
    """Configure where the control panel starts and the Theme setting
    viewers start on."""

    control_layout: Literal["floating", "left", "right"]
    """Where the control panel starts on desktop; the viewer may move it."""
    theme: Optional[Literal["auto", "light", "dark"]]
    """The Theme setting a browser takes on its first visit and when this
    changes, ``"auto"`` following the browser; None leaves the viewer's own."""

    @override
    def redundancy_key(self) -> str:
        return type(self).__name__


@dataclasses.dataclass
class FileTransferStartUpload(Message):
    """Start an upload from a client."""

    source_component_uuid: str
    transfer_uuid: str
    filename: str
    size_bytes: int


@dataclasses.dataclass
class FileTransferStartDownload(Message):
    """Start a file transfer to a client."""

    disposition: FileDisposition
    transfer_uuid: str
    filename: str
    mime_type: str
    part_count: int
    size_bytes: int
    source_uuid: Optional[str]
    """The preview button that sent the file, which the browser can ask for it
    again; None for a file a script sent, whose dialog offers no reload."""
    source_version: Optional[str]
    """Opaque stamp of the source when sent; None when it cannot change under
    the reader."""


@dataclasses.dataclass
class FileTransferPart(Message):
    """One part of a file transfer, in either direction."""

    transfer_uuid: str
    part_index: int
    content: bytes


@dataclasses.dataclass
class FileTransferAbort(Message):
    """Cancel a file transfer in either direction with a short reason."""

    transfer_uuid: str
    reason: str


@dataclasses.dataclass
class FileTransferPartAck(Message):
    """Acknowledge the bytes of an upload the server has received."""

    transfer_uuid: str
    transferred_bytes: int
    total_bytes: int


@dataclasses.dataclass
class ClientPingMessage(Message):
    """Sent client -> server to time a round trip; answered at once."""

    sent_ms: float
    """The client's clock when sent, echoed rather than read."""


@dataclasses.dataclass
class ServerPongMessage(Message):
    """The answer to one ping."""

    sent_ms: float

    @override
    def redundancy_key(self) -> str:
        # Only the latest pending sample is useful, and keeping every one
        # would be unbounded under a ping flood.
        return type(self).__name__


@dataclasses.dataclass
class CommandProps:
    """A command palette entry's props."""

    label: str
    description: Optional[str]
    hotkey: Optional[HotkeyKey]
    modifier: Optional[KeyModifier]
    """Modifiers held with the hotkey; None means none."""
    disabled: bool
    """Whether the command shows but cannot run."""
    _icon_html: Optional[str] = _default(None)


@dataclasses.dataclass
class RegisterCommandMessage(
    Message,
    entity=EntityLifecycle("command", "create", "uuid"),
):
    """Add a command to the command palette."""

    uuid: str
    container_uuid: str
    """Root container of the page whose palette and hotkeys offer it."""
    props: CommandProps


@dataclasses.dataclass
class CommandUpdateMessage(
    Message,
    entity=EntityLifecycle("command", "update_dict", "uuid"),
):
    """Update a command's props."""

    uuid: str
    updates: Dict[str, Any]


@dataclasses.dataclass
class RemoveCommandMessage(
    Message,
    entity=EntityLifecycle("command", "remove", "uuid"),
):
    """Remove a command from the command palette."""

    uuid: str


@dataclasses.dataclass
class CommandTriggerMessage(Message):
    """Sent client -> server when a command is triggered."""

    uuid: str


def _concrete_message_types(root: type[Message]) -> Iterator[type[Message]]:
    for subclass in root.__subclasses__():
        if dataclasses.is_dataclass(subclass) and not subclass.__name__.startswith("_"):
            yield subclass
        yield from _concrete_message_types(subclass)


MESSAGE_TYPES: dict[str, type[Message]] = {
    message_type.__name__: message_type for message_type in _concrete_message_types(Message)
}
"""Every wire message type, by its ``type`` discriminant."""
