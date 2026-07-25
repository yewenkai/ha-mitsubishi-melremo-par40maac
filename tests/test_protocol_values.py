"""Regression tests for MELRemo protocol values borrowed from upstream research."""

from custom_components.mitsubishi_matouch.btmatouch._adapters import _MATemperature
from custom_components.mitsubishi_matouch.btmatouch.const import _MAResult


def test_unset_temperature_decodes_to_none() -> None:
    """The device's 0xFFFF sentinel must not fail the whole status parse."""

    assert _MATemperature.decode(b"\xff\xff") is None


def test_regular_temperature_encoding_is_unchanged() -> None:
    """Known Celsius values should retain the PAR-40MAAC byte format."""

    assert _MATemperature.encode(23.5) == bytes.fromhex("3502")
    assert _MATemperature.decode(bytes.fromhex("3502")) == 23.5


def test_result_codes_do_not_treat_restart_as_bad_pin() -> None:
    """Result 0x02 requests a restart; only 0x0A is a bad PIN."""

    assert _MAResult.RESTART_JOB.value == 0x02
    assert _MAResult.BAD_PIN.value == 0x0A
