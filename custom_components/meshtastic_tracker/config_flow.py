import logging
import re
from typing import Any
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import selector
from .channel_crypto import decode_channel_key
from .const import (
    DOMAIN,
    CONF_TRACKED_NODES,
    CONF_ENCRYPTION_KEY,
    CONF_SEND_CHANNEL_NAME,
    CONF_SEND_ENCRYPTION_KEY,
    CONF_SEND_USE_AEAD,
    CONF_BASE_TOPIC,
    CONF_CHANNEL_NAME,
    CONF_VIRTUAL_NODE_ID,
    CONF_USE_AEAD,
    CONF_DEBOUNCE_MS,
    CONF_PDOP_MIN_THRESHOLD,
    CONF_PDOP_MAX_THRESHOLD,
    DEFAULT_PDOP_MIN_THRESHOLD,
    DEFAULT_PDOP_MAX_THRESHOLD,
    DEFAULT_BASE_TOPIC,
    DEFAULT_CHANNEL_NAME,
    DEFAULT_KEY,
    DEFAULT_VIRTUAL_NODE_ID,
    DEFAULT_DEBOUNCE_MS,
)
from .helpers import validate_channel_name, validate_virtual_node_id


_LOGGER = logging.getLogger(__name__)

# Node IDs must be 9 symbols total, starting with "!"
NODE_ID_PATTERN = re.compile(r"^![A-Za-z0-9]{8}$")


def _validate_send_settings(
    user_input: dict[str, Any], tracked_nodes: list[str]
) -> dict[str, str]:
    """Validate and normalize settings shared by config and options flows."""
    errors: dict[str, str] = {}

    channel_name = str(user_input.get(CONF_CHANNEL_NAME, "")).strip()
    try:
        user_input[CONF_CHANNEL_NAME] = validate_channel_name(channel_name)
    except HomeAssistantError:
        errors["base"] = "invalid_channel_name"

    encryption_key = str(user_input.get(CONF_ENCRYPTION_KEY, "")).strip()
    try:
        decode_channel_key(encryption_key)
        user_input[CONF_ENCRYPTION_KEY] = encryption_key
    except ValueError:
        errors["base"] = "invalid_channel_key"

    send_channel_name = str(user_input.get(CONF_SEND_CHANNEL_NAME, "")).strip()
    try:
        user_input[CONF_SEND_CHANNEL_NAME] = validate_channel_name(send_channel_name)
    except HomeAssistantError:
        errors["base"] = "invalid_send_channel_name"

    send_encryption_key = str(user_input.get(CONF_SEND_ENCRYPTION_KEY, "")).strip()
    try:
        decode_channel_key(send_encryption_key)
        user_input[CONF_SEND_ENCRYPTION_KEY] = send_encryption_key
    except ValueError:
        errors["base"] = "invalid_send_channel_key"

    virtual_id = str(
        user_input.get(CONF_VIRTUAL_NODE_ID, DEFAULT_VIRTUAL_NODE_ID)
    ).strip()
    try:
        virtual_id = validate_virtual_node_id(virtual_id)
        user_input[CONF_VIRTUAL_NODE_ID] = virtual_id
    except HomeAssistantError:
        errors["base"] = "invalid_virtual_node_id"

    if virtual_id and virtual_id in {node.lower() for node in tracked_nodes}:
        errors["base"] = "virtual_node_conflicts_with_tracked"

    base_topic = str(user_input.get(CONF_BASE_TOPIC, "")).strip().rstrip("/")
    if not base_topic or "+" in base_topic or "#" in base_topic:
        errors["base"] = "invalid_base_topic"
    else:
        user_input[CONF_BASE_TOPIC] = base_topic

    user_input[CONF_USE_AEAD] = bool(user_input.get(CONF_USE_AEAD, False))
    user_input[CONF_SEND_USE_AEAD] = bool(
        user_input.get(CONF_SEND_USE_AEAD, False)
    )
    return errors


class MeshtasticConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Config flow for Meshtastic Tracker integration."""

    VERSION = 3

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors = {}

        if user_input is not None:
            raw_nodes = [
                n.strip()
                for n in user_input[CONF_TRACKED_NODES].split(",")
                if n.strip()
            ]
            invalid_nodes = [n for n in raw_nodes if not NODE_ID_PATTERN.match(n)]
            if invalid_nodes:
                errors["base"] = "invalid_node_id"
                _LOGGER.warning("Invalid node IDs entered: %s", invalid_nodes)

            errors.update(_validate_send_settings(user_input, raw_nodes))

            if not errors:
                user_input[CONF_TRACKED_NODES] = [
                    node.lower() for node in raw_nodes
                ]
                return self.async_create_entry(
                    title="Meshtastic Tracker", data=user_input
                )

        data_schema = vol.Schema(
            {
                vol.Required(CONF_TRACKED_NODES): selector.TextSelector(
                    selector.TextSelectorConfig(multiline=False)
                ),
                vol.Required(
                    CONF_BASE_TOPIC, default=DEFAULT_BASE_TOPIC
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=False)),
                vol.Required(
                    CONF_CHANNEL_NAME, default=DEFAULT_CHANNEL_NAME
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=False)),
                vol.Required(
                    CONF_ENCRYPTION_KEY, default=DEFAULT_KEY
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=False)),
                vol.Optional(
                    CONF_USE_AEAD, default=False
                ): selector.BooleanSelector(),
                vol.Required(
                    CONF_VIRTUAL_NODE_ID, default=DEFAULT_VIRTUAL_NODE_ID
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=False)),
                vol.Required(
                    CONF_SEND_CHANNEL_NAME, default=DEFAULT_CHANNEL_NAME
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=False)),
                vol.Required(
                    CONF_SEND_ENCRYPTION_KEY, default=DEFAULT_KEY
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=False)),
                vol.Optional(
                    CONF_SEND_USE_AEAD, default=False
                ): selector.BooleanSelector(),
                vol.Optional(
                    CONF_DEBOUNCE_MS, default=DEFAULT_DEBOUNCE_MS
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=10,
                        max=2000,
                        unit_of_measurement="ms",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                data_schema, user_input or {}
            ),
            errors=errors,
            description_placeholders={
                "CONF_TRACK_NODES": "Comma-separated node IDs (e.g. !ABCDEFGH,!12345678)",
                "CONF_BASE_TOPIC": "Base MQTT topic (e.g. msh/EU_868)",
                "CONF_CHANNEL_NAME": "Tracked nodes channel name (e.g. LongFast)",
                "CONF_ENCRYPTION_KEY": "Tracked nodes channel PSK (Base64, e.g. AQ== for the public default key)",
                "CONF_VIRTUAL_NODE_ID": "Virtual sender node ID used for outgoing channel messages",
                "CONF_SEND_CHANNEL_NAME": "Outgoing/virtual sender channel name",
                "CONF_SEND_ENCRYPTION_KEY": "Outgoing/virtual sender channel PSK (Base64)",
            },
        )

    @staticmethod
    def async_get_options_flow(config_entry):
        return MeshtasticOptionsFlowHandler()


class MeshtasticOptionsFlowHandler(config_entries.OptionsFlow):
    """Handle options for Meshtastic Tracker integration."""

    def _current(self, key: str, default: Any) -> Any:
        """Return the effective option, falling back to entry data."""
        return self.config_entry.options.get(
            key, self.config_entry.data.get(key, default)
        )

    async def async_step_init(self, user_input=None):
        """Manage the options."""
        errors = {}

        tracked_nodes = self._current(CONF_TRACKED_NODES, [])

        if user_input is not None:
            raw_nodes = [
                n.strip()
                for n in str(user_input.get(CONF_TRACKED_NODES, "")).split(",")
                if n.strip()
            ]
            invalid_nodes = [n for n in raw_nodes if not NODE_ID_PATTERN.match(n)]
            if invalid_nodes:
                errors["base"] = "invalid_node_id"
                _LOGGER.warning("Invalid node IDs entered: %s", invalid_nodes)
            normalized_nodes = [node.lower() for node in raw_nodes]

            errors.update(_validate_send_settings(user_input, normalized_nodes))
            if not errors:
                user_input[CONF_TRACKED_NODES] = normalized_nodes

            # Validate PDOP range
            min_pdop = float(
                user_input.get(CONF_PDOP_MIN_THRESHOLD, DEFAULT_PDOP_MIN_THRESHOLD)
            )
            max_pdop = float(
                user_input.get(CONF_PDOP_MAX_THRESHOLD, DEFAULT_PDOP_MAX_THRESHOLD)
            )

            if min_pdop >= max_pdop:
                errors["base"] = "invalid_pdop_range"
            elif not errors:
                user_input[CONF_TRACKED_NODES] = normalized_nodes
                return self.async_create_entry(title="", data=user_input)

        current = self.config_entry.options
        data = self.config_entry.data
        if user_input is not None:
            tracked_nodes = user_input.get(CONF_TRACKED_NODES, tracked_nodes)
        tracked_nodes_text = ", ".join(
            tracked_nodes if isinstance(tracked_nodes, list) else [str(tracked_nodes)]
        )
        data_schema = vol.Schema(
            {
                vol.Required(
                    CONF_TRACKED_NODES,
                    default=tracked_nodes_text,
                ): selector.TextSelector(
                    selector.TextSelectorConfig(multiline=False)
                ),
                vol.Required(
                    CONF_BASE_TOPIC,
                    default=current.get(
                        CONF_BASE_TOPIC, data.get(CONF_BASE_TOPIC, DEFAULT_BASE_TOPIC)
                    ),
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=False)),
                vol.Required(
                    CONF_CHANNEL_NAME,
                    default=current.get(
                        CONF_CHANNEL_NAME,
                        data.get(CONF_CHANNEL_NAME, DEFAULT_CHANNEL_NAME),
                    ),
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=False)),
                vol.Required(
                    CONF_ENCRYPTION_KEY,
                    default=current.get(
                        CONF_ENCRYPTION_KEY, data.get(CONF_ENCRYPTION_KEY, DEFAULT_KEY)
                    ),
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=False)),
                vol.Optional(
                    CONF_USE_AEAD,
                    default=bool(
                        current.get(
                            CONF_USE_AEAD, data.get(CONF_USE_AEAD, False)
                        )
                    ),
                ): selector.BooleanSelector(),
                vol.Required(
                    CONF_VIRTUAL_NODE_ID,
                    default=current.get(
                        CONF_VIRTUAL_NODE_ID,
                        data.get(CONF_VIRTUAL_NODE_ID, DEFAULT_VIRTUAL_NODE_ID),
                    ),
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=False)),
                vol.Required(
                    CONF_SEND_CHANNEL_NAME,
                    default=current.get(
                        CONF_SEND_CHANNEL_NAME,
                        data.get(
                            CONF_SEND_CHANNEL_NAME,
                            current.get(
                                CONF_CHANNEL_NAME,
                                data.get(CONF_CHANNEL_NAME, DEFAULT_CHANNEL_NAME),
                            ),
                        ),
                    ),
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=False)),
                vol.Required(
                    CONF_SEND_ENCRYPTION_KEY,
                    default=current.get(
                        CONF_SEND_ENCRYPTION_KEY,
                        data.get(
                            CONF_SEND_ENCRYPTION_KEY,
                            current.get(
                                CONF_ENCRYPTION_KEY,
                                data.get(CONF_ENCRYPTION_KEY, DEFAULT_KEY),
                            ),
                        ),
                    ),
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=False)),
                vol.Optional(
                    CONF_SEND_USE_AEAD,
                    default=bool(
                        current.get(
                            CONF_SEND_USE_AEAD,
                            data.get(
                                CONF_SEND_USE_AEAD,
                                current.get(
                                    CONF_USE_AEAD,
                                    data.get(CONF_USE_AEAD, False),
                                ),
                            ),
                        )
                    ),
                ): selector.BooleanSelector(),
                vol.Optional(
                    CONF_PDOP_MIN_THRESHOLD,
                    default=current.get(
                        CONF_PDOP_MIN_THRESHOLD,
                        data.get(
                            CONF_PDOP_MIN_THRESHOLD, DEFAULT_PDOP_MIN_THRESHOLD
                        ),
                    ),
                ): vol.Coerce(float),
                vol.Optional(
                    CONF_PDOP_MAX_THRESHOLD,
                    default=current.get(
                        CONF_PDOP_MAX_THRESHOLD,
                        data.get(
                            CONF_PDOP_MAX_THRESHOLD, DEFAULT_PDOP_MAX_THRESHOLD
                        ),
                    ),
                ): vol.Coerce(float),
                vol.Optional(
                    CONF_DEBOUNCE_MS,
                    default=current.get(
                        CONF_DEBOUNCE_MS,
                        data.get(CONF_DEBOUNCE_MS, DEFAULT_DEBOUNCE_MS),
                    ),
                ): vol.All(vol.Coerce(int), vol.Range(min=10, max=2000)),
            }
        )

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                data_schema, user_input or {}
            ),
            errors=errors,
            description_placeholders={
                "CONF_ENCRYPTION_KEY": "Tracked nodes channel PSK (Base64)",
                "CONF_VIRTUAL_NODE_ID": "Virtual sender node ID",
                "CONF_SEND_CHANNEL_NAME": "Outgoing/virtual sender channel name",
                "CONF_SEND_ENCRYPTION_KEY": "Outgoing/virtual sender channel PSK (Base64)",
                "CONF_PDOP_MIN_THRESHOLD": "Minimum acceptable PDOP value",
                "CONF_PDOP_MAX_THRESHOLD": "Maximum acceptable PDOP value",
                "CONF_DEBOUNCE_MS": "Debounce time in milliseconds",
            },
        )
