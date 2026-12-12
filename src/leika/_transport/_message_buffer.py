"""Ordered outgoing message queues with coalescing, retained replay and windows."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import threading
from bisect import bisect_right
from collections import deque
from collections.abc import AsyncGenerator, Iterator, Sequence

from .._messages import Message

_FILE_TRANSFER_BUFFER_BYTES = 8 * 1024 * 1024
"""Maximum queued file payload per client."""

_FILE_TRANSFER_BUFFER_PARTS = 256
"""Maximum queued and in-flight file parts per client."""

_WINDOW_MAX_BYTES = 8 * 1024 * 1024
"""Encoded bytes after which a window takes no further messages."""


@dataclasses.dataclass(frozen=True)
class QueuedMessage:
    """A message's bytes, encoded once at push, with the routing it was queued under."""

    data: bytes
    redundancy_key: str | None
    entity: tuple[str, object] | None
    purge_entities: tuple[tuple[str, object], ...]
    removal: bool
    delivery_scope: str | None
    file_bytes: int = 0

    @classmethod
    def prepare(cls, message: Message, file_bytes: int = 0) -> QueuedMessage:
        return cls(
            message.encode(),
            message.redundancy_key(),
            message.lifecycle_entity(),
            message.purge_entities(),
            message.lifecycle_phase == "remove",
            message.delivery_scope(),
            file_bytes,
        )


@dataclasses.dataclass(frozen=True)
class MessageWindow:
    """One outgoing batch and the file capacity it owns until it is sent."""

    messages: tuple[QueuedMessage, ...]
    last_message_id: int
    file_bytes: int = 0
    file_parts: int = 0


@dataclasses.dataclass(frozen=True, eq=False)
class _ScopeRequest:
    scope: str
    begin: QueuedMessage
    ready: QueuedMessage


