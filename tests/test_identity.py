"""Tests for shared Meshtastic node entity identity helpers."""

import sys
import types
import unittest
from pathlib import Path

_COMPONENT_DIR = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "meshtastic_tracker"
)
if "meshtastic_tracker_test" not in sys.modules:
    _PACKAGE = types.ModuleType("meshtastic_tracker_test")
    _PACKAGE.__path__ = [str(_COMPONENT_DIR)]
    sys.modules[_PACKAGE.__name__] = _PACKAGE

from meshtastic_tracker_test.identity import (  # noqa: E402
    migrate_legacy_sensor_unique_id,
    node_device_identifier,
    node_unique_id,
    parse_node_id_from_unique_id,
    sensor_suffix_from_unique_id,
)

ENTRY_ID = "851a7220"
NODE_ID = "!deadbeef"


class IdentityTests(unittest.TestCase):
    def test_device_identifier(self):
        self.assertEqual(
            node_device_identifier(NODE_ID),
            ("meshtastic_tracker", NODE_ID),
        )

    def test_tracker_and_sensor_unique_ids_share_base(self):
        tracker_id = node_unique_id(ENTRY_ID, NODE_ID)
        sensor_id = node_unique_id(ENTRY_ID, NODE_ID, "snr")
        self.assertEqual(
            tracker_id,
            f"meshtastic_tracker_{ENTRY_ID}_{NODE_ID}",
        )
        self.assertEqual(sensor_id, f"{tracker_id}_snr")
        self.assertEqual(
            parse_node_id_from_unique_id(ENTRY_ID, sensor_id),
            NODE_ID,
        )
        self.assertEqual(
            sensor_suffix_from_unique_id(ENTRY_ID, NODE_ID, sensor_id),
            "snr",
        )

    def test_legacy_sensor_unique_id_migration(self):
        legacy = f"meshtastic_{ENTRY_ID}_{NODE_ID}_rx_snr"
        self.assertEqual(
            migrate_legacy_sensor_unique_id(ENTRY_ID, legacy),
            f"meshtastic_tracker_{ENTRY_ID}_{NODE_ID}_snr",
        )
        legacy_humidity = f"meshtastic_{ENTRY_ID}_{NODE_ID}_relative_humidity"
        self.assertEqual(
            migrate_legacy_sensor_unique_id(ENTRY_ID, legacy_humidity),
            f"meshtastic_tracker_{ENTRY_ID}_{NODE_ID}_humidity",
        )


if __name__ == "__main__":
    unittest.main()
