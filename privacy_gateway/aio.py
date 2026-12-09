"""The Gateway for asyncio code.

Masking and restoring are CPU work (regular expressions, and the name model for the hybrid
detector). Run directly in a coroutine they would stop the event loop for every other request.
`AsyncGateway` wraps a `Gateway` and runs each step in a worker thread:

    gw = AsyncGateway(Gateway())
    r = await gw.redact("Call Eleanor Whitfield on 07700 900123.")
    reply = await gw.chat(messages, llm)          # llm may be a normal or an async callable

It adds no logic of its own. Every method calls the same method of the wrapped `Gateway`, so the
checks, the holds and the errors are exactly those of the synchronous API.

Worker threads come from the event loop's default executor. Its size limits how many texts are
masked at once; set a larger executor on the loop if you need more.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import functools
import inspect
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from privacy_gateway.llm_client import Message

if TYPE_CHECKING:
    from privacy_gateway.gateway import ChatReply, Gateway, Redacted, Restored

__all__ = ["AsyncGateway"]

AnyLLM = Callable[[list[Message]], "str | Awaitable[str]"]


def _is_async_callable(fn: object) -> bool:
    """True for `async def` functions, partials of them, and objects whose __call__ is `async def`."""
    while isinstance(fn, functools.partial):
        fn = fn.func
    return inspect.iscoroutinefunction(fn) or inspect.iscoroutinefunction(getattr(fn, "__call__", None))


async def _await(value: Awaitable[str]) -> str:
    return await value


class AsyncGateway:
    """Async methods over one `Gateway`. Make it once and share it between tasks.

    Args:
        gateway: The `Gateway` to wrap. It stays usable directly, and `AsyncGateway.gateway`
            returns it (for `conversation()`, the vault, or a `StreamRestorer`).
    """

    def __init__(self, gateway: Gateway) -> None:
        self._gw = gateway

    @property
    def gateway(self) -> Gateway:
        """The wrapped synchronous Gateway."""
        return self._gw

    async def redact(self, text: str, **options: Any) -> Redacted:
        """`Gateway.redact` in a worker thread. Takes the same keyword arguments."""
        return await asyncio.to_thread(self._gw.redact, text, **options)

    async def restore(self, request_id: str, text: str, **options: Any) -> Restored:
        """`Gateway.restore` in a worker thread. Takes the same keyword arguments (`strict`)."""
        return await asyncio.to_thread(self._gw.restore, request_id, text, **options)

    async def guard(self, text: str | Redacted, **options: Any) -> None:
        """`Gateway.guard` in a worker thread: raises Held or EgressBlocked when the text may not go.

        Takes a str or a `Redacted`, and the same keyword arguments (`allow_held`).
        """
        await asyncio.to_thread(self._gw.guard, text, **options)

    async def forget(self, request_id: str) -> None:
        """`Gateway.forget` in a worker thread: delete this request's placeholder map now."""
        await asyncio.to_thread(self._gw.forget, request_id)

    async def chat(self, messages: list[Message], llm: AnyLLM, **options: Any) -> ChatReply:
        """`Gateway.chat` with an LLM that may be async. Takes the same keyword arguments.

        The whole of `Gateway.chat` runs in one worker thread, so the masking, the hold and outgoing
        checks and the restoring are that method's own code. Only the LLM call differs:

        - an async `llm` (for example `AsyncOpenAICompatible`) is awaited on this event loop, while
          the worker thread waits for its answer;
        - a normal `llm` is called in the worker thread, so a blocking client does not stop the loop.

        Either way the LLM receives only the masked messages. If this call is cancelled, a running
        async `llm` call is cancelled too.
        """
        loop = asyncio.get_running_loop()
        on_loop = _is_async_callable(llm)
        waiting: list[concurrent.futures.Future[str]] = []

        async def call_on_loop(masked: list[Message]) -> str:
            result = llm(masked)
            return await result if inspect.isawaitable(result) else result

        def shim(masked: list[Message]) -> str:
            if on_loop:
                future = asyncio.run_coroutine_threadsafe(call_on_loop(masked), loop)
            else:
                result = llm(masked)
                if not inspect.isawaitable(result):
                    return result
                # an async callable that did not look like one (a lambda around a coroutine)
                future = asyncio.run_coroutine_threadsafe(_await(result), loop)
            waiting.append(future)
            return future.result()

        try:
            return await asyncio.to_thread(self._gw.chat, messages, shim, **options)
        except asyncio.CancelledError:
            for future in waiting:
                future.cancel()
            raise
