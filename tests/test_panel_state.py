"""Status bits, actual device replies and aligned fault records."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.mitsubishi_matouch.btmatouch._structures import _MAStatusRequest
from custom_components.mitsubishi_matouch.btmatouch.const import _MAMessageType
from custom_components.mitsubishi_matouch.btmatouch.exceptions import (
    MAAuthException,
    MAPanelError,
    MAResponseException,
)
from custom_components.mitsubishi_matouch.btmatouch.faults import decode_records
from custom_components.mitsubishi_matouch.btmatouch.models import Status
from custom_components.mitsubishi_matouch.btmatouch.thermostat import Thermostat


@pytest.mark.parametrize(
    ("operation", "raw", "reported"),
    [
        (0x10, 2, "off"),
        (0x12, 0, "normal"),
        (0x12, 1, "preheating"),
        (0x12, 2, "defrosting"),
        (0x12, 4, "waiting"),
        (0x9A, 5, "cooling"),
        (0x9A, 6, "heating"),
        (0x12, 7, "compressor_off"),
        (0x12, 15, "unmapped"),
    ],
)
def test_status_nibbles(operation, raw, reported):
    frame = bytearray(50)
    frame[0], frame[6], frame[42] = 5, operation, 0xB0 | raw
    result = Status._from_bytes(frame)
    assert result.reported_state == reported and result.unit_state == raw
    assert result.horizontal_position == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("result", "kind"),
    [
        (9, MAPanelError),
        (2, MAResponseException),
        (8, MAResponseException),
        (10, MAAuthException),
        (0x37, MAPanelError),
    ],
)
async def test_panel_response_classification(result, kind):
    panel = Thermostat(0, SimpleNamespace(address="test"))

    async def write(*args, **kwargs):
        panel._response_future.set_result(bytes([5, result, 0, 0x78]))

    panel._conn = SimpleNamespace(
        is_connected=True, write_gatt_char=AsyncMock(side_effect=write)
    )
    with pytest.raises(kind) as error:
        await panel._async_write_request(
            _MAStatusRequest(message_type=_MAMessageType.STATUS_REQUEST, request_flag=0)
        )
    assert type(error.value) is kind
    if kind is MAPanelError:
        assert error.value.code == f"0x{result:02X}/0x78"
        assert "E4" not in str(error.value)


def test_history_vectors():
    # Independent examples from upstream tests/test_faults.py.
    e4 = bytes.fromhex("01040044050018060f0d2d")
    e2 = bytes.fromhex("010200420300170c1f0805")
    records = decode_records(e4 + bytes(11) + e2)
    assert [r["code"] for r in records] == ["E4", "E2"]
    assert records[0]["numeric_code"] == "0004" and records[0]["source_address"] == 5
    assert records[0]["timestamp"] == "2024-06-15T13:45"
    assert (
        decode_records(bytes.fromhex("010000640700190d0f0a1e"))[0]["timestamp"] is None
    )
    with pytest.raises(ValueError):
        decode_records(b"\x00" + e4)
