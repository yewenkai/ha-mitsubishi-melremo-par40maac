"""Control refresh regressions without a running Home Assistant instance."""

import asyncio
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.mitsubishi_matouch.btmatouch.exceptions import (
    MAConnectionException,
)


@pytest.fixture
def coordinator(monkeypatch):
    """Stub only the HA imports and scheduling boundary around MACoordinator."""
    package = "custom_components.mitsubishi_matouch"
    with patch.dict("sys.modules", {
        "homeassistant.components": SimpleNamespace(bluetooth=None),
        "homeassistant.core": SimpleNamespace(HomeAssistant=object),
        "homeassistant.helpers.update_coordinator": SimpleNamespace(
            DataUpdateCoordinator=object, UpdateFailed=Exception
        ),
        f"{package}.models": SimpleNamespace(MAConfigEntry=object),
    }):
        module = import_module(f"{package}.coordinator")
        monkeypatch.setattr(module, "CONTROL_DEBOUNCE_SECONDS", 0)
        obj = object.__new__(module.MACoordinator)
        obj.hass = None
        obj.config_entry = SimpleNamespace(
            async_create_task=lambda hass, coro, name: asyncio.create_task(coro)
        )
        obj._control_refresh_task = None
        obj._control_generation = 1
        obj.last_exception = Exception("Update failed")
        obj.last_exception.__cause__ = MAConnectionException("BLE timeout")
        obj.last_update_success = False
        obj.async_refresh = AsyncMock()
        obj.async_request_refresh = AsyncMock()
        yield obj


@pytest.mark.asyncio
async def test_recovered_connection_ignores_previous_timeout(coordinator):
    """HA keeps last_exception even when the next refresh succeeds."""
    async def recover():
        coordinator.last_update_success = True

    coordinator.async_refresh.side_effect = recover
    coordinator.async_request_refresh.side_effect = recover
    await coordinator._async_request_control_refresh()
    coordinator.async_refresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_current_timeout_is_reported_to_both_callers(coordinator):
    """Coalesced requests must share the actual refresh result."""
    results = await asyncio.gather(
        coordinator._async_request_control_refresh(),
        coordinator._async_request_control_refresh(),
        return_exceptions=True,
    )
    assert all(error is coordinator.last_exception.__cause__ for error in results)
    coordinator.async_refresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_new_control_during_refresh_waits_for_followup(coordinator):
    """A later target needs another refresh before returning success."""
    async def refresh():
        if coordinator.async_refresh.await_count == 1:
            coordinator._control_generation += 1
        else:
            coordinator.last_update_success = True

    coordinator.async_refresh.side_effect = refresh
    await coordinator._async_request_control_refresh()
    assert coordinator.async_refresh.await_count == 2
