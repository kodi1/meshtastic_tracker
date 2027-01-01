"""Meshtastic channel key and channel-hash helpers."""

import base64
import binascii

from meshtastic.util import DEFAULT_KEY, generate_channel_hash

# Expanded public default channel key (Meshtastic PSK alias "AQ==").
DEFAULT_PSK = DEFAULT_KEY


def decode_channel_key(key_b64: str) -> bytes:
    """Decode and normalize a Meshtastic Base64 channel PSK.

    Meshtastic stores a 1-byte PSK alias, expands short keys, and pads
    intermediate lengths to 16 or 32 bytes. The returned key is always the
    AES key material used on the wire.
    """
    if not isinstance(key_b64, str) or not key_b64.strip():
        raise ValueError("Channel key must be a non-empty Base64 string")

    cleaned = key_b64.strip().replace("_", "/").replace("-", "+")
    cleaned += "=" * (-len(cleaned) % 4)

    try:
        key = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as err:
        raise ValueError("Channel key is not valid Base64") from err

    if not key:
        raise ValueError("Channel key is empty")

    if len(key) == 1:
        if key[0] == 0:
            raise ValueError("Unencrypted channels are not supported for sending")
        return DEFAULT_KEY[:-1] + key

    if len(key) < 16:
        return key.ljust(16, b"\x00")
    if len(key) in (16, 32):
        return key
    if len(key) < 32:
        return key.ljust(32, b"\x00")
    raise ValueError("Channel key must be 16 or 32 bytes (or a 1-byte PSK alias)")


def channel_hash(channel_name: str, key: bytes, use_aead: bool = False) -> int:
    """Return the Meshtastic channel hash used in encrypted MeshPackets."""
    if not channel_name:
        raise ValueError("Channel name must not be empty")

    value = generate_channel_hash(channel_name, key)
    if use_aead:
        value ^= 0xAE
    return value
