"""Config flow for Powermeter V2."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import CannotConnect, InvalidAuth, PowermeterApiClient
from .const import (
    CONF_EMAIL,
    CONF_ES_TRIFASICO,
    CONF_LLAVE,
    CONF_MEDIDOR_ID,
    CONF_METER_KEY,
    CONF_NODE_ID,
    CONF_NOMBRE,
    CONF_PASSWORD,
    CONF_PRODUCTO,
    CONF_TOKEN,
    CONF_USER_ID,
    CONF_USERNAME,
    DOMAIN,
)
from .hierarchy import find_by_meter_key, summarize_meter_node

_LOGGER = logging.getLogger(__name__)

STEP_USER = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)

STEP_METER = vol.Schema(
    {
        vol.Required(CONF_METER_KEY): str,
    }
)


class PowermeterV2ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle config flow."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize."""
        self._token: str | None = None
        self._user_id: int | None = None
        self._email: str | None = None

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Login step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            session = async_get_clientsession(self.hass)
            client = PowermeterApiClient(session)

            try:
                result = await client.async_login(username, password)
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except CannotConnect as err:
                _LOGGER.error("Cannot connect during login: %s", err)
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected login error")
                errors["base"] = "unknown"
            else:
                self._token = result["token"]
                self._user_id = int(result["user_id"]) if result.get("user_id") else None
                self._email = str(result["email"])
                return await self.async_step_meter()

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER,
            errors=errors,
        )

    async def async_step_meter(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Select meter by hardware key."""
        errors: dict[str, str] = {}

        if user_input is not None:
            meter_key = user_input[CONF_METER_KEY].strip().upper()
            session = async_get_clientsession(self.hass)
            client = PowermeterApiClient(session, token=self._token)

            try:
                tree = await client.async_get_tree()
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except CannotConnect as err:
                _LOGGER.error("Cannot fetch tree: %s", err)
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected tree error")
                errors["base"] = "unknown"
            else:
                if not isinstance(tree, list):
                    errors["base"] = "unknown"
                else:
                    matches = find_by_meter_key(tree, meter_key)
                    if not matches:
                        errors["base"] = "meter_not_found"
                    else:
                        node = matches[0]
                        summary = summarize_meter_node(node)
                        medidor_id = summary["medidor_id"]
                        await self.async_set_unique_id(
                            f"{self._user_id}_{medidor_id}"
                        )
                        self._abort_if_unique_id_configured()

                        return self.async_create_entry(
                            title=f"Powermeter V2 ({summary['nombre']})",
                            data={
                                CONF_TOKEN: self._token,
                                CONF_USER_ID: self._user_id,
                                CONF_EMAIL: self._email,
                                CONF_METER_KEY: meter_key,
                                CONF_MEDIDOR_ID: medidor_id,
                                CONF_NODE_ID: summary["node_id"],
                                CONF_NOMBRE: summary["nombre"],
                                CONF_LLAVE: summary["llave"],
                                CONF_PRODUCTO: summary["producto"],
                                CONF_ES_TRIFASICO: summary["es_trifasico"],
                            },
                        )

        return self.async_show_form(
            step_id="meter",
            data_schema=STEP_METER,
            errors=errors,
        )
