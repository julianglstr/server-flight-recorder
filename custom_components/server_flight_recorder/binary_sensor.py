"""Distinguish no live telemetry from a confirmed recorder outage."""
from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass, BinarySensorEntity, BinarySensorEntityDescription,
)

from . import RecorderConfigEntry
from .entity import RecorderEntity

DESCRIPTIONS = (
    BinarySensorEntityDescription(key="reporting", translation_key="reporting", device_class=BinarySensorDeviceClass.CONNECTIVITY),
    BinarySensorEntityDescription(key="outage", translation_key="outage", device_class=BinarySensorDeviceClass.PROBLEM),
)


async def async_setup_entry(hass, entry: RecorderConfigEntry, async_add_entities):
    async_add_entities(RecorderBinarySensor(entry.runtime_data, desc, entry.entry_id) for desc in DESCRIPTIONS)


class RecorderBinarySensor(RecorderEntity, BinarySensorEntity):
    def __init__(self, coordinator, description, entry_id):
        super().__init__(coordinator, description.key, entry_id)
        self.entity_description = description

    @property
    def is_on(self):
        status = self.coordinator.data.status
        if status == "waiting":
            return None
        return status == ("ok" if self.entity_description.key == "reporting" else "outage")
