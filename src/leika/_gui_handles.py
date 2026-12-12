"""GUI handles: synchronized state, validation, callbacks and removal.

Every change goes through one path: ``_validate`` normalizes a candidate state,
the change is queued as one message, and only then is the state committed, so a
failed queue leaves the handle unchanged.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import functools
import hashlib
import inspect
import math
import numbers
import time
import uuid
import warnings
import weakref
import zipfile
from collections import deque
from collections.abc import Coroutine, Iterator, Sequence
from concurrent.futures import Future
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    ClassVar,
    Generic,
    Literal,
    Tuple,
    TypeVar,
    Union,
    cast,
    overload,
)

import numpy as np
from typing_extensions import Self, override

from . import _messages
from ._async_errors import callback_result_is_awaitable, print_async_errors, print_async_exception
from ._file_transfer import (
    MARKDOWN_RENDER_MAX_BYTES,
    guess_mime_type,
    is_markdown,
    iter_preview_text,
    validate_file_display_name,
)
from ._icons_enum import IconName
from ._image_encoding import prepare_image
from ._markdown import _link_markdown_assets
from ._messages import (
    ButtonColor,
    CommandProps,
    GuiButtonGroupProps,
    GuiButtonProps,
    GuiCheckboxProps,
    GuiColorProps,
    GuiDividerProps,
    GuiDropdownProps,
    GuiFolderProps,
    GuiFormProps,
    GuiHtmlProps,
    GuiImageProps,
    GuiListProps,
    GuiMultiSliderProps,
    GuiNumberProps,
    GuiPlaybackProps,
    GuiPlotlyProps,
    GuiProgressBarProps,
    GuiSliderMark,
    GuiSliderProps,
    GuiTabGroupProps,
    GuiTabProps,
    GuiTextProps,
    GuiToggleGroupProps,
    GuiUpdateMessage,
    GuiUploadButtonProps,
    GuiVectorProps,
    GuiVideoControlsProps,
    Message,
    NotificationProps,
    PlaybackAction,
)
from ._plotly import plotly_figure, plotly_json
from ._transport._websocket import ClientId
from ._validation import validate_bool, validate_layout_id
from ._validation import validate_finite_number as _finite_number
from ._validation import validate_positive_number as _positive_number

if TYPE_CHECKING:
    import plotly.graph_objects as go

    from ._client_handle import ClientHandle
    from ._gui_api import GuiApi

T = TypeVar("T")
TGuiHandle = TypeVar("TGuiHandle", bound="_GuiHandle")
NoneOrCoroutine = TypeVar("NoneOrCoroutine", None, Coroutine)
_Reaction = Union[Tuple[Tuple[Callable[..., Any], ...], Any], None]
"""Callbacks to run once a browser message is handled, with their event."""

_ICONS_ARCHIVE = Path(__file__).resolve().parent / "_icons" / "lucide-icons.zip"


@functools.lru_cache(maxsize=32)
def svg_from_icon(icon_name: IconName) -> str:
    """A bundled Lucide icon's ``<svg />`` markup; ValueError for an unknown name."""
    if not isinstance(icon_name, str):
        raise TypeError("icon_name must be a string from leika.Icon.")
    with zipfile.ZipFile(_ICONS_ARCHIVE) as archive:
        try:
            return archive.read(f"{icon_name}.svg").decode("utf-8")
        except KeyError:
            raise ValueError(
                f"Unknown icon {icon_name!r}. Names come from `leika.Icon.*`; "
                "see https://lucide.dev/icons/ for the full set."
            ) from None


@functools.cache
def _field_names(props_type: type) -> frozenset[str]:
    return frozenset(field.name for field in dataclasses.fields(props_type))


def _strings(values: Any, name: str) -> tuple[str, ...]:
    """A sequence of strings, refusing one string where several were meant."""
    if isinstance(values, str):
        raise ValueError(f"{name} must be a sequence of strings, not one string.")
    strings = tuple(values)
    for item in strings:
        if not isinstance(item, str):
            raise TypeError(f"{name} must contain only strings; got {item!r}.")
    return strings


def _options(values: Any, name: str) -> tuple[str, ...]:
    """Labels used as both display text and stable values."""
    options = _strings(values, f"{name} options")
    if not options:
        raise ValueError(f"{name} requires at least one option.")
    if len(set(options)) != len(options):
        raise ValueError(f"{name} options must be unique.")
    return options


def _option(options: tuple[str, ...], value: Any, name: str) -> str:
    """The declared option equal to ``value``, so a str subclass becomes the option."""
    for option in options:
        if option == value:
            return option
    raise ValueError(f"{name} value must be one of {options!r}; got {value!r}.")


def _role(color: Any) -> ButtonColor:
    if type(color) is not str or color not in ("default", "inverse"):
        raise ValueError(
            f"Button color must be 'default' or 'inverse', not {color!r}. Buttons take"
            " a role rather than a color; the accent itself is a viewer setting."
        )
    return cast(ButtonColor, color)


def _per_item(value: Any, count: int, single: type, check: Callable[[Any], Any], what: str) -> Any:
    """A single value, checked, which answers for every item however many
    there are; or a sequence of one entry per item."""
    if isinstance(value, single):
        return check(value)
    entries = tuple(check(entry) for entry in value)
    if len(entries) != count:
        raise ValueError(f"{what}: {count} for this row, but got {len(entries)}.")
    return entries


def _row(props: Any, name: str) -> tuple[Any, tuple[str, ...]]:
    """A button or toggle row's props with options, roles and merge flags checked."""
    options = _options(props.options, name)
    count = len(options)
    color = _per_item(props.color, count, str, _role, "color= takes one role per option")
    merge = _per_item(
        props.merge,
        max(0, count - 1),
        bool,
        lambda flag: validate_bool(flag, "merge= entry"),
        "merge= takes one flag per gap",
    )
    return dataclasses.replace(props, options=options, color=color, merge=merge), options


def _reals(value: Any, length: int, name: str) -> tuple[Any, ...]:
    """A fixed-length sequence, or 1-D array, of finite real numbers."""
    if isinstance(value, (str, bytes)) or (isinstance(value, np.ndarray) and value.ndim != 1):
        raise ValueError(f"{name} must be a vector of {length} numbers.")
    items = tuple(value)
    if len(items) != length:
        raise ValueError(f"{name} must have {length} components, got {len(items)}.")
    for item in items:
        if isinstance(item, (bool, np.bool_)) or not isinstance(item, numbers.Real):
            raise TypeError(f"{name} components must be real numbers; got {item!r}.")
        if not math.isfinite(item):
            raise ValueError(f"{name} components must be finite.")
    return items


_EXACT_INT = 2**53 - 1
"""The largest whole number a browser holds exactly, as JavaScript's numbers
are doubles: ``Number.MAX_SAFE_INTEGER``."""


def _exact(number: Any, name: str) -> Any:
    """``number``, refused as an int a browser would round, past ±(2**53 - 1)."""
    if isinstance(number, numbers.Integral) and abs(int(number)) > _EXACT_INT:
        raise ValueError(
            f"{name} {number} is past ±(2**53 - 1), the whole numbers a browser holds "
            "exactly; pass a float to round it."
        )
    return number


def _vector(value: Any, length: int, name: str = "value") -> tuple[float, ...]:
    return tuple(float(_exact(item, name)) for item in _reals(value, length, name))


def _slider_marks(marks: Any) -> tuple[GuiSliderMark, ...] | None:
    """Marks as values, (value, label) pairs, or GuiSliderMark records."""
    if marks is None:
        return None
    normalized: list[GuiSliderMark] = []
    for mark in marks:
        if isinstance(mark, GuiSliderMark):
            value, label = mark.value, mark.label
        elif isinstance(mark, tuple):
            if len(mark) != 2:
                raise ValueError("slider mark tuples must contain a value and a label.")
            value, label = mark
        else:
            value, label = mark, None
        if label is not None and not isinstance(label, str):
            raise TypeError("slider mark labels must be strings.")
        normalized.append(GuiSliderMark(float(_finite_number(value, "slider mark value")), label))
    return tuple(normalized)


def _number(value: Any, kind: type, name: str = "value") -> Any:
    """A finite number as a control's type, which an int control keeps whole
    and a browser holds exactly."""
    number = _exact(_finite_number(value, name), name)
    if kind is int and not float(number).is_integer():
        raise ValueError(f"{name} must be a whole number for a control of ints; got {number}.")
    return _exact(kind(number), name)


def _stepped(props: Any, step: float, kind: type) -> Any:
    """A numeric control's props with ``step``. An int control's step and
    bounds are whole, so no browser edit makes a fraction, and every int
    among them is one a browser holds exactly."""
    for name, bound in (("step", step), ("min", props.min), ("max", props.max)):
        if kind is int and bound is not None and not float(bound).is_integer():
            raise ValueError(f"{name} must be a whole number for a control of ints; got {bound}.")
        _exact(bound, name)
    return dataclasses.replace(props, step=step)


def _slider_range(props: Any, kind: type) -> Any:
    """Check a slider's range, clamp its step to the range, and normalize its marks."""
    step = _positive_number(props.step, "step")
    if _finite_number(props.min, "min") > _finite_number(props.max, "max"):
        raise ValueError(f"max= must be at least min=; got {props.min} > {props.max}.")
    if props.max > props.min:
        step = min(step, props.max - props.min)
    return _stepped(dataclasses.replace(props, marks=_slider_marks(props.marks)), step, kind)


