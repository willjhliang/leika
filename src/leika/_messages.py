"""Wire messages: the one Message base, its codec, and every message type.

The browser's TypeScript types are generated from these dataclasses; see
``_transport/_typescript.py``.
"""

from __future__ import annotations

import dataclasses
import functools
import math
from types import UnionType
from typing import Any, ClassVar, Dict, Iterator, Optional, Tuple, Union, cast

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
    if modifier is None or modifier == "":
        return None
    parts = modifier.split("+")
    modifier_set = set(parts)
    valid = set(_KEY_MODIFIER_CANONICAL_ORDER)
    unknown = modifier_set - valid
    if unknown:
        raise ValueError(
            f"Unknown modifier(s) in {modifier!r}: {sorted(unknown)!r}. "
            f"Valid modifiers: {sorted(valid)!r}."
        )
    if len(parts) != len(modifier_set):
        duplicates = [p for p in parts if parts.count(p) > 1]
        raise ValueError(f"Duplicate modifier(s) in {modifier!r}: {sorted(set(duplicates))!r}.")
    return cast(
        KeyModifier,
        "+".join(m for m in _KEY_MODIFIER_CANONICAL_ORDER if m in modifier_set),
    )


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

# Entity lifecycle markers, which drive coalescing and garbage collection.
EntityType: TypeAlias = Literal[
    "gui", "command", "notification", "modal", "page", "viewport", "viewport-content"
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
    """Where a message class sits in an entity's lifecycle, given as the
    ``entity=`` class argument."""

    type: EntityType
    phase: LifecyclePhase
    id_field: EntityIdField | Tuple[EntityIdField, ...]


class Message:
    """Base of every wire message. Concrete messages are dataclasses whose
    fields are the wire schema; the class name is the ``type`` discriminant."""

    excluded_self_client: Optional[int] = None
    """Client this message is not sent to: the one whose change it echoes."""

    _tags: ClassVar[Tuple[TagLiteral, ...]] = ()
    entity_type: ClassVar[Optional[EntityType]] = None
    lifecycle_phase: ClassVar[Optional[LifecyclePhase]] = None
    entity_id_field: ClassVar[EntityIdField | Tuple[EntityIdField, ...] | None] = None
    """Field, or fields for page-scoped entities, that identify the entity."""

    def __init_subclass__(
        cls,
        tag: Optional[TagLiteral] = None,
        entity: Optional[EntityLifecycle] = None,
    ) -> None:
        """Add ``tag`` to the generated TypeScript tag unions, and place the
        class in ``entity``'s lifecycle."""
        super().__init_subclass__()
        if tag is not None:
            cls._tags = cls._tags + (tag,)
        if entity is not None:
            cls.entity_type = entity.type
            cls.lifecycle_phase = entity.phase
            cls.entity_id_field = entity.id_field

    def lifecycle_entity(self) -> tuple[str, object] | None:
        """The ``(entity type, identity)`` this message creates, updates or removes."""
        fields = self.entity_id_field
        if self.entity_type is None or fields is None:
            return None
        if isinstance(fields, str):
            return self.entity_type, getattr(self, fields)
        return self.entity_type, tuple(getattr(self, field) for field in fields)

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


def check_wire_types(record: object) -> None:
    """Check each field of a wire dataclass against its annotation."""
    for name, annotation in _wire_fields(type(record)):
        try:
            _check_outbound(getattr(record, name), annotation)
        except TypeError as error:
            raise TypeError(f"{type(record).__name__}.{name}: {error}") from None


def _type_error(annotation: object, value: object) -> TypeError:
    return TypeError(f"expected {annotation!r}, got {type(value).__name__}")


def _check_outbound(value: Any, annotation: Any) -> None:
    """Reject an outbound value that doesn't match its wire annotation.

    Numpy scalars stand in for Python numbers; ``Any`` values are only
    required to be encodable.
    """
    if annotation is Any:
        return
    if annotation in (type(None), bool, str, bytes):
        if type(value) is not annotation:
            raise _type_error(annotation, value)
        return
    if annotation is int or annotation is float:
        numbers = (int, np.integer) if annotation is int else (int, float, np.integer, np.floating)
        if isinstance(value, bool) or not isinstance(value, numbers):
            raise _type_error(annotation, value)
        return
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is Union or origin is UnionType:
        for option in args:
            try:
                _check_outbound(value, option)
                return
            except TypeError:
                pass
        raise _type_error(annotation, value)
    if origin is Literal:
        if not any(type(value) is type(option) and value == option for option in args):
            raise _type_error(annotation, value)
        return
    if origin is tuple:
        if type(value) is not tuple:
            raise _type_error(annotation, value)
        if len(args) == 2 and args[1] is Ellipsis:
            args = (args[0],) * len(value)
        elif len(value) != len(args):
            raise TypeError(f"expected {annotation!r} with {len(args)} items, got {len(value)}")
        for item, item_annotation in zip(value, args):
            _check_outbound(item, item_annotation)
        return
    if origin is dict:
        if type(value) is not dict:
            raise _type_error(annotation, value)
        for key, item in value.items():
            _check_outbound(key, args[0])
            _check_outbound(item, args[1])
        return
    if dataclasses.is_dataclass(annotation):
        if type(value) is not annotation:
            raise _type_error(annotation, value)
        check_wire_types(value)
        return
    raise TypeError(f"unsupported protocol annotation: {annotation!r}")


# Bounds on what one decoded browser message may contain, beyond the
# transport's 4 MiB frame limit.
_DECODED_NODE_LIMIT = 100_000
_DECODED_CONTAINER_ITEMS_LIMIT = 65_536
_DECODED_DEPTH_LIMIT = 64
_DECODED_PAYLOAD_BYTES_LIMIT = 4 * 1024 * 1024
_JAVASCRIPT_SAFE_INTEGER_MAX = (1 << 53) - 1


def _check_decoded_shape(value: object) -> None:
    """Bound decoded amplification and reject values outside JSON plus bytes."""
    nodes = 0
    payload_bytes = 0
    stack: list[tuple[object, int]] = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        nodes += 1
        if nodes > _DECODED_NODE_LIMIT:
            raise ValueError("decoded protocol message contains too many values")
        if depth > _DECODED_DEPTH_LIMIT:
            raise ValueError("decoded protocol message is nested too deeply")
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
            if len(item) > _DECODED_CONTAINER_ITEMS_LIMIT:
                raise ValueError("decoded protocol mapping contains too many items")
            if any(type(key) is not str for key in item):
                raise TypeError("decoded protocol mapping keys must be strings")
            stack.extend((key, depth + 1) for key in item)
            stack.extend((child, depth + 1) for child in item.values())
        elif type(item) is list:
            if len(item) > _DECODED_CONTAINER_ITEMS_LIMIT:
                raise ValueError("decoded protocol sequence contains too many items")
            stack.extend((child, depth + 1) for child in item)
        else:
            raise TypeError(f"unsupported decoded protocol value: {type(item).__name__}")
        if payload_bytes > _DECODED_PAYLOAD_BYTES_LIMIT:
            raise ValueError("decoded protocol string and binary payload is too large")


def _from_wire(value: Any, annotation: Any) -> Any:
    """Validate one decoded browser value against its annotation and rebuild it.

    Scalars are exact (a bool is not an int). ``Any`` stays dynamic for property
    updates, whose handlers validate each property.
    """
    if annotation is Any:
        return value
    if annotation in (type(None), bool, str, bytes):
        if type(value) is not annotation:
            raise _type_error(annotation, value)
        return value
    if annotation is int:
        if type(value) is not int:
            raise _type_error(annotation, value)
        return value
    if annotation is float:
        # One wire number type covers integral and fractional values.
        if type(value) not in (int, float):
            raise _type_error(annotation, value)
        return float(value)
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is Union or origin is UnionType:
        for option in args:
            try:
                return _from_wire(value, option)
            except TypeError:
                pass
        raise _type_error(annotation, value)
    if origin is Literal:
        if any(type(value) is type(option) and value == option for option in args):
            return value
        raise _type_error(annotation, value)
    if origin is tuple:
        if type(value) is not list:
            raise _type_error(annotation, value)
        if len(args) == 2 and args[1] is Ellipsis:
            args = (args[0],) * len(value)
        elif len(value) != len(args):
            raise TypeError(f"expected {annotation!r} with {len(args)} items, got {len(value)}")
        return tuple(
            _from_wire(item, item_annotation) for item, item_annotation in zip(value, args)
        )
    if origin is dict:
        if type(value) is not dict:
            raise _type_error(annotation, value)
        return {_from_wire(key, args[0]): _from_wire(item, args[1]) for key, item in value.items()}
    if dataclasses.is_dataclass(annotation):
        if type(value) is not dict:
            raise _type_error(annotation, value)
        return _record_from_wire(cast(type, annotation), value)
    raise TypeError(f"unsupported protocol annotation: {annotation!r}")


def _record_from_wire(cls: type, mapping: dict[str, Any]) -> Any:
    fields = dict(_wire_fields(cls))
    unknown = mapping.keys() - fields.keys()
    if unknown:
        raise TypeError(f"unexpected field(s) for {cls.__name__}: {sorted(unknown)!r}")
    return cls(**{key: _from_wire(item, fields[key]) for key, item in mapping.items()})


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
class RunJavascriptMessage(Message):
    """Run JavaScript on the client; used to load Plotly's runtime."""

    source: str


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


ButtonColor = Literal["default", "inverse"]
"""The two roles a button or toggle can take."""


@dataclasses.dataclass
class GuiBaseProps:
    """Props shared by GUI inputs."""

    order: float
    label: Optional[str]
    """Row label, or None for a control, such as a button, that fills its row."""
    hint: Optional[str]
    visible: bool
    disabled: bool


@dataclasses.dataclass
class GuiFolderProps:
    order: float
    label: Optional[str]
    """Header, or None for a folder drawn without header or border."""
    visible: bool
    expand_by_default: bool
    popup: bool
    """Whether the folder is one row whose children open in a popout."""


@dataclasses.dataclass
class GuiFolderMessage(_CreateGuiComponentMessage):
    container_uuid: str
    props: GuiFolderProps


@dataclasses.dataclass
class GuiFormProps:
    order: float
    label: Optional[str]
    """Row label, or None for a row the trigger fills. Ignored when ``mini``."""
    visible: bool
    mini: bool
    """Whether the form wraps one field, drawn as that field's row with a send
    button, instead of opening a popout."""


@dataclasses.dataclass
class GuiFormMessage(_CreateGuiComponentMessage):
    """A container whose children's values are committed together, drawn as
    one row that opens a popout."""

    container_uuid: str
    props: GuiFormProps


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
class GuiHtmlProps:
    order: float
    content: str
    visible: bool


@dataclasses.dataclass
class GuiHtmlMessage(_CreateGuiComponentMessage):
    container_uuid: str
    props: GuiHtmlProps


PlaybackAction = Literal["play", "pause", "seek", "step", "speed", "loop"]


@dataclasses.dataclass
class GuiPlaybackProps:
    order: float
    label: str | None
    visible: bool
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


@dataclasses.dataclass
class GuiPlaybackMessage(_CreateGuiComponentMessage):
    container_uuid: str
    props: GuiPlaybackProps


@dataclasses.dataclass
class GuiPlaybackCommandMessage(Message):
    uuid: str
    action: PlaybackAction
    value: float


@dataclasses.dataclass
class GuiVideoControlsProps:
    order: float
    label: str | None
    """Row label; labelled controls use the compact layout."""
    sync_group: str
    """Playback group driven, in each browser independently."""
    visible: bool
    _timeline: bool
    """(Private) Whether browsers report their timeline, as they do while the
    handle has a timeline callback."""


@dataclasses.dataclass
class GuiVideoControlsMessage(_CreateGuiComponentMessage):
    container_uuid: str
    props: GuiVideoControlsProps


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
class GuiDividerProps:
    order: float
    visible: bool


@dataclasses.dataclass
class GuiDividerMessage(_CreateGuiComponentMessage):
    container_uuid: str
    props: GuiDividerProps


@dataclasses.dataclass
class GuiProgressBarProps:
    order: float
    value: float
    """Percentage, from 0 to 100."""
    animated: bool
    visible: bool


@dataclasses.dataclass
class GuiProgressBarMessage(_CreateGuiComponentMessage):
    container_uuid: str
    props: GuiProgressBarProps


@dataclasses.dataclass
class GuiPlotlyProps:
    order: float
    _plotly_json_str: str
    """(Private) The figure as JSON."""
    _theme_templates: str
    """JSON "light" and "dark" templates for a figure without its own."""
    aspect: float
    """Width over height."""
    visible: bool


@dataclasses.dataclass
class GuiPlotlyMessage(_CreateGuiComponentMessage):
    container_uuid: str
    props: GuiPlotlyProps


@dataclasses.dataclass
class GuiImageProps:
    order: float
    label: Optional[str]
    _data: bytes
    """(Private) Encoded image bytes, in ``_format``."""
    _format: Literal["jpeg", "png"]
    visible: bool


@dataclasses.dataclass
class GuiImageMessage(_CreateGuiComponentMessage):
    container_uuid: str
    props: GuiImageProps


@dataclasses.dataclass
class GuiTabGroupProps:
    order: float
    visible: bool


@dataclasses.dataclass
class GuiTabGroupMessage(_CreateGuiComponentMessage):
    container_uuid: str
    props: GuiTabGroupProps


@dataclasses.dataclass
class GuiTabProps:
    label: str
    _icon_html: Optional[str]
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
    entity=EntityLifecycle("modal", "create", "uuid"),
):
    order: float
    uuid: str
    title: str


