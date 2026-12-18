"""Diagnostic entities share the climate poll and never open a BLE session."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import (
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import (
    CONNECTION_BLUETOOTH,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .btmatouch.models import UNIT_STATES
from .coordinator import MACoordinator
from .models import MAConfigEntry

SENSORS = (
    SensorEntityDescription(key="connection_source", icon="mdi:bluetooth-connect"),
    SensorEntityDescription(key="success_rate", native_unit_of_measurement="%"),
    SensorEntityDescription(
        key="reported_state",
        device_class=SensorDeviceClass.ENUM,
        options=["off", *UNIT_STATES.values(), "unmapped"],
    ),
    SensorEntityDescription(key="panel_response", icon="mdi:message-alert-outline"),
    SensorEntityDescription(key="link_losses", icon="mdi:bluetooth-off"),
    SensorEntityDescription(
        key="info_state",
        device_class=SensorDeviceClass.ENUM,
        options=["pending", "detected", "disabled", "unavailable_info"],
    ),
    SensorEntityDescription(
        key="rssi",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    ),
    SensorEntityDescription(key="source", entity_registry_enabled_default=False),
    SensorEntityDescription(
        key="duration_ms",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MILLISECONDS,
    ),
    SensorEntityDescription(key="failures", icon="mdi:alert-circle-outline"),
    SensorEntityDescription(
        key="last_success", device_class=SensorDeviceClass.TIMESTAMP
    ),
    SensorEntityDescription(
        key="last_control",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "none",
            "confirmed",
            "not_sent",
            "rejected",
            "mismatch",
            "unknown_result",
        ],
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: MAConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Attach diagnostics to the existing panel device."""
    async_add_entities(
        [PanelDiagnostic(entry.runtime_data.coordinator, desc) for desc in SENSORS]
    )


class PanelDiagnostic(CoordinatorEntity[MACoordinator], SensorEntity):
    """Keep failure information accessible when the climate entity is unavailable."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, description):
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_translation_key = description.key
        mac = coordinator.config_entry.runtime_data.config.mac_address
        self._attr_unique_id = f"matouch_{format_mac(mac)}_{description.key}"
        self._attr_device_info = DeviceInfo(connections={(CONNECTION_BLUETOOTH, mac)})

    @property
    def available(self) -> bool:
        if self.entity_description.key == "reported_state":
            return self.coordinator.last_update_success
        return True

    @property
    def native_value(self):
        return getattr(self.coordinator, self.entity_description.key)
