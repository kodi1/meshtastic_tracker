"""Tests for Meshtastic 2.8 channel-message construction."""

import struct
import sys
import types
import unittest
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESCCM
from meshtastic.protobuf import mesh_pb2, mqtt_pb2, portnums_pb2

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

CHANNEL_NAME = "LongFast"
CHANNEL_KEY = "AQ=="
VIRTUAL_ID = 0xDEADBEEF
BROADCAST_ID = 0xFFFFFFFF


class ChannelMessageEnvelopeTests(unittest.TestCase):
    def _parse(self, payload: bytes) -> mqtt_pb2.ServiceEnvelope:
        envelope = mqtt_pb2.ServiceEnvelope()
        envelope.ParseFromString(payload)
        return envelope

    def _nonce(self, envelope: mqtt_pb2.ServiceEnvelope) -> bytes:
        return (
            envelope.packet.id.to_bytes(8, "little")
            + getattr(envelope.packet, "from").to_bytes(4, "little")
            + b"\x00" * 4
        )

    def test_default_key_expansion(self):
        self.assertEqual(
            decode_channel_key("AQ==").hex(),
            "d4f1bb3a20290759f0bcffabcf4e6901",
        )
        self.assertEqual(
            decode_channel_key("Ag==").hex(),
            "d4f1bb3a20290759f0bcffabcf4e6902",
        )

    def test_short_and_long_key_normalization(self):
        self.assertEqual(decode_channel_key("AAECAwQFBgcICQoLDA0ODw=="), bytes(range(16)))
        self.assertEqual(decode_channel_key("AAECAw=="), bytes(range(4)) + b"\x00" * 12)
        self.assertEqual(
            decode_channel_key("AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="),
            bytes(range(32)),
        )

    def test_invalid_key_is_rejected(self):
        with self.assertRaises(ValueError):
            decode_channel_key("not base64!")
        with self.assertRaises(ValueError):
            decode_channel_key("AA==")
        with self.assertRaises(ValueError):
            decode_channel_key("AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8g")

    def test_ctr_envelope_round_trip(self):
        text = "Hello from Home Assistant 👋"
        payload = build_channel_message_envelope(
            text=text,
            from_id=VIRTUAL_ID,
            to_id=BROADCAST_ID,
            channel_name=CHANNEL_NAME,
            key_b64=CHANNEL_KEY,
        )
        envelope = self._parse(payload)
        key = decode_channel_key(CHANNEL_KEY)

        self.assertEqual(envelope.channel_id, CHANNEL_NAME)
        self.assertEqual(envelope.gateway_id, "!deadbeef")
        self.assertEqual(getattr(envelope.packet, "from"), VIRTUAL_ID)
        self.assertEqual(envelope.packet.to, BROADCAST_ID)
        self.assertEqual(
            envelope.packet.channel,
            channel_hash(CHANNEL_NAME, key),
        )
        self.assertEqual(
            f"msh/EU_868/2/e/{envelope.channel_id}/{envelope.gateway_id}",
            "msh/EU_868/2/e/LongFast/!deadbeef",
        )
        self.assertNotEqual(envelope.packet.id, 0)

        decryptor = Cipher(
            algorithms.AES(key), modes.CTR(self._nonce(envelope))
        ).decryptor()
        plaintext = decryptor.update(envelope.packet.encrypted) + decryptor.finalize()
        data = mesh_pb2.Data()
        data.ParseFromString(plaintext)
        self.assertEqual(data.portnum, portnums_pb2.PortNum.TEXT_MESSAGE_APP)
        self.assertEqual(data.payload.decode("utf-8"), text)

        try_encrypt_envelope(envelope, CHANNEL_KEY)
        self.assertEqual(envelope.packet.decoded.payload.decode("utf-8"), text)

    def test_aead_envelope_round_trip(self):
        text = "AEAD broadcast"
        payload = build_channel_message_envelope(
            text=text,
            from_id=VIRTUAL_ID,
            to_id=BROADCAST_ID,
            channel_name=CHANNEL_NAME,
            key_b64=CHANNEL_KEY,
            use_aead=True,
        )
        envelope = self._parse(payload)
        key = decode_channel_key(CHANNEL_KEY)

        self.assertEqual(
            envelope.packet.channel,
            channel_hash(CHANNEL_NAME, key, use_aead=True),
        )
        aad = struct.pack("<II", VIRTUAL_ID, BROADCAST_ID)
        plaintext = AESCCM(key, tag_length=12).decrypt(
            self._nonce(envelope)[:13],
            envelope.packet.encrypted,
            aad,
        )
        data = mesh_pb2.Data()
        data.ParseFromString(plaintext)
        self.assertEqual(data.payload.decode("utf-8"), text)

        try_encrypt_envelope(envelope, CHANNEL_KEY, use_aead=True)
        self.assertEqual(envelope.packet.decoded.payload.decode("utf-8"), text)


if __name__ == "__main__":
    unittest.main()