@dataclasses.dataclass
class GuiCloseModalMessage(
    Message,
    entity=EntityLifecycle("modal", "remove", "uuid"),
):
    uuid: str
    removed_uuids: Tuple[str, ...] = ()

    @override
    def purge_entities(self) -> tuple[tuple[str, object], ...]:
        return (("modal", self.uuid), *(("gui", uuid) for uuid in self.removed_uuids))


@dataclasses.dataclass
class GuiButtonProps(GuiBaseProps):
    text: str
    """Text on the button's face; ``label`` names its row."""
    color: ButtonColor
    _icon_html: Optional[str]
    """(Private) Icon HTML."""
    _hold_callback_freqs: Tuple[float, ...]
    """(Private) Frequencies, in Hz, of hold callbacks."""
    _prefetch: bool
    """(Private) Whether a file button asks for its file when it scrolls into
    view (``GuiPreviewWarmMessage``)."""
    _busy: bool
    """(Private) Whether a file button is producing its file; drawn as disabled."""


@dataclasses.dataclass
class GuiButtonMessage(_CreateGuiComponentMessage):
    value: bool
    container_uuid: str
    props: GuiButtonProps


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
    """Server->client: one validated image for an existing text stream.

    Published in document order, before later images finish preparing.
    The final file transfer still owns complete, downloadable contents.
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
    color: ButtonColor
    _icon_html: Optional[str]
    mime_type: str
    """MIME type of the files that can be uploaded."""


@dataclasses.dataclass
class GuiUploadButtonMessage(_CreateGuiComponentMessage):
    container_uuid: str
    props: GuiUploadButtonProps


@dataclasses.dataclass
class GuiSliderProps(GuiBaseProps):
    min: float
    max: float
    step: float
    precision: int
    """Decimal places shown."""
    show_value: bool
    """Whether to show the editable number box beside the slider."""
    marks: Optional[Tuple[GuiSliderMark, ...]]


@dataclasses.dataclass
class GuiSliderMessage(_CreateGuiComponentMessage):
    value: float
    container_uuid: str
    props: GuiSliderProps


@dataclasses.dataclass
class GuiMultiSliderProps(GuiBaseProps):
    min: float
    max: float
    step: float
    min_range: Optional[float]
    """Smallest allowed gap between handles."""
    precision: int
    fixed_endpoints: bool
    """Whether the first and last handles are fixed."""
    marks: Optional[Tuple[GuiSliderMark, ...]]


@dataclasses.dataclass
class GuiMultiSliderMessage(_CreateGuiComponentMessage):
    value: Tuple[float, ...]
    container_uuid: str
    props: GuiMultiSliderProps


@dataclasses.dataclass
class GuiNumberProps(GuiBaseProps):
    precision: int
    step: float
    min: Optional[float]
    max: Optional[float]


@dataclasses.dataclass
class GuiNumberMessage(_CreateGuiComponentMessage):
    value: float
    container_uuid: str
    props: GuiNumberProps


@dataclasses.dataclass
class GuiToggleGroupProps(GuiBaseProps):
    color: Tuple[ButtonColor, ...]
    """One colorway per toggle."""
    options: Tuple[str, ...]
    multiple: bool
    """Whether several options may be on; otherwise turning one on turns the
    rest off."""
    required: bool
    """Whether one option must stay on."""
    merge: Tuple[bool, ...]
    """One flag per gap between toggles; see ``GuiButtonGroupProps.merge``."""


@dataclasses.dataclass
class GuiToggleGroupMessage(_CreateGuiComponentMessage):
    value: Tuple[str, ...]
    """The options on, in declaration order."""
    container_uuid: str
    props: GuiToggleGroupProps


@dataclasses.dataclass
class GuiColorProps(GuiBaseProps):
    pass


@dataclasses.dataclass
class GuiColorMessage(_CreateGuiComponentMessage):
    value: Union[Tuple[int, int, int], Tuple[int, int, int, int]]
    """RGB or RGBA channels in [0, 255]."""
    container_uuid: str
    props: GuiColorProps


@dataclasses.dataclass
class GuiCheckboxProps(GuiBaseProps):
    pass


@dataclasses.dataclass
class GuiCheckboxMessage(_CreateGuiComponentMessage):
    value: bool
    container_uuid: str
    props: GuiCheckboxProps


@dataclasses.dataclass
class GuiVectorProps(GuiBaseProps):
    min: Optional[Tuple[float, ...]]
    max: Optional[Tuple[float, ...]]
    step: float
    precision: int


@dataclasses.dataclass
class GuiVectorMessage(_CreateGuiComponentMessage):
    value: Tuple[float, ...]
    """Two or three components."""
    container_uuid: str
    props: GuiVectorProps


@dataclasses.dataclass
class GuiTextProps(GuiBaseProps):
    multiline: bool
    rows: Optional[int]
    """A multiline box's height in lines. None means three lines when
    editable, or fitted to the text when read-only."""
    editable: bool
    markdown: bool
    """Whether a read-only value is drawn as Markdown."""
    _source: str
    """(Private) The Markdown to render, with relative image paths pointed at
    server URLs. Empty unless ``markdown``."""


@dataclasses.dataclass
class GuiTextMessage(_CreateGuiComponentMessage):
    value: str
    container_uuid: str
    props: GuiTextProps


@dataclasses.dataclass
class GuiListProps(GuiBaseProps):
    mark: Optional[Literal["check", "radio"]]
    """What each row carries beside its text: nothing, a checkbox, or a radio."""
    frozen: bool
    """Whether rows cannot be added, removed or moved; a marked list's rows
    also keep their text."""


@dataclasses.dataclass
class GuiListMessage(_CreateGuiComponentMessage):
    value: Union[Tuple[str, ...], Tuple[Tuple[str, bool], ...]]
    """The entries, or with a mark, (text, marked) pairs."""
    container_uuid: str
    props: GuiListProps


@dataclasses.dataclass
class GuiDropdownProps(GuiBaseProps):
    options: Tuple[str, ...]
    searchable: bool
    """Whether the open dropdown has a search box."""


@dataclasses.dataclass
class GuiDropdownMessage(_CreateGuiComponentMessage):
    value: str
    container_uuid: str
    props: GuiDropdownProps


@dataclasses.dataclass
class GuiButtonGroupProps(GuiBaseProps):
    color: Tuple[ButtonColor, ...]
    """One colorway per button, so a row can put its accent on one action."""
    options: Tuple[str, ...]
    merge: Tuple[bool, ...]
    """One flag per gap between buttons: True joins the pair into one block."""


@dataclasses.dataclass
class GuiButtonGroupMessage(_CreateGuiComponentMessage):
    value: str
    container_uuid: str
    props: GuiButtonGroupProps


@dataclasses.dataclass
class GuiUpdateMessage(
    Message,
    entity=EntityLifecycle("gui", "update_dict", "uuid"),
):
    """Sent client <-> server when properties of a GUI component change."""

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
class ViewportImageProps:
    """An image pane's props."""

    _data: bytes
    _format: Literal["jpeg", "png"]
    title: str
    visible: bool
    loading: bool | str
    """False hides the overlay, True shows it, and a string adds that text."""
    fit: Optional[Literal["fit", "fill", "stretch"]]
    """How the image is sized; None follows the viewer's "Image fit" setting."""


