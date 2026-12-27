"""Platform for Mitsubishi MA Touch climate entities."""

from typing import Any, ClassVar

from homeassistant.components.climate import (
    ATTR_TARGET_TEMP_HIGH,
    ATTR_TARGET_TEMP_LOW,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, PRECISION_HALVES, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import (
    CONNECTION_BLUETOOTH,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import MAConfigEntry
from .btmatouch.const import MA_MAX_TEMP, MA_MIN_TEMP, MAOperationMode
from .btmatouch.exceptions import MAException
from .const import (
    DEVICE_MODEL,
    DEVICE_MODEL_ID,
    HA_TO_MA_FAN,
    HA_TO_MA_HVAC,
    HA_TO_MA_VANE,
    MA_TO_HA_FAN,
    MA_TO_HA_HVAC,
    MA_TO_HA_VANE,
    MANUFACTURER,
)
from .coordinator import MACoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MAConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Handle config entry setup."""

    async_add_entities(
        [MAClimate(entry.runtime_data.coordinator)],
    )


async def async_unload_entry(hass: HomeAssistant, entry: MAConfigEntry) -> bool:
    """Unload a config entry."""

    return True


class MAClimate(CoordinatorEntity[MACoordinator], ClimateEntity):
    """Climate entity to represent an MA Touch thermostat."""

    _attr_entity_has_name = True
    _attr_name = None
    _attr_translation_key = "matouch"

    _BASE_FEATURES = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TARGET_TEMPERATURE_RANGE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.SWING_MODE
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_precision = PRECISION_HALVES
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = MA_MIN_TEMP
    _attr_max_temp = MA_MAX_TEMP
    _attr_hvac_modes: ClassVar[list[HVACMode]] = list(HA_TO_MA_HVAC.keys())
    _attr_fan_modes: ClassVar[list[str]] = list(HA_TO_MA_FAN.keys())
    _attr_swing_modes: ClassVar[list[str]] = list(HA_TO_MA_VANE.keys())

    _attr_hvac_mode: HVACMode | None = None
    _attr_hvac_action: HVACAction | None = None
    _attr_native_current_temperature: float | None = None
    _attr_native_target_temperature: float | None = None
    _attr_native_target_temperature_high: float | None = None
    _attr_native_target_temperature_low: float | None = None
    _attr_fan_mode: str | None = None
    _attr_swing_mode: str | None = None

    if not hasattr(ClimateEntity, "native_temperature_unit"):
        # Compatibility with HA releases predating the native temperature API.
        _attr_temperature_unit = UnitOfTemperature.CELSIUS
        current_temperature = property(
            lambda self: self._attr_native_current_temperature
        )
        target_temperature = property(lambda self: self._attr_native_target_temperature)
        target_temperature_low = property(
            lambda self: self._attr_native_target_temperature_low
        )
        target_temperature_high = property(
            lambda self: self._attr_native_target_temperature_high
        )

    def __init__(self, coordinator: MACoordinator):
        """Initialize the MA Touch entity."""

        super().__init__(coordinator)

        self._config = coordinator.config_entry.runtime_data.config
        self._attr_unique_id = f"matouch_{format_mac(self._config.mac_address)}"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, self._config.mac_address)},
            name=f"MA Touch {format_mac(self._config.mac_address)}",
            manufacturer=MANUFACTURER,
            model=DEVICE_MODEL,
            model_id=DEVICE_MODEL_ID,
            sw_version=coordinator.software_version,
            hw_version=coordinator.firmware_version,
        )

        self._sync_status()

    @property
    def available(self) -> bool:
        """Keep HomeKit responsive across one transient background failure."""
        return super().available or self.coordinator.cached_after_failure

    def _sync_capabilities(self):
        caps = self.coordinator.capabilities
        if caps:
            self._attr_hvac_modes = [
                mode
                for mode in HA_TO_MA_HVAC
                if mode == HVACMode.OFF or mode.value in caps.modes
            ]
            # A zero vane field on the 40MAAC does not rule out working vane
            # controls. Keep the original list when the field is inconclusive.
            if caps.fan_steps:
                self._attr_fan_modes = list(caps.speeds)
            if caps.vertical_vane:
                self._attr_swing_modes = [
                    "auto",
                    *[f"position_{i}" for i in range(1, caps.vertical_vane + 2)],
                    "swing",
                ]
            self._attr_target_temperature_step = caps.step_c

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""

        self._sync_status()
        super()._handle_coordinator_update()

    def _sync_status(self) -> None:
        status = self.coordinator.data

        self._sync_capabilities()
        self._attr_supported_features = self._BASE_FEATURES
        if status is None:
            return
        if self.coordinator.single_auto:
            self._attr_supported_features &= (
                ~ClimateEntityFeature.TARGET_TEMPERATURE_RANGE
            )
        match status.operation_mode:
            case MAOperationMode.AUTO:
                self._attr_min_temp = (
                    status.min_auto_temperature
                    if status.min_auto_temperature is not None
                    else MA_MIN_TEMP
                )
                self._attr_max_temp = (
                    status.max_auto_temperature
                    if status.max_auto_temperature is not None
                    else MA_MAX_TEMP
                )
                if self.coordinator.single_auto:
                    self._attr_native_target_temperature = status.cool_setpoint
                    self._attr_native_target_temperature_high = None
                    self._attr_native_target_temperature_low = None
                else:
                    self._attr_native_target_temperature = None
                    self._attr_native_target_temperature_high = status.cool_setpoint
                    self._attr_native_target_temperature_low = status.heat_setpoint
            case MAOperationMode.HEAT:
                self._attr_min_temp = (
                    status.min_heat_temperature
                    if status.min_heat_temperature is not None
                    else MA_MIN_TEMP
                )
                self._attr_max_temp = (
                    status.max_heat_temperature
                    if status.max_heat_temperature is not None
                    else MA_MAX_TEMP
                )
                self._attr_native_target_temperature = status.heat_setpoint
                self._attr_native_target_temperature_high = None
                self._attr_native_target_temperature_low = None
            case MAOperationMode.COOL | MAOperationMode.DRY:
                self._attr_min_temp = (
                    status.min_cool_temperature
                    if status.min_cool_temperature is not None
                    else MA_MIN_TEMP
                )
                self._attr_max_temp = (
                    status.max_cool_temperature
                    if status.max_cool_temperature is not None
                    else MA_MAX_TEMP
                )
                self._attr_native_target_temperature = status.cool_setpoint
                self._attr_native_target_temperature_high = None
                self._attr_native_target_temperature_low = None
            case _:
                self._attr_native_target_temperature = None
                self._attr_native_target_temperature_high = None
                self._attr_native_target_temperature_low = None

        self._attr_hvac_mode = MA_TO_HA_HVAC[status.operation_mode]
        self._attr_hvac_action = self._get_current_hvac_action()
        self._attr_native_current_temperature = status.room_temperature
        self._attr_fan_mode = MA_TO_HA_FAN.get(status.fan_mode)
        self._attr_swing_mode = MA_TO_HA_VANE.get(status.vane_mode)

    @property
    def extra_state_attributes(self):
        status = self.coordinator.data
        if self.coordinator.cached_after_failure:
            return {"state_cached": True, "last_success": self.coordinator.last_success}
        if not status or not self.coordinator.last_update_success:
            return {}
        if self._attr_hvac_action is None:
            source = "unknown"
        elif status.reported_state != "normal":
            source = "panel"
        elif status.operation_mode is MAOperationMode.FAN:
            source = "mode"
        else:
            source = "estimate"
        return {
            "panel_state": status.reported_state,
            "unit_state_raw": status.unit_state,
            "action_source": source,
        }

    def _get_current_hvac_action(self) -> HVACAction | None:
        """Return the current hvac action."""

        status = self.coordinator.data

        if status is None or status.operation_mode is MAOperationMode.OFF:
            return HVACAction.OFF

        # Explicit device states take precedence over the room-temperature estimate.
        explicit = {
            "preheating": HVACAction.PREHEATING,
            "defrosting": HVACAction.DEFROSTING,
            "waiting": HVACAction.IDLE,
            "cooling": HVACAction.COOLING,
            "heating": HVACAction.HEATING,
            "compressor_off": HVACAction.IDLE,
        }
        if status.reported_state in explicit:
            return explicit[status.reported_state]
        if status.reported_state == "unmapped":
            return None
        if status.operation_mode is MAOperationMode.FAN:
            return HVACAction.FAN
        if status.room_temperature is None:
            return None

        match status.operation_mode:
            case MAOperationMode.AUTO:
                if self.coordinator.single_auto:
                    target = status.cool_setpoint
                    if target is None:
                        return None
                    if status.room_temperature == target:
                        return HVACAction.IDLE
                    return (
                        HVACAction.HEATING
                        if status.room_temperature < target
                        else HVACAction.COOLING
                    )
                if (
                    status.heat_setpoint is not None
                    and status.room_temperature <= status.heat_setpoint
                ):
                    return HVACAction.HEATING
                if (
                    status.cool_setpoint is not None
                    and status.room_temperature >= status.cool_setpoint
                ):
                    return HVACAction.COOLING
                return HVACAction.IDLE
            case MAOperationMode.HEAT:
                return (
                    HVACAction.HEATING
                    if status.heat_setpoint is not None
                    and status.room_temperature <= status.heat_setpoint
                    else HVACAction.IDLE
                )
            case MAOperationMode.COOL:
                return (
                    HVACAction.COOLING
                    if status.cool_setpoint is not None
                    and status.room_temperature >= status.cool_setpoint
                    else HVACAction.IDLE
                )
            case MAOperationMode.DRY:
                return (
                    HVACAction.DRYING
                    if status.cool_setpoint is not None
                    and status.room_temperature >= status.cool_setpoint
                    else HVACAction.IDLE
                )
            case _:
                return HVACAction.IDLE

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set new target temperature."""

        try:
            if (temperature := kwargs.get(ATTR_TEMPERATURE)) is not None:
                match self.coordinator.requested_mode:
                    case MAOperationMode.AUTO if self.coordinator.single_auto:
                        await self.coordinator.async_set_cool_setpoint(temperature)
                    case MAOperationMode.HEAT:
                        await self.coordinator.async_set_heat_setpoint(temperature)
                    case MAOperationMode.COOL | MAOperationMode.DRY:
                        await self.coordinator.async_set_cool_setpoint(temperature)
                    case _:
                        raise ServiceValidationError(
                            "Target setpoint is ambiguous in this mode"
                        )

            target_low = kwargs.get(ATTR_TARGET_TEMP_LOW)
            target_high = kwargs.get(ATTR_TARGET_TEMP_HIGH)
            if target_low is not None or target_high is not None:
                if self.coordinator.single_auto:
                    raise ServiceValidationError(
                        "This panel uses a single automatic setpoint"
                    )
                await self.coordinator.async_set_targets(
                    heat_setpoint=target_low,
                    cool_setpoint=target_high,
                )
        except MAException as ex:
            raise HomeAssistantError(f"Failed to set temperature: {ex}") from ex
        except ValueError as ex:
            raise ServiceValidationError("Invalid temperature") from ex

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set new target HVAC mode."""

        try:
            await self.coordinator.async_set_operation_mode(HA_TO_MA_HVAC[hvac_mode])
        except MAException as ex:
            raise HomeAssistantError(f"Failed to set HVAC mode: {ex}") from ex

    async def async_set_fan_mode(self, fan_mode) -> None:
        """Set new target fan mode."""

        try:
            await self.coordinator.async_set_fan_mode(HA_TO_MA_FAN[fan_mode])
        except MAException as ex:
            raise HomeAssistantError(f"Failed to set fan mode: {ex}") from ex

    async def async_set_swing_mode(self, swing_mode) -> None:
        """Set new target swing operation."""

        try:
            await self.coordinator.async_set_vane_mode(HA_TO_MA_VANE[swing_mode])
        except MAException as ex:
            raise HomeAssistantError(f"Failed to set swing mode: {ex}") from ex
