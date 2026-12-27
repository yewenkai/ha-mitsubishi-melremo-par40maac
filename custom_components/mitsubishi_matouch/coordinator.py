"""Coordinate BLE sessions and verify control batches against the panel."""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from time import monotonic

from bleak.backends.device import BLEDevice
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .btmatouch.const import MAFanMode, MAOperationMode, MAVaneMode
from .btmatouch.exceptions import (
    MAAuthException,
    MAConnectionException,
    MAControlRequestFailedException,
    MAException,
    MAPanelError,
    MATimeoutException,
)
from .btmatouch.thermostat import Status, Thermostat
from .const import (
    CONF_ADAPTIVE,
    CONF_CAPABILITIES,
    CONF_HYBRID,
    CONF_PERSISTENT,
    DOMAIN,
)
from .models import MAConfigEntry
from .quality import Quality

_LOGGER = logging.getLogger(__name__)
CONTROL_DEBOUNCE_SECONDS = 0.1
POLL_TIMEOUT = 45
MAX_INTERVAL = 300
VERIFY_DELAY = 0.5
OFF_INTERVAL = 30
BACKGROUND_TIMEOUT = 10
FAST_RETRIES = (5, 10, 20, 40, 80, 160)
MAX_CACHE_AGE = 90
HYBRID_SECONDS = 60
POLL_SPACING = 0.5


@dataclass
class _Batch:
    """Only the refresh task that owns this batch may issue writes."""

    targets: dict = field(default_factory=dict)
    task: asyncio.Task | None = None
    attempted: bool = False
    result: Status | None = None

    def mismatches(self, status: Status) -> list[str]:
        return [
            key for key, value in self.targets.items() if getattr(status, key) != value
        ]