def _list_rows(value: Any, mark: Any) -> Any:
    """A list's rows: strings without a mark, ``(text, marked)`` pairs with one.

    A bare string is an unmarked row; without a mark, a pair keeps its text.
    """
    if mark not in (None, "check", "radio"):
        raise ValueError(f"mark must be None, 'check', or 'radio'; got {mark!r}.")
    if isinstance(value, str):
        raise ValueError("A list value must be a sequence of rows, not one string.")
    rows: list[Tuple[str, bool]] = []
    for row in value:
        if isinstance(row, str):
            row = (row, False)
        try:
            text, marked = row
        except (TypeError, ValueError):
            raise ValueError(f"Rows are strings or (text, bool) pairs; got {row!r}.") from None
        if not isinstance(text, str) or type(marked) is not bool:
            raise TypeError(f"Rows are strings or (text, bool) pairs; got {row!r}.")
        rows.append((text, marked))
    if mark is None:
        return tuple(text for text, _ in rows)
    if mark == "radio" and sum(marked for _, marked in rows) > 1:
        raise ValueError("A radio list can have at most one selected row.")
    return tuple(rows)


@dataclasses.dataclass(frozen=True)
class GuiEvent(Generic[TGuiHandle]):
    """A GUI update or click, as passed to callbacks."""

    client: ClientHandle | None
    """Client that triggered this event, or None for a change made in Python."""
    client_id: int | None
    """ID of that client, or None."""
    target: TGuiHandle
    """GUI element that was affected."""
    value: Any = dataclasses.field(default=None, repr=False)
    """The value when the event happened, which later updates do not change;
    None for a handle without a value."""


@dataclasses.dataclass
class _GuiHandleState(Generic[T]):
    """One handle's synchronized state. Commits replace ``props`` wholesale, so
    a read never sees half of an update."""

    uuid: str
    gui_api: GuiApi
    props: Any
    value: T
    parent_container_id: str | None
    """A page's root for a top-level control or command; None for modals and
    notifications, which belong to no page."""
    icon: IconName | None = None
    initial_value: Any = None
    """What a form reset restores; None for handles that are not fields."""
    update_timestamp: float = 0.0
    callbacks: list[Callable[..., Any]] = dataclasses.field(default_factory=list)
    children: dict[str, _GuiHandle[Any]] = dataclasses.field(default_factory=dict)
    """Contained handles in creation order, a tab group's tabs included."""
    edits: dict[ClientId, int] = dataclasses.field(default_factory=dict)
    """An input's receipts: the latest browser edit Python answered from each
    connected browser, by client; see :meth:`GuiInputHandle._answer`."""
    removed: bool = False


@dataclasses.dataclass(frozen=True)
class _Change:
    """A validated candidate state and the wire fields it changes."""

    props: Any
    value: Any
    icon: IconName | None
    updates: dict[str, Any]
    value_set: bool
    """Whether this change assigns the value: it changed, or a button was pressed."""


class _GuiHandle(Generic[T]):
    """Base of every handle: identity, synchronized props, callbacks and removal.

    Each handle also subclasses its props dataclass, so type checkers see the
    props as attributes; reads come from ``_impl.props``, and assignments publish.
    """

    _impl: _GuiHandleState[T]
    _is_button: ClassVar[bool] = False
    """Whether the value is a press: never synchronized, and reported every time."""

    # Identity, not the props dataclass's field-wise equality.
    __eq__ = object.__eq__
    __hash__ = object.__hash__

    def __init__(self, impl: _GuiHandleState[T]) -> None:
        object.__setattr__(self, "_impl", impl)

    @property
    def id(self) -> str:
        """Stable identifier for this handle."""
        return self._impl.uuid

    def __getattr__(self, name: str) -> Any:
        props = getattr(self.__dict__.get("_impl"), "props", None)
        if props is not None and name in _field_names(type(props)):
            return getattr(props, name)
        raise AttributeError(f"{type(self).__name__} has no attribute {name!r}.")

    def __setattr__(self, name: str, value: Any) -> None:
        if isinstance(getattr(type(self), name, None), property):
            object.__setattr__(self, name, value)
        elif not name.startswith("_"):
            self.update(**{name: value})
        else:
            props = self.__dict__["_impl"].props
            if props is not None and name in _field_names(type(props)):
                raise AttributeError(f"{name!r} is derived internal state.")
            object.__setattr__(self, name, value)

    def update(self, **changes: Any) -> None:
        """Validate and publish one or more properties together, in one
        message; Python commits them once that message is queued."""
        props = self._impl.props
        fields = frozenset() if props is None else _field_names(type(props))
        names = {name for name in fields if not name.startswith("_")}
        if isinstance(self, GuiInputHandle):
            names.add("value")
        if "_icon_html" in fields:
            names.add("icon")
        unknown = sorted(set(changes) - names)
        if unknown:
            raise TypeError(f"{type(self).__name__} has no settable property {unknown[0]!r}.")
        self._update(changes)

    def remove(self) -> None:
        """Permanently remove this element, and everything inside it.

        Removal is terminal: later updates and callback registrations raise
        ``RuntimeError``, while reads return the last state.
        """
        gui_api = self._impl.gui_api
        with gui_api._lock:
            if self._impl.removed:
                warnings.warn(
                    f"Attempted to remove an already removed {type(self).__name__}.", stacklevel=2
                )
                return
            gui_api._websock_interface.queue_message_or_raise(self._removal_message())
            self._retire()

    def _update(self, changes: dict[str, Any]) -> None:
        """Publish a change, private props included, then run value callbacks."""
        gui_api = self._impl.gui_api
        with gui_api._lock:
            change = self._prepare(changes)
            if change is None:
                return
            self._commit(change)
            if not change.value_set or not self._impl.callbacks:
                return
            callbacks = tuple(self._impl.callbacks)
        gui_api._schedule_callbacks(callbacks, GuiEvent(None, None, self, change.value))

    def _prepare(self, changes: dict[str, Any]) -> _Change | None:
        """Validate a candidate state; None when it would change nothing."""
        self._check_live()
        changes = dict(changes)
        # `value` is an input's own state; other handles may have a `value` prop.
        value_given = isinstance(self, GuiInputHandle) and "value" in changes
        value = changes.pop("value") if value_given else self._impl.value
        icon = self._impl.icon
        if "icon" in changes:
            icon = changes.pop("icon")
            changes["_icon_html"] = None if icon is None else svg_from_icon(icon)
        old = self._impl.props
        props, value = self._validate(
            dataclasses.replace(old, **changes) if changes else old, value
        )
        updates: dict[str, Any] = {}
        if props is not None:
            # Fields still holding the committed props' objects passed this check.
            _messages.check_wire_types(props, old)
            updates = {
                field.name: new
                for field in dataclasses.fields(props)
                if (new := getattr(props, field.name)) != getattr(old, field.name)
            }
        value_changed = value != self._impl.value
        if value_changed and not self._is_button:
            updates["value"] = value
        value_set = value_changed or (value_given and self._is_button)
        if not updates and not value_set:
            return None
        return _Change(props, value, icon, updates, value_set)

    def _validate(self, props: Any, value: T) -> tuple[Any, T]:
        """Check and normalize a candidate state."""
        return props, value

    def _commit(self, change: _Change) -> None:
        """Queue a validated change, then apply it."""
        if change.updates:
            message = self._update_message(change.updates, change.props)
            self._impl.gui_api._websock_interface.queue_message_or_raise(message)
        self._apply(change)

    def _apply(self, change: _Change) -> None:
        impl = self._impl
        impl.props, impl.value, impl.icon = change.props, change.value, change.icon
        if change.value_set:
            impl.update_timestamp = time.time()

    def _accepts_input(self) -> bool:
        """Whether a browser may act on this handle now."""
        props = self._impl.props
        return (
            not self._impl.removed
            and getattr(props, "visible", True)
            and not getattr(props, "disabled", False)
            and getattr(props, "editable", True)
        )

    def _receive(self, message: Any, client: ClientHandle, client_id: ClientId) -> _Reaction:
        """Act on a browser message naming this handle, holding the GUI lock,
        and return the callbacks to run after it."""
        return None

    def _refuse(self, message: Any, client: ClientHandle | None, client_id: ClientId) -> None:
        """Answer a browser message this handle will not act on, holding the
        GUI lock; ``client`` is None once the sender has gone."""

    def _create_message(self) -> Message:
        """A panel control's creation message; other handles override this."""
        impl = self._impl
        message_type = _messages.GUI_COMPONENT_MESSAGES[type(impl.props)]
        value = {"value": impl.value} if "value" in _field_names(message_type) else {}
        return message_type(
            uuid=impl.uuid, container_uuid=impl.parent_container_id, props=impl.props, **value
        )

    def _update_message(self, updates: dict[str, Any], props: Any) -> Message:
        return GuiUpdateMessage(self._impl.uuid, updates)

    def _removal_message(self) -> Message:
        descendants = tuple(child.id for child in self._descendants())
        return _messages.GuiRemoveMessage(self._impl.uuid, descendants)

    def _descendants(self) -> Iterator[_GuiHandle[Any]]:
        for child in self._impl.children.values():
            yield child
            yield from child._descendants()

    def _retire(self) -> None:
        """Mark this subtree removed and unregister it, without messages."""
        for child in tuple(self._impl.children.values()):
            child._retire()
        self._impl.removed = True
        self._impl.gui_api._unregister(self)

    def _check_live(self) -> None:
        if self._impl.removed:
            raise RuntimeError(f"Cannot update a removed {type(self).__name__}.")

    def _add_callback(self, func: Any, callbacks: list[Callable[..., Any]] | None = None) -> Any:
        """Register ``func`` in ``callbacks``, by default the handle's main list."""
        if not callable(func):
            raise TypeError("callback must be callable")
        with self._impl.gui_api._lock:
            self._check_live()
            (self._impl.callbacks if callbacks is None else callbacks).append(func)
        return func

    def _remove_callback(
        self, callback: Literal["all"] | Callable[..., Any], callbacks: list[Any] | None = None
    ) -> None:
        with self._impl.gui_api._lock:
            callbacks = self._impl.callbacks if callbacks is None else callbacks
            callbacks[:] = [] if callback == "all" else [cb for cb in callbacks if cb != callback]


