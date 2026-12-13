"""Frame-level checks for the optional session-3 capability probe."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from bleak.exc import BleakError

from custom_components.mitsubishi_matouch.btmatouch.capabilities import (
    parse_device_info,
)
from custom_components.mitsubishi_matouch.btmatouch.const import (
    MAOperationMode,
    _MAMessageType,
)
from custom_components.mitsubishi_matouch.btmatouch.exceptions import (
    MAAuthException,
    MAResponseException,
)
from custom_components.mitsubishi_matouch.btmatouch.models import Status
from custom_components.mitsubishi_matouch.btmatouch.thermostat import Thermostat


def device_info(mode=0x2F, fan=0x0B):
    # Synthetic and free of controller identifiers.
    body = bytearray(76)
    body[1], body[23], body[28] = mode, fan, 1
    return bytes.fromhex("050000000000") + bytes(body)


def test_panel_profiles():
    single = parse_device_info(device_info())
    assert single.auto_kind == 1 and single.fan_auto and single.fan_steps == 4
    assert single.indoor_units == 1 and single.step_c == 0.5
    dual = parse_device_info(device_info(0x4F, 0x4A) + b"\x00")
    assert dual.auto_kind == 2 and dual.vertical_vane == 4
    assert dual.speeds == ("auto", "low", "medium", "high")
    for data in [
        bytes(82),
        device_info()[:-1],
        device_info(0xFF),
        device_info(1, 0xFF),
    ]:
        with pytest.raises(ValueError):
            parse_device_info(data)


@pytest.mark.parametrize(
    ("flags", "mode"),
    [
        (0x08, "OFF"),
        (0x0A, "COOL"),
        (0x32, "DRY"),
        (2, "FAN"),
        (0x12, "HEAT"),
        (0x9A, "AUTO"),
        (0x7A, "AUTO"),
    ],
)
def test_wire_modes(flags, mode):
    frame = bytearray(50)
    frame[0] = 5
    frame[6] = flags
    result = Status._from_bytes(frame)
    assert result.operation_mode.name == mode
    assert result.single_auto == (flags == 0x9A)


@pytest.fixture
def panel():
    p = Thermostat(0, SimpleNamespace(address="test", name="M/RC_40MAAC_TEST"))
    p.detect_capabilities = True
    p.info_state = "pending"
    return p


@pytest.mark.asyncio
async def test_probe_order_and_single_auto_frame(panel):
    seen = []

    async def write(request):
        seen.append(request.message_type)
        if request.message_type == _MAMessageType.DEVICE_INFO:
            return device_info()
        return b""

    panel._async_write_request = write
    await panel.async_login(0)
    await panel.async_login(0)
    assert seen == [1, 3, 0x301, 5, 0x303, 0x401, 1, 3, 0x401]
    assert panel.info_state == "detected"
    assert int(panel._control_flags_for_operation_mode(MAOperationMode.AUTO)) == 0x99


@pytest.mark.asyncio
async def test_optional_probe_fails_closed_once(panel):
    calls = []

    async def write(request):
        calls.append(request.message_type)
        if request.message_type == _MAMessageType.BEGIN_INFO:
            raise MAResponseException("unsupported")

    panel._async_write_request = write
    panel.async_connect = AsyncMock()
    panel.async_disconnect = AsyncMock()
    await panel.async_login(0)
    panel.async_disconnect.assert_awaited_once()
    panel.async_connect.assert_awaited_once()
    assert calls == [1, 3, 0x301, 1, 3, 0x401]
    assert panel.info_state == "unavailable_info" and panel.capabilities is None


@pytest.mark.asyncio
async def test_probe_never_retries_bad_pin(panel):
    panel._async_write_request = AsyncMock(side_effect=MAAuthException())
    with pytest.raises(MAAuthException):
        await panel.async_login(0)
    panel._async_write_request.assert_awaited_once()


@pytest.mark.asyncio
async def test_info_fragment_reassembly(panel):
    payload = device_info()
    wire = (len(payload) + 3).to_bytes(2, "little") + b"\x03" + payload
    wire += (sum(wire) & 0xFFFF).to_bytes(2, "little")
    panel._expected_response_type = 5
    panel._response_future = asyncio.get_running_loop().create_future()
    await panel._on_message_received(None, b"\xff\xff")
    await panel._on_message_received(None, wire[:1])
    for i in range(1, len(wire), 20):
        await panel._on_message_received(None, wire[i : i + 20])
    assert panel._response_future.result() == payload


@pytest.mark.asyncio
async def test_descriptor_fallback_is_specific(panel):
    client = MagicMock()
    client.start_notify = AsyncMock(side_effect=BleakError("busy"))
    client._backend._notify_cancels = {}
    client._backend._address_as_int = 123
    register = client._backend._client.bluetooth_gatt_start_notify = AsyncMock(
        return_value=("stop", "cancel")
    )
    client.services.get_characteristic.return_value.handle = 25
    receive = AsyncMock()
    panel._conn = client
    with pytest.raises(BleakError, match="busy"):
        await panel._subscribe(client, receive)
    register.assert_not_awaited()
    client.start_notify.side_effect = BleakError(
        "does not have a characteristic client config descriptor"
    )
    await panel._subscribe(client, receive)
    register.await_args.args[2](25, b"test")
    await asyncio.gather(*panel._notify_tasks)
    receive.assert_awaited_once()
    assert client._backend._notify_cancels[25] == ("stop", "cancel")
