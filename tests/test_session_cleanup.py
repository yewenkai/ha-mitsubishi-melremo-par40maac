"""Session resources must be released even after cancellation or a dropped link."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.mitsubishi_matouch.btmatouch.exceptions import (
    MAConnectionException,
)
from custom_components.mitsubishi_matouch.btmatouch.thermostat import Thermostat


@pytest.mark.asyncio
async def test_cancel_during_login_releases_lock_and_partial_frame():
    panel = Thermostat(pin=0, ble_device=SimpleNamespace(address="test"))
    client = SimpleNamespace(is_connected=False, disconnect=AsyncMock())
    panel._conn = client
    panel.async_connect = AsyncMock()
    started = asyncio.Event()

    async def login(**kwargs):
        panel._receive_buffer = b"partial"
        panel._response_future = asyncio.get_running_loop().create_future()
        started.set()
        await asyncio.Event().wait()

    panel.async_login = login
    task = asyncio.create_task(panel.__aenter__())
    await asyncio.wait_for(started.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not panel._connection_lock.locked()
    assert panel._conn is None and panel._response_future is None
    assert panel._receive_buffer == b""
    client.disconnect.assert_awaited_once()


@pytest.mark.asyncio
async def test_logout_error_and_late_disconnect_do_not_break_session():
    panel = Thermostat(pin=0, ble_device=SimpleNamespace(address="test"))
    client = SimpleNamespace(is_connected=True, disconnect=AsyncMock())
    panel._conn = client
    panel.async_connect = AsyncMock()
    panel.async_login = AsyncMock()
    panel.async_logout = AsyncMock(side_effect=MAConnectionException())
    async with panel:
        panel._response_future = asyncio.get_running_loop().create_future()
        panel._on_disconnected(object())
        assert not panel._response_future.done()
    client.disconnect.assert_awaited_once()
    assert panel._conn is None and not panel._connection_lock.locked()


@pytest.mark.asyncio
async def test_old_notifications_cannot_complete_new_request(monkeypatch):
    from custom_components.mitsubishi_matouch.btmatouch import thermostat

    old = SimpleNamespace(
        start_notify=AsyncMock(), is_connected=True, disconnect=AsyncMock()
    )
    monkeypatch.setattr(thermostat, "establish_connection", AsyncMock(return_value=old))
    panel = Thermostat(pin=0, ble_device=SimpleNamespace(address="test"))
    panel._async_read_char_str = AsyncMock(return_value="test")
    panel._on_message_received = AsyncMock()
    await panel.async_connect()
    notify = old.start_notify.await_args.args[1]
    await notify(None, b"first")
    await panel.async_disconnect()
    panel._conn = object()
    await notify(None, b"late")
    panel._on_message_received.assert_awaited_once_with(None, b"first")
