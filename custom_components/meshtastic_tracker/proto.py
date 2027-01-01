"""
proto.py — Meshtastic protobuf and encryption helpers
Builds and parses ServiceEnvelope messages for MQTT communication.
https://github.com/kvj/hass_Mtastic_MQTT/blob/main/custom_components/mtastic_mqtt/proto.py
"""

import logging
import secrets
import struct
import time
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESCCM
from meshtastic.protobuf import mesh_pb2, mqtt_pb2, portnums_pb2, telemetry_pb2

from .channel_crypto import channel_hash, decode_channel_key

_LOGGER = logging.getLogger(__name__)

# ----------------------------------------------------------------------------
# Internal conversion helpers (used for decoding incoming envelopes)
# ----------------------------------------------------------------------------


def _as_position(obj, envelope):
    """Convert Position protobuf message into simplified dict."""
    return (
        "position",
        {
            "latitude_i": getattr(obj, "latitude_i", None),
            "longitude_i": getattr(obj, "longitude_i", None),
            "altitude": getattr(obj, "altitude", None),
            "ground_speed": getattr(obj, "ground_speed", None),
            "sats_in_view": getattr(obj, "sats_in_view", None),
            "precision_bits": getattr(obj, "precision_bits", None),
            "ground_track": getattr(obj, "ground_track", None),
            "PDOP": getattr(obj, "PDOP", None),
        },
    )


def _as_telemetry(obj, envelope):
    """Convert Telemetry messages into structured JSON."""
    type_ = obj.WhichOneof("variant")
    _LOGGER.debug(f"_as_telemetry: {type_}")

    if type_ == "device_metrics":
        return (
            "device_metrics",
            {
                "battery_level": obj.device_metrics.battery_level,
                "voltage": obj.device_metrics.voltage,
                "channel_utilization": obj.device_metrics.channel_utilization,
                "air_util_tx": obj.device_metrics.air_util_tx,
            },
        )

    elif type_ == "environment_metrics":
        return (
            "environment_metrics",
            {
                "temperature": obj.environment_metrics.temperature,
                "relative_humidity": obj.environment_metrics.relative_humidity,
                "barometric_pressure": obj.environment_metrics.barometric_pressure,
                "gas_resistance": obj.environment_metrics.gas_resistance,
            },
        )

    return (None, {})


def _as_node_info(obj, envelope):
    """Convert NODEINFO_APP messages to JSON."""
    return (
        "nodeinfo",
        {
            "id": obj.id,
            "shortname": obj.short_name,
            "longname": obj.long_name,
        },
    )


def _as_neighbor_info(obj, envelope):
    """Convert neighbor info packets to JSON."""
    payload = {
        "neighbors": [{"node_id": n.node_id, "snr": n.snr} for n in obj.neighbors],
        "neighbors_count": len(obj.neighbors),
    }
    return ("neighborinfo", payload)


def _as_text_message(obj, envelope):
    """Convert raw text packets to JSON."""
    return (
        "text_message",
        {
            "text": obj,
            "rx_time": envelope.packet.rx_time,
        },
    )


def _build_nonce(packet_id: int, from_id: int) -> bytes:
    """Build the 16-byte CryptoEngine nonce: 64-bit packet ID + sender + 4 zero bytes."""
    return (
        struct.pack("<I", packet_id)
        + b"\x00" * 4
        + struct.pack("<I", from_id)
        + b"\x00" * 4
    )


_converters = {
    portnums_pb2.POSITION_APP: (mesh_pb2.Position, _as_position),
    portnums_pb2.TELEMETRY_APP: (telemetry_pb2.Telemetry, _as_telemetry),
    portnums_pb2.NODEINFO_APP: (mesh_pb2.User, _as_node_info),
    portnums_pb2.NEIGHBORINFO_APP: (mesh_pb2.NeighborInfo, _as_neighbor_info),
    portnums_pb2.TEXT_MESSAGE_APP: (None, _as_text_message),
}


