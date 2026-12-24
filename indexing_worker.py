"""
Single background worker for API requests that change the document index.

Parsing, embedding and storing a document is synchronous and can take many
seconds. Run directly inside an ``async def`` route it blocks the event loop,
so every other request (search, health checks) waits until it is finished.

The worker has exactly one thread on purpose: requests that change the index
still run one at a time, in arrival order, as they did on the event loop. Two
uploads of the same document therefore cannot interleave. Requests that change
a document's owner or visibility use the same worker, so the "may this caller
replace it?" check stays valid until the write is done.

Scheduled folder scans run on their own thread. ``index_write_lock`` keeps their
writes to PostgreSQL and LanceDB from interleaving with the worker's.
"""

import asyncio
import contextvars
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial, wraps
from typing import Any, Callable, TypeVar

T = TypeVar("T")

# Held while one change is applied to PostgreSQL and LanceDB. Never take it on
# the event loop.
index_write_lock = threading.RLock()


def holding_index_write_lock(func: Callable[..., T]) -> Callable[..., T]:
    """Decorator: run a synchronous job while holding ``index_write_lock``."""
    @wraps(func)
    def locked(*args: Any, **kwargs: Any) -> T:
        with index_write_lock:
            return func(*args, **kwargs)
    return locked


_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="indexing")


async def run_in_indexing_worker(func: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    """Run ``func`` on the indexing thread and return (or raise) its outcome.

    Shielded: if the request is cancelled, queued or running work still
    completes, so its own cleanup always happens.
    """
    context = contextvars.copy_context()
    future = asyncio.get_running_loop().run_in_executor(
        _executor, partial(context.run, func, *args, **kwargs)
    )
    return await asyncio.shield(future)
