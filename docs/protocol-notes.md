# MELRemo / PAR-40MAAC Protocol Notes

[中文说明](protocol-notes-zh.md)

These notes are based on BLE HCI captures between an iPhone running MELRemo and a Mitsubishi Electric `PAR-40MAAC` panel. Only the parts needed by the current implementation are documented.

## GATT

Observed key handles:

- `0x0013`: firmware version read
- `0x0015`: software/model version read
- `0x0017`: request write without response
- `0x0019`: response notify
- `0x001a`: CCCD, write `0100` to enable notify

Example BLE address:

```text
28:e9:8e:xx:xx:xx
```

Example device name:

```text
M/RC_40MAAC_28E98EXXXXXX
```

## Frame Format

Full frame structure:

```text
length_le16 | message_id_u8 | payload | checksum_le16
```

Where:

- `length` is the length of `message_id + payload + checksum`.
- `message_id` increments and wraps.
- `checksum` is the 16-bit sum of all bytes in `length + message_id + payload`.
- 16-bit fields are little-endian.

## Authentication And Session

The PIN appears in authentication requests as a 16-bit little-endian value using a hex/BCD-like representation of the four displayed digits. For example, sample PIN `1234` is encoded as:

```text
34 12
```

Common authentication/session requests:

```text
0001 login
0003 session step
0401 session step
0403 logout step
0101 logout step
0103 logout step
0205 status request
0105 control request
```

## State And Control

Status request example:

```text
06 00 <id> 05 02 00 <checksum>
```

The control request payload is broadly compatible with the structure in the original `hass-mitsubishi_matouch` project:

```text
0501 | request_flag | flags_a | flags_b | flags_c | operation_mode_flags | setpoints... | vane_fan_mode | 00 | 00
```

The setpoint uses the original Mitsubishi temperature adapter, where a value such as `40 02` represents 24.0 C.

## Known Limits

- Only `PAR-40MAAC` has been tested directly.
- Other MELRemo-compatible panels may require additional captures.
- BLE connection failures usually happen before the protocol layer. Fix ESPHome Bluetooth Proxy placement, interference, or connection occupation first.

## Protocol checks for 0.9.0

The [upstream implementation](https://github.com/cyaneous/hass-mitsubishi_matouch/tree/1b4f851c5240f12f00530ba994d747f77c0b6fd8) informed these mappings. Offsets are zero-based within the response payload.

- Initial information query after session 0 closes: `0001 → 0003 → 0301 → 0005 → 0303 → 0401`. The information response has a 6-byte header followed by 76 or 77 bytes. A local 82-byte PAR-40MAAC response indicated one automatic setpoint, four manual fan speeds, automatic fan, 0.5 °C steps and one indoor unit. The vane field was zero, so the integration preserves the existing vane choices.
- In 34 recorded status replies, byte 6 included `0x9A` for single-setpoint automatic mode, paired with control flags `0x99`. The older `0x7A` mapping remains available. This capture confirms mode selection. Direct setpoint changes in automatic mode still need a live check.
- The low nibble of byte 42 follows upstream conventions. Values 1, 2, 4, 5, 6 and 7 denote preheat, defrost, shared outdoor unit wait, cooling, heating and compressor stop request. Reserved values remain available as raw data. All 34 recorded values were zero. Non-zero states have only been simulated. Bits 4–6 are exposed as raw horizontal vane diagnostics.
- Results `0x02`, `0x08` and `0x0A` indicate restart, busy and authentication failure. Device errors retain their result and trailing detail byte. Connection loss, authentication failure and menu activity do not establish a hardware fault.

## Offline fault records

Pass only complete 11-byte g0 records after stripping framing, checksums and padding. Do not pass login traffic or entire BLE frames. This example is an upstream test vector.

```bash
python3 custom_components/mitsubishi_matouch/btmatouch/faults.py 01040044050018060f0d2d
```

The example yields E4, numeric code 0004, source address 5 and controller-local time 2024-06-15 13:45. Empty records are skipped and invalid dates yield null. The header length and indexing of live history responses on this panel remain unverified. The decoder never scans arbitrary bytes for potential codes.