class _HasIcon:
    """An element showing an icon, set by name."""

    _impl: _GuiHandleState[Any]

    @property
    def icon(self) -> IconName | None:
        """Icon to display, or None for none."""
        return self._impl.icon

    @icon.setter
    def icon(self, icon: IconName | None) -> None:
        cast(_GuiHandle[Any], self).update(icon=icon)


class GuiContainer(_GuiHandle[None]):
    """A handle whose ``with`` block places new GUI elements inside it.

    If the block raises, the container and everything built in it is removed.
    """

    def __enter__(self) -> Self:
        self._check_live()
        self._impl.gui_api._push_container_uuid(self.id)
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self._impl.gui_api._pop_container_uuid()
        if exc_type is not None and not self._impl.removed:
            try:
                self.remove()
            except Exception as cleanup_error:  # Keep the caller's exception.
                print_async_exception(cleanup_error)


class GuiInputHandle(_GuiHandle[T], Generic[T]):
    """A control with a value.

    Added through a page's :attr:`Page.gui`, its state is shared by every
    client; added through :attr:`ClientHandle.gui`, it is local to that client.
    """

    @property
    def value(self) -> T:
        """Value of the input. Synchronized automatically when assigned.

        :meta private:
        """
        # Private for Sphinx, which cannot render the TypeVar; each handle's
        # docstring declares its value instead.
        return self._impl.value

    @value.setter
    def value(self, value: T) -> None:
        self.update(value=value)

    @property
    def update_timestamp(self) -> float:
        """Time the value was last set."""
        return self._impl.update_timestamp

    def on_update(
        self: TGuiHandle, func: Callable[[GuiEvent[TGuiHandle]], NoneOrCoroutine]
    ) -> Callable[[GuiEvent[TGuiHandle]], NoneOrCoroutine]:
        """Call ``func`` when the value changes, from a browser or from Python
        (then ``event.client`` is None).

        Regular functions run in a thread pool; async functions run on the
        server's event loop, which avoids races between callbacks. Every other
        ``on_*`` registration runs its callbacks the same way.
        """
        return self._add_callback(func)

    def remove_update_callback(self, callback: Literal["all"] | Callable = "all") -> None:
        """Remove one update callback, or ``"all"`` of them."""
        self._remove_callback(callback)

    @override
    def _receive(self, message: Any, client: ClientHandle, client_id: ClientId) -> _Reaction:
        """Apply a browser's value, and answer its edit."""
        updates = message.updates if isinstance(message, GuiUpdateMessage) else {}
        if updates.keys() - {"_edit"} != {"value"}:
            return None
        try:
            change = self._prepare({"value": self._client_value(updates["value"])})
        except (TypeError, ValueError, OverflowError):
            self._refuse(message, client, client_id)
            return None
        self._answer(message, client, client_id, change)
        if change is None:
            return None
        return tuple(self._impl.callbacks), GuiEvent(client, client_id, self, change.value)

    @override
    def _refuse(self, message: Any, client: ClientHandle | None, client_id: ClientId) -> None:
        if isinstance(message, GuiUpdateMessage):
            self._answer(message, client, client_id, None)

    def _answer(
        self,
        message: GuiUpdateMessage,
        client: ClientHandle | None,
        client_id: ClientId,
        change: _Change | None,
    ) -> None:
        """Commit a browser's edit, or nothing for one refused or changing
        nothing, and answer it.

        A browser shows its own edit at once and names it with a random
        ``_edit``. Every browser hears the answer: the value Python keeps and,
        as ``_edits``, the latest edit answered from each connected browser.
        An answer that replaces an older one queued for the same control so
        still answers what the older one did. A browser waiting on its edit
        shows the value of the update that lists it, and none before.
        """
        edit = message.updates.get("_edit")
        if type(edit) is not int or client is None or self._is_button:
            if change is not None:
                self._commit(change)
            return
        impl = self._impl
        edits = {
            other: answered
            for other, answered in impl.edits.items()
            if other == client_id or impl.gui_api._resolve_client(other) is not None
        }
        edits[client_id] = edit
        change = change or _Change(impl.props, impl.value, impl.icon, {}, False)
        updates = {**change.updates, "value": change.value, "_edits": tuple(edits.values())}
        self._commit(dataclasses.replace(change, updates=updates))
        impl.edits = edits

    def _client_value(self, value: Any) -> Any:
        """A browser's value, before the validation every value goes through.
        A sequence-valued control takes only an array, never a mapping's keys."""
        if isinstance(self._impl.value, tuple) and type(value) is not list:
            raise TypeError("This control takes an array from the browser.")
        return value

    def _is_field(self) -> bool:
        """Whether this input holds an answer a form can reset."""
        return not self._is_button and getattr(self._impl.props, "editable", True)


class GuiCheckboxHandle(GuiInputHandle[bool], GuiCheckboxProps):
    """Handle for a checkbox.

    .. attribute:: value
       :type: bool
    """

    @override
    def _validate(self, props: Any, value: bool) -> tuple[Any, bool]:
        return props, validate_bool(value, "checkbox value")


class GuiToggleGroupHandle(GuiInputHandle[Tuple[str, ...]], GuiToggleGroupProps):
    """Handle for a row of toggles.

    .. attribute:: value
       :type: tuple[str, ...]

       The options that are on, in declared order; at most one unless
       ``multiple``. Assign a tuple, or one option's text. New ``options``
       keep those still on, and a required row left with none turns on its
       first.
    """

    @override
    def _prepare(self, changes: dict[str, Any]) -> _Change | None:
        if "options" in changes and "value" not in changes:
            changes = {**changes, "value": None}
        return super()._prepare(changes)

    @override
    def _validate(self, props: Any, value: Any) -> tuple[Any, tuple[str, ...]]:
        """None keeps the options still on, or turns on a required row's first."""
        props, options = _row(props, "Toggle")
        if value is None:
            value = tuple(option for option in self._impl.value if option in options)
            if props.required and not value:
                value = options[:1]
        wanted = (value,) if isinstance(value, str) else _strings(value, "Toggle value")
        unknown = [option for option in wanted if option not in options]
        if unknown:
            raise ValueError(f"Unknown toggle option(s) {unknown!r}; options are {options!r}.")
        if len(set(wanted)) != len(wanted):
            raise ValueError("A toggle group value cannot repeat an option.")
        if not props.multiple and len(wanted) > 1:
            raise ValueError(
                f"{wanted!r} turns on {len(wanted)} options, but this row holds one at a"
                " time. Pass multiple=True to allow several."
            )
        if props.required and not wanted:
            raise ValueError("A required row of toggles cannot be empty.")
        return props, tuple(option for option in options if option in wanted)


TRows = TypeVar("TRows", Tuple[str, ...], Tuple[Tuple[str, bool], ...])


class GuiListHandle(GuiInputHandle[TRows], Generic[TRows], GuiListProps):
    """Handle for an editable list of text rows, each optionally marked.

    .. attribute:: value
       :type: tuple[str, ...] | tuple[tuple[str, bool], ...]

       The rows in order: strings, or with a mark ``(text, marked)`` pairs.
       Assigning replaces the rows, e.g. ``handle.value += ("next",)``; with a
       mark, a bare string is an unmarked row.
    """

    @property
    def marked(self) -> Tuple[str, ...]:
        """The text of the marked rows, in order."""
        if self._impl.props.mark is None:
            return ()
        return tuple(text for text, marked in self._impl.value if marked)

    @override
    def _validate(self, props: Any, value: Any) -> tuple[Any, Any]:
        return props, _list_rows(value, props.mark)

    @override
    def _client_value(self, value: Any) -> Any:
        props, current = self._impl.props, self._impl.value
        rows = _list_rows(super()._client_value(value), props.mark)
        if props.frozen and (
            len(rows) != len(current)
            or (props.mark is not None and [t for t, _ in rows] != [t for t, _ in current])
        ):
            raise ValueError("A frozen list keeps its rows' count and order.")
        return rows


class GuiTextHandle(GuiInputHandle[str], GuiTextProps):
    """Handle for text, editable or read-only.

    .. attribute:: value
       :type: str
    """

    _image_root: Path | None

    @override
    def _validate(self, props: Any, value: str) -> tuple[Any, str]:
        if type(value) is not str:
            raise TypeError(f"Text value must be a string; got {value!r}.")
        if props.markdown and props.editable:
            raise ValueError("markdown text must be read-only (editable=False).")
        if props.rows is not None and (type(props.rows) is not int or props.rows < 1):
            raise ValueError("rows= is a height in lines and must be a positive integer or None.")
        # Rendered Markdown points its relative images at server URLs. Linking
        # reads every image, so it runs only when what is rendered changes.
        old = self._impl.props
        if not props.markdown:
            source = ""
        elif old.markdown and old._source and value == self._impl.value:
            source = old._source
        elif self._image_root is None:
            source = value
        else:
            register = self._impl.gui_api._server._websock_server.register_http_asset
            source = _link_markdown_assets(value, self._image_root, register)
        return dataclasses.replace(props, _source=source), value


IntOrFloat = TypeVar("IntOrFloat", int, float)


class GuiNumberHandle(GuiInputHandle[IntOrFloat], Generic[IntOrFloat], GuiNumberProps):
    """Handle for a number input.

    .. attribute:: value
       :type: IntOrFloat
    """

    @override
    def _validate(self, props: Any, value: Any) -> tuple[Any, Any]:
        kind = type(self._impl.value)
        value = _number(value, kind)
        props = _stepped(props, _positive_number(props.step, "step"), kind)
        if props.min is not None and props.max is not None and props.min > props.max:
            raise ValueError(f"max= must be at least min=; got {props.min} > {props.max}.")
        if props.min is not None and value < props.min:
            raise ValueError(f"value {value} is below min={props.min}.")
        if props.max is not None and value > props.max:
            raise ValueError(f"value {value} is above max={props.max}.")
        return props, value


