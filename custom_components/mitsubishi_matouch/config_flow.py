"""Config flow for the Mitsubishi MA Touch integration."""

import re
from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_MAC, CONF_PIN
from homeassistant.core import callback
from homeassistant.helpers.device_registry import format_mac

from .const import (
    CONF_ADAPTIVE,
    CONF_CAPABILITIES,
    CONF_HYBRID,
    CONF_INTERVAL,
    CONF_PERSISTENT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .schemas import SCHEMA_BLUETOOTH, SCHEMA_USER


class MAConfigFlow(ConfigFlow, domain=DOMAIN):
    """Config flow for Mitsubishi MA Touch thermostats."""

    MINOR_VERSION = 2

    def __init__(self) -> None:
        """Initialize the config flow."""

        self._discovery_info: BluetoothServiceInfoBleak | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return PanelOptions()

    def _panel_id(self, address: str) -> str:
        """Preserve existing discovery IDs, including older uppercase addresses."""
        normalized = format_mac(address)
        for existing in self._async_current_ids():
            if existing and format_mac(existing) == normalized:
                return existing
        return normalized

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle a flow initialized by the user."""

        errors: dict[str, str] = {}
        if user_input is None:
            return self.async_show_form(
                step_id="user",
                data_schema=SCHEMA_USER,
                errors=errors,
            )

        mac_address = format_mac(user_input[CONF_MAC].strip())
        if not validate_mac(mac_address):
            errors[CONF_MAC] = "invalid_mac_address"
            return self.async_show_form(
                step_id="user",
                data_schema=SCHEMA_USER,
                errors=errors,
            )

        pin = user_input[CONF_PIN]
        if not validate_pin(pin):
            errors[CONF_PIN] = "invalid_pin"
            return self.async_show_form(
                step_id="user",
                data_schema=SCHEMA_USER,
                errors=errors,
            )

        await self.async_set_unique_id(self._panel_id(mac_address))
        self._abort_if_unique_id_configured(updates=user_input)

        return self.async_create_entry(
            title=f"MA Touch {mac_address}",
            data={"mac_address": mac_address, "pin": pin},
            options={CONF_ADAPTIVE: True, CONF_HYBRID: True, CONF_PERSISTENT: True},
        )

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Handle bluetooth discovery."""

        # Renamed panels may keep only the M/RC_ prefix. Do not claim every
        # unrelated device matching the wildcard in the manifest.
        name = (discovery_info.name or "").upper()
        if (
            not name.startswith("M/RC_40MAAC_")
            and not discovery_info.address.upper().startswith(
                ("28:E9:8E:", "58:52:8A:")
            )
            and "0277df18-e796-11e6-bf01-fe55135034f3"
            not in {uuid.lower() for uuid in discovery_info.service_uuids}
        ):
            return self.async_abort(reason="not_supported")
        self._discovery_info = discovery_info

        await self.async_set_unique_id(self._panel_id(discovery_info.address))
        self._abort_if_unique_id_configured()

        self.context.update({"title_placeholders": {"name": discovery_info.name}})

        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle flow start."""

        mac_address = format_mac(self._discovery_info.address)

        errors: dict[str, str] = {}
        if user_input is None:
            return self.async_show_form(
                step_id="bluetooth_confirm",
                data_schema=SCHEMA_BLUETOOTH,
                description_placeholders={CONF_MAC: mac_address},
                errors=errors,
            )

        pin = user_input[CONF_PIN]
        if not validate_pin(pin):
            errors[CONF_PIN] = "invalid_pin"
            return self.async_show_form(
                step_id="bluetooth_confirm",
                data_schema=SCHEMA_BLUETOOTH,
                errors=errors,
            )

        await self.async_set_unique_id(self._panel_id(mac_address))
        self._abort_if_unique_id_configured()

        return self.async_create_entry(
            title=self._discovery_info.name or f"MA Touch {mac_address}",
            data={"pin": pin},
            options={CONF_ADAPTIVE: True, CONF_HYBRID: True, CONF_PERSISTENT: True},
        )


def validate_mac(mac: str) -> bool:
    """Return whether or not given value is a valid MAC address."""

    return bool(re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", mac))


def validate_pin(pin: str) -> bool:
    """The protocol expects exactly four decimal digits."""
    return len(pin) == 4 and pin.isascii() and pin.isdecimal()


class PanelOptions(OptionsFlow):
    """Connection policy is independent for each controller."""

    async def async_step_init(self, user_input=None):
        current = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_ADAPTIVE, default=current.get(CONF_ADAPTIVE, False)
                ): bool,
                vol.Required(
                    CONF_HYBRID, default=current.get(CONF_HYBRID, False)
                ): bool,
                vol.Required(
                    CONF_PERSISTENT, default=current.get(CONF_PERSISTENT, True)
                ): bool,
                vol.Required(
                    CONF_CAPABILITIES, default=current.get(CONF_CAPABILITIES, True)
                ): bool,
                vol.Required(
                    CONF_INTERVAL,
                    default=current.get(CONF_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): vol.All(vol.Coerce(int), vol.Range(min=5, max=60)),
            }
        )
        if user_input is not None:
            return self.async_create_entry(
                title="", data={**current, **schema(user_input)}
            )
        return self.async_show_form(step_id="init", data_schema=schema)
