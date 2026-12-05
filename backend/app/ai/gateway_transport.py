"""Bounded async HTTP transport for the customer gateway.

The business service still owns authorization, message persistence and quota
settlement. Only the remote HTTP operation is cancellable. No external
requests are made on import, application startup or monitoring.
"""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
from typing import Awaitable, Callable, Mapping, Any

import httpx


DisconnectCheck = Callable[[], Awaitable[bool]]
disconnect_check: ContextVar[DisconnectCheck | None] = ContextVar(
    "gateway_disconnect_check", default=None
)


class GatewayClientDisconnected(RuntimeError):
    """The caller disconnected; do not try an alternate provider."""


async def post_with_deadline(
    client: httpx.AsyncClient, url: str, headers: Mapping[str, str],
    payload: Mapping[str, Any], timeout_seconds: float, check: DisconnectCheck,
) -> httpx.Response:
    """One cooperative wall-clock HTTP budget including the response body.

    Cancellation stops the local HTTP task. It does not prove that the
    provider stopped generating or that no tokens were consumed.
    """
    async def is_disconnected() -> bool:
        try:
            return await check()
        except Exception:
            # An unavailable request channel is not permission to keep
            # spending the customer's finite upstream request budget.
            return True

    async def disconnected() -> None:
        while True:
            if await is_disconnected():
                return
            await asyncio.sleep(0.05)

    async with asyncio.timeout(timeout_seconds):
        if await is_disconnected():
            raise GatewayClientDisconnected("customer disconnected before dispatch")
        upstream = asyncio.create_task(
            client.post(url, headers=dict(headers), json=dict(payload), timeout=timeout_seconds)
        )
        watcher = asyncio.create_task(disconnected())
        try:
            done, _ = await asyncio.wait(
                {upstream, watcher}, return_when=asyncio.FIRST_COMPLETED
            )
            if watcher in done:
                raise GatewayClientDisconnected("customer disconnected during dispatch")
            return await upstream
        finally:
            for task in (upstream, watcher):
                if not task.done():
                    task.cancel()
            await asyncio.gather(upstream, watcher, return_exceptions=True)