class GuiSliderHandle(GuiInputHandle[IntOrFloat], Generic[IntOrFloat], GuiSliderProps):
    """Handle for a slider.

    .. attribute:: value
       :type: IntOrFloat
    """

    @override
    def _validate(self, props: Any, value: Any) -> tuple[Any, Any]:
        kind = type(self._impl.value)
        props = _slider_range(props, kind)
        value = _number(value, kind)
        if not props.min <= value <= props.max:
            raise ValueError(f"value {value} is outside [{props.min}, {props.max}].")
        return props, value


class GuiMultiSliderHandle(
    GuiInputHandle[Tuple[IntOrFloat, ...]], Generic[IntOrFloat], GuiMultiSliderProps
):
    """Handle for a slider with several thumbs.

    .. attribute:: value
       :type: tuple[IntOrFloat, ...]
    """

    @override
    def _validate(self, props: Any, value: Any) -> tuple[Any, Any]:
        kind = type(self._impl.value[0]) if self._impl.value else float
        props = _slider_range(props, kind)
        if isinstance(value, (str, bytes)):
            raise ValueError("value must be a sequence of numbers.")
        values = tuple(_number(item, kind, "value entries") for item in value)
        gaps = [right - left for left, right in zip(values, values[1:])]
        if not values:
            raise ValueError("value must contain at least one slider value.")
        if any(not props.min <= item <= props.max for item in values):
            raise ValueError(f"value {values} has entries outside [{props.min}, {props.max}].")
        if any(gap < 0 for gap in gaps):
            raise ValueError("value entries must be in ascending order.")
        if props.min_range is not None:
            if _exact(props.min_range, "min_range") < 0:
                raise ValueError("min_range must be non-negative.")
            if any(gap < props.min_range for gap in gaps):
                raise ValueError("value entries are closer than min_range.")
        return props, values


TColor = TypeVar("TColor", bound=Tuple[int, ...])


class GuiColorHandle(GuiInputHandle[TColor], Generic[TColor], GuiColorProps):
    """Handle for an RGB or RGBA color picker.

    .. attribute:: value
       :type: tuple[int, int, int] | tuple[int, int, int, int]

       Channels in [0, 255]; assigned float channels in [0, 1] are scaled.
    """

    @override
    def _client_value(self, value: Any) -> Any:
        value = super()._client_value(value)
        if any(type(channel) is not int or not 0 <= channel <= 255 for channel in value):
            raise ValueError("A browser sends color channels as integers in [0, 255].")
        return value

    @override
    def _validate(self, props: Any, value: Any) -> tuple[Any, Any]:
        channels = len(self._impl.value)
        if channels not in (3, 4):
            raise ValueError(f"A color has 3 (RGB) or 4 (RGBA) channels, got {channels}.")

        def color(given: Any) -> tuple[int, ...]:
            scaled = (
                channel * 255 if isinstance(channel, (float, np.floating)) else channel
                for channel in _reals(given, channels, "color")
            )
            return tuple(max(0, min(255, int(channel))) for channel in scaled)

        return dataclasses.replace(props, _initial_value=color(props._initial_value)), color(value)


TVector = TypeVar("TVector", bound=Tuple[float, ...])


class GuiVectorHandle(GuiInputHandle[TVector], Generic[TVector], GuiVectorProps):
    """Handle for a vector input of two or three components.

    .. attribute:: value
       :type: tuple[float, float] | tuple[float, float, float]
    """

    @override
    def _validate(self, props: Any, value: Any) -> tuple[Any, Any]:
        length = len(self._impl.value)
        if length not in (2, 3):
            raise ValueError(f"A vector has 2 or 3 components, got {length}.")
        vector = _vector(value, length)
        low = None if props.min is None else _vector(props.min, length, "min")
        high = None if props.max is None else _vector(props.max, length, "max")
        props = _stepped(props, _positive_number(props.step, "step"), float)
        if low is not None and high is not None and any(lo > hi for lo, hi in zip(low, high)):
            raise ValueError("Each vector min component must be at most its max component.")
        if low is not None and any(item < lo for item, lo in zip(vector, low)):
            raise ValueError(f"value {vector} has a component below min={low}.")
        if high is not None and any(item > hi for item, hi in zip(vector, high)):
            raise ValueError(f"value {vector} has a component above max={high}.")
        return dataclasses.replace(props, min=low, max=high), vector


StringType = TypeVar("StringType", bound=str)


class GuiDropdownHandle(GuiInputHandle[StringType], Generic[StringType], GuiDropdownProps):
    """Handle for a dropdown.

    .. attribute:: value
       :type: StringType

       The selected option.
    """

    def __init__(self, impl: _GuiHandleState[StringType]) -> None:
        super().__init__(impl)
        self._open_callbacks: list[Callable[..., Any]] = []

    def on_open(
        self, func: Callable[[GuiEvent[GuiDropdownHandle[StringType]]], NoneOrCoroutine]
    ) -> Callable[[GuiEvent[GuiDropdownHandle[StringType]]], NoneOrCoroutine]:
        """Call ``func`` whenever a browser opens this dropdown, so it can
        refresh ``options``. Opening alone does not call ``on_update``."""
        return self._add_callback(func, self._open_callbacks)

    def remove_open_callback(self, callback: Literal["all"] | Callable = "all") -> None:
        """Remove one open callback, or ``"all"`` of them."""
        self._remove_callback(callback, self._open_callbacks)

    @property
    def options(self) -> tuple[StringType, ...]:
        """Options to choose from. Assigning options without the current value
        selects the first option."""
        return cast("tuple[StringType, ...]", self._impl.props.options)

    @options.setter
    def options(self, options: Sequence[StringType]) -> None:  # type: ignore[override]
        self.update(options=options)

    @override
    def _receive(self, message: Any, client: ClientHandle, client_id: ClientId) -> _Reaction:
        if isinstance(message, _messages.GuiDropdownOpenMessage):
            return tuple(self._open_callbacks), GuiEvent(client, client_id, self, self.value)
        return super()._receive(message, client, client_id)

    @override
    def _prepare(self, changes: dict[str, Any]) -> _Change | None:
        if "options" in changes and "value" not in changes:
            changes = {**changes, "value": None}
        return super()._prepare(changes)

    @override
    def _validate(self, props: Any, value: Any) -> tuple[Any, Any]:
        """None keeps the current value while it is an option, else selects the first."""
        options = _options(props.options, "Dropdown")
        if value is None:
            value = self._impl.value if self._impl.value in options else options[0]
        return dataclasses.replace(props, options=options), _option(options, value, "Dropdown")


class GuiButtonHandle(_HasIcon, GuiInputHandle[bool], GuiButtonProps):
    """Handle for a button.

    .. attribute:: value
       :type: bool

       True once pressed; set it back to False to detect the next press.
    """

    _is_button = True
    _HoldCallback = Callable[["GuiEvent[GuiButtonHandle]"], "None | Coroutine"]

    def __init__(self, impl: _GuiHandleState[bool]) -> None:
        super().__init__(impl)
        self._hold_callbacks: dict[float, list[Callable[..., Any]]] = {}

    @override
    def _validate(self, props: Any, value: bool) -> tuple[Any, bool]:
        _role(props.color)
        return props, validate_bool(value, "button value")

    @override
    def _client_value(self, value: Any) -> Any:
        if value is not True:
            raise ValueError("A browser button update must be a press.")
        return value

    @override
    def _receive(self, message: Any, client: ClientHandle, client_id: ClientId) -> _Reaction:
        if isinstance(message, _messages.GuiButtonHoldMessage):
            callbacks = tuple(self._hold_callbacks.get(message.frequency, ()))
            return callbacks, GuiEvent(client, client_id, self, self._impl.value)
        return super()._receive(message, client, client_id)

    def on_click(
        self: TGuiHandle, func: Callable[[GuiEvent[TGuiHandle]], NoneOrCoroutine]
    ) -> Callable[[GuiEvent[TGuiHandle]], NoneOrCoroutine]:
        """Call ``func`` when the button is pressed."""
        return self._add_callback(func)

    @overload
    def on_hold(
        self, func: None = None, callback_hz: float = 10.0
    ) -> Callable[[_HoldCallback], _HoldCallback]: ...

    @overload
    def on_hold(self, func: _HoldCallback, callback_hz: float = 10.0) -> _HoldCallback: ...

    def on_hold(
        self, func: _HoldCallback | None = None, callback_hz: float = 10.0
    ) -> Callable[[_HoldCallback], _HoldCallback] | _HoldCallback:
        """Call ``func`` when the button is pressed, with the pointer or a
        held Space or Enter, then repeatedly until it is released. Use as
        ``@button.on_hold`` or
        ``@button.on_hold(callback_hz=30.0)``, or call directly.

        Args:
            func: The callback; None returns a decorator.
            callback_hz: Calls per second while held, at most 60.
        """
        callback_hz = float(_positive_number(callback_hz, "callback_hz"))
        if callback_hz > 60.0:
            raise ValueError("callback_hz must be a positive number no greater than 60 Hz.")

        def register(f: GuiButtonHandle._HoldCallback) -> GuiButtonHandle._HoldCallback:
            if not callable(f):
                raise TypeError("callback must be callable")
            with self._impl.gui_api._lock:
                frequencies = tuple(dict.fromkeys((*self._hold_callbacks, callback_hz)))
                self._update({"_hold_callback_freqs": frequencies})
                self._hold_callbacks.setdefault(callback_hz, []).append(f)
            return f

        return register if func is None else register(func)

    def remove_hold_callback(
        self, callback: Literal["all"] | _HoldCallback = "all", *, callback_hz: float | None = None
    ) -> None:
        """Remove hold callbacks, optionally only at one registered frequency."""
        with self._impl.gui_api._lock:
            remaining: dict[float, list[Callable[..., Any]]] = {}
            for frequency, callbacks in self._hold_callbacks.items():
                if callback_hz is None or frequency == callback_hz:
                    callbacks = [] if callback == "all" else [c for c in callbacks if c != callback]
                if callbacks:
                    remaining[frequency] = callbacks
            self._update({"_hold_callback_freqs": tuple(remaining)})
            self._hold_callbacks = remaining


