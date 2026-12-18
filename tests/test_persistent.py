"""Exercise actual session locking and lifecycle without a physical panel."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.mitsubishi_matouch.btmatouch import thermostat as lib
from custom_components.mitsubishi_matouch.btmatouch.exceptions import (
    MAConnectionException,
    MAStateException,
)


@pytest.fixture
def panel(monkeypatch):
    controller = lib.Thermostat(0, SimpleNamespace(address="test"))
    controller.persistent = True

    async def connect():
        controller._conn = SimpleNamespace(is_connected=True, disconnect=AsyncMock())

    controller.async_connect = AsyncMock(side_effect=connect)
    controller.async_login = AsyncMock()
    controller.async_logout = AsyncMock()
    controller._async_read_char = AsyncMock()
    monkeypatch.setattr(lib, "KEEPALIVE_INTERVAL", 0.01)
    return controller


@pytest.mark.asyncio
async def test_keepalive_reuse_and_shutdown(panel):
    read = asyncio.Event()
    panel._async_read_char.side_effect = lambda uuid: read.set()
    async with panel:
        assert panel.ready
        client = panel._conn
    await asyncio.wait_for(read.wait(), 1)
    async with panel:
        count = panel._async_read_char.await_count
        await asyncio.sleep(0.025)
        assert panel._async_read_char.await_count == count
    assert panel.sessions == 1
    panel.async_login.assert_awaited_once()
    await panel.async_close(shutdown=True)
    await panel.async_close(shutdown=True)
    assert panel._idle_task is None and not panel.ready
    panel.async_logout.assert_awaited_once()
    client.disconnect.assert_awaited_once()
    with pytest.raises(MAStateException):
        async with panel:
            pytest.fail("closing panel must not reconnect")


@pytest.mark.asyncio
async def test_hybrid_expires_without_another_poll(panel):
    panel.persistent = False
    async with panel:
        panel.reuse_until = lib.monotonic() + 0.05
    await asyncio.wait_for(panel._idle_task, 1)
    assert not panel.ready
    panel.async_logout.assert_awaited_once()


@pytest.mark.asyncio
async def test_keepalive_failure_drops_then_reconnects(panel):
    panel._async_read_char.side_effect = MAConnectionException()
    async with panel:
        client = panel._conn
    await asyncio.wait_for(panel._idle_task, 1)
    assert not panel.ready and panel.keepalive_failures == 1
    client.disconnect.assert_awaited_once()
    async with panel:
        assert panel.sessions == 2
    await panel.async_close()


@pytest.mark.asyncio
async def test_dropped_client_released_before_reconnect(panel):
    async with panel:
        old = panel._conn
    old.is_connected = False
    panel._on_disconnected(old)
    async with panel:
        old.disconnect.assert_awaited_once()
        assert panel.link_losses == 1 and panel.sessions == 2
    await panel.async_close()


@pytest.mark.asyncio
async def test_exception_breaks_persistent_session(panel):
    with pytest.raises(MAConnectionException):
        async with panel:
            raise MAConnectionException()
    assert not panel.ready and not panel._connection_lock.locked()
    assert panel._idle_task is None


@pytest.mark.asyncio
async def test_no_poll_eventually_frees_slot(panel, monkeypatch):
    monkeypatch.setattr(lib, "IDLE_RELEASE", 0)
    async with panel:
        pass
    await asyncio.wait_for(panel._idle_task, 1)
    assert panel._conn is None
    panel.async_logout.assert_awaited_once()
