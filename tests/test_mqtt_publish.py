"""Integration test: publish a Meshtastic channel message to a real MQTT broker.

Copy ``mqtt_test_config.example.json`` to ``mqtt_test_config.json``, adjust the
broker and Meshtastic settings, and run::

    python -m unittest tests.test_mqtt_publish

Every value used by the test is loaded from the JSON config file. The test is
skipped when ``mqtt_test_config.json`` is absent.
"""

import json
import sys
import threading
import types
import unittest
import uuid
from pathlib import Path

from meshtastic.protobuf import mqtt_pb2, portnums_pb2

try:
    import paho.mqtt.client as paho
except ImportError:  # pragma: no cover - handled by test skip
    paho = None

# Load the integration submodules without importing Home Assistant.
_COMPONENT_DIR = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "meshtastic_tracker"
)
_PACKAGE = types.ModuleType("meshtastic_tracker_test")
_PACKAGE.__path__ = [str(_COMPONENT_DIR)]
sys.modules[_PACKAGE.__name__] = _PACKAGE

from meshtastic_tracker_test.channel_crypto import (  # noqa: E402
    channel_hash,
    decode_channel_key,
)
from meshtastic_tracker_test.proto import (  # noqa: E402
    build_channel_message_envelope,
    try_encrypt_envelope,
)

CONFIG_PATH = Path(__file__).with_name("mqtt_test_config.json")
REQUIRED_CONFIG_KEYS = (
    "host",
    "port",
    "username",
    "password",
    "tls",
    "timeout",
    "base_topic",
    "channel_name",
    "encryption_key",
    "virtual_node_id",
    "use_aead",
    "to_id",
    "qos",
)


@unittest.skipUnless(CONFIG_PATH.exists(), f"Missing MQTT test config: {CONFIG_PATH}")
class MqttPublishIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if paho is None:
            raise unittest.SkipTest("paho-mqtt is not installed")

        with CONFIG_PATH.open(encoding="utf-8") as config_file:
            cls.config = json.load(config_file)

        missing = [key for key in REQUIRED_CONFIG_KEYS if key not in cls.config]
        if missing:
            raise AssertionError(
                f"Missing keys in {CONFIG_PATH}: {', '.join(missing)}"
            )

    def test_publish_channel_message_to_real_broker(self):
        config = self.config
        host = str(config["host"])
        port = int(config["port"])
        timeout = float(config["timeout"])
        qos = int(config["qos"])
        base_topic = str(config["base_topic"]).rstrip("/")
        channel_name = str(config["channel_name"])
        encryption_key = str(config["encryption_key"])
        virtual_node_id = str(config["virtual_node_id"])
        use_aead = bool(config["use_aead"])

        from_id = int(virtual_node_id[1:], 16)
        to_id = int(str(config["to_id"])[1:], 16)
        topic = f"{base_topic}/2/e/{channel_name}/{virtual_node_id}"
        text = f"Home Assistant MQTT integration test {uuid.uuid4().hex}"

        connected = threading.Event()
        subscribed = threading.Event()
        received = threading.Event()
        state = {"granted": [], "message": None}

        def on_connect(client, userdata, flags, reason_code, properties):
            state["reason_code"] = reason_code
            connected.set()

        def on_subscribe(client, userdata, mid, reason_code_list, properties):
            state["granted"] = list(reason_code_list)
            subscribed.set()

        def on_message(client, userdata, message):
            if message.topic == topic:
                state["message"] = message
                received.set()

        client = paho.Client(
            callback_api_version=paho.CallbackAPIVersion.VERSION2,
            client_id=f"meshtastic-tracker-test-{uuid.uuid4().hex[:8]}",
        )
        client.on_connect = on_connect
        client.on_subscribe = on_subscribe
        client.on_message = on_message

        if config["username"] is not None:
            client.username_pw_set(config["username"], config["password"])
        if config["tls"]:
            client.tls_set()

        try:
            client.connect(host, port, keepalive=60)
            client.loop_start()

            self.assertTrue(
                connected.wait(timeout),
                f"Timed out connecting to MQTT broker {host}:{port}",
            )
            self.assertFalse(
                getattr(state["reason_code"], "is_failure", False),
                f"MQTT broker rejected connection: {state['reason_code']}",
            )

            result, _mid = client.subscribe(topic, qos=qos)
            self.assertEqual(result, paho.MQTT_ERR_SUCCESS)
            self.assertTrue(
                subscribed.wait(timeout),
                f"Timed out subscribing to {topic}",
            )
            self.assertFalse(
                any(getattr(code, "is_failure", False) for code in state["granted"]),
                f"MQTT broker rejected subscription to {topic}: {state['granted']}",
            )

            payload = build_channel_message_envelope(
                text=text,
                from_id=from_id,
                to_id=to_id,
                channel_name=channel_name,
                key_b64=encryption_key,
                use_aead=use_aead,
            )

            info = client.publish(topic, payload=payload, qos=qos, retain=False)
            info.wait_for_publish(timeout=timeout)
            self.assertEqual(info.rc, paho.MQTT_ERR_SUCCESS)
            self.assertTrue(
                info.is_published(),
                f"Timed out publishing message to {topic}",
            )

            self.assertTrue(
                received.wait(timeout),
                f"Did not receive published message on {topic}",
            )

            message = state["message"]
            self.assertEqual(message.topic, topic)
            self.assertEqual(message.payload, payload)

            envelope = mqtt_pb2.ServiceEnvelope()
            envelope.ParseFromString(message.payload)
            self.assertEqual(envelope.channel_id, channel_name)
            self.assertEqual(envelope.gateway_id, virtual_node_id)
            self.assertEqual(getattr(envelope.packet, "from"), from_id)
            self.assertEqual(envelope.packet.to, to_id)
            self.assertEqual(
                envelope.packet.channel,
                channel_hash(
                    channel_name,
                    decode_channel_key(encryption_key),
                    use_aead=use_aead,
                ),
            )
            self.assertTrue(envelope.packet.HasField("encrypted"))

            try_encrypt_envelope(envelope, encryption_key, use_aead=use_aead)
            self.assertEqual(
                envelope.packet.decoded.portnum,
                portnums_pb2.PortNum.TEXT_MESSAGE_APP,
            )
            self.assertEqual(
                envelope.packet.decoded.payload.decode("utf-8"),
                text,
            )
        finally:
            client.disconnect()
            client.loop_stop()


if __name__ == "__main__":
    unittest.main()