class GuiButtonGroupHandle(GuiInputHandle[str], GuiButtonGroupProps):
    """Handle for a row of buttons.

    .. attribute:: value
       :type: str

       The option last pressed. New ``options`` without it make it the first
       option, which is no press.
    """

    _is_button = True

    def on_click(
        self: TGuiHandle, func: Callable[[GuiEvent[TGuiHandle]], NoneOrCoroutine]
    ) -> Callable[[GuiEvent[TGuiHandle]], NoneOrCoroutine]:
        """Call ``func`` when any button in the row is pressed."""
        return self._add_callback(func)

    @override
    def _prepare(self, changes: dict[str, Any]) -> _Change | None:
        """New options without the option last pressed start the row over on
        its first, as a new row starts, which is no press."""
        if "options" in changes and "value" not in changes:
            options = _options(changes["options"], "Button")
            if self._impl.value not in options:
                change = super()._prepare({**changes, "options": options, "value": options[0]})
                return None if change is None else dataclasses.replace(change, value_set=False)
        return super()._prepare(changes)

    @override
    def _validate(self, props: Any, value: Any) -> tuple[Any, str]:
        props, options = _row(props, "Button")
        return props, _option(options, value, "Button")


@dataclasses.dataclass(frozen=True)
class UploadedFile:
    """Result of a file upload."""

    name: str
    """Name of the file."""
    content: bytes
    """Contents of the file."""


class GuiUploadButtonHandle(_HasIcon, GuiInputHandle[UploadedFile], GuiUploadButtonProps):
    """Handle for an upload button.

    .. attribute:: value
       :type: UploadedFile

       The last uploaded file.
    """

    _is_button = True

    @override
    def _validate(self, props: Any, value: Any) -> tuple[Any, UploadedFile]:
        _role(props.color)
        if not isinstance(value, UploadedFile):
            raise TypeError("upload button value must be an UploadedFile")
        if type(value.content) is not bytes:
            raise TypeError("UploadedFile.content must be bytes")
        # An empty name is the value before any upload.
        name = validate_file_display_name(value.name) if value.name else ""
        return props, UploadedFile(name, value.content)

    def on_upload(
        self: TGuiHandle, func: Callable[[GuiEvent[TGuiHandle]], NoneOrCoroutine]
    ) -> Callable[[GuiEvent[TGuiHandle]], NoneOrCoroutine]:
        """Call ``func`` when a file has been uploaded."""
        return self._add_callback(func)


FileContent = Union[bytes, Path, Callable[["GuiEvent[Any]"], Union[bytes, Path]]]
"""What a file button sends: the bytes themselves, a path to read them from, or
a synchronous function called at click time returning either."""


def _file_content(content: object, filename: str | None, factory: str) -> FileContent:
    """Check a file button's contents and name before they are used."""
    if filename is not None:
        validate_file_display_name(filename)
    if type(content) is not bytes and not isinstance(content, Path) and not callable(content):
        raise TypeError(
            "content= must be bytes, a Path, or a synchronous callable returning one of those"
        )
    if inspect.iscoroutinefunction(content) or inspect.iscoroutinefunction(
        getattr(content, "__call__", None)
    ):
        raise TypeError(
            "content providers must be synchronous callables; async providers are not supported"
        )
    if filename is None and type(content) is bytes:
        raise ValueError(
            "filename= is required when the contents are bytes, which carry no name;"
            f" passed to {factory}()."
        )
    return cast(FileContent, content)


def _announced_file(content: FileContent, filename: str | None) -> dict[str, str | None]:
    """A preview button's props naming its file before a press: the name
    given, or else a path's own, and its guessed MIME type."""
    if filename is None and isinstance(content, Path):
        with contextlib.suppress(ValueError):  # A press reports a bad name.
            filename = validate_file_display_name(content.name)
    mime_type = None if filename is None else guess_mime_type(filename)
    return {"_preview_filename": filename, "_preview_mime_type": mime_type}


class _GuiFileButtonHandle(GuiButtonHandle):
    """A button that hands one file to the client that pressed it.

    The button is busy while the file is produced, which the browser draws as
    disabled without touching the caller's own ``disabled``.
    """

    _content: FileContent
    _filename: str | None
    _factory: ClassVar[str]
    """The ``GuiApi`` method that adds this kind of button."""

    @property
    def content(self) -> FileContent:
        """What the button sends: bytes, a path to read at click time, or a
        synchronous function of the click event returning one of those."""
        return self._content

    @content.setter
    def content(self, content: FileContent) -> None:
        with self._impl.gui_api._lock:
            self._check_live()
            self._content = _file_content(content, self._filename, self._factory)
            self._file_changed()

    @property
    def filename(self) -> str | None:
        """Name the file is sent under, or None to take it from the path that
        the contents were read from."""
        return self._filename

    @filename.setter
    def filename(self, filename: str | None) -> None:
        with self._impl.gui_api._lock:
            self._check_live()
            _file_content(self._content, filename, self._factory)
            self._filename = filename
            self._file_changed()

    def _file_changed(self) -> None:
        """Called once the contents or name have changed."""

    def _resolve(self, event: GuiEvent[Any]) -> Tuple[str, bytes | Path]:
        """The name and contents to send for one press."""
        content = self._content(event) if callable(self._content) else self._content
        if callback_result_is_awaitable(content):
            if callable(close := getattr(content, "close", None)):
                close()  # Not left to warn "never awaited".
            raise TypeError(
                "content providers must return bytes or a Path directly; async "
                "providers are not supported"
            )
        if type(content) is not bytes and not isinstance(content, Path):
            raise TypeError("content providers must return bytes or a Path")
        if self._filename is not None:
            return self._filename, content
        if isinstance(content, Path):
            return validate_file_display_name(content.name), content
        raise ValueError("Bytes have no name to save under; pass filename=, or return a Path.")

    @override
    def _receive(self, message: Any, client: ClientHandle, client_id: ClientId) -> _Reaction:
        if not isinstance(message, GuiUpdateMessage):
            return super()._receive(message, client, client_id)
        if self._impl.props._busy:
            return None
        reaction = super()._receive(message, client, client_id)
        if reaction is not None:
            # Busy until the file is out, so one press sends one file.
            self._update({"_busy": True})
        return reaction

    def _finish_press(self) -> None:
        with self._impl.gui_api._lock:
            if not self._impl.removed and self._impl.props._busy:
                self._update({"_busy": False})


class GuiDownloadButtonHandle(_GuiFileButtonHandle):
    """Handle for a button that saves a file on the client that presses it.
    Its ``value`` is a :class:`GuiButtonHandle`'s."""

    _factory = "add_download_button"

    @override
    def _receive(self, message: Any, client: ClientHandle, client_id: ClientId) -> _Reaction:
        reaction = super()._receive(message, client, client_id)
        if reaction is None or not isinstance(message, GuiUpdateMessage):
            return reaction
        # The file is on its way before whatever else the press does.
        return (self._send, *reaction[0]), reaction[1]

    def _send(self, event: GuiEvent[Any]) -> None:
        """Send the file to whoever pressed, then release the busy state."""
        try:
            if event.client is not None:
                filename, content = self._resolve(event)
                event.client.send_file_download(filename, content, save_immediately=True)
        finally:
            self._finish_press()


_PreviewWork = Literal["warm", "preview", "reload", "watch"]


@dataclasses.dataclass
class _PreviewQueue:
    """One client's preview work for one button, which one pool worker runs in order."""

    client: ClientHandle
    pending: deque[tuple[_PreviewWork, Callable[[], None]]] = dataclasses.field(
        default_factory=deque
    )
    active: _PreviewWork | None = None
    worker: Future[None] | None = None


