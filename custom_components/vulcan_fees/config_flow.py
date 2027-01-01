from typing import Any
import logging

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import CONF_LOGIN, CONF_PASSWORD, CONF_UNIT, DOMAIN
from .vulcan import VulcanFeesClient, VulcanError

_LOGGER = logging.getLogger(__name__)


class VulcanFeesConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}

        if user_input is not None:
            client = VulcanFeesClient(
                async_get_clientsession(self.hass),
                user_input[CONF_LOGIN],
                user_input[CONF_PASSWORD],
                user_input[CONF_UNIT],
            )
            try:
                await client.async_get_fees()
            except VulcanError as err:
                _LOGGER.error("Vulcan integration setup failed: %s", err)
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(
                    f"{user_input[CONF_UNIT]}_{user_input[CONF_LOGIN]}"
                )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Opłaty Vulcan ({user_input[CONF_LOGIN]})",
                    data=user_input,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_LOGIN): str,
                    vol.Required(CONF_PASSWORD): str,
                    vol.Required(CONF_UNIT, default="gliwice"): str,
                }
            ),
            errors=errors,
        )
