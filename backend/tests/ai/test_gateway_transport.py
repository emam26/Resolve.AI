import asyncio

import httpx
import pytest

from backend.app.ai.gateway_transport import GatewayClientDisconnected, post_with_deadline


def test_async_http_deadline_cancels_slow_upstream():
    async def scenario():
        cancelled = asyncio.Event()

        async def handler(request):
            try:
                await asyncio.sleep(5)
                return httpx.Response(200, json={"ok": True}, request=request)
            finally:
                cancelled.set()

        async def connected():
            return False

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(TimeoutError):
                await post_with_deadline(client, "https://synthetic.invalid", {}, {}, 0.05, connected)
            assert cancelled.is_set()

    asyncio.run(scenario())


def test_disconnect_cancels_upstream_and_pre_dispatch_check():
    async def scenario():
        started, cancelled = asyncio.Event(), asyncio.Event()
        calls = []

        async def handler(request):
            calls.append(1)
            started.set()
            try:
                await asyncio.sleep(5)
                return httpx.Response(200, json={}, request=request)
            finally:
                cancelled.set()

        async def disconnected():
            return started.is_set()

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(GatewayClientDisconnected):
                await post_with_deadline(client, "https://synthetic.invalid", {}, {}, 1, disconnected)
            assert cancelled.is_set() and calls == [1]
            with pytest.raises(GatewayClientDisconnected):
                await post_with_deadline(client, "https://synthetic.invalid", {}, {}, 1, disconnected)
            assert calls == [1]

    asyncio.run(scenario())


def test_successful_async_request_cleans_up_disconnect_watcher():
    async def scenario():
        async def handler(request):
            return httpx.Response(200, json={"ok": True}, request=request)

        async def connected():
            return False

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await post_with_deadline(client, "https://synthetic.invalid", {}, {}, 1, connected)
            assert result.json() == {"ok": True}

    asyncio.run(scenario())


def test_pre_dispatch_check_failure_is_treated_as_disconnect():
    async def scenario():
        calls = []

        async def handler(request):
            calls.append(request)
            return httpx.Response(200, request=request)

        async def unavailable_check():
            raise RuntimeError("request channel unavailable")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(GatewayClientDisconnected):
                await post_with_deadline(
                    client, "https://synthetic.invalid", {}, {}, 1, unavailable_check
                )
        assert calls == []

    asyncio.run(scenario())