class AsyncMessageBuffer:
    """Thread-safe queue of outgoing messages for one or all clients.

    A newer message replaces a queued one with the same redundancy key, and a
    removal purges its entity's messages. A persistent buffer retains state
    for clients that connect later and tracks each client's delivery; a
    connection-local buffer drops each message once it is in a window.
    """

    def __init__(
        self,
        event_loop: asyncio.AbstractEventLoop,
        persistent_messages: bool,
        *,
        max_window_size: int = 128,
        window_duration_sec: float = 1.0 / 60.0,
    ) -> None:
        self.event_loop = event_loop
        self.persistent_messages = persistent_messages
        self.max_window_size = max_window_size
        self.window_duration_sec = window_duration_sec
        self.message_event = asyncio.Event()
        self.flush_event = asyncio.Event()
        self.done = False
        self.atomic_counter = 0
        self._lock = threading.RLock()
        self._file_condition = threading.Condition(self._lock)
        self._scheduled: set[asyncio.Event] = set()
        """Events with a set pending on the loop, so wakeups coalesce."""
        self._next_id = 0
        self._queued: dict[int, QueuedMessage] = {}
        self._ids: list[int] = []
        """Sorted replay index, compacted when stale IDs outnumber live ones."""
        self._id_from_key: dict[str, int] = {}
        self._ids_from_entity: dict[tuple[str, object], set[int]] = {}
        self._tombstones: dict[int, None] = {}
        """Retained removals, in ID order, until every connected client has them."""
        self._sent_through: dict[int, int] = {}
        self._scope_requests: dict[int, _ScopeRequest] = {}
        self._file_bytes = 0
        self._file_parts = 0

    def __len__(self) -> int:
        """Number of queued or, when persistent, retained messages."""
        with self._lock:
            return len(self._queued)

    def push(self, message: Message, *, file_bytes: int = 0) -> bool:
        """Queue one message, returning whether the buffer is still open.

        ``file_bytes`` is file capacity its producer already reserved for it.
        """
        return self._insert((QueuedMessage.prepare(message, file_bytes),))

    def push_many(self, messages: Sequence[Message]) -> bool:
        """Queue related messages together, or none of them on a closed buffer."""
        return self._insert(tuple(QueuedMessage.prepare(message) for message in messages))

    def _insert(self, records: tuple[QueuedMessage, ...]) -> bool:
        with self._lock:
            if self.done:
                return False
            if not records:
                return True
            # Schedule first: a closed loop raises before any state changes.
            self._wake_locked()
            for record in records:
                stale = set()
                if record.redundancy_key in self._id_from_key:
                    stale.add(self._id_from_key[record.redundancy_key])
                for entity in record.purge_entities:
                    stale.update(self._ids_from_entity.get(entity, ()))
                for message_id in stale:
                    self._remove_locked(message_id)

                message_id = self._next_id
                self._next_id += 1
                self._queued[message_id] = record
                self._ids.append(message_id)
                if record.redundancy_key is not None:
                    self._id_from_key[record.redundancy_key] = message_id
                if record.entity is not None:
                    self._ids_from_entity.setdefault(record.entity, set()).add(message_id)
                if self.persistent_messages and record.removal:
                    self._tombstones[message_id] = None
            self._prune_tombstones_locked()
            return True

    def _remove_locked(self, message_id: int) -> None:
        record = self._queued.pop(message_id)
        if len(self._ids) > max(128, 2 * len(self._queued)):
            self._ids = list(self._queued)
        key = record.redundancy_key
        if key is not None and self._id_from_key.get(key) == message_id:
            del self._id_from_key[key]
        if record.entity is not None:
            entity_ids = self._ids_from_entity[record.entity]
            entity_ids.discard(message_id)
            if not entity_ids:
                del self._ids_from_entity[record.entity]
        self._tombstones.pop(message_id, None)

    def _prune_tombstones_locked(self) -> None:
        """Drop removals every connected client has been sent; a later client
        needs only the surviving state."""
        if self._tombstones:
            delivered = min(self._sent_through.values(), default=self._next_id - 1)
            while self._tombstones and (oldest := next(iter(self._tombstones))) <= delivered:
                self._remove_locked(oldest)

    def register_client(self, client_id: int) -> None:
        """Track a connected client's delivery of retained removals."""
        if self.persistent_messages:
            with self._lock:
                self._sent_through.setdefault(client_id, -1)

    def unregister_client(self, client_id: int) -> None:
        if self.persistent_messages:
            with self._lock:
                self._sent_through.pop(client_id, None)
                self._scope_requests.pop(client_id, None)
                self._prune_tombstones_locked()

    def mark_messages_sent(self, client_id: int, last_message_id: int) -> None:
        """Record a successful send through ``last_message_id``."""
        if self.persistent_messages:
            with self._lock:
                if client_id in self._sent_through:
                    self._sent_through[client_id] = last_message_id
                    self._prune_tombstones_locked()

    def request_delivery_scope(
        self, client_id: int, scope: str, begin_message: Message, ready_message: Message
    ) -> bool:
        """Switch one client to a retained scope, framed by begin and ready."""
        request = _ScopeRequest(
            scope,
            QueuedMessage.prepare(begin_message),
            QueuedMessage.prepare(ready_message),
        )
        with self._lock:
            if self.done or client_id not in self._sent_through:
                return False
            # The browser waits on this page, so it skips the batching delay.
            self._wake_locked()
            self._schedule_locked(self.flush_event)
            self._scope_requests[client_id] = request
            return True

    def delivery_scope_from_client(self, client_id: int) -> str | None:
        with self._lock:
            request = self._scope_requests.get(client_id)
        return None if request is None else request.scope

    def reserve_file_bytes(self, size: int) -> bool:
        """Reserve outgoing file capacity, blocking until it is available.

        Returns False once the buffer closes. Capacity stays reserved through
        the websocket send, not merely until the part leaves this buffer.
        """
        with self._file_condition:
            while not self.done and (
                self._file_bytes + size > _FILE_TRANSFER_BUFFER_BYTES
                or self._file_parts >= _FILE_TRANSFER_BUFFER_PARTS
            ):
                self._file_condition.wait()
            if self.done:
                return False
            self._file_bytes += size
            self._file_parts += 1
            return True

    def release_file_bytes(self, size: int, parts: int = 1) -> None:
        with self._file_condition:
            self._file_bytes -= size
            self._file_parts -= parts
            self._file_condition.notify_all()

    def file_transfer_must_be_deferred(self) -> bool:
        """Whether a synchronous transfer would wait on its own held delivery."""
        with self._lock:
            return self.atomic_counter > 0

    @contextlib.contextmanager
    def atomic(self) -> Iterator[None]:
        """Hold windows until the outermost block exits."""
        with self._lock:
            self.atomic_counter += 1
        try:
            yield
        finally:
            with self._lock:
                self.atomic_counter -= 1
                if not self.done:
                    self._wake_locked()

    def _wake_locked(self) -> None:
        if self.atomic_counter == 0:
            self._schedule_locked(self.message_event)

    def _schedule_locked(self, event: asyncio.Event) -> None:
        """Set ``event`` on the owning loop, with at most one set pending."""
        if event not in self._scheduled:
            self.event_loop.call_soon_threadsafe(self._set_event, event)
            self._scheduled.add(event)

    def _set_event(self, event: asyncio.Event) -> None:
        with self._lock:
            self._scheduled.discard(event)
        event.set()

    def flush(self) -> None:
        """Send pending messages without waiting out the batching delay."""
        with self._lock:
            if not self.done:
                self._schedule_locked(self.flush_event)

    def set_done(self) -> None:
        """Close the buffer, discarding queued messages and ending windows."""
        with self._lock:
            self.done = True
            for record in self._queued.values():
                if record.file_bytes:
                    self._file_bytes -= record.file_bytes
                    self._file_parts -= 1
            self._queued.clear()
            self._ids.clear()
            self._id_from_key.clear()
            self._ids_from_entity.clear()
            self._tombstones.clear()
            self._scope_requests.clear()
            self._file_condition.notify_all()
        # The loop may already be closed during teardown.
        with contextlib.suppress(RuntimeError):
            self.event_loop.call_soon_threadsafe(self.message_event.set)
            self.event_loop.call_soon_threadsafe(self.flush_event.set)

    def _ids_locked(self, after: int, through: int, scope: str | None = None) -> Iterator[int]:
        """Queued IDs in order; given a scope, only that scope's."""
        # Removals may compact ``_ids`` during iteration; keep this generation.
        ids = self._ids
        for index in range(bisect_right(ids, after), len(ids)):
            if ids[index] > through:
                break
            record = self._queued.get(ids[index])
            if record is not None and (scope is None or record.delivery_scope == scope):
                yield ids[index]

    async def window_generator(self, client_id: int) -> AsyncGenerator[MessageWindow, None]:
        """Yield ordered windows for one client until the buffer closes.

        A scope request first drains earlier global messages, then sends its
        begin message, the scope's retained messages and its ready message, all
        on this one ordered stream; live messages of other scopes are skipped.
        """
        self.register_client(client_id)
        cursor = -1  # The last message ID sent or skipped.
        scope: str | None = None
        request: _ScopeRequest | None = None  # Replaying or in effect.
        # A scope switch in progress: its first ``prefix`` items are the global
        # messages through ``cutoff``, then begin, the scope's messages and ready.
        replay: deque[int | QueuedMessage] = deque()
        prefix = cutoff = 0
        next_start = 0.0  # The next window's slot, on the loop's clock.
        early = self.window_duration_sec / 4
        flush_wait = self.event_loop.create_task(self.flush_event.wait())
        try:
            while not self.done:
                records: list[QueuedMessage] = []
                size = 0

                def add(record: QueuedMessage) -> bool:
                    nonlocal size
                    if records and (
                        len(records) >= self.max_window_size
                        or size + len(record.data) > _WINDOW_MAX_BYTES
                    ):
                        return False
                    records.append(record)
                    size += len(record.data)
                    return True

                with self._lock:
                    high_water = self._next_id - 1
                    latest = None if self.atomic_counter else self._scope_requests.get(client_id)
                    if latest is not None and latest is not request:
                        globals_ = [
                            message_id
                            for message_id in self._ids_locked(cursor, high_water)
                            if self._queued[message_id].delivery_scope is None
                        ]
                        scoped = self._ids_locked(-1, high_water, latest.scope)
                        replay = deque([*globals_, latest.begin, *scoped, latest.ready])
                        request, prefix, cutoff = latest, len(globals_), high_water
                    if self.atomic_counter:
                        pass
                    elif replay:
                        while replay:
                            item = replay[0]
                            record = (
                                item if isinstance(item, QueuedMessage) else self._queued.get(item)
                            )
                            if record is not None and not add(record):
                                break
                            replay.popleft()
                            if prefix and isinstance(item, int):
                                prefix -= 1
                                cursor = item
                        if not prefix:
                            cursor = max(cursor, cutoff)
                        if not replay and request is not None:
                            scope = request.scope
                    else:
                        for message_id in self._ids_locked(cursor, high_water):
                            record = self._queued[message_id]
                            wanted = record.delivery_scope is None or record.delivery_scope == scope
                            if wanted and not add(record):
                                break
                            if not self.persistent_messages:
                                self._remove_locked(message_id)
                            cursor = message_id
                        else:
                            cursor = high_water

                # A window that catches up holds the next one back until its
                # slot; a message waking an idle stream goes at once. Slots
                # come once per batching delay, counted from the previous slot
                # rather than from a late send, and a window may take one a
                # quarter delay early (the generic cell rate algorithm), so
                # timer lateness neither builds up nor merges a steady 60 Hz
                # stream's updates. Windows sent earlier than that, flushed or
                # replayed, take no slot.
                caught_up = bool(records) and not replay and cursor == high_water
                if records:
                    now = self.event_loop.time()
                    if now >= next_start - early:
                        next_start = max(next_start, now) + self.window_duration_sec
                    file_sizes = [record.file_bytes for record in records if record.file_bytes]
                    yield MessageWindow(tuple(records), cursor, sum(file_sizes), len(file_sizes))
                else:
                    if cursor >= 0:
                        self.mark_messages_sent(client_id, cursor)
                    await self.message_event.wait()
                    self.message_event.clear()
                if caught_up:
                    completed, _ = await asyncio.wait(
                        [flush_wait],
                        timeout=max(0.0, next_start - early - self.event_loop.time()),
                    )
                    if flush_wait in completed and not self.done:
                        self.flush_event.clear()
                        flush_wait = self.event_loop.create_task(self.flush_event.wait())
        finally:
            self.unregister_client(client_id)
            flush_wait.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await flush_wait
