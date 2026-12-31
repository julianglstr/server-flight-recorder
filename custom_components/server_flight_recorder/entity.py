"""Shared device identity for recorder entities."""
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import RecorderCoordinator


class RecorderEntity(CoordinatorEntity[RecorderCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: RecorderCoordinator, key: str, entry_id: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name=coordinator.data.name,
            manufacturer="Server Flight Recorder",
            model="Monitored server",
            configuration_url=coordinator.client.url,
        )
