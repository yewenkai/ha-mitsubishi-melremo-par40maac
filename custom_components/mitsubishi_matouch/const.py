"""Constants for the Mitsubishi MA Touch integration."""

from homeassistant.components.climate import HVACMode
from homeassistant.components.climate.const import (
    FAN_AUTO,
    FAN_HIGH,
    FAN_LOW,
    FAN_MEDIUM,
)

from .btmatouch.const import MAFanMode, MAOperationMode, MAVaneMode

DOMAIN = "mitsubishi_matouch"

MANUFACTURER = "Mitsubishi Electric"
DEVICE_MODEL = "MELRemo wired controller"
DEVICE_MODEL_ID = "PAR-40MAAC"

VANE_AUTO = "auto"
VANE_POSITION_1 = "position_1"
VANE_POSITION_2 = "position_2"
VANE_POSITION_3 = "position_3"
VANE_POSITION_4 = "position_4"
VANE_POSITION_5 = "position_5"
VANE_SWING = "swing"

MA_TO_HA_HVAC: dict[MAOperationMode, HVACMode] = {
    MAOperationMode.OFF: HVACMode.OFF,
    MAOperationMode.AUTO: HVACMode.AUTO,
    MAOperationMode.HEAT: HVACMode.HEAT,
    MAOperationMode.COOL: HVACMode.COOL,
    MAOperationMode.DRY: HVACMode.DRY,
    MAOperationMode.FAN: HVACMode.FAN_ONLY,
}

HA_TO_MA_HVAC: dict[HVACMode, MAOperationMode] = {
    HVACMode.OFF: MAOperationMode.OFF,
    HVACMode.AUTO: MAOperationMode.AUTO,
    HVACMode.HEAT: MAOperationMode.HEAT,
    HVACMode.COOL: MAOperationMode.COOL,
    HVACMode.DRY: MAOperationMode.DRY,
    HVACMode.FAN_ONLY: MAOperationMode.FAN,
}

MA_TO_HA_FAN: dict[MAFanMode, str] = {
    MAFanMode.AUTO: FAN_AUTO,
    MAFanMode.HIGH: FAN_HIGH,
    MAFanMode.MEDIUM: FAN_MEDIUM,
    MAFanMode.LOW: FAN_LOW,
    MAFanMode.QUIET: "quiet",
}

HA_TO_MA_FAN: dict[str, MAFanMode] = {
    FAN_AUTO: MAFanMode.AUTO,
    FAN_HIGH: MAFanMode.HIGH,
    FAN_MEDIUM: MAFanMode.MEDIUM,
    FAN_LOW: MAFanMode.LOW,
    "quiet": MAFanMode.QUIET,
}

MA_TO_HA_VANE: dict[MAVaneMode, str] = {
    MAVaneMode.AUTO: VANE_AUTO,
    MAVaneMode.STEP_1: VANE_POSITION_1,
    MAVaneMode.STEP_2: VANE_POSITION_2,
    MAVaneMode.STEP_3: VANE_POSITION_3,
    MAVaneMode.STEP_4: VANE_POSITION_4,
    MAVaneMode.STEP_5: VANE_POSITION_5,
    MAVaneMode.SWING: VANE_SWING,
}

HA_TO_MA_VANE: dict[str, MAVaneMode] = {
    value: key for key, value in MA_TO_HA_VANE.items()
}

DEFAULT_SCAN_INTERVAL = 10
CONF_PERSISTENT = "persistent_connection"
CONF_INTERVAL = "poll_interval"
CONF_CAPABILITIES = "detect_capabilities"
CONF_ADAPTIVE = "adaptive_polling"
CONF_HYBRID = "hybrid_connection"
