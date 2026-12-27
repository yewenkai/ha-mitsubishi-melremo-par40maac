"""HA config-entry lifecycle with real scheduling and simulated BLE."""

from types import MappingProxyType, SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("homeassistant")
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant

import custom_components.mitsubishi_matouch as integration
from custom_components.mitsubishi_matouch import (
    binary_sensor,
    climate,
    config_flow,
    sensor,
)
from custom_components.mitsubishi_matouch.btmatouch.const import MAOperationMode
from custom_components.mitsubishi_matouch.btmatouch.exceptions import MAPanelError
from custom_components.mitsubishi_matouch.btmatouch.models import Status
from custom_components.mitsubishi_matouch.btmatouch.thermostat import Thermostat


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", [False, True])
@pytest.mark.parametrize("hybrid", [False, True])
async def test_ha_entry_smoke(tmp_path, fault, hybrid):
    hass = HomeAssistant(str(tmp_path))
    hass.config_entries = SimpleNamespace(
        async_forward_entry_setups=AsyncMock(),
        async_unload_platforms=AsyncMock(return_value=True),
    )
    try:
        entry = ConfigEntry(
            subentries_data=None,
            domain="mitsubishi_matouch",
            version=1,
            minor_version=1,
            title="test",
            source="user",
            data={"pin": "0000"},
            unique_id="aa:bb:cc:dd:ee:ff",
            discovery_keys=MappingProxyType({}),
            options={
                "adaptive_polling": True,
                "hybrid_connection": True,
                "persistent_connection": False,
            }
            if hybrid
            else {},
            state=ConfigEntryState.SETUP_IN_PROGRESS,
        )
        assert config_flow.MAConfigFlow.async_supports_options_flow(entry)
        dev = SimpleNamespace(address=entry.unique_id.upper(), name="M/RC_40MAAC_TEST")
        wire = bytearray(50)
        wire[0], wire[6], wire[42] = 5, 18, 2
        fake = Status._from_bytes(wire)

        async def connect(self):
            self._conn = SimpleNamespace(is_connected=True, disconnect=AsyncMock())

        with (
            patch.object(bluetooth, "async_ble_device_from_address", return_value=dev),
            patch.object(bluetooth, "async_last_service_info", return_value=None),
            patch.object(Thermostat, "async_connect", connect),
            patch.object(Thermostat, "async_login", AsyncMock()),
            patch.object(Thermostat, "async_logout", AsyncMock()),
            patch.object(Thermostat, "async_apply_controls", AsyncMock()),
            patch.object(
                Thermostat,
                "async_get_status",
                AsyncMock(
                    return_value=fake,
                    side_effect=MAPanelError(9, 120) if fault else None,
                ),
            ) as read,
        ):
            assert await integration.async_setup_entry(hass, entry)
            co = entry.runtime_data.coordinator
            assert co.hybrid is hybrid
            assert co._thermostat.ready is (not hybrid and not fault)
            assert entry.unique_id == "aa:bb:cc:dd:ee:ff"
            assert entry.data["pin"] == "0000"
            entities = []
            for mod in (climate, sensor, binary_sensor):
                await mod.async_setup_entry(hass, entry, entities.extend)
            assert len(entities) == 14
            assert entities[0].available is not fault
            assert entities[-1].available
            if fault:
                assert co.panel_response == "0x09/0x78"
                read.side_effect = None
                await co.async_refresh()
            await co.async_set_operation_mode(MAOperationMode.HEAT)
            assert co.last_control == "confirmed" and co._thermostat.ready
            if hybrid:
                deadline = co._thermostat.reuse_until
                sessions = co._thermostat.sessions
                await co.async_refresh()
                assert co._thermostat.sessions == sessions
                assert co._thermostat.reuse_until == deadline
            assert await integration.async_unload_entry(hass, entry)
            assert not co._thermostat.ready
    finally:
        await hass.async_stop(force=True)
