"""Class representing a Mitsubishi MA Touch BLE thermostat."""

import asyncio
import logging
from time import monotonic
from types import TracebackType
from typing import Self

from bleak import BleakClient
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import establish_connection
from construct import ConstructError, StreamError

from ._structures import (
    _MAAuthenticatedRequest,
    _MAControlRequest,
    _MAControlResponse,
    _MAMessageFooter,
    _MAMessageHeader,
    _MARequest,
    _MAResponse,
    _MAStatusRequest,
    _MAStatusResponse,
)
from .capabilities import Capabilities, parse_device_info
from .const import (
    DEFAULT_COMMAND_TIMEOUT,
    DEFAULT_MAX_CONNECT_RETRIES,
    DEFAULT_RESPONSE_TIMEOUT,
    MAFanMode,
    MAOperationMode,
    MAVaneMode,
    _MACharacteristic,
    _MAMessageType,
    _MAOperationModeFlags,
    _MAResult,
)
from .exceptions import (
    MAAlreadyAwaitingResponseException,
    MAAuthException,
    MAConnectionException,
    MAControlRequestFailedException,
    MAException,
    MAPanelError,
    MARequestException,
    MAResponseException,
    MAStateException,
    MATimeoutException,
)
from .models import Status

__all__ = ["Thermostat"]

_LOGGER = logging.getLogger(__name__)


KEEPALIVE_INTERVAL = 8
IDLE_RELEASE = 75


