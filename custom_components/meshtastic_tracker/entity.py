"""Shared entity helpers for Meshtastic Tracker."""

import logging

from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import DeviceInfo

from .const import DOMAIN
from .identity import (
    migrate_legacy_sensor_unique_id,
    node_device_identifier,
    node_unique_id,
    parse_node_id_from_unique_id,
    sensor_suffix_from_unique_id,
)

_LOGGER = logging.getLogger(__name__)


def node_device_info(friendly_name: str, node_id: str) -> DeviceInfo:
    """Return the shared device info for a tracked Meshtastic node."""
    return DeviceInfo(
        identifiers={node_device_identifier(node_id)},
        name=f"{friendly_name} {node_id}",
        manufacturer="Meshtastic",
        model="Mesh Node",
    )


def async_sync_node_entities(hass, entry, tracked_nodes: list[str]) -> None:
    """Remove stale node entities and migrate legacy sensor unique IDs."""
    node_ids = {str(node).strip().lower() for node in tracked_nodes if node}
    registry = er.async_get(hass)

    for entity_entry in er.async_entries_for_config_entry(
        registry, entry.entry_id
    ):
        if entity_entry.platform != DOMAIN:
            continue

        unique_id = entity_entry.unique_id
        legacy_unique_id = migrate_legacy_sensor_unique_id(
            entry.entry_id, unique_id
        )
        if legacy_unique_id is not None:
            node_id = parse_node_id_from_unique_id(
                entry.entry_id, legacy_unique_id
            )
            if node_id and node_id.lower() in node_ids:
                try:
                    registry.async_update_entity(
                        entity_entry.entity_id, new_unique_id=legacy_unique_id
                    )
                except ValueError:
                    _LOGGER.debug(
                        "Sensor unique ID already migrated or duplicated: %s -> %s",
                        unique_id,
                        legacy_unique_id,
                    )
                    registry.async_remove(entity_entry.entity_id)
            else:
                registry.async_remove(entity_entry.entity_id)
            continue

        node_id = parse_node_id_from_unique_id(entry.entry_id, unique_id)
        if node_id is None:
            continue

        if node_id.lower() not in node_ids:
            _LOGGER.debug(
                "Removing stale entity %s for untracked node %s",
                entity_entry.entity_id,
                node_id,
            )
            registry.async_remove(entity_entry.entity_id)


def _async_rename_node_sensors(
    hass, entry, node_id: str, tracker_entity_id: str
) -> None:
    """Rename all sensor entity IDs of a node to match its tracker entity ID."""
    tracker_object_id = tracker_entity_id.split(".", 1)[1]
    registry = er.async_get(hass)

    for entity_entry in er.async_entries_for_config_entry(
        registry, entry.entry_id
    ):
        if (
            entity_entry.platform != DOMAIN
            or entity_entry.domain != "sensor"
        ):
            continue

        suffix = sensor_suffix_from_unique_id(
            entry.entry_id, node_id, entity_entry.unique_id
        )
        if suffix is None:
            continue

        target_entity_id = f"sensor.{tracker_object_id}_{suffix}"
        if entity_entry.entity_id == target_entity_id:
            continue

        existing = registry.async_get(target_entity_id)
        if existing is not None and existing.entity_id != entity_entry.entity_id:
            _LOGGER.warning(
                "Cannot rename sensor %s to %s: entity ID already exists",
                entity_entry.entity_id,
                target_entity_id,
            )
            continue

        try:
            registry.async_update_entity(
                entity_entry.entity_id, new_entity_id=target_entity_id
            )
        except ValueError:
            _LOGGER.warning(
                "Failed to rename sensor %s to %s",
                entity_entry.entity_id,
                target_entity_id,
                exc_info=True,
            )


def async_sync_tracker_sensor_ids(hass, entry, tracked_nodes: list[str]) -> None:
    """Ensure sensors match the current entity ID base of their device tracker."""
    registry = er.async_get(hass)
    for node_id in tracked_nodes:
        node_id = str(node_id).strip()
        if not node_id:
            continue
        tracker_entity_id = registry.async_get_entity_id(
            "device_tracker",
            DOMAIN,
            node_unique_id(entry.entry_id, node_id),
        )
        if tracker_entity_id is not None:
            _async_rename_node_sensors(hass, entry, node_id, tracker_entity_id)


@callback
def async_register_tracker_sensor_id_sync(hass, entry):
    """Rename sensor entities when their device tracker entity ID changes."""
    registry = er.async_get(hass)

    @callback
    def _handle_entity_registry_updated(event):
        data = event.data
        if data.get("action") != "update" or "old_entity_id" not in data:
            return

        new_entity_id = data.get("entity_id")
        if not isinstance(new_entity_id, str) or not new_entity_id.startswith(
            "device_tracker."
        ):
            return

        entity_entry = registry.async_get(new_entity_id)
        if (
            entity_entry is None
            or entity_entry.platform != DOMAIN
            or entity_entry.config_entry_id != entry.entry_id
        ):
            return

        node_id = parse_node_id_from_unique_id(
            entry.entry_id, entity_entry.unique_id
        )
        if (
            node_id is None
            or entity_entry.unique_id
            != node_unique_id(entry.entry_id, node_id)
        ):
            return

        _async_rename_node_sensors(hass, entry, node_id, new_entity_id)

    return hass.bus.async_listen(
        er.EVENT_ENTITY_REGISTRY_UPDATED,
        _handle_entity_registry_updated,
    )
