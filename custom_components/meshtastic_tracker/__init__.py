"""Initialize the Meshtastic Tracker integration."""

import logging
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.components import mqtt

from .const import (
    DOMAIN,
    CONF_BASE_TOPIC,
    CONF_CHANNEL_NAME,
    CONF_TRACKED_NODES,
    CONF_FRIENDLY_NAME,
    CONF_ENCRYPTION_KEY,
    CONF_SEND_CHANNEL_NAME,
    CONF_SEND_ENCRYPTION_KEY,
    CONF_SEND_USE_AEAD,
    CONF_VIRTUAL_NODE_ID,
    CONF_USE_AEAD,
    CONF_DEBOUNCE_MS,
    DEFAULT_BASE_TOPIC,
    DEFAULT_CHANNEL_NAME,
    DEFAULT_DEBOUNCE_MS,
    DEFAULT_VIRTUAL_NODE_ID,
)

from .coordinator import MeshtasticTrackerCoordinator
from .entity import (
    async_register_tracker_sensor_id_sync,
    async_sync_node_entities,
    async_sync_tracker_sensor_ids,
)
from .helpers import validate_meshtastic_id
from .proto import build_channel_message_envelope

_LOGGER = logging.getLogger(__name__)
PLATFORMS: list[str] = ["sensor", "device_tracker"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Meshtastic Tracker from a config entry."""
    data = entry.data
    options = entry.options

    base_topic = options.get(
        CONF_BASE_TOPIC, data.get(CONF_BASE_TOPIC, DEFAULT_BASE_TOPIC)
    )
    channel_name = options.get(
        CONF_CHANNEL_NAME, data.get(CONF_CHANNEL_NAME, DEFAULT_CHANNEL_NAME)
    )

    tracked_nodes = options.get(CONF_TRACKED_NODES, data.get(CONF_TRACKED_NODES, []))
    friendly_name = (
        entry.title
        or options.get(CONF_FRIENDLY_NAME)
        or data.get(CONF_FRIENDLY_NAME, "Meshtastic Tracker")
    )
    encryption_key = options.get(CONF_ENCRYPTION_KEY, data.get(CONF_ENCRYPTION_KEY))
    send_channel_name = options.get(
        CONF_SEND_CHANNEL_NAME,
        data.get(CONF_SEND_CHANNEL_NAME, channel_name),
    )
    send_encryption_key = options.get(
        CONF_SEND_ENCRYPTION_KEY,
        data.get(CONF_SEND_ENCRYPTION_KEY, encryption_key),
    )
    send_use_aead = options.get(
        CONF_SEND_USE_AEAD, data.get(CONF_SEND_USE_AEAD, None)
    )
    virtual_node_id = str(
        options.get(
            CONF_VIRTUAL_NODE_ID,
            data.get(CONF_VIRTUAL_NODE_ID, DEFAULT_VIRTUAL_NODE_ID),
        )
    ).lower()
    use_aead = bool(
        options.get(CONF_USE_AEAD, data.get(CONF_USE_AEAD, False))
    )
    debounce_ms = options.get(
        CONF_DEBOUNCE_MS, data.get(CONF_DEBOUNCE_MS, DEFAULT_DEBOUNCE_MS)
    )
    coordinator = MeshtasticTrackerCoordinator(
        hass=hass,
        entry=entry,
        base_topic=base_topic,
        channel_name=channel_name,
        tracked_nodes=tracked_nodes,
        friendly_name=friendly_name,
        encryption_key=encryption_key,
        virtual_node_id=virtual_node_id,
        use_aead=use_aead,
        send_channel_name=send_channel_name,
        send_encryption_key=send_encryption_key,
        send_use_aead=(
            bool(send_use_aead)
            if send_use_aead is not None
            else use_aead
        ),
        debounce_ms=debounce_ms,
    )

    await coordinator.async_config_entry_first_refresh()
    await coordinator.async_start()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    # Register global send_packet service once
    if not hass.services.has_service(DOMAIN, "send_packet"):

        def _select_send_coordinator(call: ServiceCall):
            coordinators = hass.data.get(DOMAIN, {})
            if not coordinators:
                raise HomeAssistantError("Meshtastic Tracker is not configured")
            if len(coordinators) == 1:
                return next(iter(coordinators.values()))

            # For multiple entries, use from_id to select the virtual sender ID.
            requested = call.data.get("from_id")
            if isinstance(requested, str):
                requested = requested.strip().lower()
                for candidate in coordinators.values():
                    if candidate.virtual_node_id.lower() == requested:
                        return candidate
            raise HomeAssistantError(
                "Multiple Meshtastic Tracker entries are configured; "
                "pass the virtual sender ID as from_id"
            )

        async def handle_send_packet(call: ServiceCall):
            """Handle meshtastic_tracker.send_packet service call."""
            data = call.data
            text = data.get("text")
            if not isinstance(text, str) or not text:
                raise HomeAssistantError("Missing required field: text")

            to_id_str = validate_meshtastic_id(
                data.get("to_id", "!FFFFFFFF"), "to_id"
            )
            to_id = int(to_id_str[1:], 16)
            if to_id != 0xFFFFFFFF:
                raise HomeAssistantError(
                    "Direct messages are not supported on Meshtastic 2.8; "
                    "use the broadcast ID !FFFFFFFF"
                )

            send_coordinator = _select_send_coordinator(call)
            if not send_coordinator.send_encryption_key:
                raise HomeAssistantError(
                    "No channel key is configured for the virtual sender"
                )

            if "channel" in data:
                _LOGGER.debug("Ignoring deprecated channel field on send_packet")
            legacy_from = data.get("from_id")
            if (
                legacy_from is not None
                and str(legacy_from).strip().lower()
                != send_coordinator.virtual_node_id.lower()
            ):
                _LOGGER.debug(
                    "Ignoring deprecated from_id %s; using configured virtual sender %s",
                    legacy_from,
                    send_coordinator.virtual_node_id,
                )

            from_id = int(send_coordinator.virtual_node_id[1:], 16)
            try:
                payload = build_channel_message_envelope(
                    text=text,
                    from_id=from_id,
                    to_id=to_id,
                    channel_name=send_coordinator.send_channel_name,
                    key_b64=send_coordinator.send_encryption_key,
                    use_aead=send_coordinator.send_use_aead,
                )
            except ValueError as exc:
                raise HomeAssistantError(f"Failed to generate payload: {exc}") from exc

            mqtt_topic = (
                f"{send_coordinator.base_topic}/2/e/"
                f"{send_coordinator.send_channel_name}/{send_coordinator.virtual_node_id}"
            )
            _LOGGER.debug(
                "Publishing Meshtastic channel message from %s on %s (channel=%s, aead=%s)",
                send_coordinator.virtual_node_id,
                mqtt_topic,
                send_coordinator.send_channel_name,
                send_coordinator.send_use_aead,
            )
            await mqtt.async_publish(
                hass, mqtt_topic, payload, qos=0, retain=False, encoding=None
            )
            _LOGGER.debug(
                "Meshtastic message '%s' published to %s (%d bytes)",
                text,
                mqtt_topic,
                len(payload),
            )

        hass.services.async_register(DOMAIN, "send_packet", handle_send_packet)
        _LOGGER.debug("Service meshtastic_tracker.send_packet registered globally")

    entry.async_on_unload(entry.add_update_listener(reload_entry))
    async_sync_node_entities(hass, entry, tracked_nodes)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_sync_tracker_sensor_ids(hass, entry, tracked_nodes)
    entry.async_on_unload(
        async_register_tracker_sensor_id_sync(hass, entry)
    )
    _LOGGER.debug(
        "Meshtastic Tracker setup complete — topic=%s, nodes=%s, name=%s",
        base_topic,
        tracked_nodes,
        friendly_name,
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry and its platforms."""
    _LOGGER.debug("Unloading Meshtastic Tracker integration for %s", entry.entry_id)
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    coordinator: MeshtasticTrackerCoordinator | None = hass.data[DOMAIN].pop(
        entry.entry_id, None
    )
    if coordinator:
        await coordinator.async_stop()

    _LOGGER.info("Meshtastic Tracker unloaded (ok=%s)", unload_ok)
    return unload_ok


async def reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Handle config options or friendly name updates."""
    from .const import (
        CONF_CHANNEL_NAME,
        CONF_TRACKED_NODES,
        CONF_ENCRYPTION_KEY,
        CONF_FRIENDLY_NAME,
        CONF_VIRTUAL_NODE_ID,
        CONF_USE_AEAD,
    )

    coordinator: MeshtasticTrackerCoordinator | None = hass.data[DOMAIN].get(
        entry.entry_id
    )

    if coordinator is None:
        _LOGGER.debug("Coordinator not found — performing full reload")
        await hass.config_entries.async_reload(entry.entry_id)
        return

    # ✅ Prefer entry.title (UI rename) over options
    new_name = entry.title or entry.options.get(CONF_FRIENDLY_NAME)
    new_topic = entry.options.get(CONF_BASE_TOPIC, coordinator.base_topic)
    new_channel = entry.options.get(CONF_CHANNEL_NAME, coordinator.channel_name)
    new_nodes = entry.options.get(CONF_TRACKED_NODES, coordinator.tracked_nodes)
    new_key = entry.options.get(CONF_ENCRYPTION_KEY, coordinator.encryption_key)
    new_send_channel = entry.options.get(
        CONF_SEND_CHANNEL_NAME, coordinator.send_channel_name
    )
    new_send_key = entry.options.get(
        CONF_SEND_ENCRYPTION_KEY, coordinator.send_encryption_key
    )
    new_send_use_aead = bool(
        entry.options.get(CONF_SEND_USE_AEAD, coordinator.send_use_aead)
    )
    new_virtual_id = str(
        entry.options.get(CONF_VIRTUAL_NODE_ID, coordinator.virtual_node_id)
    ).lower()
    new_use_aead = bool(
        entry.options.get(CONF_USE_AEAD, coordinator.use_aead)
    )
    new_debounce = entry.options.get(
        CONF_DEBOUNCE_MS, coordinator._debounce_delay * 1000
    )

    if new_name != coordinator.friendly_name:
        _LOGGER.debug(
            "Detected rename: '%s' → '%s' — updating coordinator name dynamically",
            coordinator.friendly_name,
            new_name,
        )
        await coordinator.async_update_friendly_name(new_name)
        return

    if (
        new_topic != coordinator.mqtt_topic
        or new_channel != coordinator.channel_name
        or new_nodes != coordinator.tracked_nodes
        or new_key != coordinator.encryption_key
        or new_send_channel != coordinator.send_channel_name
        or new_send_key != coordinator.send_encryption_key
        or new_send_use_aead != coordinator.send_use_aead
        or new_virtual_id != coordinator.virtual_node_id
        or new_use_aead != coordinator.use_aead
        or abs(new_debounce - coordinator._debounce_delay * 1000) > 1
    ):
        _LOGGER.debug("Detected config change beyond name — reloading integration")
        await hass.config_entries.async_reload(entry.entry_id)
    else:
        _LOGGER.debug("No meaningful config changes detected — skipping reload")
