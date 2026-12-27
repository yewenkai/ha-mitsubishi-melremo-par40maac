"""Diagnostics support for Mitsubishi MELRemo thermostats."""

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .models import MAConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: MAConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a config entry without exposing the PIN."""

    coordinator = entry.runtime_data.coordinator
    status = coordinator.data

    return {
        "device": {
            "adaptive_polling": coordinator.adaptive,
            "hybrid_connection": coordinator.hybrid,
            "quality_24h": coordinator.quality.summary(),
            "connection_source_changes_since_setup": coordinator.source_changes,
            "last_phases_ms": {
                "connect_ms": coordinator._thermostat.connect_ms,
                "login_ms": coordinator._thermostat.login_ms,
                **coordinator.quality.phases,
            },
            "panel_error": coordinator.panel_error,
            "panel_problem": coordinator.panel_problem,
            "capabilities": asdict(coordinator.capabilities)
            if coordinator.capabilities
            else None,
            "capability_status": coordinator._thermostat.info_state,
            "persistent_connection": coordinator.persistent,
            "sessions": coordinator._thermostat.sessions,
            "link_losses": coordinator._thermostat.link_losses,
            "uptime_seconds": coordinator._thermostat.uptime,
            "keepalive_failures": coordinator._thermostat.keepalive_failures,
            "firmware_version": coordinator.firmware_version,
            "software_version": coordinator.software_version,
            "last_update_success": coordinator.last_update_success,
            "state_cached": coordinator.cached_after_failure,
            "last_error": coordinator.last_error,
            "last_control": coordinator.last_control,
            "consecutive_failures": coordinator.failures,
            "last_success": coordinator.last_success.isoformat()
            if coordinator.last_success
            else None,
            "duration_ms": coordinator.duration_ms,
            "advertisement_rssi": coordinator.rssi,
            "update_interval_seconds": (
                coordinator.update_interval.total_seconds()
                if coordinator.update_interval is not None
                else None
            ),
        },
        "status": (
            {
                "unit_state_raw": status.unit_state,
                "reported_state": status.reported_state,
                "horizontal_vane_raw": status.horizontal_position,
                "single_auto": coordinator.single_auto,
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
