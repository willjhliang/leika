"""Named pages, each with its own panes, saved layout and control panel."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from typing import TYPE_CHECKING, NewType

from . import _messages
from ._gui_api import GuiApi
from ._panes import Panes
from ._validation import StrictAttributes, validate_layout_id, validate_string

if TYPE_CHECKING:
    from ._server import Server


PageId = NewType("PageId", str)


def _validate_page_name(value: object) -> str:
    name = validate_string(value, "page name")
    if not name.strip():
        raise ValueError("page name must not be empty or only whitespace.")
    return name


def _page_name_from_label(value: object) -> str:
    return "Main" if value is None or value == "" else _validate_page_name(value)


class Page(StrictAttributes):
    """A named page: its panes, and the control panel shown while it is selected."""

    def __init__(self, owner: Pages, page_id: str, name: str, panes: Panes, gui: GuiApi) -> None:
        self._owner = owner
        self._page_id = page_id
        self._name = name
        self._panes = panes
        self._gui = gui

    @property
    def panes(self) -> Panes:
        """This page's panes."""
        return self._panes

    @property
    def gui(self) -> GuiApi:
        """This page's control panel and commands."""
        return self._gui

    @property
    def page_id(self) -> PageId:
        """Stable identifier that keeps the page's browser-saved layout."""
        return PageId(self._page_id)

    @property
    def name(self) -> str:
        """Unique name listed in the control panel's page menu; assigning renames
        the page."""
        with self._owner._lock:
            return self._name

    @name.setter
    def name(self, value: str) -> None:
        self._owner._rename(self, _validate_page_name(value))


class Pages(StrictAttributes):
    """The workspace's pages, starting with :attr:`default`; iterating yields
    them in the order added.

    Each page has its own panes, control panel and saved layout, and pane IDs
    are local to it.
    """

    def __init__(self, owner: Server, default_name: str) -> None:
        self._owner = owner
        self._lock = threading.RLock()
        self._page_from_page_id: dict[str, Page] = {}
        self._default = self._add(default_name, "default", is_default=True)

    @property
    def default(self) -> Page:
        """The first page, whose panes and GUI are ``server.panes`` and ``server.gui``."""
        return self._default

    def _check_name_available(self, name: str, excluding: Page | None = None) -> None:
        if any(p is not excluding and p._name == name for p in self._page_from_page_id.values()):
            raise ValueError(f"Page name {name!r} already exists.")

    def _add(self, name: str, page_id: str, *, is_default: bool) -> Page:
        with self._lock:
            if page_id in self._page_from_page_id:
                raise ValueError(f"Page ID {page_id!r} already exists.")
            self._check_name_available(name)
            panes = Panes(self._owner, page_id)
            server = self._owner
            server._websock_server.queue_messages_or_raise(
                (
                    _messages.PageCreateMessage(page_id=page_id, name=name, is_default=is_default),
                    panes._snapshot_message(),
                    _messages.PageCatalogMessage(page_ids=(*self._page_from_page_id, page_id)),
                )
            )
            gui = GuiApi(
                server,
                thread_executor=server._thread_executor,
                event_loop=server._event_loop,
                page_id=page_id,
                orders=server._gui_orders,
            )
            page = Page(self, page_id, name, panes, gui)
            self._page_from_page_id[page_id] = page
            return page

    def add(self, name: str, *, page_id: str | None = None) -> Page:
        """Add a page and return it.

        Args:
            name: Unique name listed in the control panel's page menu, not
                empty or only whitespace.
            page_id: Stable ID that keeps the page's browser-saved layout across
                restarts; a UUID by default.
        """
        name = _validate_page_name(name)
        page_id = str(uuid.uuid4()) if page_id is None else validate_layout_id(page_id, "Page ID")
        return self._add(name, page_id, is_default=False)

    def _rename(self, page: Page, name: str) -> None:
        with self._lock:
            if page._name == name:
                return
            self._check_name_available(name, page)
            self._owner._websock_server.queue_message_or_raise(
                _messages.PageUpdateMessage(page_id=page._page_id, name=name)
            )
            page._name = name

    def __len__(self) -> int:
        with self._lock:
            return len(self._page_from_page_id)

    def __iter__(self) -> Iterator[Page]:
        with self._lock:
            return iter(tuple(self._page_from_page_id.values()))
