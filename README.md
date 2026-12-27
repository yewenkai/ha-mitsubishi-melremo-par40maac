# Mitsubishi MELRemo PAR-40MAAC for Home Assistant

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[中文说明](README-zh.md)

This is an experimental Home Assistant custom integration for controlling Mitsubishi Electric wired controller panels over Bluetooth through the MELRemo, also written as MEL Remo, protocol.

The project is based on and derived from [cyaneous/hass-mitsubishi_matouch](https://github.com/cyaneous/hass-mitsubishi_matouch). It keeps the original Home Assistant integration structure and applies protocol fixes verified with a real `PAR-40MAAC` panel and MELRemo iPhone BLE captures, so the air conditioner can be controlled through Home Assistant and an ESPHome Bluetooth Proxy.

The protocol analysis, code changes, and documentation were completed on real hardware with assistance from Codex and OpenAI.

## Disclaimer

This project is intended for learning, research, interoperability, and
automation on equipment you own or are authorized to operate. Use and
distribution are governed by the MIT License below.

It is not affiliated with, endorsed by, sponsored by, or supported by Mitsubishi Electric or any of its affiliates. Mitsubishi Electric, MELRemo, MEL Remo, MA Touch, and related names may be trademarks of their respective owners.

To avoid suggesting official affiliation, this repository does not ship the
Mitsubishi Electric corporate logo as Home Assistant brand artwork.

Do not use this project to access, interfere with, damage, bypass security controls on, or operate any computer system, building system, HVAC system, Bluetooth device, or network that you do not own or have explicit permission to use. This project is not intended to attack, intrude into, or impair Mitsubishi Electric systems or any third-party system.

The software is provided as-is, without warranty. You are responsible for complying with local laws, safety requirements, device warranty terms, building management rules, and any applicable service terms. HVAC control can affect comfort, energy usage, and equipment operation; use it carefully.

## Verified Hardware

Verified:

- Mitsubishi Electric `PAR-40MAAC`
- BLE name in the form `M/RC_40MAAC_XXXXXXXXXXXX`
- Panels that can be connected and controlled by MELRemo
- The PIN is shown on the panel and must be entered during setup

Panel reference:

- [PAR-40MAA wall mounted controller - Mitsubishi Electric Australia](https://www.mitsubishielectric.com.au/product/par-40maa-wall-mounted-controller/)

Possibly compatible but not verified:

- `PAR-4*MA`
- `PAR-4*MAAC`
- Other Mitsubishi MA Touch / MA remote panels supported by MELRemo

If your device is visible in MELRemo and Home Assistant can see the service UUID `0277df18-e796-11e6-bf01-fe55135034f3`, this integration may be worth trying.

## Repository Layout

```text
custom_components/mitsubishi_matouch/  Home Assistant custom integration
esphome/                               ESP32-S3 Bluetooth Proxy example
tools/melremo_capture/                 iPhone + Mac MELRemo BLE capture helpers
docs/                                  development log, protocol notes, troubleshooting
```

The internal Home Assistant domain remains `mitsubishi_matouch` for compatibility with the original integration and Home Assistant config flow. The repository and display name are changed to `Mitsubishi MELRemo PAR-40MAAC`.

## Installation

### Manual Install

Copy the custom component into your Home Assistant config directory:

```bash
cp -R custom_components/mitsubishi_matouch /config/custom_components/
```

Then restart Home Assistant.

### HACS Custom Repository

Add this repository to HACS as a custom repository:

```text
https://github.com/yewenkai/ha-mitsubishi-melremo-par40maac
```

Select `Integration` as the category.

## ESPHome Bluetooth Proxy

If the Home Assistant host is not close enough to the air conditioner panel, use an ESP32-S3 as a Bluetooth Proxy.

Examples are included:

```text
esphome/esp32-s3-dongle.yaml
esphome/secrets.yaml.example
```

Common ESP32-S3 Dongle boards can be purchased from Taobao. Place the ESP32-S3 around 0.5-1 m from the panel when possible to reduce BLE connection failures.

The key ESPHome configuration is:

```yaml
esp32_ble_tracker:
  scan_parameters:
    active: true

bluetooth_proxy:
  active: true
```

Firmware compilation and flashing can use either the official Docker / ESPHome Dashboard path or a local conda virtual environment with `esphome compile` and `esphome upload`.

See:

- [ESPHome firmware guide](esphome/README.md)
- [ESPHome Bluetooth Proxy notes](docs/esphome-bluetooth-proxy.md)
- [中文 ESPHome 固件说明](esphome/README-zh.md)
- [中文 ESPHome 蓝牙中继说明](docs/esphome-bluetooth-proxy-zh.md)

Do not commit a real `secrets.yaml` file.

## Add A Device

1. Close MELRemo on your phone so it does not keep the panel connection.
2. Show the current PIN on the panel.
3. Keep the panel on its main or status screen.
4. Add `Mitsubishi MELRemo PAR-40MAAC` in Home Assistant.
5. Select or enter the panel MAC address.
6. Enter the current PIN.

If the PIN was changed, always use the PIN currently shown by the panel.

Using Apple Home? Select the `climate` domain when [configuring HomeKit Bridge](#homekit-bridge).

## Supported Controls

The Home Assistant climate entity currently supports:

- Power and operation modes: auto, heat, cool, dry, and fan only
- Heating and cooling setpoints, with a single target or two limits in automatic mode depending on panel capabilities
- Fan modes: auto, quiet, low, medium, and high
- Vane modes: auto, fixed positions 1 through 5, and swing

## Upgrade and connection settings (0.11.0)

Back up the previous folder outside `custom_components`, replace the entire `mitsubishi_matouch` directory and restart Home Assistant. The one-time upgrade enables persistent BLE even on panels where it was off. It preserves PINs, entity IDs, intervals and other options. Subsequent per-panel opt-outs survive restarts.

- New entries enable persistent BLE, adaptive polling and hybrid fallback. Adaptive polling uses the configured interval while running, 30 seconds while off and a 5-second follow-up after control. With adaptive polling disabled, the configured interval applies in both states.
- Controls wake a waiting staggered poll and replace it with the control readback. BLE operations already in progress finish first.
- On the first background connection error or timeout, the climate entity keeps a reading less than 90 seconds old and exposes `state_cached: true`. A second failure makes it unavailable. Authentication errors, panel faults and failed controls bypass this grace period. Transport retry intervals increase from 5 to 10, 20, 40, 80, 160 and finally 300 seconds.
- Hybrid mode retains the link for 60 s after control readback. Further controls extend it, polls do not. This can temporarily block phone access. Persistent mode takes precedence.

New sensors report the adapter at the last successful read (only when a unique slot is visible) and rolling 24-hour communication success. Each refresh counts once. Control confirmation is tracked separately. Download diagnostics for sample count, mean and P95 successful duration, link losses, recent connect/login/write/read timings and observed adapter changes since setup. Reload resets metrics. Adapter addresses are excluded from diagnostics.

Go to Settings → Devices & services → Mitsubishi MELRemo PAR-40MAAC → Configure. Saving the options reloads the selected panel.

| Option | Default | Behavior |
|---|---|---|
| Keep the Bluetooth connection open | On | Reuses a logged-in session, reads a characteristic about every 8 idle seconds and releases the link after about 75 seconds without polls. This occupies a BLE slot and may prevent the MELRemo phone app from connecting. |
| Polling interval | 10 seconds | Select 5–60 seconds. Repeated communication failures increase the interval to at most 300 seconds. Success restores your setting. |
| Read panel capabilities on startup | On | Queries device info once during initial login. Adjusts HVAC modes, temperature step, fan and vane choices. An unsupported probe falls back to normal login. Inconclusive vane data keeps the original controls. |

Disable persistent mode on selected panels if BLE slots run out. Home Assistant selects an available Bluetooth route on reconnect. Previously attempted commands are never replayed.

## Control confirmation and diagnostics

- Controls share a 0.1-second batching window. The last value for each setting wins. Initial reads and controls have a 45-second budget. Later background reads have 10 seconds, plus cleanup. A mismatch triggers another read after 0.5 seconds. A lost write response can trigger one read-only reconnection within the remaining time.
- Device diagnostics include the last control result, successful poll time, duration, failed poll count, advertisement signal, unexpected disconnects and capability detection. The optional advertisement source is disabled by default and can differ from the connection path. Download diagnostics to see modes, fan steps, temperature step and indoor unit count. The export excludes the PIN.
- Panel operating state prioritizes explicit preheat, defrost, shared outdoor unit wait, cooling, heating and compressor stop requests. Normal (unspecified) does not establish compressor activity. The climate attribute `action_source` distinguishes panel feedback (`panel`), fan mode (`mode`), temperature estimates (`estimate`) and missing information (`unknown`). Verify actual compressor operation independently before relying on it for automations.
- Panel response code shows the protocol result. `0x00` indicates successful communication. A controller in a menu may return `0x09`. Exit the menu and check the display. Repeated identical panel errors spanning at least 3 minutes trigger Persistent panel error. This diagnostic is unavailable on transport failure and clears on success. A protocol reply alone cannot establish a service code such as E4.
- The live fault history layout has not been verified on the PAR-40MAAC. Use the [offline fault record decoder](docs/protocol-notes.md#offline-fault-records) for extracted records. The integration sends no speculative service requests.

## Practical Use Cases

After the air conditioner is available as a Home Assistant climate entity, it can be combined with other Home Assistant integrations and automations.

### HomeKit Bridge

> Select the `climate` domain in Home Assistant when configuring HomeKit Bridge. The same `climate` entity controls power, fan speed, and temperature. Selecting only `switch` or `fan` will leave the air conditioner out of the list.

1. Go to Settings → Devices & services → Entities. Search for the air conditioner by name and note its entity ID. It starts with `climate.`, for example `climate.mitsubishi_aircon`.
2. Under Settings → Devices & services, add HomeKit Bridge or open the configuration for your existing bridge. Select `climate` under Domains to include and keep your other selected domains.
3. To share only this air conditioner among your climate devices, use Include mode in the bridge options and select the entity ID you found above. In Exclude mode, leave the air conditioner unchecked.

Save the configuration. For a new bridge, follow the [pairing instructions](https://www.home-assistant.io/integrations/homekit/) to add it to Apple Home. Look for the air conditioner by room and name in the Home app. It may appear as a heater/cooler or thermostat. The domain name `climate` is used in Home Assistant.

### Siri and Apple Home

Once you see the air conditioner in the Home app, try saying “Siri, turn on the bedroom AC” or “Siri, turn off the bedroom AC” using the name you assigned in the app.

The Home Assistant climate entity supports setting the fan speed to `auto`, but the Apple Home app usually does not expose "auto fan speed" as a selectable option in its air-conditioner UI. If you want to trigger auto fan speed from Apple Home, create a Home Assistant script and expose that script through HomeKit Bridge as a scene or switch:

```yaml
script:
  mitsubishi_set_auto_fan:
    alias: Mitsubishi AC Auto Fan
    sequence:
      - service: climate.set_fan_mode
        target:
          entity_id: climate.mitsubishi_aircon
        data:
          fan_mode: auto
```

Replace `climate.mitsubishi_aircon` with your air-conditioner entity ID. Then include `script.mitsubishi_set_auto_fan` in HomeKit Bridge so Apple Home or Siri can indirectly set auto fan speed.

If there is an Apple TV, HomePod, or similar Apple home hub in the home, the Apple Home app on iPhone can usually control the air conditioner remotely through Apple's HomeKit remote access. Another option is to expose Home Assistant securely to the internet, for example through a VPN, HTTPS reverse proxy, or another trusted remote access method, and then control the air conditioner through Home Assistant while away from home.

Avoid exposing Home Assistant directly to the public internet without authentication, HTTPS, and proper network protection.

### Simple Temperature Automation

This integration can also work with a temperature sensor, such as a Mijia thermometer already connected to Home Assistant, to build simple comfort automations.

For example:

- When the iPhone is detected at home, it is nighttime, and the room temperature stays above a configured threshold for a period of time, Home Assistant can turn on the air conditioner automatically to avoid waking up from heat.
- When turning on the air conditioner, Home Assistant can also turn off an existing Mijia fan or another fan that is already connected to Home Assistant.
- If the room temperature becomes too low for a period of time, Home Assistant can turn the air conditioner off automatically, although this may not be necessary in every home.

Treat these automations as examples only. Tune thresholds, delays, and safety conditions for your own room, sensor placement, and air conditioner behavior.

## Key Protocol Fixes

The original integration structure is reusable, but the tested `PAR-40MAAC` panel uses different low-level frame details:

- Frame length is 16-bit little-endian.
- Request message type is 16-bit little-endian.
- PIN is 16-bit little-endian.
- CRC/checksum is a 16-bit little-endian byte sum.
- Status and control responses are returned through the notify characteristic.

These differences were fixed based on MELRemo BLE captures.

## Capture And Protocol Analysis

For unsupported panels, an iPhone and Mac can be used to capture BLE traffic between MELRemo and the panel:

```bash
brew install libimobiledevice
tools/melremo_capture/start_ios_ble_capture.sh
tools/melremo_capture/extract_att.sh captures/melremo/example.pcap > captures/melremo/att.tsv
tools/melremo_capture/decode_frames.py captures/melremo/att.tsv > captures/melremo/frames.txt
```

Capture files may contain device addresses, PINs, or other private data. Do not publish raw captures by default.

See:

- [Protocol notes](docs/protocol-notes.md)
- [Development log](docs/development-log.md)
- [MELRemo capture guide](tools/melremo_capture/README.md)
- [中文协议笔记](docs/protocol-notes-zh.md)
- [中文开发日志](docs/development-log-zh.md)
- [中文抓包说明](tools/melremo_capture/README-zh.md)

## Related Work

This project follows the Mitsubishi Electric MELRemo / MA Remote local Bluetooth control path. It is different from MELCloud cloud control, CN105 indoor-unit serial control, and infrared remote-control solutions.

- [cyaneous/hass-mitsubishi_matouch](https://github.com/cyaneous/hass-mitsubishi_matouch): the Home Assistant integration framework directly referenced and modified by this project, targeting Mitsubishi MA Touch BLE thermostats.
- [Home Assistant MELCloud](https://www.home-assistant.io/integrations/melcloud/): the official Home Assistant integration for MELCloud enabled devices. It depends on the MELCloud ecosystem.
- [pymitsubishi/homeassistant-mitsubishi](https://github.com/pymitsubishi/homeassistant-mitsubishi): a local network control approach for Mitsubishi MAC-577IF-2E / MAC-587 Wi-Fi adapter based installations.
- [echavet/MitsubishiCN105ESPHome](https://github.com/echavet/MitsubishiCN105ESPHome): an ESPHome + CN105 serial-port approach that connects directly to the indoor unit control board.
- Infrared remote-control solutions, such as [BroadLink](https://www.home-assistant.io/integrations/broadlink/) or ESPHome IR, are easier to deploy but usually cannot reliably read the air conditioner's real state.

The focus of this project is to integrate BLE-capable MA Remote panels through the MELRemo Bluetooth protocol without opening the indoor unit and without depending on MELCloud, then expose the panel as a Home Assistant climate entity.

## Troubleshooting

- `ESP_GATT_CONN_FAIL_ESTABLISH` usually means BLE connection establishment failed before the protocol layer. Move the ESP32-S3 closer to the panel first.
- Do not keep MELRemo and Home Assistant connected to the panel at the same time.
- Keep the panel on its main or status screen.
- If the setup reports a PIN error, check the current PIN on the panel again.
- If the integration connects but cannot control the unit, enable debug logging for `custom_components.mitsubishi_matouch` and inspect request types and responses. Outgoing logs omit raw frames to protect the PIN. Redact device addresses before sharing logs.

## Credits

This project is derived from the MIT-licensed [cyaneous/hass-mitsubishi_matouch](https://github.com/cyaneous/hass-mitsubishi_matouch) project and preserves the original license notice.

Thanks to the original author for the Home Assistant integration framework, entity model, Bluetooth discovery code, and MA Touch control model. This repository mainly adds `PAR-40MAAC` / MELRemo protocol fixes, ESPHome Bluetooth Proxy notes, capture helpers, and bilingual documentation.

## License

This project is distributed under the [MIT License](LICENSE). The original
copyright and license notice from `cyaneous/hass-mitsubishi_matouch` are
preserved in the repository.
