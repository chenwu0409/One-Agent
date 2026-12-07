"""M2 unit/control tests must never silently fall through to a paid provider."""
import httpx
import pytest


@pytest.fixture(autouse=True)
def deny_real_network(monkeypatch):
    def blocked(*args,**kwargs):
        raise AssertionError("M2 offline test attempted a real HTTP transport")
    async def blocked_async(*args,**kwargs):
        raise AssertionError("M2 offline test attempted a real async HTTP transport")
    monkeypatch.setattr(httpx.HTTPTransport,"handle_request",blocked)
    monkeypatch.setattr(httpx.AsyncHTTPTransport,"handle_async_request",blocked_async)
