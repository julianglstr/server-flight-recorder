"""Server metrics. Stale telemetry is never reported as a live measurement."""
from homeassistant.components.sensor import (
    SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTemperature, UnitOfPower, UnitOfTime

from . import RecorderConfigEntry
from .api import STATUS_VALUES
from .entity import RecorderEntity

MEASUREMENT = SensorStateClass.MEASUREMENT
DESCRIPTIONS = (
    SensorEntityDescription(key="status", translation_key="status", device_class=SensorDeviceClass.ENUM, options=list(STATUS_VALUES)),
    SensorEntityDescription(key="cpu", translation_key="cpu", native_unit_of_measurement=PERCENTAGE, state_class=MEASUREMENT),
    SensorEntityDescription(key="ram", translation_key="ram", native_unit_of_measurement=PERCENTAGE, state_class=MEASUREMENT),
    SensorEntityDescription(key="temp", translation_key="temp", native_unit_of_measurement=UnitOfTemperature.CELSIUS, device_class=SensorDeviceClass.TEMPERATURE, state_class=MEASUREMENT),
    SensorEntityDescription(key="iowait", translation_key="iowait", native_unit_of_measurement=PERCENTAGE, state_class=MEASUREMENT),
    SensorEntityDescription(key="load", translation_key="load", state_class=MEASUREMENT),
    SensorEntityDescription(key="igpu", translation_key="igpu", native_unit_of_measurement=PERCENTAGE, state_class=MEASUREMENT),
    SensorEntityDescription(key="watt", translation_key="watt", native_unit_of_measurement=UnitOfPower.WATT, device_class=SensorDeviceClass.POWER, state_class=MEASUREMENT),
    SensorEntityDescription(key="fan", translation_key="fan", native_unit_of_measurement="rpm", state_class=MEASUREMENT),
    SensorEntityDescription(key="up", translation_key="up", native_unit_of_measurement=UnitOfTime.SECONDS, device_class=SensorDeviceClass.DURATION),
    SensorEntityDescription(key="stuck_count", translation_key="stuck_count", state_class=MEASUREMENT),
    SensorEntityDescription(key="last_seen", translation_key="last_seen", device_class=SensorDeviceClass.TIMESTAMP),
    SensorEntityDescription(key="last_outage", translation_key="last_outage", device_class=SensorDeviceClass.TIMESTAMP),
    SensorEntityDescription(key="last_outage_end", translation_key="last_outage_end", device_class=SensorDeviceClass.TIMESTAMP),
)


async def async_setup_entry(hass, entry: RecorderConfigEntry, async_add_entities):
    async_add_entities(RecorderSensor(entry.runtime_data, desc, entry.entry_id) for desc in DESCRIPTIONS)


class RecorderSensor(RecorderEntity, SensorEntity):
    def __init__(self, coordinator, description, entry_id):
        super().__init__(coordinator, description.key, entry_id)
        self.entity_description = description

    @property
    def available(self):
        key = self.entity_description.key
        return super().available and (key not in self.coordinator.data.metrics
                                       or self.coordinator.data.status == "ok")

    @property
    def native_value(self):
        key = self.entity_description.key
        snapshot = self.coordinator.data
        if key in snapshot.metrics:
            return snapshot.metrics[key]
        return getattr(snapshot, key)