class _PageScopedMessage(Message):
    """Retained payload delivered only while its page is subscribed."""

    @override
    def delivery_scope(self) -> str:
        return self.page_id

    page_id: str


@dataclasses.dataclass
class _ViewportPaneCreateMessage(
    _PageScopedMessage,
    entity=EntityLifecycle("viewport-content", "create", ("page_id", "pane_id")),
):
    page_id: str
    pane_id: str
    placement: Literal["left", "right", "top", "bottom"]
    relative_to: Optional[str]
    """Pane to split beside; None, or a pane the browser no longer shows, means
    its last pane, and a pane added to an empty workspace fills it."""
    equalize_group: Tuple[str, ...]
    """Sibling pane IDs whose combined share, including this pane's, is
    redistributed equally on insertion. Empty for standalone panes."""


@dataclasses.dataclass
class ViewportEmptyProps:
    title: str
    visible: bool
    loading: bool | str


@dataclasses.dataclass
class ViewportPaneMessage(
    _ViewportPaneCreateMessage,
    entity=EntityLifecycle("viewport", "create", ("page_id", "pane_id")),
):
    """A pane's placement, retained in creation order. Content messages have
    their own lifecycle, so replacing content never reorders placement."""

    props: ViewportEmptyProps


@dataclasses.dataclass
class ViewportEmptyMessage(_ViewportPaneCreateMessage):
    """An empty pane's content, which also clears a pane."""

    props: ViewportEmptyProps


