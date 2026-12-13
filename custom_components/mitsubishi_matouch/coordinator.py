"""Data update coordinator for Mitsubishi MA Touch thermostats."""

import asyncio
import logging
from datetime import timedelta
from dataclasses import replace

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from bleak.backends.device import BLEDevice

from .btmatouch.const import MAOperationMode, MAFanMode, MAVaneMode
from .btmatouch.thermostat import Status, Thermostat
from .btmatouch.exceptions import (
    MAAuthException,
    MAConnectionException,
    MAControlRequestFailedException,
    MAException,
)

from .models import MAConfigEntry

_LOGGER = logging.getLogger(__name__)

CONTROL_DEBOUNCE_SECONDS = 0.25


class MACoordinator(DataUpdateCoordinator):
    """Mitsubishi MA Touch data update coordinator."""

    def __init__(self, hass: HomeAssistant, config_entry: MAConfigEntry, pin: str, scan_interval: int, ble_device: BLEDevice):
        """Initialize the coordinator."""

        super().__init__(
            hass,
            _LOGGER,
            # Name of the data. For logging purposes.
            name=ble_device.address,
            config_entry=config_entry,
            # Polling interval. Will only be polled if there are subscribers.
            update_interval=timedelta(seconds=scan_interval),
            # Set always_update to `False` if the data returned from the
            # api can be compared via `__eq__` to avoid duplicate updates
            # being dispatched to listeners
            always_update=True,
        )

        self._thermostat = Thermostat(
            pin=int(pin, 16),
            ble_device=ble_device,
        )
        self._mac_address = ble_device.address
        self._target_heat_setpoint: float | None = None
        self._target_cool_setpoint: float | None = None
        self._target_operation_mode: MAOperationMode | None = None
        self._target_fan_mode: MAFanMode | None = None
        self._target_vane_mode: MAVaneMode | None = None
        self._control_generation = 0
        self._control_refresh_task: asyncio.Task[None] | None = None

    @property
    def firmware_version(self) ->  str | None:
        """Get the thermostat firmware version."""

        return self._thermostat.firmware_version

    @property
    def software_version(self) -> str | None:
        """Get the thermostat software version."""

        return self._thermostat.software_version

    async def _async_setup(self) -> None:
        """Set up the coordinator

        This is the place to set up your coordinator,
        or to load data, that only needs to be loaded once.

        This method will be called automatically during
        coordinator.async_config_entry_first_refresh.
        """

    async def _async_update_data(self) -> Status:
        """Fetch data from API endpoint.

        This is the place to pre-process the data to lookup tables
        so entities can quickly look up their data.
        """

        try:
            ble_device = bluetooth.async_ble_device_from_address(
                self.hass,
                self._mac_address.upper(),
                connectable=True,
            )
            if ble_device is None:
                raise MAConnectionException(
                    "Thermostat is not currently reachable through a connectable Bluetooth adapter"
                )
            self._thermostat.update_ble_device(ble_device)

            # Note: asyncio.TimeoutError and aiohttp.ClientError are already
            # handled by the data update coordinator.
            async with self._thermostat as thermostat:
                targets = (
                    self._target_heat_setpoint,
                    self._target_cool_setpoint,
                    self._target_operation_mode,
                    self._target_fan_mode,
                    self._target_vane_mode,
                )

                try:
                    await thermostat.async_apply_controls(
                        current_operation_mode=(
                            self.data.operation_mode if self.data is not None else None
                        ),
                        heat_setpoint=targets[0],
                        cool_setpoint=targets[1],
                        operation_mode=targets[2],
                        fan_mode=targets[3],
                        vane_mode=targets[4],
                    )
                except MAControlRequestFailedException:
                    self._clear_applied_targets(targets)
                    raise
                else:
                    self._clear_applied_targets(targets)

                status = await thermostat.async_get_status()
                return self._apply_pending_targets_to_status(status)
        except MAAuthException as ex:
            raise UpdateFailed(f"Authentication failed: {ex}") from ex
            # Raising ConfigEntryAuthFailed will cancel future updates
            # and start a config flow with SOURCE_REAUTH (async_step_reauth)
            # raise ConfigEntryAuthFailed from ex
        except MAControlRequestFailedException as ex:
            raise UpdateFailed(f"Control request failed: {ex}") from ex
        except MAException as ex:
            raise UpdateFailed(f"Error communicating with thermostat: {ex}") from ex

    def _clear_applied_targets(
        self,
        targets: tuple[
            float | None,
            float | None,
            MAOperationMode | None,
            MAFanMode | None,
            MAVaneMode | None,
        ],
    ) -> None:
        """Clear targets that were not replaced while the BLE request was running."""

        attributes = (
            "_target_heat_setpoint",
            "_target_cool_setpoint",
            "_target_operation_mode",
            "_target_fan_mode",
            "_target_vane_mode",
        )
        for attribute, target in zip(attributes, targets, strict=True):
            if getattr(self, attribute) == target:
                setattr(self, attribute, None)

    def _apply_optimistic_update(self, **changes) -> None:
        """Apply optimistic status changes to coordinator data."""

        previous = self.data
        if previous is None:
            return

        self.async_set_updated_data(replace(previous, **changes))

    def _apply_pending_targets_to_status(self, status: Status) -> Status:
        """Overlay queued control targets on fetched status to avoid UI bounce-back."""

        changes: dict[str, float | MAOperationMode | MAFanMode | MAVaneMode] = {}

        if self._target_heat_setpoint is not None:
            changes["heat_setpoint"] = self._target_heat_setpoint
        if self._target_cool_setpoint is not None:
            changes["cool_setpoint"] = self._target_cool_setpoint
        if self._target_operation_mode is not None:
            changes["operation_mode"] = self._target_operation_mode
        if self._target_fan_mode is not None:
            changes["fan_mode"] = self._target_fan_mode
        if self._target_vane_mode is not None:
            changes["vane_mode"] = self._target_vane_mode

        if not changes:
            return status

        return replace(status, **changes)

    def _raise_if_request_failed(self) -> None:
        """Raise request failures from the latest refresh for service handling."""

        # HA retains last_exception after a successful refresh.
        if self.last_update_success:
            return

        last_exception = self.last_exception
        if last_exception is None:
            return

        root_exception = last_exception.__cause__ or last_exception
        if isinstance(root_exception, MAException):
            raise root_exception

    async def _async_request_control_refresh(self) -> None:
        """Coalesce controls arriving at nearly the same time into one BLE session."""

        task = self._control_refresh_task
        if task is None or task.done():
            task = self.config_entry.async_create_task(
                self.hass,
                self._async_debounced_control_refresh(),
                "Mitsubishi MELRemo control refresh",
            )
            self._control_refresh_task = task

        await asyncio.shield(task)

    async def _async_debounced_control_refresh(self) -> None:
        """Wait briefly for related control changes before refreshing."""

        await asyncio.sleep(CONTROL_DEBOUNCE_SECONDS)
        while True:
            generation = self._control_generation
            # We already batch controls here. Wait for the locked refresh itself,
            # since async_request_refresh can return before queued work runs.
            await self.async_refresh()
            if generation == self._control_generation:
                self._raise_if_request_failed()
                return

    async def async_set_targets(
        self,
        *,
        heat_setpoint: float | None = None,
        cool_setpoint: float | None = None,
        operation_mode: MAOperationMode | None = None,
        fan_mode: MAFanMode | None = None,
        vane_mode: MAVaneMode | None = None,
    ) -> None:
        """Queue one or more controls and apply them in one refresh."""

        changes: dict[str, float | MAOperationMode | MAFanMode | MAVaneMode] = {}
        if heat_setpoint is not None:
            self._target_heat_setpoint = heat_setpoint
            changes["heat_setpoint"] = heat_setpoint
        if cool_setpoint is not None:
            self._target_cool_setpoint = cool_setpoint
            changes["cool_setpoint"] = cool_setpoint
        if operation_mode is not None:
            self._target_operation_mode = operation_mode
            changes["operation_mode"] = operation_mode
        if fan_mode is not None:
            self._target_fan_mode = fan_mode
            changes["fan_mode"] = fan_mode
        if vane_mode is not None:
            self._target_vane_mode = vane_mode
            changes["vane_mode"] = vane_mode

        if not changes:
            return

        self._control_generation += 1
        self._apply_optimistic_update(**changes)
        await self._async_request_control_refresh()

    async def async_set_heat_setpoint(self, temperature: float) -> None:
        """Sets the heat setpoint."""

        await self.async_set_targets(heat_setpoint=temperature)

    async def async_set_cool_setpoint(self, temperature: float) -> None:
        """Sets the cool setpoint."""

        await self.async_set_targets(cool_setpoint=temperature)

    async def async_set_operation_mode(self, operation_mode: MAOperationMode) -> None:
        """Sets the operation mode."""

        await self.async_set_targets(operation_mode=operation_mode)

    async def async_set_fan_mode(self, fan_mode: MAFanMode) -> None:
        """Sets the fan mode."""

        await self.async_set_targets(fan_mode=fan_mode)

    async def async_set_vane_mode(self, vane_mode: MAVaneMode) -> None:
        """Sets the vane mode."""

        await self.async_set_targets(vane_mode=vane_mode)
