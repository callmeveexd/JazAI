"""Pair Home Assistant with JazAI: it shows a code, you type it into JazAI."""

from __future__ import annotations

import asyncio
import secrets
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_TOKEN
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import client
from .const import DEFAULT_PORT, DOMAIN


class JazAIConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._host = ""
        self._port = DEFAULT_PORT
        self._code = ""
        self._task: asyncio.Task[str] | None = None
        self._token = ""
        self._error: str | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._host = user_input[CONF_HOST].strip()
            self._port = user_input[CONF_PORT]
            await self.async_set_unique_id(f"{self._host.lower()}:{self._port}")
            if self.source != "reauth":
                self._abort_if_unique_id_configured()
            try:
                await client.check(async_get_clientsession(self.hass), self._host, self._port)
            except client.JazAIError:
                errors["base"] = "cannot_connect"
            else:
                return await self.async_step_pair()
        elif self._error:
            errors["base"], self._error = self._error, None
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=self._host): str,
                vol.Required(CONF_PORT, default=self._port): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_pair(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._task is None:
            self._code = f"{secrets.randbelow(1_000_000):06d}"
            self._task = self.hass.async_create_task(
                client.pair(async_get_clientsession(self.hass), self._host, self._port, self._code),
                eager_start=False,
            )
        if not self._task.done():
            return self.async_show_progress(
                step_id="pair",
                progress_action="pair",
                progress_task=self._task,
                description_placeholders={"code": self._code},
            )
        task, self._task = self._task, None
        try:
            self._token = task.result()
        except client.JazAIError:
            self._error = "not_paired"
            return self.async_show_progress_done(next_step_id="user")
        return self.async_show_progress_done(next_step_id="finish")

    async def async_step_finish(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        data = {CONF_HOST: self._host, CONF_PORT: self._port, CONF_TOKEN: self._token}
        if self.source == "reauth":
            return self.async_update_reload_and_abort(self._get_reauth_entry(), data=data)
        return self.async_create_entry(title="JazAI", data=data)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        self._host, self._port = entry_data[CONF_HOST], entry_data[CONF_PORT]
        return await self.async_step_user()

    def async_remove(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