def convert_envelope_to_json(envelope) -> dict:
    """Convert a protobuf ServiceEnvelope to a simplified dict for logging or display."""
    result = {
        "from": getattr(envelope.packet, "from"),
        "rx_snr": getattr(envelope.packet, "rx_snr"),
        "rx_rssi": getattr(envelope.packet, "rx_rssi"),
        "hops_taken": getattr(envelope.packet, "hop_start")
        - getattr(envelope.packet, "hop_limit"),
        "sender": envelope.gateway_id,
        "packet_id": getattr(envelope.packet, "id", "None"),
        "rx_time": getattr(envelope.packet, "rx_time", "None"),
    }

    if config := _converters.get(envelope.packet.decoded.portnum):
        # Decode payload
        if config[0]:
            obj = config[0]()
            obj.ParseFromString(envelope.packet.decoded.payload)
            _LOGGER.debug(f"convert_packet_to_json(): proto = {obj}")
        else:
            obj = envelope.packet.decoded.payload.decode("utf-8", errors="ignore")

        type_, payload = config[1](obj, envelope)
        if type_ and payload:
            result.update({"type": type_})
            result = {**result, **payload}
    else:
        _LOGGER.debug(
            f"convert_packet_to_json(): unsupported portnum = {envelope.packet.decoded.portnum}"
        )

    return result


# ----------------------------------------------------------------------------
# Message construction (encryption + envelope building)
# ----------------------------------------------------------------------------


def build_channel_message_envelope(
    text: str,
    from_id: int,
    to_id: int,
    channel_name: str,
    key_b64: str,
    use_aead: bool = False,
    hops: int = 3,
) -> bytes:
    """Build a serialized 2.8 ServiceEnvelope for a channel text message."""
    if not text:
        raise ValueError("Message text must not be empty")
    if not channel_name:
        raise ValueError("Channel name must not be empty")
    if from_id <= 0 or from_id >= 0xFFFFFFFF:
        raise ValueError("Sender ID must be a unicast node ID")
    if to_id <= 0 or to_id > 0xFFFFFFFF:
        raise ValueError("Destination ID is out of range")

    key_bytes = decode_channel_key(key_b64)

    data_msg = mesh_pb2.Data()
    data_msg.portnum = portnums_pb2.PortNum.TEXT_MESSAGE_APP
    data_msg.payload = text.encode("utf-8")
    plaintext = data_msg.SerializeToString()

    packet_id = secrets.randbits(32) or 1
    nonce = _build_nonce(packet_id, from_id)

    if use_aead:
        aad = struct.pack("<II", from_id, to_id)
        ciphertext = AESCCM(key_bytes, tag_length=12).encrypt(
            nonce[:13], plaintext, aad
        )
    else:
        cipher = Cipher(
            algorithms.AES(key_bytes), modes.CTR(nonce), backend=default_backend()
        )
        encryptor = cipher.encryptor()
        ciphertext = encryptor.update(plaintext) + encryptor.finalize()

    packet = mesh_pb2.MeshPacket()
    packet.id = packet_id
    setattr(packet, "from", from_id)  # Python reserved keyword workaround
    packet.to = to_id
    # On the wire, encrypted packets carry the channel hash, not the index.
    packet.channel = channel_hash(channel_name, key_bytes, use_aead)
    packet.hop_limit = hops
    packet.hop_start = hops
    packet.priority = mesh_pb2.MeshPacket.Priority.HIGH
    packet.rx_time = int(time.time())
    packet.encrypted = ciphertext

    node_id = f"!{from_id:08x}"
    envelope = mqtt_pb2.ServiceEnvelope()
    envelope.packet.CopyFrom(packet)
    envelope.channel_id = channel_name
    envelope.gateway_id = node_id

    return envelope.SerializeToString()


def try_encrypt_envelope(envelope, key_b64, use_aead: bool = False):
    """Decrypt a received envelope into ``packet.decoded``.

    Mirrors Meshtastic's CryptoEngine/AES-CTR nonce layout and supports
    AES-CCM channels when ``use_aead`` is enabled.
    """
    packet = envelope.packet
    if not packet.HasField("encrypted") or not packet.encrypted:
        raise ValueError("Packet has no encrypted payload")

    key_bytes = decode_channel_key(key_b64)
    from_id = getattr(packet, "from")
    nonce = _build_nonce(packet.id, from_id)

    if use_aead:
        aad = struct.pack("<II", from_id, packet.to)
        decrypted_bytes = AESCCM(key_bytes, tag_length=12).decrypt(
            nonce[:13], packet.encrypted, aad
        )
    else:
        cipher = Cipher(
            algorithms.AES(key_bytes), modes.CTR(nonce), backend=default_backend()
        )
        decryptor = cipher.decryptor()
        decrypted_bytes = (
            decryptor.update(packet.encrypted) + decryptor.finalize()
        )

    data = mesh_pb2.Data()
    data.ParseFromString(decrypted_bytes)
    packet.decoded.CopyFrom(data)
