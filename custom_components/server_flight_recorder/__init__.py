"""Server Flight Recorder for Home Assistant."""
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import RecorderClient
from .coordinator import RecorderCoordinator

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]
type RecorderConfigEntry = ConfigEntry[RecorderCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: RecorderConfigEntry) -> bool:
    client = RecorderClient(async_get_clientsession(hass), entry.data[CONF_URL])
    coordinator = RecorderCoordinator(hass, client, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RecorderConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