class GuiPreviewButtonHandle(_GuiFileButtonHandle):
    """Handle for a button that shows a file in a dialog on the client that
    presses it. Its ``value`` is a :class:`GuiButtonHandle`'s."""

    _factory = "add_preview_button"
    _max_bytes: int
    _PENDING_MAX = 32
    _IMAGES_MAX = 128
    """Early image messages per stream; the browser keeps no more, and the rest
    arrive with the completed document."""

    def __init__(self, impl: _GuiHandleState[bool]) -> None:
        super().__init__(impl)
        self._queues: dict[ClientId, _PreviewQueue] = {}

    @override
    def _file_changed(self) -> None:
        self._update(_announced_file(self._content, self._filename))

    @override
    def _receive(self, message: Any, client: ClientHandle, client_id: ClientId) -> _Reaction:
        if isinstance(message, _messages.GuiPreviewWarmMessage):
            self._queue("warm", client, client_id, lambda: self._send_path(client, "warm"))
        elif isinstance(message, _messages.GuiPreviewWatchMessage):
            self._queue("watch", client, client_id, lambda: self._watch(client, message.version))
        elif isinstance(message, _messages.GuiPreviewReloadMessage):
            event = GuiEvent(client, client_id, self, self._impl.value)
            self._queue("reload", client, client_id, lambda: self._send(event, None, "reload"))
        else:
            request = message if isinstance(message, _messages.GuiPreviewOpenMessage) else None
            if request is not None:  # A press, with its busy state and on_click callbacks.
                message = GuiUpdateMessage(self.id, {"value": True})
            reaction = super()._receive(message, client, client_id)
            if reaction is not None and isinstance(message, GuiUpdateMessage):
                event = reaction[1]
                if not self._queue(
                    "preview", client, client_id, lambda: self._send(event, request)
                ):
                    self._finish_press()
            return reaction
        return None

    def _queue(
        self, kind: _PreviewWork, client: ClientHandle, client_id: ClientId, run: Callable[[], None]
    ) -> bool:
        """Queue preview work for one client, returning whether it was admitted.

        One worker per client runs the work in order, so a slow warm or reload
        cannot finish after a newer press and replace newer contents. Warm and
        watch are advisory: dropped while other work is pending, and superseded
        by a press or reload. Presses and reloads always run, up to 32 pending.
        """
        queue = self._queues.setdefault(client_id, _PreviewQueue(client))
        if kind in ("warm", "watch"):
            if queue.active is not None or queue.pending:
                return False
        else:
            queue.pending = deque(
                item for item in queue.pending if item[0] in ("preview", "reload")
            )
        if len(queue.pending) >= self._PENDING_MAX:
            return False
        queue.pending.append((kind, run))
        if queue.worker is None:
            try:
                queue.worker = self._impl.gui_api._thread_executor.submit(
                    self._drain, client_id, queue
                )
            except RuntimeError as error:  # The server is shutting down.
                del self._queues[client_id]
                print_async_exception(error)
                return False
            queue.worker.add_done_callback(print_async_errors)
        return True

    def _drain(self, client_id: ClientId, queue: _PreviewQueue) -> None:
        """Run one client's queued preview work in order, on one pool worker."""
        gui_api = self._impl.gui_api
        while True:
            with gui_api._lock:
                queue.active = None
                if self._queues.get(client_id) is not queue:
                    return
                if not queue.pending:
                    del self._queues[client_id]
                    return
                kind, run = queue.pending.popleft()
                queue.active = kind
            try:
                # Work can go stale while earlier work runs.
                if not self._impl.removed and gui_api._resolve_client(client_id) is queue.client:
                    run()
            except BaseException as error:
                print_async_exception(error)
                if kind == "preview":  # Close the loading dialog the click opened.
                    with contextlib.suppress(Exception):
                        queue.client._websock_connection.queue_message(
                            _messages.GuiPreviewCancelMessage(self.id)
                        )
                        queue.client.gui.add_notification(
                            "Could not preview file",
                            "The file could not be prepared. Try again after checking its source.",
                        )
            finally:
                if kind == "preview":
                    self._finish_press()

    def _discard_previews(self, client_id: ClientId | None = None) -> None:
        """Drop queued preview work, of one client or all; a running worker
        stops before its next item, its queue being gone."""
        with self._impl.gui_api._lock:
            dropped = [
                self._queues.pop(key)
                for key in tuple(self._queues)
                if client_id is None or key == client_id
            ]
            for queue in dropped:
                if queue.worker is not None:
                    queue.worker.cancel()
            if any(kind == "preview" for queue in dropped for kind, _ in queue.pending):
                self._finish_press()

    @override
    def _retire(self) -> None:
        super()._retire()
        self._discard_previews()

    def _send(
        self,
        event: GuiEvent[Any],
        request: _messages.GuiPreviewOpenMessage | None = None,
        disposition: Literal["preview", "reload"] = "preview",
    ) -> None:
        """Resolve the file as a press does, running a content function, and
        open it in a dialog or refill the open one."""
        if event.client is not None:
            filename, content = self._resolve(event)
            self._show(event.client, filename, content, disposition, request)

    def _watch(self, client: ClientHandle, version: str | None) -> None:
        """Resend the file into the open dialog if it changed since ``version``."""
        if self._version() not in (None, version):
            self._send_path(client, "reload")

    def _send_path(self, client: ClientHandle, disposition: Literal["warm", "reload"]) -> None:
        """Send the file on disk without a press: to warm a button or refresh
        a watched dialog. Never runs a content function, and quietly sends
        nothing for bytes or a missing, oversized or unreadable file."""
        path = self._content
        if not isinstance(path, Path):
            return
        try:
            filename = self._filename or validate_file_display_name(path.name)
            if path.stat().st_size <= self._max_bytes:
                self._show(client, filename, path, disposition)
        except (OSError, ValueError):
            return  # Missing or changing: the next watch or a press finds it.

    def _version(self) -> str | None:
        """The file's modification time and size, or None for contents that
        are not a path or a file that is missing (as while it is rewritten in
        place, which should not blank the preview)."""
        if not isinstance(self._content, Path):
            return None
        try:
            stat = self._content.stat()
        except OSError:
            return None
        return f"{stat.st_mtime_ns}:{stat.st_size}"

    def _show(
        self,
        client: ClientHandle,
        filename: str,
        content: bytes | Path,
        disposition: Literal["preview", "reload", "warm"],
        request: _messages.GuiPreviewOpenMessage | None = None,
    ) -> None:
        """Send one file to one client's dialog: to open it, to refill it, or
        held ahead of a press (``warm``).

        The version is read before the contents, so a file written during the
        send looks newer than what went out and the next watch resends it.
        """
        version = self._version()
        cached_key = None if request is None else request.cached_key
        stream_uuid = None
        if disposition != "reload" and cached_key is None:
            stream_uuid = self._send_text_stream(client, filename, content, version)
        prepared = self._prepared(client, filename, content, stream_uuid)
        source = {"source_uuid": self.id, "source_version": version, "max_bytes": self._max_bytes}
        if disposition == "warm":
            client._send_file(filename, prepared, 1024 * 1024, "warm", **source)
            return
        # Only identical prepared Markdown, image URLs included, may reuse a
        # browser's copy.
        cache_key = None
        if isinstance(prepared, bytes) and len(prepared) <= MARKDOWN_RENDER_MAX_BYTES:
            if is_markdown(filename):
                cache_key = hashlib.sha256(filename.encode() + b"\0" + prepared).hexdigest()
        reused = cached_key is not None and cached_key == cache_key
        client._websock_connection.queue_message(
            _messages.GuiPreviewReadyMessage(
                self.id,
                None if request is None else request.request_uuid,
                cache_key,
                version,
                reused,
            )
        )
        if reused:
            client.flush()
            return
        if cached_key is not None:
            self._send_text_stream(client, filename, content, version)
        client._send_preview(filename, prepared, disposition=disposition, **source)

    def _send_text_stream(
        self, client: ClientHandle, filename: str, content: bytes | Path, version: str | None
    ) -> str | None:
        """Stream a text file's text ahead of its transfer; the stream's ID."""
        stream_uuid = f"{self.id}:{version}" if version is not None else str(uuid.uuid4())
        for mime, size, index, text, done in iter_preview_text(filename, content, self._max_bytes):
            message = _messages.GuiPreviewTextMessage(
                self.id, filename, mime, size, text, stream_uuid, version, index, done
            )
            if client._websock_connection.queue_message(message) is False:
                return None
            client.flush()
        return stream_uuid

    def _prepared(
        self, client: ClientHandle, filename: str, content: bytes | Path, stream_uuid: str | None
    ) -> bytes | Path:
        """The contents as the browser should receive them.

        The browser receives a document as a blob without a base URL, so a
        path-backed Markdown file's relative images are registered with the
        server and linked by URL, each announced on the text stream as soon as
        it is ready. Bytes have no directory and pass unchanged.
        """
        if not isinstance(content, Path) or not is_markdown(filename):
            return content
        limit = min(self._max_bytes, MARKDOWN_RENDER_MAX_BYTES)
        with open(content, "rb") as file:
            payload = file.read(limit + 1)
        if len(payload) > limit:
            return content
        images = 0

        def image_ready(source: str, url: str) -> None:
            nonlocal images
            if stream_uuid is None or images >= self._IMAGES_MAX:
                return
            images += 1
            client._websock_connection.queue_message(
                _messages.GuiPreviewImageMessage(self.id, stream_uuid, source, url)
            )
            client.flush()

        linked = _link_markdown_assets(
            payload.decode("utf-8", errors="replace"),
            content.parent,
            client._server._websock_server.register_http_asset,
            image_ready,
        ).encode("utf-8")
        return linked if len(linked) <= MARKDOWN_RENDER_MAX_BYTES else content


class GuiTabGroupHandle(_GuiHandle[None], GuiTabGroupProps):
    """Handle for a tab group."""

    def add_tab(self, label: str, icon: IconName | None = None) -> GuiTabHandle:
        """Add a tab, and return a handle to fill it with."""
        return self._impl.gui_api._add(
            GuiTabHandle, GuiTabProps(label=label), parent=self.id, icon=icon
        )


class GuiTabHandle(_HasIcon, GuiContainer, GuiTabProps):
    """Use as a context to place GUI elements into a tab."""

    @override
    def _create_message(self) -> Message:
        impl = self._impl
        return _messages.GuiTabMessage(impl.uuid, cast(str, impl.parent_container_id), impl.props)

    @override
    def _update_message(self, updates: dict[str, Any], props: Any) -> Message:
        group = cast(str, self._impl.parent_container_id)
        return _messages.GuiTabUpdateMessage(self._impl.uuid, group, props)


class GuiFolderHandle(GuiContainer, GuiFolderProps):
    """Use as a context to place GUI elements into a folder."""

    @override
    def _validate(self, props: Any, value: None) -> tuple[Any, None]:
        if props.popup and (props.label is None or not props.label.strip()):
            raise ValueError("A popup folder needs a label for its row, not only whitespace.")
        return props, value


