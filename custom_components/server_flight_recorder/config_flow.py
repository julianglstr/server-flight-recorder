"""Set up a recorder via its local HTTP endpoint."""
from homeassistant import config_entries
from homeassistant.const import CONF_URL
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import voluptuous as vol

from .api import RecorderClient, RecorderError, normalize_url
from .const import DOMAIN


class RecorderConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                url = normalize_url(user_input[CONF_URL])
            except ValueError:
                errors[CONF_URL] = "invalid_url"
            else:
                await self.async_set_unique_id(url)
                self._abort_if_unique_id_configured()
                try:
                    snapshot = await RecorderClient(
                        async_get_clientsession(self.hass), url
                    ).async_status()
                except RecorderError:
                    errors["base"] = "cannot_connect"
                else:
                    return self.async_create_entry(
                        title=snapshot.name, data={CONF_URL: url}
                    )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_URL, default=(user_input or {}).get(CONF_URL, "")): str
            }),
            errors=errors,
        )
