"""
Single background worker for API requests that change the document index.

Parsing, embedding and storing a document is synchronous and can take many
seconds. Run directly inside an ``async def`` route it blocks the event loop,
so every other request (search, health checks) waits until it is finished.

The worker has exactly one thread on purpose: requests that change the index
still run one at a time, in arrival order, as they did on the event loop. Two
uploads of the same document therefore cannot interleave, and the
"may this caller replace it?" check stays valid until the write is done.
"""

import asyncio
import contextvars
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any, Callable, TypeVar

T = TypeVar("T")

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
