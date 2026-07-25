"""Tests for batched MELRemo control requests."""

from types import MethodType

import pytest

from custom_components.mitsubishi_matouch.btmatouch.const import (
    MAFanMode,
    MAOperationMode,
    MAVaneMode,
    _MAOperationModeFlags,
)
from custom_components.mitsubishi_matouch.btmatouch.thermostat import Thermostat


@pytest.mark.asyncio
async def test_apply_controls_uses_one_session_for_related_controls() -> None:
    """Related controls should be applied in one ordered transaction."""

    thermostat = object.__new__(Thermostat)
    calls: list[tuple[str, object]] = []

    async def async_set_heat_setpoint(self, temperature) -> None:
        calls.append(("heat", temperature))

    async def async_set_cool_setpoint(self, temperature) -> None:
        calls.append(("cool", temperature))

    async def async_set_vane_mode(self, vane_mode) -> None:
        calls.append(("vane", vane_mode))

    async def async_write_control_request(self, **kwargs) -> None:
        calls.append(("fan", kwargs))

    thermostat.async_set_heat_setpoint = MethodType(
        async_set_heat_setpoint, thermostat
    )
    thermostat.async_set_cool_setpoint = MethodType(
        async_set_cool_setpoint, thermostat
    )
    thermostat.async_set_vane_mode = MethodType(
        async_set_vane_mode, thermostat
    )
    thermostat._async_write_control_request = MethodType(
        async_write_control_request, thermostat
    )

    await thermostat.async_apply_controls(
        current_operation_mode=MAOperationMode.COOL,
        cool_setpoint=23.5,
        heat_setpoint=19.0,
        fan_mode=MAFanMode.AUTO,
        vane_mode=MAVaneMode.STEP_3,
    )

    assert calls == [
        ("heat", 19.0),
        ("cool", 23.5),
        (
            "fan",
            {
                "flags_c": 0x01,
                "operation_mode_flags": (
                    _MAOperationModeFlags.POWER | _MAOperationModeFlags.COOL
                ),
                "fan_mode": MAFanMode.AUTO,
            },
        ),
        ("vane", MAVaneMode.STEP_3),
    ]


@pytest.mark.asyncio
async def test_apply_controls_changes_mode_before_related_controls() -> None:
    """A mode change should precede the follow-up controls."""

    thermostat = object.__new__(Thermostat)
    calls: list[tuple[str, object]] = []

    async def async_set_operation_mode(self, operation_mode) -> None:
        calls.append(("mode", operation_mode))

    async def async_set_heat_setpoint(self, temperature) -> None:
        calls.append(("heat", temperature))

    thermostat.async_set_operation_mode = MethodType(
        async_set_operation_mode, thermostat
    )
    thermostat.async_set_heat_setpoint = MethodType(
        async_set_heat_setpoint, thermostat
    )

    await thermostat.async_apply_controls(
        operation_mode=MAOperationMode.HEAT,
        heat_setpoint=21.0,
    )

    assert calls == [
        ("mode", MAOperationMode.HEAT),
        ("heat", 21.0),
    ]


@pytest.mark.asyncio
async def test_apply_controls_mode_only_avoids_follow_up() -> None:
    """A mode-only update should not emit another control."""

    thermostat = object.__new__(Thermostat)
    modes: list[MAOperationMode] = []

    async def async_set_operation_mode(self, operation_mode) -> None:
        modes.append(operation_mode)

    thermostat.async_set_operation_mode = MethodType(
        async_set_operation_mode, thermostat
    )

    await thermostat.async_apply_controls(operation_mode=MAOperationMode.OFF)

    assert modes == [MAOperationMode.OFF]
