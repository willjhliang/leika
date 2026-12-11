"""Running user callbacks and reporting failures of background work."""

from __future__ import annotations

import asyncio
import inspect
import sys
import traceback
from concurrent.futures import Executor, Future
from typing import Any, Callable


def print_async_exception(exc: BaseException) -> None:
    print("Task failed with exception:", file=sys.stderr)
    traceback.print_exception(type(exc), exc, exc.__traceback__)


def print_async_errors(future: Future[Any] | asyncio.Future[Any]) -> None:
    """Report a failed executor future or event-loop task; cancellation is an
    expected part of shutdown."""
    if not future.cancelled() and (exc := future.exception()) is not None:
        print_async_exception(exc)


def callback_result_is_awaitable(result: object) -> bool:
    return isinstance(result, Future) or inspect.isawaitable(result)


async def await_callback_result(result: object) -> None:
    """Await a concurrent future or any other awaitable a callback returned."""
    if isinstance(result, Future):
        await asyncio.wrap_future(result)
    elif inspect.isawaitable(result):
        await result


async def await_user_callback(executor: Executor, callback: Callable[..., Any], *args: Any) -> None:
    """Run a callback, then await any work it returns, reporting its failure.

    Coroutine functions, including objects with an async ``__call__``, start on
    the event loop; other callables run in ``executor`` so they cannot block it.
    """
    try:
        call = getattr(callback, "__call__", None)
        if inspect.iscoroutinefunction(callback) or inspect.iscoroutinefunction(call):
            result = callback(*args)
        else:
            result = await asyncio.wrap_future(executor.submit(callback, *args))
        await await_callback_result(result)
    except Exception as exc:
        # Cancellation is a BaseException and passes through, so teardown can
        # retire in-flight user work.
        print_async_exception(exc)
