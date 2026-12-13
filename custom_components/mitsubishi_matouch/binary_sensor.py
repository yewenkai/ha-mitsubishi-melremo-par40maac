"""Report persistent controller errors without interpreting a lost radio link as a fault."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import (
    CONNECTION_BLUETOOTH,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import MACoordinator


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([PanelProblem(entry.runtime_data.coordinator)])


class PanelProblem(CoordinatorEntity[MACoordinator], BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "panel_problem"

    def __init__(self, coordinator):
        super().__init__(coordinator)
        mac = coordinator.config_entry.runtime_data.config.mac_address
        self._attr_unique_id = f"matouch_{format_mac(mac)}_panel_problem"
        self._attr_device_info = DeviceInfo(connections={(CONNECTION_BLUETOOTH, mac)})

    @property
    def available(self) -> bool:
        return (
            self.coordinator.last_update_success
            or self.coordinator.panel_error is not None
        )

    @property
    def is_on(self) -> bool:
        return self.coordinator.panel_problem

    @property
    def extra_state_attributes(self):
        return {"panel_error": self.coordinator.panel_error}
