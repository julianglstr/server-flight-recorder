"""Read a single recorder snapshot for all Home Assistant entities."""
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import RecorderClient, RecorderError, Snapshot
from .const import DOMAIN, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)


class RecorderCoordinator(DataUpdateCoordinator[Snapshot]):
    def __init__(self, hass: HomeAssistant, client: RecorderClient, entry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=UPDATE_INTERVAL, always_update=False)
        self.client = client

    async def _async_update_data(self) -> Snapshot:
        try:
            return await self.client.async_status()
        except RecorderError as err:
            raise UpdateFailed(str(err)) from err