class MACoordinator(DataUpdateCoordinator[Status]):
    """Keep Home Assistant state tied to actual panel readbacks."""

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: MAConfigEntry,
        pin: str,
        scan_interval: int,
        ble_device: BLEDevice,
    ):
        super().__init__(
            hass,
            _LOGGER,
            name=ble_device.address,
            config_entry=config_entry,
            update_interval=timedelta(seconds=scan_interval),
            always_update=True,
        )
        self._thermostat = Thermostat(pin=int(pin, 16), ble_device=ble_device)
        self.persistent = getattr(config_entry, "options", {}).get(
            CONF_PERSISTENT, True
        )
        self._thermostat.persistent = self.persistent
        options = getattr(config_entry, "options", {})
        self.adaptive = options.get(CONF_ADAPTIVE, False)
        self.hybrid = options.get(CONF_HYBRID, False) and not self.persistent
        self._control_pending = asyncio.Event()
        self._last_read_at: float | None = None
        self.cached_after_failure = False
        self.quality = Quality()
        self._thermostat.detect_capabilities = getattr(config_entry, "options", {}).get(
            CONF_CAPABILITIES, True
        )
        if self._thermostat.detect_capabilities:
            self._thermostat.info_state = "pending"
        self._mac_address = ble_device.address.upper()
        self._base_interval = scan_interval
        self._queued: _Batch | None = None
        self._active: _Batch | None = None
        self._control_lock = asyncio.Lock()
        self.failures = 0
        self.last_success: datetime | None = None
        self.last_error: str | None = None
        self.duration_ms: int | None = None
        self.rssi: int | None = None
        self.source: str | None = None
        self.connection_source: str | None = None
        self._previous_source: str | None = None
        self.source_changes = 0
        self.last_control = "none"
        self.panel_error: str | None = None
        self._panel_error_since: float | None = None
        self.panel_problem = False

    def _record_panel_response(self, error: MAPanelError | None) -> None:
        """Only repeated matching device replies count towards the 3-minute alert."""
        now = monotonic()
        code = error.code if error else None
        if not code or code != self.panel_error:
            self._panel_error_since = now if code else None
        self.panel_error = code
        self.panel_problem = (
            self._panel_error_since is not None and now - self._panel_error_since >= 180
        )

    @property
    def panel_response(self) -> str | None:
        return "0x00" if self.last_update_success else self.panel_error

    @property
    def reported_state(self) -> str | None:
        if self.data is None or not self.last_update_success:
            return None
        return self.data.reported_state

    @property
    def link_losses(self) -> int:
        return self._thermostat.link_losses

    @property
    def info_state(self) -> str:
        return self._thermostat.info_state

    async def async_shutdown(self) -> None:
        """Cancel queued commands and release the BLE slot on reload or stop."""
        await super().async_shutdown()
        pending = [
            b.task
            for b in (self._queued, self._active)
            if b and b.task and b.task is not asyncio.current_task()
        ]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        if self.persistent or self.hybrid:
            await self._thermostat.async_close(shutdown=True)

    @property
    def success_rate(self):
        return self.quality.rate

    def _observe_connection(self):
        """Inspect the live slot before logout. Never infer routing from RSSI."""
        try:
            from habluetooth import get_manager

            allocations = get_manager().async_current_allocations() or []
            sources = {
                slot.source
                for slot in allocations
                if slot.slots > 0
                and any(addr.upper() == self._mac_address for addr in slot.allocated)
            }
        except (ImportError, AttributeError, RuntimeError, TypeError, ValueError):
            sources = set()
        self.connection_source = next(iter(sources)) if len(sources) == 1 else None
        if self.connection_source:
            if (
                self._previous_source
                and self._previous_source != self.connection_source
            ):
                self.source_changes += 1
            self._previous_source = self.connection_source

    def _next_delay(self, mode, controlled):
        if not self.adaptive:
            return self._base_interval
        if controlled or mode != MAOperationMode.OFF:
            return 5 if controlled else self._base_interval
        return OFF_INTERVAL

    async def _stagger(self):
        # Reserve only the start time, never hold a lock across BLE I/O.
        key = f"{DOMAIN}_next_poll"
        now = monotonic()
        slot = max(now, self.hass.data.get(key, now))
        self.hass.data[key] = slot + POLL_SPACING
        if slot > now:
            try:
                async with asyncio.timeout(slot - now):
                    await self._control_pending.wait()
            except TimeoutError:
                pass

    def _can_reuse(self):
        return (
            self.persistent
            or (self.hybrid and monotonic() < self._thermostat.reuse_until)
        ) and self._thermostat.ready

    @property
    def capabilities(self):
        return self._thermostat.capabilities

    @property
    def single_auto(self) -> bool:
        return self._thermostat.single_auto

    @property
    def firmware_version(self) -> str | None:
        return self._thermostat.firmware_version

    @property
    def software_version(self) -> str | None:
        return self._thermostat.software_version

    @property
    def requested_mode(self) -> MAOperationMode:
        """Allow a temperature command immediately after a mode command."""
        for batch in (self._queued, self._active):
            if batch and "operation_mode" in batch.targets:
                return batch.targets["operation_mode"]
        return self.data.operation_mode if self.data else MAOperationMode.OFF

    async def _session(
        self, batch: _Batch | None, *, verify_only: bool = False
    ) -> Status:
        """Read-only by default. Never replay a control in a later poll."""
        info = bluetooth.async_last_service_info(
            self.hass, self._mac_address, connectable=True
        )
        self.rssi = info.rssi if info else None
        self.source = info.source if info else None
        # Connected panels may stop advertising. Only look up a new route on reconnect.
        if not self._can_reuse():
            device = bluetooth.async_ble_device_from_address(
                self.hass, self._mac_address, connectable=True
            )
            if device is None:
                raise MAConnectionException(
                    "No connectable Bluetooth adapter for the panel"
                )
            self._thermostat.update_ble_device(device)
        async with self._thermostat as panel:
            if batch is not None and not verify_only:
                batch.attempted = True
                write_start = monotonic()
                await panel.async_apply_controls(
                    current_operation_mode=self.data.operation_mode
                    if self.data
                    else None,
                    **batch.targets,
                )
                self.quality.phases["write_ms"] = round(
                    (monotonic() - write_start) * 1000
                )
            read_start = monotonic()
            status = await panel.async_get_status()
            if batch and batch.mismatches(status):
                # Some panels acknowledge a write before updating the status frame.
                await asyncio.sleep(VERIFY_DELAY)
                status = await panel.async_get_status()
            self.quality.phases["readback_ms"] = round(
                (monotonic() - read_start) * 1000
            )
            if batch:
                if self.hybrid:
                    panel.reuse_until = monotonic() + HYBRID_SECONDS
                # Preserve a complete readback if only logout/disconnect times out.
                batch.result = status
            self._observe_connection()
            return status

    async def _poll(self, batch: _Batch | None) -> Status:
        reused = self._can_reuse()
        try:
            return await self._session(batch)
        except (MAAuthException, MAControlRequestFailedException, MAPanelError):
            raise
        except (MAException, TimeoutError, OSError):
            if reused and batch is None:
                return await self._session(None)
            if not batch or not batch.attempted:
                raise
            # A lost reply does not tell us whether a write reached the panel.
            # Reconnect once within the same deadline, without sending any writes.
            return await self._session(batch, verify_only=True)

    async def _async_update_data(self) -> Status:
        batch = self._active
        if batch is not None and batch.task is not asyncio.current_task():
            batch = None
        if batch is None:
            if self.adaptive and not self._control_pending.is_set():
                await self._stagger()
            # Release HA's refresh lock for a queued control. Its readback
            # replaces this poll. Never convert a failed refresh to success.
            if (
                self._control_pending.is_set()
                and self.last_update_success
                and self.data is not None
            ):
                return self.data
        self.quality.phases = {}
        self._thermostat.connect_ms = self._thermostat.login_ms = None
        started = monotonic()
        try:
            try:
                # Allow full setup/probing and control verification deadlines.
                timeout = (
                    BACKGROUND_TIMEOUT
                    if batch is None and self.last_success
                    else POLL_TIMEOUT
                )
                async with asyncio.timeout(timeout):
                    status = await self._poll(batch)
            except TimeoutError:
                if batch is None or batch.result is None:
                    raise
                status = batch.result
        except Exception as exc:
            self.duration_ms = round((monotonic() - started) * 1000)
            self.quality.record(False, self.duration_ms, self.link_losses)
            self.failures += 1
            delay = min(MAX_INTERVAL, self._base_interval * 2 ** min(self.failures, 8))
            transient = isinstance(
                exc, (MAConnectionException, MATimeoutException, OSError)
            )
            if transient and self.failures <= len(FAST_RETRIES):
                delay = FAST_RETRIES[self.failures - 1]
            self.cached_after_failure = (
                transient
                and batch is None
                and self.failures == 1
                and self.data is not None
                and self._last_read_at is not None
                and monotonic() - self._last_read_at < MAX_CACHE_AGE
            )
            self._record_panel_response(exc if isinstance(exc, MAPanelError) else None)
            if self.panel_error:
                delay = min(delay, 60)
            self.update_interval = timedelta(seconds=delay)
            self.last_error = type(exc).__name__
            if batch:
                self.last_control = (
                    "rejected"
                    if isinstance(exc, MAControlRequestFailedException)
                    else "unknown_result"
                    if batch.attempted
                    else "not_sent"
                )
            # HA normally suppresses listener updates on consecutive failures.
            if not self.last_update_success:
                self.async_update_listeners()
            if isinstance(exc, TimeoutError):
                raise UpdateFailed("Panel communication timed out") from exc
            if isinstance(exc, (MAException, OSError)):
                raise UpdateFailed(f"Panel communication failed: {exc}") from exc
            raise

        self.duration_ms = round((monotonic() - started) * 1000)

        self.failures = 0
        self.quality.record(True, self.duration_ms, self.link_losses)
        self.update_interval = timedelta(
            seconds=self._next_delay(status.operation_mode, batch is not None)
        )
        self._record_panel_response(None)
        self.cached_after_failure = False
        self._last_read_at = monotonic()
        self.last_success = datetime.now(UTC)
        self.last_error = None
        if batch:
            self.last_control = "mismatch" if batch.mismatches(status) else "confirmed"
        return status

    async def _run_batch(self, batch: _Batch) -> None:
        try:
            await asyncio.sleep(CONTROL_DEBOUNCE_SECONDS)
            async with self._control_lock:
                self._queued = None
                self._active = batch
                try:
                    # HA serializes this refresh with scheduled polls. Unlike
                    # async_request_refresh, this waits for the actual readback.
                    await self.async_refresh()
                    self._check_control_result(batch)
                finally:
                    self._active = None
                    if self._queued is None:
                        self._control_pending.clear()
        finally:
            if self._queued is batch:
                self._queued = None
                if self._active is None:
                    self._control_pending.clear()

    def _check_control_result(self, batch: _Batch) -> None:
        """Only a matching readback confirms a command, regardless of old errors."""
        if batch.result is not None:
            mismatch = batch.mismatches(batch.result)
            if mismatch:
                raise MAControlRequestFailedException(
                    "Panel reported different settings: " + ", ".join(mismatch)
                )
            return
        failure = self.last_exception if not self.last_update_success else None
        cause = getattr(failure, "__cause__", None) or failure
        if isinstance(
            cause, (MAAuthException, MAControlRequestFailedException, MAPanelError)
        ):
            raise cause
        if batch.attempted:
            raise MAException(
                "Control result unknown. Check the panel before retrying."
            ) from cause
        if isinstance(cause, MAException):
            raise cause
        if isinstance(cause, TimeoutError):
            raise MATimeoutException("Timed out before sending controls") from cause
        raise MAConnectionException("Could not send controls") from cause

    async def async_set_targets(
        self,
        *,
        heat_setpoint: float | None = None,
        cool_setpoint: float | None = None,
        operation_mode: MAOperationMode | None = None,
        fan_mode: MAFanMode | None = None,
        vane_mode: MAVaneMode | None = None,
    ) -> None:
        """Merge rapid changes until dispatch. Later requests get their own result."""
        if self._shutdown_requested:
            raise MAConnectionException("Panel is shutting down")
        values = {
            "heat_setpoint": heat_setpoint,
            "cool_setpoint": cool_setpoint,
            "operation_mode": operation_mode,
            "fan_mode": fan_mode,
            "vane_mode": vane_mode,
        }
        changes = {key: value for key, value in values.items() if value is not None}
        if not changes:
            return
        # Use the same half-degree rounding as the BLE encoder before comparison.
        for key in ("heat_setpoint", "cool_setpoint"):
            if key in changes:
                step = self.capabilities.step_c if self.capabilities else 0.5
                changes[key] = round(changes[key] / step) * step
        batch = self._queued
        if batch is None:
            batch = self._queued = _Batch()
            batch.task = self.config_entry.async_create_task(
                self.hass, self._run_batch(batch), "Mitsubishi MELRemo control refresh"
            )
        self._control_pending.set()
        batch.targets.update(changes)
        await asyncio.shield(batch.task)

    async def async_set_heat_setpoint(self, temperature: float) -> None:
        await self.async_set_targets(heat_setpoint=temperature)

    async def async_set_cool_setpoint(self, temperature: float) -> None:
        await self.async_set_targets(cool_setpoint=temperature)

    async def async_set_operation_mode(self, operation_mode: MAOperationMode) -> None:
        await self.async_set_targets(operation_mode=operation_mode)

    async def async_set_fan_mode(self, fan_mode: MAFanMode) -> None:
        await self.async_set_targets(fan_mode=fan_mode)

    async def async_set_vane_mode(self, vane_mode: MAVaneMode) -> None:
        await self.async_set_targets(vane_mode=vane_mode)
