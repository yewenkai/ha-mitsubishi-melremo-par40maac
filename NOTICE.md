# Notice

This project is derived from:

- Repository: `cyaneous/hass-mitsubishi_matouch`
- URL: https://github.com/cyaneous/hass-mitsubishi_matouch
- License: MIT

The original project provided the Home Assistant custom integration structure, BLE discovery metadata, entity implementation, and most MA Touch control model code.

This repository adds and documents changes verified against a Mitsubishi Electric `PAR-40MAAC` panel controlled by MELRemo:

- little-endian frame length, message type, PIN, and checksum handling
- 16-bit checksum handling
- unsolicited response tolerance and protocol debug logging
- ESPHome Bluetooth Proxy example
- iPhone/Mac MELRemo BLE capture helpers
- English and Chinese documentation and troubleshooting notes

Protocol analysis and implementation updates were completed with the assistance of Codex and OpenAI.

This project is intended for learning, research, interoperability, and
automation on authorized equipment. Use and distribution are governed by the
MIT License. It is not affiliated with Mitsubishi Electric and must not be used
to access, interfere with, bypass security controls on, or impair any system
without explicit authorization.

Versions 0.8.0 through 0.9.0 adapt session management, capability and status field
layouts, the legacy ESPHome notification fallback, and fault record decoding from
cyaneous/hass-mitsubishi_matouch at 1b4f851c5240f12f00530ba994d747f77c0b6fd8
(MIT, Copyright (c) 2024 Cyaneous, Inc.). The fault record examples originate
from its tests/test_faults.py. See LICENSE and docs/protocol-notes.md for the
license and the scope of PAR-40MAAC verification.
