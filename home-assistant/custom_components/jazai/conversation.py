"""The Assist conversation agent: what you say to Assist goes to JazAI, and its answer comes back."""

from __future__ import annotations

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_TOKEN, MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import intent
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import client


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([JazAIAgent(entry)])


class JazAIAgent(conversation.ConversationEntity):
    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, entry: ConfigEntry) -> None:
        self.entry = entry
        self._attr_unique_id = entry.entry_id
        self._attr_name = entry.title

    @property
    def supported_languages(self) -> list[str] | str:
        return MATCH_ALL

    async def _async_handle_message(
        self, user_input: conversation.ConversationInput, chat_log: conversation.ChatLog
    ) -> conversation.ConversationResult:
        response = intent.IntentResponse(language=user_input.language)
        data = self.entry.data
        try:
            answer = await client.ask(
                async_get_clientsession(self.hass), data[CONF_HOST], data[CONF_PORT], data[CONF_TOKEN], user_input.text
            )
        except client.NotPaired:
            self.entry.async_start_reauth(self.hass)
            answer = None
            problem = "JazAI no longer knows Home Assistant. Pair it again in Settings, Devices and services."
        except client.TooSlow:
            answer = None
            problem = "JazAI did not answer in time. Look at the PC: it may be busy or waiting for you."
        except client.JazAIError:
            answer = None
            problem = "I could not reach JazAI. Check that the PC is on and the companion link is turned on."
        if answer is None:
            response.async_set_error(intent.IntentResponseErrorCode.UNKNOWN, problem)
        else:
            chat_log.async_add_assistant_content_without_tools(
                conversation.AssistantContent(agent_id=user_input.agent_id, content=answer)
            )
            response.async_set_speech(answer)
        return conversation.ConversationResult(response=response, conversation_id=chat_log.conversation_id)