@dataclasses.dataclass
class ViewportImageMessage(_ViewportPaneCreateMessage):
    """An image pane's content."""

    props: ViewportImageProps


@dataclasses.dataclass
class ViewportPlotlyProps:
    """A Plotly pane's props."""

    _plotly_json_str: str
    _theme_templates: str
    """JSON "light" and "dark" templates for a figure without its own."""
    title: str
    visible: bool
    loading: bool | str


@dataclasses.dataclass
class ViewportMatplotlibProps:
    """A Matplotlib pane's props."""

    _svg: str
    """The figure as SVG source, rendered as is."""
    title: str
    visible: bool
    loading: bool | str


@dataclasses.dataclass
class ViewportMatplotlibMessage(_ViewportPaneCreateMessage):
    """A Matplotlib pane's content."""

    props: ViewportMatplotlibProps


@dataclasses.dataclass
class ViewportPlotlyMessage(_ViewportPaneCreateMessage):
    """A Plotly pane's content."""

    props: ViewportPlotlyProps


@dataclasses.dataclass
class ViewportVideoProps:
    """A video pane's props; the media itself travels over HTTP."""

    _url: str
    autoplay: bool
    loop: bool
    muted: bool
    controls: bool
    sync_group: str | None
    fps: float | None
    title: str
    visible: bool
    loading: bool | str


@dataclasses.dataclass
class ViewportVideoMessage(_ViewportPaneCreateMessage):
    """A video pane's content."""

    props: ViewportVideoProps


@dataclasses.dataclass
class ViewportViserProps:
    """A Viser pane's props."""

    _url: str
    """Leika's same-origin proxy path for a Viser server, or the caller's URL."""
    title: str
    visible: bool
    loading: bool | str


@dataclasses.dataclass
class ViewportViserMessage(_ViewportPaneCreateMessage):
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
    """Configure where the control panel starts and the initial theme."""

    control_layout: Literal["floating", "left", "right"]
    """Where the control panel starts on desktop; the viewer may move it."""
    theme: Literal["auto", "light", "dark"]
    """The viewer's initial Theme setting; ``"auto"`` follows the browser."""

    @override
    def redundancy_key(self) -> str:
        return type(self).__name__


@dataclasses.dataclass
class FileTransferStartUpload(Message):
    """Start an upload from a client."""

    source_component_uuid: str
    transfer_uuid: str
    filename: str
    mime_type: str
    part_count: int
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

    source_component_uuid: Optional[str]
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

    source_component_uuid: Optional[str]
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
    _icon_html: Optional[str]
    disabled: bool
    """Whether the command shows but cannot run."""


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
