"""Support for Mitsubishi MA Touch thermostats."""

import logging

from homeassistant.components import bluetooth
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import CONF_INTERVAL, DEFAULT_SCAN_INTERVAL
from .coordinator import MACoordinator
from .models import MAConfig, MAConfigEntry, MAConfigEntryRuntimeData

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.CLIMATE,
    Platform.SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: MAConfigEntry) -> bool:
    """Handle config entry setup."""

    mac_address: str = entry.unique_id
    pin: str = entry.data.get("pin")

    if pin is None or len(pin) != 4:
        raise ConfigEntryNotReady(
            f"MA Touch thermostat '{mac_address}' is missing PIN configuration"
        )

    device = bluetooth.async_ble_device_from_address(
        hass, mac_address.upper(), connectable=True
    )

    if device is None:
        raise ConfigEntryNotReady(
            f"MA Touch thermostat '{mac_address}' could not be found"
        )

    config = MAConfig(
        mac_address=mac_address,
        pin=pin,
        scan_interval=getattr(entry, "options", {}).get(
            CONF_INTERVAL, DEFAULT_SCAN_INTERVAL
        ),
    )

    coordinator = MACoordinator(
        hass,
        config_entry=entry,
        pin=config.pin,
        scan_interval=config.scan_interval,
        ble_device=device,
    )

    entry.runtime_data = MAConfigEntryRuntimeData(
        config=config, coordinator=coordinator
    )

    # Fetch initial data so we have data when entities subscribe
    #
    # If the refresh fails, async_config_entry_first_refresh will
    # raise ConfigEntryNotReady and setup will try again later
    #
    # If you do not want to retry setup on failure, use
    # coordinator.async_refresh() instead
    if coordinator.persistent:

        async def stop(_event):
            await coordinator.async_shutdown()

        entry.async_on_unload(
            hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stop)
        )
    await coordinator.async_config_entry_first_refresh()

    entry.async_on_unload(entry.add_update_listener(update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MAConfigEntry) -> bool:
    """Handle config entry unload."""

    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.coordinator.async_shutdown()
    return True


async def update_listener(hass: HomeAssistant, entry: MAConfigEntry) -> None:
    """Handle config entry update."""

    await hass.config_entries.async_reload(entry.entry_id)
