"""Models for the btmatouch library."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Self

from ._structures import (
    _MAStatusResponse,
    _MAStruct,
)
from .const import (
    MAFanMode,
    MAOperationMode,
    MAVaneMode,
    _MAOperationModeFlags,
)

# Low nibble of status payload byte 42 (zero-based). Keep reserved values
# visible in diagnostics without inventing compressor activity.
UNIT_STATES = {
    0: "normal",
    1: "preheating",
    2: "defrosting",
    4: "waiting",
    5: "cooling",
    6: "heating",
    7: "compressor_off",
}

__all__ = [
    "Status",
]


@dataclass
class _BaseModel[StructType: _MAStruct](ABC):
    @classmethod
    @abstractmethod
    def _from_struct(cls: type[Self], struct: StructType) -> Self:
        """Convert the structure to a model."""

    @classmethod
    @abstractmethod
    def _struct_type(cls: type[Self]) -> type[StructType]:
        """Return the structure type associated with the model."""

    @classmethod
    def _from_bytes(cls: type[Self], data: bytes) -> Self:
        """Convert the data to a model."""
        return cls._from_struct(cls._struct_type().from_bytes(data))


@dataclass
class Status(_BaseModel[_MAStatusResponse]):
    """Status model."""

    max_cool_temperature: float | None
    min_cool_temperature: float | None
    max_heat_temperature: float | None
    min_heat_temperature: float | None
    max_auto_temperature: float | None
    min_auto_temperature: float | None
    cool_setpoint: float | None
    heat_setpoint: float | None
    room_temperature: float | None
    fan_mode: MAFanMode
    vane_mode: MAVaneMode
    hold: bool
    operation_mode: MAOperationMode
    single_auto: bool = False
    unit_state: int = 0
    horizontal_position: int = 0

    @property
    def reported_state(self) -> str:
        """Normal (0) does not independently establish compressor activity."""
        if self.operation_mode is MAOperationMode.OFF:
            return "off"
        return UNIT_STATES.get(self.unit_state, "unmapped")

    @classmethod
    def _from_struct(cls, struct: _MAStatusResponse) -> Self:
        return cls(
            max_cool_temperature=struct.max_cool_temperature,
            min_cool_temperature=struct.min_cool_temperature,
            max_heat_temperature=struct.max_heat_temperature,
            min_heat_temperature=struct.min_heat_temperature,
            max_auto_temperature=struct.max_auto_temperature,
            min_auto_temperature=struct.min_auto_temperature,
            cool_setpoint=struct.cool_setpoint,
            heat_setpoint=struct.heat_setpoint,
            room_temperature=struct.room_temperature,
            fan_mode=struct.fan_mode,
            vane_mode=struct.vane_mode,
            hold=struct.hold,
            unit_state=struct.unknown_8 & 0x0F,
            horizontal_position=(struct.unknown_8 >> 4) & 0x07,
            single_auto=bool(
                struct.operation_mode_flags & _MAOperationModeFlags.AUTO_SINGLE
            ),
            operation_mode=_decode_mode(struct.operation_mode_flags),
        )

    @classmethod
    def _struct_type(cls) -> type[_MAStatusResponse]:
        return _MAStatusResponse


def _decode_mode(flags: _MAOperationModeFlags) -> MAOperationMode:
    """Status frames report power in bit 1, unlike outbound control frames."""
    if not flags & _MAOperationModeFlags.FAN:
        return MAOperationMode.OFF
    if flags & (_MAOperationModeFlags.AUTO | _MAOperationModeFlags.AUTO_SINGLE):
        return MAOperationMode.AUTO
    if flags & _MAOperationModeFlags.DRY and flags & _MAOperationModeFlags.HEAT:
        return MAOperationMode.DRY
    if flags & _MAOperationModeFlags.HEAT:
        return MAOperationMode.HEAT
    if flags & _MAOperationModeFlags.COOL:
        return MAOperationMode.COOL
    return MAOperationMode.FAN
