# 🛰️ Meshtastic Tracker for Home Assistant

## Overview

This custom [Home Assistant](https://www.home-assistant.io/) integration adds **native Meshtastic network support** — letting you track, monitor, and communicate with your Meshtastic nodes directly through Home Assistant.

The integration automatically creates **device trackers**, **telemetry sensors**, and **environmental data sensors** for all nodes visible within a given MQTT Meshtastic channel. It merges data across all gateways participating in that channel to maintain consistent node state visibility.

Additionally, the addon provides the ability to **send encrypted channel broadcasts** via MQTT using the Meshtastic 2.8 protobuf format.

> 🧩 Some parts of this integration are adapted from [kvj/hass_Mtastic_MQTT](https://github.com/kvj/hass_Mtastic_MQTT).  
> Updated, refactored, and expanded for modern Home Assistant and the latest Meshtastic protocol.

---

## ✨ Features

- 🗺️ **Device Tracker** — Tracks nodes across multiple gateways in the same MQTT channel  
- 🌡️ **Telemetry & Environment Sensors** — Battery, voltage, RSSI, SNR, hops, temperature, humidity, and more  
- 💬 **Send Messages** — Encrypted channel broadcasts over Meshtastic 2.8 MQTT protobufs using a configured virtual sender ID
- 🔧 **Meshtastic Protobufs** — Uses the Meshtastic Python protobuf definitions for packet decoding and encoding
- 🧩 **HACS Compatible** — Fully supported by the [Home Assistant Community Store](https://hacs.xyz/)

---

## ⚙️ Installation (Manual)

1. Copy this repository into your Home Assistant `custom_components` directory:  
   ```
   <config>/custom_components/meshtastic_tracker
   ```
2. Restart Home Assistant.  
3. Add the integration via:  
   **Settings → Devices & Services → Add Integration → Meshtastic Tracker**.  

---

## 🧩 Installing via HACS

You can install this integration directly through HACS.

### 🪄 Step 1 — Add the Repository to HACS

1. In Home Assistant, go to **HACS → Integrations**.  
2. Click the **⋮ menu** in the top-right → **Custom repositories**.  
3. Paste the repository URL:
   ```
   https://github.com/kodi1/meshtastic_tracker
   ```
4. Select **Integration** as the category.  
5. Click **Add**, then close the dialog.

### 🧰 Step 2 — Install the Integration

1. Go back to **HACS → Integrations**.  
2. Search for **Meshtastic Tracker**.  
3. Click **Download / Install**.  
4. Restart Home Assistant once complete.

### ⚙️ Step 3 — Configure in Home Assistant

1. Go to **Settings → Devices & Services → Add Integration**.  
2. Search for **Meshtastic Tracker**.  
3. Enter the base topic (e.g. `msh/EU_868`), the tracked-nodes channel name and PSK, and the virtual sender node ID (default `!deadfeef`).
4. Configure the **virtual sender channel name and PSK** separately. This is the channel/key used when Home Assistant publishes messages as the virtual sender; it can be the same as or different from the tracked-nodes channel.
5. Enable **uses AEAD** separately for the tracked-nodes channel and the virtual sender channel if that channel uses AES-CCM on Meshtastic 2.8.1 or later.
6. Save — entities will appear automatically.

---

## 💬 Message Sending

Meshtastic 2.8 removed MQTT JSON support, so sending uses encrypted protobuf `ServiceEnvelope` packets on the `/2/e/` topic family.

- Only **channel broadcasts** are supported (`to_id: "!FFFFFFFF"`). Direct messages are rejected because 2.8 requires PKI encryption for them.
- The **virtual sender channel name and PSK** configured during setup are used for packet construction. Configure the PSK explicitly—use `AQ==` for the public default channel. The tracked-nodes channel/key is used for receiving.
- Messages are sent as a configurable **virtual node ID**, default `!deadbeef`. This ID must differ from the real MQTT gateway's node ID so the gateway accepts the downlink. It should not collide with a real node on the mesh.
- Outgoing packets are signed only by channel encryption. Recipients using the default `Compatible` packet-signature policy accept them; `Strict` mode may reject them.

The service publishes to:
```text
<base_topic>/2/e/<channel_name>/!<virtual_node_id>
```

For full details on the protocol, see the official documentation:
👉 [Meshtastic MQTT Integration Guide](https://meshtastic.org/docs/software/integrations/mqtt/)

---

## 🌉 MQTT Bridge Configuration

To connect your Home Assistant MQTT server to the Meshtastic MQTT broker, a **Mosquitto bridge** is required.

Example `mosquitto.conf` section:

```ini
# Meshtastic MQTT Bridge
connection meshtastic-bridge
address mqtt.meshtastic.org:1883
username meshdev
password large4cats

start_type automatic
cleansession true
try_private false
notifications false
bridge_attempt_unsubscribe true
remote_clientid <your_random_id>

# Bridge only the required topics
topic msh/EU_868/2/e/LongFast/# both 0 lora/ ""
```

### Notes:
- Replace `<your_random_id>` with a **unique random string**, e.g. `ha_bridge_01`.  
- The topic `msh/EU_868/2/e/LongFast` should match your configured Meshtastic channel.  
- The `/2/e/` protobuf topic family is used by this integration for both receiving and sending.

---

## 🧠 How It Works

1. Subscribes to the configured Meshtastic MQTT protobuf topic.
2. Parses protobuf packets locally using the Meshtastic Python protobuf definitions.
3. Creates `device_tracker` and `sensor` entities in Home Assistant.  
4. Provides the `send_packet` service for encrypted channel broadcasts.

---

## 🧾 Example Entities

| Type | Entity ID | Description |
|------|------------|-------------|
| Device Tracker | `device_tracker.node_1234` | Node location |
| Sensor | `sensor.node_1234_battery` | Battery level |
| Sensor | `sensor.node_1234_rssi` | Signal strength |
| Sensor | `sensor.node_1234_snr` | Signal-to-noise ratio |
| Sensor | `sensor.node_1234_message` | Last received message |

---

## 🧰 Debugging

Enable debug logs in your Home Assistant `configuration.yaml`:

```yaml
logger:
  default: warning
  logs:
    custom_components.meshtastic_tracker: debug
```

---

## 🧪 Tests

Unit tests do not require external services:

```bash
python -m unittest discover -s tests
```

The MQTT integration test publishes a real encrypted channel message to the
broker configured in `tests/mqtt_test_config.json`. Copy the example config
and adjust it for your broker before running the test:

```bash
cp tests/mqtt_test_config.example.json tests/mqtt_test_config.json
python -m unittest tests.test_mqtt_publish
```

Set `username`/`password` to `null` for an anonymous broker. The test is
skipped automatically when `tests/mqtt_test_config.json` is not present.

---

## 🖼️ Screenshots

| Map | Telemetry | Environment |
|-----|------------|-------------|
| ![Map](images/Screenshot_20251007_203945.png) | ![Telemetry](images/Screenshot_20251007_201106.png) | ![Environment](images/Screenshot_20251007_201127.png) |

---

## 🏷️ GitHub Topics

`home-assistant` • `homeassistant-custom-component` • `meshtastic` • `mqtt` • `iot` • `lora` • `lora-mesh` • `device-tracker` • `sensor` • `protobuf` • `mesh-network` • `hacs` • `hacs-integration` • `telemetry` • `environmental-sensors`

---

## 🛠️ Credits

- Based on [kvj/hass_Mtastic_MQTT](https://github.com/kvj/hass_Mtastic_MQTT)  
- Maintained and expanded for modern Home Assistant environments

---