class GuiFormHandle(GuiContainer, GuiFormProps):
    """Use as a context to place fields whose answers are submitted together.

    A form takes one panel row: its label and a button opening the fields in a
    popout, which ends in a Reset and a Submit. Fields' ``on_update`` still
    fires on every edit; :meth:`on_submit` fires on Submit, on Enter in a
    single-line text field, or on :meth:`submit_form`. Forms cannot be nested.

    Example::

        with server.gui.add_form(label="Profile") as form:
            name = server.gui.add_text("Name", "")
            age = server.gui.add_number("Age", 0)

        @form.on_submit
        def _(event):
            print(name.value, age.value)
    """

    @override
    def _validate(self, props: Any, value: None) -> tuple[Any, None]:
        if props.mini != self._impl.props.mini:
            raise ValueError("A form cannot change between mini and regular after it is added.")
        return props, value

    @override
    def _accepts_input(self) -> bool:
        # A submit reaches a hidden regular form too, as submit_form() does. A
        # mini form's comes from the Send beside its field, which the browser
        # draws only while the form shows and enables only while the field
        # takes input.
        impl = self._impl
        if impl.removed or not impl.props.mini:
            return not impl.removed
        return impl.props.visible and all(f._accepts_input() for f in impl.children.values())

    @override
    def _receive(self, message: Any, client: ClientHandle, client_id: ClientId) -> _Reaction:
        if isinstance(message, _messages.GuiFormSubmitMessage):
            return self._submit(), GuiEvent(client, client_id, self)
        if self.visible and not self.mini:  # Only a visible regular form draws a Reset.
            self.reset_form()
        return None

    def _admit(self, child: _GuiHandle[Any]) -> None:
        """Enforce a mini form's one rule: a single, direct, editable field."""
        if self._impl.props.mini and (
            not (isinstance(child, GuiInputHandle) and child._is_field()) or self._impl.children
        ):
            raise ValueError(
                "A mini form holds a single field (exactly one direct editable field); "
                "use add_form() for additional rows or containers."
            )

    @override
    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        super().__exit__(exc_type, exc_value, traceback)
        if exc_type is None and self._impl.props.mini and not self._impl.children:
            self.remove()
            raise ValueError("A mini form holds a single field, but none was added to this one.")

    def on_submit(
        self, func: Callable[[GuiEvent[GuiFormHandle]], NoneOrCoroutine]
    ) -> Callable[[GuiEvent[GuiFormHandle]], NoneOrCoroutine]:
        """Call ``func`` when the form is submitted."""
        return self._add_callback(func)

    def remove_submit_callback(self, callback: Literal["all"] | Callable = "all") -> None:
        """Remove one submit callback, or ``"all"`` of them."""
        self._remove_callback(callback)

    def reset_form(self) -> None:
        """Set every field in the form, nested ones included, back to the value
        it was declared with. Each change fires that field's ``on_update``."""
        gui_api = self._impl.gui_api
        with gui_api._lock:
            self._check_live()
            changes = [
                (field, change)
                for field in self._descendants()
                if isinstance(field, GuiInputHandle) and field._impl.initial_value is not None
                if (change := field._prepare({"value": field._impl.initial_value})) is not None
            ]
            messages = [
                field._update_message(change.updates, change.props)
                for field, change in changes
                if change.updates
            ]
            if messages:
                gui_api._websock_interface.queue_messages_or_raise(messages)
            for field, change in changes:
                field._apply(change)
            # Snapshot under the lock, as one change's callbacks are.
            reactions = [
                (tuple(field._impl.callbacks), GuiEvent(None, None, field, change.value))
                for field, change in changes
            ]
        for callbacks, event in reactions:
            gui_api._schedule_callbacks(callbacks, event)

    def submit_form(self) -> None:
        """Submit the form: run ``on_submit`` callbacks and close its popout on
        every client."""
        self._impl.gui_api._schedule_callbacks(self._submit(), GuiEvent(None, None, self))

    def _submit(self) -> tuple[Callable[..., Any], ...]:
        """Publish a submit and return the callbacks to run. Publishing first
        means a raising callback cannot leave a popout open."""
        gui_api = self._impl.gui_api
        with gui_api._lock:
            self._check_live()
            gui_api._websock_interface.queue_message_or_raise(
                _messages.GuiFormSubmitMessage(self.id)
            )
            return tuple(self._impl.callbacks)


class GuiModalHandle(GuiContainer):
    """Use as a context to place GUI elements into a modal."""

    _order: float
    _title: str

    def close(self) -> None:
        """Close this modal and permanently remove all contained GUI elements."""
        self.remove()

    @override
    def _create_message(self) -> Message:
        return _messages.GuiModalMessage(self._order, self._impl.uuid, self._title)

    @override
    def _receive(self, message: Any, client: ClientHandle, client_id: ClientId) -> _Reaction:
        self.close()  # A browser dismissed it: close it for every browser.
        return None


class GuiProgressBarHandle(_GuiHandle[None], GuiProgressBarProps):
    """Handle for a progress bar, whose ``value`` is a percentage."""

    @override
    def _validate(self, props: Any, value: None) -> tuple[Any, None]:
        if not 0 <= _finite_number(props.value) <= 100:
            raise ValueError(f"Progress bar value is a percentage in [0, 100]; got {props.value}.")
        return props, value


class GuiHtmlHandle(_GuiHandle[None], GuiHtmlProps):
    """Handle for trusted raw HTML, which the browser injects unsanitized."""


class GuiDividerHandle(_GuiHandle[None], GuiDividerProps):
    """Handle for a divider."""


@dataclasses.dataclass(frozen=True)
class PlaybackState:
    """Immutable snapshot of a Python-controlled timeline, with times in seconds."""

    time: float
    duration: float
    playing: bool
    speed: float
    loop: bool
    fps: float | None
    buffering: bool


@dataclasses.dataclass(frozen=True)
class PlaybackEvent:
    """One accepted browser command and its resulting state, before user code runs."""

    client: ClientHandle
    client_id: ClientId
    target: GuiPlaybackHandle
    action: PlaybackAction
    value: float | None
    """Requested seek time, step direction (-1/+1), or speed; otherwise None."""
    state: PlaybackState


class GuiPlaybackHandle(_GuiHandle[None], GuiPlaybackProps):
    """Playback controls for a clock that Python owns.

    Assign ``time``, ``playing``, ``speed``, ``loop``, ``duration``, ``fps`` or
    ``buffering``, or ``update(...)`` several, without invoking callbacks.
    Nothing runs in the background: call :meth:`advance` from your render loop
    or publish the time yourself.
    """

    @property
    def state(self) -> PlaybackState:
        """A consistent snapshot; safe to keep after the next update."""
        props = self._impl.props
        names = _field_names(PlaybackState)
        return PlaybackState(**{name: getattr(props, name) for name in names})

    def on_update(
        self, func: Callable[[PlaybackEvent], NoneOrCoroutine]
    ) -> Callable[[PlaybackEvent], NoneOrCoroutine]:
        """Call ``func`` after a browser command has updated the handle. Read
        ``event.state`` rather than the handle, which may have advanced since."""
        return self._add_callback(func)

    def remove_update_callback(self, callback: Literal["all"] | Callable = "all") -> None:
        """Remove one update callback, or ``"all"`` of them."""
        self._remove_callback(callback)

    @override
    def _validate(self, props: Any, value: None) -> tuple[Any, None]:
        duration = _finite_number(props.duration, "duration")
        if not 0 <= _finite_number(props.time, "time") <= duration:
            raise ValueError("playback requires 0 <= time <= duration")
        _positive_number(props.speed, "speed")
        if props.fps is not None:
            _positive_number(props.fps, "fps")
        return props, value

    @override
    def _update_message(self, updates: dict[str, Any], props: Any) -> Message:
        # Bounds and playhead are coupled: retain one complete state, so a
        # reconnect cannot replay an old seek against another duration.
        return GuiUpdateMessage(self._impl.uuid, dataclasses.asdict(props))

    @override
    def _accepts_input(self) -> bool:
        return super()._accepts_input() and self.duration > 0

    @override
    def _receive(self, message: Any, client: ClientHandle, client_id: ClientId) -> _Reaction:
        try:
            self._command(message.action, message.value)
        except (TypeError, ValueError, OverflowError):
            return None
        value = message.value if message.action in ("seek", "step", "speed") else None
        event = PlaybackEvent(client, client_id, self, message.action, value, self.state)
        return tuple(self._impl.callbacks), event

    def advance(self, seconds: float) -> PlaybackState:
        """Advance by elapsed wall time × speed, respecting pause, buffering and
        loop, and return the resulting state. A non-looping timeline stops at
        its end; a looping one wraps. Callbacks are not called.
        """
        if _finite_number(seconds, "seconds") < 0:
            raise ValueError("seconds must be nonnegative")
        with self._impl.gui_api._lock:
            state = self.state
            if not state.playing or state.buffering or self.disabled or state.duration == 0:
                return state
            target = state.time + seconds * state.speed
            if target < state.duration:
                self.time = target
            elif state.loop:
                self.time = target % state.duration
            else:
                self.update(time=state.duration, playing=False)
            return self.state

    def _command(self, action: PlaybackAction, value: float) -> None:
        """Apply a validated intent against current state, never a stale browser copy."""
        state = self.state
        if action == "play":
            self.update(playing=True, time=0.0 if state.time >= state.duration else state.time)
        elif action == "pause":
            self.playing = False
        elif action == "seek":
            target = max(0.0, min(value, state.duration))
            if state.fps is not None:
                target = min(state.duration, math.floor(target * state.fps + 0.5) / state.fps)
            self.time = target
        elif action == "step":
            if state.fps is None or value not in (-1, 1):
                raise ValueError("step requires fps and a direction of -1 or 1")
            target = (math.floor(state.time * state.fps + 0.5) + value) / state.fps
            self.update(time=max(0.0, min(target, state.duration)), playing=False)
        elif action == "speed":
            self.speed = value
        else:
            self.loop = not state.loop


@dataclasses.dataclass(frozen=True)
class VideoTimelineEvent:
    """One browser's timeline for a video group, as that browser presents it."""

    client: ClientHandle
    client_id: ClientId
    target: GuiVideoControlsHandle
    time: float
    """Media time in seconds of the frame the group's leading video presented."""
    duration: float
    """Group duration in seconds; 0 until the videos' metadata loads."""
    playing: bool
    """Whether playback is meant to run; still true while it buffers."""
    rate: float
    loop: bool
    changed: bool
    """Whether this browser's timeline changed, as in its first report after it
    connects or its page becomes visible, a play, pause, rate, loop or duration
    change, or the frame presented after a seek or new source. False for a
    frame that playback presented on its own."""