class Thermostat:
    """Representation of a Mitsubishi MA Touch thermostat."""

    def __init__(
        self,
        pin: int,
        ble_device: BLEDevice,
        max_connect_retries: int = DEFAULT_MAX_CONNECT_RETRIES,
        command_timeout: int = DEFAULT_COMMAND_TIMEOUT,
        response_timeout: int = DEFAULT_RESPONSE_TIMEOUT,
    ):
        """Initialize the thermostat.

        The thermostat will be in a disconnected state after initialization.

        Args:
            mac_address (str): The MAC address of the thermostat.
            pin (int): The PIN for accessing the thermostat (hex representation).
            connection_timeout (int, optional): The connection timeout in seconds. Defaults to DEFAULT_CONNECTION_TIMEOUT.
            command_timeout (int, optional): The command timeout in seconds. Defaults to DEFAULT_COMMAND_TIMEOUT.
            response_timeout (int, optional): The response waiting timeout in seconds. Defaults to DEFAULT_RESPONSE_TIMEOUT.
        """

        self._mac_address = ble_device.address
        self._pin = pin
        self._ble_device = ble_device
        self._max_connect_retries = max_connect_retries
        self._command_timeout = command_timeout
        self._response_timeout = response_timeout

        self._firmware_version: str | None = None
        self._software_version: str | None = None

        self._conn: BleakClient | None = None
        self._connection_lock = asyncio.Lock()
        self.persistent = False
        self.reuse_until = 0.0
        self.connect_ms = self.login_ms = None
        self.detect_capabilities = False
        self.info_state = "disabled"
        self.capabilities: Capabilities | None = None
        self.single_auto = "40MAAC" in (getattr(ble_device, "name", "") or "").upper()
        self._notify_tasks: set[asyncio.Task] = set()
        self._authenticated = False
        self._closing = False
        self._idle_task: asyncio.Task | None = None
        self.sessions = 0
        self.link_losses = 0
        self.keepalive_failures = 0
        self._session_started: float | None = None
        self._gatt_lock = asyncio.Lock()
        self._response_future: asyncio.Future[bytes] | None = None
        self._expected_response_type: int | None = None

        self._message_id = 0
        self._receive_buffer = bytes(0)

    @property
    def is_connected(self) -> bool:
        """Check if the thermostat is connected.

        Returns:
            bool: True if connected, False otherwise.
        """

        if self._conn is None:
            return False

        return self._conn.is_connected

    @property
    def firmware_version(self) -> str | None:
        """Get the thermostat firmware version."""

        return self._firmware_version

    @property
    def software_version(self) -> str | None:
        """Get the thermostat software version."""

        return self._software_version

    def update_ble_device(self, ble_device: BLEDevice) -> None:
        """Update the connection path used for the next BLE session."""

        if self.ready:
            raise MAStateException("Cannot update BLE device while connected")

        self._ble_device = ble_device
        self._mac_address = ble_device.address

    async def async_connect(self) -> None:
        """Connect to the thermostat.

        After connecting, the device data and status will be queried and stored.

        Raises:
            MAStateException: If the thermostat is already connected.
            MAConnectionException: If the connection fails.
            MATimeoutException: If the connection times out.
            MARequestException: If an error occurs while sending a command.
        """

        if self.is_connected:
            raise MAStateException("Already connected")

        _LOGGER.debug("[%s] Connecting...", self._mac_address)

        self._message_id = 0

        try:
            self._conn = await establish_connection(
                BleakClient,
                self._ble_device,
                self._mac_address,
                disconnected_callback=self._on_disconnected,
                max_attempts=self._max_connect_retries,
            )

            _LOGGER.debug("[%s] Connected!", self._mac_address)

            client = self._conn

            async def receive(sender: BleakGATTCharacteristic, data: bytearray) -> None:
                # A callback from a previous session can arrive after reconnect.
                if client is self._conn:
                    await self._on_message_received(sender, data)

            await self._subscribe(client, receive)

            if self._firmware_version is None or self._software_version is None:
                self._firmware_version = await self._async_read_char_str(
                    _MACharacteristic.FIRMWARE_VERSION
                )
                self._software_version = await self._async_read_char_str(
                    _MACharacteristic.SOFTWARE_VERSION
                )
                _LOGGER.debug(
                    "[%s] Firmware version: %s, software version: %s",
                    self._mac_address,
                    self._firmware_version,
                    self._software_version,
                )
        except BleakError as ex:
            raise MAConnectionException(
                f"Could not connect to the device: {ex}"
            ) from ex
        except TimeoutError as ex:
            raise MATimeoutException("Timeout during connection attempt") from ex

    async def _subscribe(self, client, receive) -> None:
        """Fallback only for the specific old ESPHome descriptor failure."""
        try:
            await client.start_notify(_MACharacteristic.NOTIFY, receive)
            return
        except BleakError as exc:
            if "does not have a characteristic client config descriptor" not in str(
                exc
            ):
                raise
            backend = getattr(client, "_backend", None)
            api = getattr(backend, "_client", None)
            address = getattr(backend, "_address_as_int", None)
            cleanup = getattr(backend, "_notify_cancels", None)
            if (
                not hasattr(api, "bluetooth_gatt_start_notify")
                or address is None
                or not isinstance(cleanup, dict)
            ):
                raise
            characteristic = client.services.get_characteristic(
                _MACharacteristic.NOTIFY
            )
            if not characteristic or characteristic.handle in cleanup:
                raise

        def on_data(_handle, data):
            if client is not self._conn:
                return
            task = asyncio.create_task(receive(characteristic, bytearray(data)))
            self._notify_tasks.add(task)
            task.add_done_callback(self._notify_tasks.discard)

        try:
            cleanup[characteristic.handle] = await api.bluetooth_gatt_start_notify(
                address, characteristic.handle, on_data, self._command_timeout
            )
        except Exception as exc:
            raise BleakError("ESPHome notification subscription failed") from exc

    async def async_disconnect(self) -> None:
        """Disconnect from the thermostat.

        Before disconnection all pending futures will be cancelled.

        Raises:
            MAStateException: If the thermostat is not connected.
            MAConnectionException: If the disconnection fails.
            MATimeoutException: If the disconnection times out.
        """

        client, self._conn = self._conn, None
        if client is None:
            return

        try:
            await client.disconnect()
        except EOFError:
            pass
        except BleakError as ex:
            raise MAConnectionException("Could not disconnect from the device") from ex
        except TimeoutError as ex:
            raise MATimeoutException("Timeout during disconnection") from ex

    async def async_login(self, pin: int) -> None:
        """Authentication, etc via unknown messages.

        Raises:
            MAStateException: If the thermostat is not connected.
            MARequestException: If an error occurs while sending the command.
            MATimeoutException: If the command times out.
            MAAlreadyAwaitingResponseException: If a status command is already pending.
            MAAuthException: If the PIN is incorrect.
        """

        request = _MAAuthenticatedRequest(
            message_type=_MAMessageType.LOGIN_REQUEST, request_flag=0x01, pin=pin
        )
        await self._async_write_request(request)

        # not sure what this does yet, but seems to be required
        request = _MAAuthenticatedRequest(
            message_type=_MAMessageType.UNKNOWN_1, request_flag=0x01, pin=pin
        )
        await self._async_write_request(request)

        # not sure what this does yet, but seems to be required
        # PAR-40MAAC capture: session 0 ends before the optional session 3;
        # session 4 (operation) starts only after session 3 has ended.
        if self.detect_capabilities and self.info_state == "pending":
            self.info_state = "unavailable_info"
            try:
                async with asyncio.timeout(10):
                    self.capabilities = await self._read_capabilities(pin)
            except MAAuthException:
                raise
            except (
                MAException,
                ConstructError,
                TimeoutError,
                OSError,
                ValueError,
            ) as exc:
                # Never continue in an ambiguous session. Reconnect without
                # probing, before any controls can have been written.
                _LOGGER.debug("Skipping device info (%s)", type(exc).__name__)
                await self._drop_client()
                await self.async_connect()
                await self.async_login(pin)
                return
            self.info_state = "detected"
            self.single_auto = self.capabilities.auto_kind == 1

        request = _MAAuthenticatedRequest(
            message_type=_MAMessageType.UNKNOWN_2, request_flag=0x01, pin=pin
        )
        await self._async_write_request(request)

    async def _read_capabilities(self, pin: int) -> Capabilities:
        await self._async_write_request(
            _MAAuthenticatedRequest(
                message_type=_MAMessageType.BEGIN_INFO, request_flag=1, pin=pin
            )
        )
        raw = await self._async_write_request(
            _MAStatusRequest(message_type=_MAMessageType.DEVICE_INFO, request_flag=0)
        )
        await self._async_write_request(
            _MAAuthenticatedRequest(
                message_type=_MAMessageType.END_INFO, request_flag=1, pin=pin
            )
        )
        return parse_device_info(raw)

    async def async_logout(self, pin: int) -> None:
        """Unknown messages at end of connection.

        Raises:
            MAStateException: If the thermostat is not connected.
            MARequestException: If an error occurs while sending the command.
            MATimeoutException: If the command times out.
            MAAlreadyAwaitingResponseException: If a status command is already pending.
            MAAuthException: If the PIN is incorrect.
        """

        # not sure what this does yet, but seems to be required
        request = _MAAuthenticatedRequest(
            message_type=_MAMessageType.UNKNOWN_3, request_flag=0x01, pin=pin
        )
        await self._async_write_request(request)

        # not sure what this does yet, but seems to be required
        request = _MAAuthenticatedRequest(
            message_type=_MAMessageType.UNKNOWN_4, request_flag=0x01, pin=pin
        )
        await self._async_write_request(request)

        # not sure what this does yet, but seems to be required
        request = _MAAuthenticatedRequest(
            message_type=_MAMessageType.UNKNOWN_5, request_flag=0x01, pin=pin
        )
        await self._async_write_request(request)

    async def async_get_status(self) -> Status:
        """Query the latest status.

        Returns:
            Status: The status.

        Raises:
            MAStateException: If the thermostat is not connected.
            MARequestException: If an error occurs while sending the command.
            MATimeoutException: If the command times out.
            MAAlreadyAwaitingResponseException: If a status command is already pending.
            MAResponseException: If the status update response was invalid.
        """

        request = _MAStatusRequest(
            message_type=_MAMessageType.STATUS_REQUEST, request_flag=0x00
        )
        response_bytes = await self._async_write_request(request)
        response = _MAStatusResponse.from_bytes(response_bytes)
        status = Status._from_struct(response)
        if status.single_auto:
            self.single_auto = True
        _LOGGER.debug(
            "[%s] Status payload: %s", self._mac_address, response_bytes.hex()
        )
        _LOGGER.debug("[%s] Status IN: %s", self._mac_address, vars(response))
        # _LOGGER.debug("[%s] Status OUT: %s", self._mac_address, vars(status))
        return status

    async def async_set_cool_setpoint(self, temperature: float) -> None:
        """Set the heating setpoint temperature.

        Temperatures are in degrees Celsius and specified in 0.5 degree increments.

        Args:
            temperature (float): The new target temperature in degrees Celsius.

        Raises:
            MAStateException: If the thermostat is not connected.
            MAAlreadyAwaitingResponseException: If a status command is already pending.
            MARequestException: If an error occurs during the command.
            MATimeoutException: If the command times out.
            MAResponseException: If the temperature is invalid.
        """

        await self._async_write_control_request(flags_b=0x01, cool_setpoint=temperature)

    async def async_set_heat_setpoint(self, temperature: float) -> None:
        """Set the heating setpoint temperature.

        Temperatures are in degrees Celsius and specified in 0.5 degree increments.

        Args:
            temperature (float): The new target temperature in degrees Celsius.

        Raises:
            MAStateException: If the thermostat is not connected.
            MAAlreadyAwaitingResponseException: If a status command is already pending.
            MARequestException: If an error occurs during the command.
            MATimeoutException: If the command times out.
            MAResponseException: If the temperature is invalid.
        """

        await self._async_write_control_request(flags_b=0x02, heat_setpoint=temperature)

    def _control_flags_for_operation_mode(
        self,
        operation_mode: MAOperationMode,
    ) -> _MAOperationModeFlags:
        """Return control-request mode flags for the supplied operation mode."""

        match operation_mode:
            case MAOperationMode.AUTO:
                if self.single_auto:
                    return (
                        _MAOperationModeFlags.POWER
                        | _MAOperationModeFlags.AUTO_SINGLE
                        | _MAOperationModeFlags.COOL
                        | _MAOperationModeFlags.HEAT
                    )
                return (
                    _MAOperationModeFlags.POWER
                    | _MAOperationModeFlags.AUTO
                    | _MAOperationModeFlags.HEAT
                    | _MAOperationModeFlags.COOL
                    | _MAOperationModeFlags.DRY
                )
            case MAOperationMode.HEAT:
                return _MAOperationModeFlags.POWER | _MAOperationModeFlags.HEAT
            case MAOperationMode.COOL:
                return _MAOperationModeFlags.POWER | _MAOperationModeFlags.COOL
            case MAOperationMode.DRY:
                return (
                    _MAOperationModeFlags.POWER
                    | _MAOperationModeFlags.HEAT
                    | _MAOperationModeFlags.DRY
                )
            case MAOperationMode.FAN:
                return _MAOperationModeFlags.POWER | _MAOperationModeFlags.FAN
            case _:
                return _MAOperationModeFlags.NONE

    async def async_set_operation_mode(self, operation_mode: MAOperationMode) -> None:
        """Set the operation mode.

        Args:
            operation_mode (MAOperationMode): The new operation mode.

        Raises:
            MAStateException: If the thermostat is not connected.
            MAAlreadyAwaitingResponseException: If a status command is already pending.
            MARequestException: If an error occurs during the command.
            MATimeoutException: If the command times out.
            MAResponseException: If the operation mode is not supported.
        """

        match operation_mode:
            case MAOperationMode.OFF:
                await self._async_write_control_request(
                    flags_a=0x01,
                    operation_mode_flags=_MAOperationModeFlags.HEAT,
                )
            case _:
                await self._async_write_control_request(
                    flags_a=0x01,
                    operation_mode_flags=_MAOperationModeFlags.POWER
                    | _MAOperationModeFlags.HEAT,
                )

        if operation_mode is not MAOperationMode.OFF:
            await self._async_write_control_request(
                flags_a=0x02,
                operation_mode_flags=self._control_flags_for_operation_mode(
                    operation_mode
                ),
            )

    async def async_set_fan_mode(self, fan_mode: MAFanMode) -> None:
        """Set the fan mode.

        Args:
            fan_mode (MAFanMode): The new fan mode.

        Raises:
            MAStateException: If the thermostat is not connected.
            MAAlreadyAwaitingResponseException: If a status command is already pending.
            MARequestException: If an error occurs during the command.
            MATimeoutException: If the command times out.
            MAResponseException: If the fan_mode is invalid.
        """

        status = await self.async_get_status()

        await self._async_write_control_request(
            flags_c=0x01,
            operation_mode_flags=self._control_flags_for_operation_mode(
                status.operation_mode
            ),
            fan_mode=fan_mode,
        )

    async def async_set_vane_mode(self, vane_mode: MAVaneMode) -> None:
        """Set the vane mode.

        Args:
            vane_mode (MAVaneMode): The new vane mode.

        Raises:
            MAStateException: If the thermostat is not connected.
            MAAlreadyAwaitingResponseException: If a status command is already pending.
            MARequestException: If an error occurs during the command.
            MATimeoutException: If the command times out.
            MAResponseException: If the vane_mode is invalid.
        """

        await self._async_write_control_request(flags_c=0x02, vane_mode=vane_mode)

    async def async_apply_controls(
        self,
        *,
        current_operation_mode: MAOperationMode | None = None,
        operation_mode: MAOperationMode | None = None,
        cool_setpoint: float | None = None,
        heat_setpoint: float | None = None,
        fan_mode: MAFanMode | None = None,
        vane_mode: MAVaneMode | None = None,
    ) -> None:
        """Apply queued controls in one authenticated BLE session."""

        if operation_mode is not None:
            await self.async_set_operation_mode(operation_mode)

        if heat_setpoint is not None:
            await self.async_set_heat_setpoint(heat_setpoint)
        if cool_setpoint is not None:
            await self.async_set_cool_setpoint(cool_setpoint)

        effective_operation_mode = operation_mode or current_operation_mode
        if fan_mode is not None and effective_operation_mode is None:
            effective_operation_mode = (await self.async_get_status()).operation_mode

        if fan_mode is not None:
            await self._async_write_control_request(
                flags_c=0x01,
                operation_mode_flags=(
                    self._control_flags_for_operation_mode(effective_operation_mode)
                    if effective_operation_mode is not None
                    else _MAOperationModeFlags.NONE
                ),
                fan_mode=fan_mode,
            )

        if vane_mode is not None:
            await self.async_set_vane_mode(vane_mode)

    ### Internal ###

    @property
    def ready(self) -> bool:
        """Only reuse authenticated sessions with a live BLE transport."""
        return self._authenticated and self.is_connected and not self._closing

    @property
    def uptime(self) -> int | None:
        if self.ready and self._session_started is not None:
            return int(monotonic() - self._session_started)
        return None

    async def __aenter__(self) -> Self:
        await self._connection_lock.acquire()
        try:
            self._stop_idle()
            if self._closing:
                raise MAStateException("Panel is shutting down")
            self.connect_ms = self.login_ms = None
            if self.ready and (self.persistent or monotonic() < self.reuse_until):
                return self
            if self._session_started is not None:
                await self._drop_client()
            start = monotonic()
            try:
                await self.async_connect()
            finally:
                self.connect_ms = round((monotonic() - start) * 1000)
            start = monotonic()
            try:
                await self.async_login(pin=self._pin)
            finally:
                self.login_ms = round((monotonic() - start) * 1000)
            self._authenticated = True
            self.sessions += 1
            self._session_started = monotonic()
            return self
        except BaseException:
            try:
                await self._drop_client()
            finally:
                self._connection_lock.release()
            raise

    async def _drop_client(self) -> None:
        """Caller holds the session lock, including while clearing partial frames."""
        self._authenticated = False
        self._session_started = None
        try:
            async with asyncio.timeout(5):
                await self.async_disconnect()
        except (MAException, OSError, BleakError) as exc:
            _LOGGER.debug("BLE disconnect failed (%s)", type(exc).__name__)
        finally:
            future, self._response_future = self._response_future, None
            if future is not None:
                if not future.done():
                    future.cancel()
                elif not future.cancelled():
                    future.exception()
            self._expected_response_type = None
            self._receive_buffer = b""

    async def _finish(self, *, logout: bool) -> None:
        try:
            if logout and self._authenticated and self.is_connected:
                try:
                    async with asyncio.timeout(5):
                        await self.async_logout(pin=self._pin)
                except (
                    MAException,
                    OSError,
                    BleakError,
                    ConstructError,
                    ValueError,
                ) as exc:
                    _LOGGER.debug("BLE logout failed (%s)", type(exc).__name__)
        finally:
            await self._drop_client()

    def _stop_idle(self) -> None:
        # Called only under the lock. The idle task can only be sleeping or waiting.
        task, self._idle_task = self._idle_task, None
        if task is not None and not task.done():
            task.cancel()

    async def _idle(self) -> None:
        """Use a non-mutating GATT read between polls. Never keep an orphan alive."""
        deadline = monotonic() + IDLE_RELEASE
        if not self.persistent:
            deadline = min(deadline, self.reuse_until)
        while True:
            await asyncio.sleep(min(KEEPALIVE_INTERVAL, max(0, deadline - monotonic())))
            async with self._connection_lock:
                if self._idle_task is not asyncio.current_task():
                    return
                if not self.ready or monotonic() >= deadline:
                    await self._finish(logout=self.ready)
                    return
                try:
                    async with asyncio.timeout(self._command_timeout):
                        await self._async_read_char(_MACharacteristic.SOFTWARE_VERSION)
                except (TimeoutError, MAException, BleakError, OSError):
                    self.keepalive_failures += 1
                    await self._drop_client()
                    return

    async def async_close(self, *, shutdown: bool = False) -> None:
        """Close on reload, HA stop or before an isolated information session."""
        if shutdown:
            self._closing = True
        async with self._connection_lock:
            self._stop_idle()
            if self._conn is not None:
                await self._finish(logout=True)

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        try:
            if (
                exc_type is None
                and self.ready
                and (self.persistent or monotonic() < self.reuse_until)
            ):
                self._idle_task = asyncio.create_task(
                    self._idle(), name="MELRemo BLE keepalive"
                )
            else:
                await self._finish(logout=exc_type is None)
        finally:
            self._connection_lock.release()

    async def _async_read_char_str(self, uuid: str) -> str:
        return "".join(map(chr, await self._async_read_char(uuid)))

    async def _async_read_char(self, uuid: str) -> bytearray:
        """Read a device characteristic.

        Args:
            uuid (str): The uuid of the characteristic to read

        Raises:
            MAStateException: If the thermostat is not connected.
            MARequestException: If an error occurs while sending the command.
            MATimeoutException: If the command times out.
        """

        if not self.is_connected:
            raise MAStateException("Cannot read char - not connected")

        async with self._gatt_lock:
            try:
                return await self._conn.read_gatt_char(uuid)
            except BleakError as ex:
                raise MARequestException("Error during read") from ex
            except TimeoutError as ex:
                raise MATimeoutException("Timeout during read") from ex

    async def _async_write_request(self, request: _MARequest) -> bytes:
        """Write a request to the thermostat.

        Args:
            command (_MARequest): The request to write.

        Raises:
            MAStateException: If the thermostat is not connected.
            MARequestException: If an error occurs while sending the command.
            MATimeoutException: If the command times out.
        """

        _LOGGER.debug(
            "[%s] _async_write_request() called with request: %s",
            self._mac_address,
            type(request).__name__,
        )

        if not self.is_connected:
            raise MAStateException("Cannot write request - not connected")

        if self._response_future is not None:
            raise MAAlreadyAwaitingResponseException(
                "Already awaiting a command response"
            )

        # TODO: clean this up
        payload = request.to_bytes()
        message = _MAMessageHeader(
            length=(1 + len(payload) + 2), message_id=self._message_id
        ).to_bytes()
        message += payload
        message += _MAMessageFooter(crc=self._crc_sum(message)).to_bytes()

        self._message_id = self._message_id + 1 if self._message_id < 0x07 else 0

        self._response_future = asyncio.Future()
        self._expected_response_type = request.message_type & 0xFF

        async with self._gatt_lock:
            try:
                for i in range(0, len(message), 20):
                    part = message[i : i + 20]
                    _LOGGER.debug(
                        "SND: %s (%d bytes)", type(request).__name__, len(part)
                    )
                    await self._conn.write_gatt_char(
                        _MACharacteristic.WRITE, part, response=False
                    )
            except BleakError as ex:
                self._response_future = None
                self._expected_response_type = None
                raise MARequestException(f"Error during request write: {ex}") from ex
            except TimeoutError as ex:
                self._response_future = None
                self._expected_response_type = None
                raise MATimeoutException("Timeout during request write") from ex

        try:
            response_bytes = await asyncio.wait_for(
                self._response_future, self._response_timeout
            )
            response_header = _MAResponse.from_bytes(response_bytes)
            if response_header.message_type != request.message_type & 0xFF:
                raise MAResponseException(
                    f"Incorrect response message type received: {response_header.message_type}"
                )
            match response_header.result:
                case _MAResult.SUCCESS:
                    return response_bytes
                case _MAResult.IN_MENUS:
                    # A menu or a startup fault can produce exactly the same
                    # result. Retain the detail byte, never manufacture an E-code.
                    raise MAPanelError(
                        0x09, response_bytes[-1] if len(response_bytes) >= 3 else None
                    )
                case _MAResult.RESTART_JOB:
                    raise MAResponseException("Thermostat requested a session restart")
                case _MAResult.RETRY:
                    raise MAResponseException("Thermostat requested a retry")
                case _MAResult.BAD_PIN:
                    raise MAAuthException("Failure result received: Incorrect PIN?")
                case _:
                    raise MAPanelError(
                        response_bytes[1],
                        response_bytes[-1] if len(response_bytes) >= 3 else None,
                    )
        except TimeoutError as ex:
            raise MATimeoutException("Timeout while awaiting response") from ex
        except StreamError as ex:
            raise MAResponseException(f"Failed to parse response header: {ex}") from ex
        finally:
            self._response_future = None
            self._expected_response_type = None

    async def _async_write_control_request(
        self,
        flags_a: int = 0,
        flags_b: int = 0,
        flags_c: int = 0,
        operation_mode_flags: _MAOperationModeFlags = _MAOperationModeFlags.NONE,
        cool_setpoint: float = 0,
        heat_setpoint: float = 0,
        fan_mode: MAFanMode = MAFanMode.NONE,
        vane_mode: MAVaneMode = MAVaneMode.NONE,
    ) -> None:
        request = _MAControlRequest(
            message_type=_MAMessageType.CONTROL_REQUEST,
            request_flag=0x01,
            flags_a=flags_a,
            flags_b=flags_b,
            flags_c=flags_c,
            operation_mode_flags=operation_mode_flags,
            cool_setpoint=cool_setpoint,
            heat_setpoint=heat_setpoint,
            unknown_setpoint_1=0,
            unknown_setpoint_2=0,
            unknown_setpoint_3=0,
            vane_fan_mode=(vane_mode.value << 4) + (fan_mode.value >> 4),
        )

        response_bytes = await self._async_write_request(request)
        response = _MAControlResponse.from_bytes(response_bytes)

        if response.unknown_1 != 0x01 or response.unknown_2 != 0x01:
            raise MAControlRequestFailedException(
                f"Control request failed: unknown_1={response.unknown_1}, unknown_2={response.unknown_2}"
            )
        # TODO: do we need further checks here?

    def _crc_sum(self, frame: bytes) -> int:
        """Calculate frame CRC."""

        return sum(frame) & 0xFFFF

    def _describe_payload(self, payload: bytes) -> str:
        """Return a compact description for debug logging."""

        if len(payload) < 2:
            return f"payload={payload.hex()}"

        try:
            response_header = _MAResponse.from_bytes(payload)
            return (
                f"payload={payload.hex()}, "
                f"message_type={response_header.message_type}, "
                f"result={response_header.result}"
            )
        except (ConstructError, ValueError, TypeError):
            return f"payload={payload.hex()}"

    def _on_disconnected(self, client: BleakClient) -> None:
        """Handle disconnection from the thermostat."""

        if client is not self._conn:
            return
        if self._authenticated:
            self.link_losses += 1
        self._authenticated = False
        _LOGGER.debug("[%s] Disconnected.", self._mac_address)

        if self._response_future is not None and not self._response_future.done():
            exception = MAConnectionException(
                "Connection closed while awaiting response"
            )
            self._response_future.set_exception(exception)

    async def _on_message_received(
        self, _: BleakGATTCharacteristic, data: bytearray
    ) -> None:
        """Handle received messages from the thermostat."""

        _LOGGER.debug("[%s] RCV: %s", self._mac_address, data.hex())

        self._receive_buffer += bytes(data)
        # Notifications can split the length prefix or contain more than one
        # frame. The session-3 response is larger than a normal status reply.
        while len(self._receive_buffer) >= 2:
            size = int.from_bytes(self._receive_buffer[:2], "little")
            if not 5 <= size <= 128:
                self._receive_buffer = b""
                _LOGGER.warning("Discarded invalid BLE frame length %d", size)
                return
            if len(self._receive_buffer) < size + 2:
                return
            frame = self._receive_buffer[: size + 2]
            self._receive_buffer = self._receive_buffer[size + 2 :]
            self._handle_frame(frame)

    def _handle_frame(self, frame: bytes) -> None:
        payload = frame[3:-2]
        crc = int.from_bytes(frame[-2:], "little")
        expected_crc = self._crc_sum(frame[:-2])
        if crc != expected_crc:
            _LOGGER.warning(
                "[%s] Ignoring response with invalid checksum: payload=%s, crc=0x%04x, expected=0x%04x",
                self._mac_address,
                payload.hex(),
                crc,
                expected_crc,
            )
            return

        expected_response_type = self._expected_response_type
        if (
            self._response_future is not None
            and not self._response_future.done()
            and expected_response_type is not None
        ):
            if len(payload) < 1:
                _LOGGER.warning(
                    "[%s] Ignoring empty unsolicited response",
                    self._mac_address,
                )
                return

            if payload[0] != expected_response_type:
                _LOGGER.warning(
                    "[%s] Ignoring unsolicited response while awaiting 0x%02x: %s",
                    self._mac_address,
                    expected_response_type,
                    self._describe_payload(payload),
                )
                return

            self._response_future.set_result(payload)
        else:
            _LOGGER.warning(
                "[%s] Ignoring unsolicited response: %s",
                self._mac_address,
                self._describe_payload(payload),
            )
