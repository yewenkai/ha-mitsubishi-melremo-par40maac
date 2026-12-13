"""Decode extracted 11-byte g0 history records, never guess a live frame offset.

Field layout and check-code alphabet from cyaneous/hass-mitsubishi_matouch
1b4f851 (MIT). This offline decoder has no Bluetooth or HA dependencies.
"""

import json
from datetime import datetime

_PREFIX = "AbEFJLPU"
_SUFFIX = "-123456789ABCDEFOHJLPU"
RECORD_SIZE = 11


def decode_records(data: bytes) -> list[dict]:
    """Decode only aligned records. Empty slots do not indicate a fault."""
    if not data or len(data) % RECORD_SIZE:
        raise ValueError("Expected complete 11-byte records without a frame header")
    records = []
    for start in range(0, len(data), RECORD_SIZE):
        r = data[start : start + RECORD_SIZE]
        if not r[0] & 1:
            continue
        kind, suffix = divmod(r[3], 32)
        alpha = _PREFIX[kind] + _SUFFIX[suffix] if 0 < suffix < len(_SUFFIX) else None
        digits = (r[2] >> 4, r[2] & 15, r[1] >> 4, r[1] & 15)
        numeric = (
            "".join(map(str, digits)) if max(digits) < 10 and digits[0] < 8 else None
        )
        try:
            stamp = (
                datetime(2000 + r[6], *r[7:11]).isoformat(timespec="minutes")
                if r[6] < 100
                else None
            )
        except ValueError:
            stamp = None
        records.append(
            {
                "code": alpha,
                "numeric_code": numeric,
                "source_address": r[4],
                "unit_number": r[5],
                "timestamp": stamp,
            }
        )
    return records


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "hex_records", help="Hexadecimal g0 record array, no transport headers"
    )
    args = parser.parse_args()
    try:
        print(json.dumps(decode_records(bytes.fromhex(args.hex_records)), indent=2))
    except ValueError as error:
        parser.error(str(error))
