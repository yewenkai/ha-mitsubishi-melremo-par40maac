"""Diagnostics support for Mitsubishi MELRemo thermostats."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PIN
from homeassistant.core import HomeAssistant

from .models import MAConfigEntry

TO_REDACT = {CONF_PIN}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: MAConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a config entry without exposing the PIN."""

    coordinator = entry.runtime_data.coordinator
    status = coordinator.data

    return {
        "entry": {
            "title": entry.title,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "device": {
            "firmware_version": coordinator.firmware_version,
            "software_version": coordinator.software_version,
            "last_update_success": coordinator.last_update_success,
            "last_error": (
                str(coordinator.last_exception)
                if coordinator.last_exception is not None
                else None
            ),
            "update_interval_seconds": (
                coordinator.update_interval.total_seconds()
                if coordinator.update_interval is not None
                else None
            ),
        },
        "status": (
            {
                "operation_mode": status.operation_mode.name,
                "room_temperature": status.room_temperature,
                "heat_setpoint": status.heat_setpoint,
                "cool_setpoint": status.cool_setpoint,
                "fan_mode": status.fan_mode.name,
                "vane_mode": status.vane_mode.name,
                "hold": status.hold,
                "min_heat_temperature": status.min_heat_temperature,
                "max_heat_temperature": status.max_heat_temperature,
                "min_cool_temperature": status.min_cool_temperature,
                "max_cool_temperature": status.max_cool_temperature,
                "min_auto_temperature": status.min_auto_temperature,
                "max_auto_temperature": status.max_auto_temperature,
            }
            if status is not None
            else None
        ),
    }