class GuiVideoControlsHandle(_GuiHandle[None], GuiVideoControlsProps):
    """Controls for a video group whose playback belongs to each browser."""

    @override
    def _validate(self, props: Any, value: None) -> tuple[Any, None]:
        validate_layout_id(props.sync_group, "sync_group")
        return props, value

    @override
    def _accepts_input(self) -> bool:
        # Browsers report a timeline whether or not the controls are shown.
        return not self._impl.removed and bool(self._impl.callbacks)

    @override
    def _receive(self, message: Any, client: ClientHandle, client_id: ClientId) -> _Reaction:
        if message.time < 0 or message.duration < 0 or message.rate <= 0:
            return None
        fields = (message.time, message.duration, message.playing, message.rate, message.loop)
        event = VideoTimelineEvent(client, client_id, self, *fields, message.changed)
        return tuple(self._impl.callbacks), event

    def on_timeline(
        self, func: Callable[[VideoTimelineEvent], NoneOrCoroutine]
    ) -> Callable[[VideoTimelineEvent], NoneOrCoroutine]:
        """Call ``func`` with each browser's timeline for this group.

        While a callback is registered, every browser showing one of the
        group's videos reports, visible controls or not: each frame its leading
        (first visible) video presents, at most ``fps`` times a second when all
        videos share one ``fps``; each play, pause, seek, rate, loop or
        duration change; and once when it starts reporting or its page becomes
        visible. ``round(event.time * fps)`` is the presented frame's index.
        A shared scene can follow the browser whose last ``event.changed``
        report is the latest. One browser's callbacks run in order, each
        before its next event is handled, so keep them short.
        """
        self._add_callback(func)
        self._update({"_timeline": True})
        return func

    def remove_timeline_callback(self, callback: Literal["all"] | Callable = "all") -> None:
        """Remove one timeline callback, or ``"all"`` of them; browsers stop
        reporting once none remain."""
        with self._impl.gui_api._lock:
            self._remove_callback(callback)
            if not self._impl.callbacks and not self._impl.removed:
                self._update({"_timeline": False})


class GuiPlotlyHandle(_GuiHandle[None], GuiPlotlyProps):
    """Handle for a Plotly figure, kept as JSON rather than the caller's Figure."""

    _config: dict[str, Any] | None
    """The Plotly config every serialization of this plot carries."""

    @override
    def _validate(self, props: Any, value: None) -> tuple[Any, None]:
        _positive_number(props.aspect, "aspect")
        return props, value

    @property
    def figure(self) -> go.Figure:
        """Independent snapshot of the displayed figure. Assign it to publish edits."""
        return plotly_figure(self._impl.props._plotly_json_str)

    @figure.setter
    def figure(self, figure: go.Figure) -> None:
        self._update({"_plotly_json_str": plotly_json(figure, self._config)})


class GuiImageHandle(_GuiHandle[None], GuiImageProps):
    """Handle for an image."""

    _image: np.ndarray
    _jpeg_quality: int | None
    _user_format: Literal["auto", "jpeg", "png"]
    """The format the caller asked for, which ``_format`` resolves 'auto' from."""

    @property
    def image(self) -> np.ndarray:
        """A copy of the image. Synchronized automatically when assigned."""
        return self._image.copy()

    @image.setter
    def image(self, image: np.ndarray) -> None:
        self._encode(image, self._user_format)

    @property
    def format(self) -> Literal["auto", "jpeg", "png"]:
        """Image format. 'auto' will use PNG for RGBA images and JPEG for RGB."""
        return self._user_format

    @format.setter
    def format(self, value: Literal["auto", "jpeg", "png"]) -> None:
        self._encode(None, value)

    def _encode(self, image: np.ndarray | None, user_format: Any) -> None:
        """Publish ``image`` (None keeps the current one) in ``user_format``,
        encoding outside the lock and again if either changed meanwhile."""
        source = self._image if image is None else image
        prepared = prepare_image(source, user_format, self._jpeg_quality)
        with self._impl.gui_api._lock:
            if image is None and self._image is not source:
                prepared = prepare_image(self._image, user_format, self._jpeg_quality)
            elif image is not None and self._user_format != user_format:
                user_format = self._user_format
                prepared = prepare_image(image, user_format, self._jpeg_quality)
            snapshot, resolved_format, data = prepared
            height, width = snapshot.shape[:2]
            self._update(
                {"_format": resolved_format, "_data": data, "_width": width, "_height": height}
            )
            self._image, self._user_format = snapshot, user_format


@dataclasses.dataclass(frozen=True)
class CommandEvent:
    """A command trigger from a browser, as passed to callbacks."""

    client: ClientHandle
    """Client that triggered this command."""
    client_id: int
    """ID of that client."""
    target: CommandHandle
    """Command handle that was triggered."""


_RESERVED_HOTKEYS = {
    ("K", "cmd/ctrl"),
    ("P", "cmd/ctrl+shift"),
    ("E", "cmd/ctrl"),
    ("escape", None),
}


class CommandHandle(_HasIcon, _GuiHandle[None], CommandProps):
    """Handle for a command in the command palette (Ctrl/Cmd+K), optionally
    bound to a hotkey. Experimental: this API may change."""

    def __str__(self) -> str:
        return self._impl.uuid

    @override
    def _create_message(self) -> Message:
        impl = self._impl
        container = cast(str, impl.parent_container_id)
        return _messages.RegisterCommandMessage(impl.uuid, container, impl.props)

    @override
    def _validate(self, props: Any, value: None) -> tuple[Any, None]:
        if props.modifier is not None and not isinstance(props.modifier, str):
            raise TypeError("modifier must be a string or None")
        modifier = _messages._normalize_key_modifier(props.modifier)
        if props.hotkey is None and modifier is not None:
            raise ValueError("modifier requires hotkey to also be set.")
        if (props.hotkey, modifier) in _RESERVED_HOTKEYS:
            raise ValueError(
                "Leika reserves Cmd/Ctrl+K and Cmd/Ctrl+Shift+P for the "
                "command palette, and Cmd/Ctrl+E and Escape for pane zoom."
            )
        return dataclasses.replace(props, modifier=modifier), value

    @override
    def _update_message(self, updates: dict[str, Any], props: Any) -> Message:
        return _messages.CommandUpdateMessage(self._impl.uuid, updates)

    @override
    def _removal_message(self) -> Message:
        return _messages.RemoveCommandMessage(self._impl.uuid)

    @override
    def _receive(self, message: Any, client: ClientHandle, client_id: ClientId) -> _Reaction:
        return tuple(self._impl.callbacks), CommandEvent(client, client_id, self)

    def on_trigger(
        self, func: Callable[[CommandEvent], NoneOrCoroutine]
    ) -> Callable[[CommandEvent], NoneOrCoroutine]:
        """Call ``func`` when the command is triggered."""
        return self._add_callback(func)


_MAX_AUTO_CLOSE_SECONDS = 2_147_483.647
"""The longest delay a browser timer accepts."""


class NotificationHandle(_GuiHandle[None], NotificationProps):
    """Handle for a notification.

    Each update restarts its auto-close deadline. Loading notifications, and
    timeouts of None or 0, stay until a later update or removal.
    """

    _expiry_generation: int = 0
    _expiry_timer: asyncio.TimerHandle | None = None
    """The pending deadline; only the event loop touches it."""

    @override
    def _validate(self, props: Any, value: None) -> tuple[Any, None]:
        # A non-string title is left to the wire type check.
        if isinstance(props.title, str) and not props.title.strip():
            raise ValueError("Notification title must not be empty or only whitespace.")
        seconds = props.auto_close_seconds
        if seconds is not None:
            if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
                raise TypeError("auto_close_seconds must be a number or None.")
            seconds = float(seconds)
            if not math.isfinite(seconds) or not 0.0 <= seconds <= _MAX_AUTO_CLOSE_SECONDS:
                raise ValueError(
                    "auto_close_seconds must be within [0, 2147483.647] seconds or None."
                )
        return dataclasses.replace(props, auto_close_seconds=seconds), value

    @override
    def _create_message(self) -> Message:
        return _messages.NotificationShowMessage(self._impl.uuid, self._impl.props)

    @override
    def _update_message(self, updates: dict[str, Any], props: Any) -> Message:
        # The full props each time, so the client shares the show path.
        return _messages.NotificationUpdateMessage(self._impl.uuid, props)

    @override
    def _removal_message(self) -> Message:
        return _messages.RemoveNotificationMessage(self._impl.uuid)

    @override
    def _prepare(self, changes: dict[str, Any]) -> _Change | None:
        # Every update restarts the deadline, in the browser too, so even an
        # unchanged one is published.
        props = self._impl.props
        return super()._prepare(changes) or _Change(
            props, None, None, dataclasses.asdict(props), False
        )

    @override
    def _apply(self, change: _Change) -> None:
        super()._apply(change)
        self._restart_expiry()

    @override
    def _retire(self) -> None:
        super()._retire()
        self._restart_expiry()

    def _restart_expiry(self) -> None:
        """Replace the deadline that mirrors the browser's timer, so a closed
        notification is not replayed to browsers that connect later. The loop
        holds this handle weakly."""
        self._expiry_generation += 1
        generation, props = self._expiry_generation, self._impl.props
        delay = None if self._impl.removed or props.loading else props.auto_close_seconds or None
        handle = weakref.ref(self)
        loop = self._impl.gui_api._event_loop

        def expire() -> None:
            if (notification := handle()) is not None:
                notification._expire(generation)

        def install() -> None:
            if (notification := handle()) is None:
                return
            if notification._expiry_timer is not None:
                notification._expiry_timer.cancel()
            notification._expiry_timer = None if delay is None else loop.call_later(delay, expire)

        loop.call_soon_threadsafe(install)

    def _expire(self, generation: int) -> None:
        with self._impl.gui_api._lock:
            if self._impl.removed or generation != self._expiry_generation:
                return
            # The server can finish stopping between the timer and the removal.
            with contextlib.suppress(RuntimeError):
                self.remove()
