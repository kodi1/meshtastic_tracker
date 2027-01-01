"""Shared identity helpers for Meshtastic node entities."""

from .const import DOMAIN

_LEGACY_KEY_TO_SUFFIX = {
    "rx_snr": "snr",
    "rx_rssi": "rssi",
    "relative_humidity": "humidity",
    "barometric_pressure": "pressure",
}


def node_device_identifier(node_id: str) -> tuple[str, str]:
    """Return the device registry identifier for a Meshtastic node."""
    return (DOMAIN, node_id)


def node_entity_id_base(entry_id: str, node_id: str) -> str:
    """Return the common unique-ID base for a tracked node."""
    return f"meshtastic_tracker_{entry_id}_{node_id}"


def node_unique_id(
    entry_id: str, node_id: str, suffix: str | None = None
) -> str:
    """Return the unique ID for a tracker or sensor entity of a node."""
    base = node_entity_id_base(entry_id, node_id)
    return f"{base}_{suffix}" if suffix else base


def parse_node_id_from_unique_id(entry_id: str, unique_id: str) -> str | None:
    """Extract the node ID from a meshtastic_tracker unique ID."""
    prefix = f"meshtastic_tracker_{entry_id}_"
    if not unique_id.startswith(prefix):
        return None
    rest = unique_id[len(prefix) :]
    node_id = rest.split("_", 1)[0]
    return node_id or None


def sensor_suffix_from_unique_id(
    entry_id: str, node_id: str, unique_id: str
) -> str | None:
    """Extract the sensor suffix from a tracker-based unique ID."""
    prefix = f"{node_unique_id(entry_id, node_id)}_"
    if not unique_id.startswith(prefix):
        return None
    return unique_id[len(prefix) :] or None


def migrate_legacy_sensor_unique_id(entry_id: str, unique_id: str) -> str | None:
    """Convert a legacy sensor unique ID to the tracker-based scheme."""
    prefix = f"meshtastic_{entry_id}_"
    if not unique_id.startswith(prefix):
        return None
    rest = unique_id[len(prefix) :]
    node_id, separator, key = rest.partition("_")
    if not node_id or not separator or not key:
        return None
    suffix = _LEGACY_KEY_TO_SUFFIX.get(key, key)
    return node_unique_id(entry_id, node_id, suffix)
