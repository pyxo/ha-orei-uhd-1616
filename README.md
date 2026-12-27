# OREI UHD-1616 for Home Assistant

Control an [OREI UHD-1616](https://support.orei.com/hc/en-us/articles/41705342331671) 16x16 HDMI matrix from Home Assistant, over your network or a serial cable. Everything runs locally.

> **Status:** in use on a real UHD-1616. Not every command has been tried on hardware, so please [report](https://github.com/pyxo/ha-orei-uhd-1616/issues) anything that does not work.

## Install

Requires Home Assistant 2026.11 or newer.

1. Go to **Settings > Marketplace** and select **Add from link**. This needs a connected GitHub account.
2. Enter `https://github.com/pyxo/ha-orei-uhd-1616` and select **Add**, then install it.
3. Follow the setup wizard. If it does not open by itself, go to **Settings > Devices & services > Add integration** and pick **OREI UHD-1616 HDMI Matrix**.

## Setup

1. Choose how the matrix is connected:
   - **Network:** the IP address or hostname, and the TCP port (8000 by default).
   - **Serial port:** the port or USB adapter, and the baud rate (115200 by default).
2. Home Assistant sends `r type!` and continues only if the matrix answers `UHD-1616`.
3. Name the 16 inputs and the 16 outputs.

For a USB serial adapter, Home Assistant saves a path that does not change after a restart. An adapter with its own serial number is followed to any USB socket. One without must stay in the same socket.

To change things later, open the integration under **Settings > Devices & services**:

- **Configure** renames inputs and outputs. Entity IDs stay the same. Automations that pick a source by its old name need the new name.
- **Reconfigure** changes the address, or switches between network and serial.

## Devices and entities

| Device | Entities |
| --- | --- |
| **Matrix** | Power, beep, front panel lock, front display time, preset buttons, restart, restart network, factory reset, network details |
| **Each input** | EDID mode, connection status, CEC remote |
| **Each output** | Media player, scaler mode, ARC, video output on/off, connection status, CEC remote |

The buttons for factory reset and for saving and clearing presets are disabled until you enable them on the entity's page.

### Switch sources

Each output is a media player, and your input names are its sources:

```yaml
action: media_player.select_source
target:
  entity_id: media_player.living_room
data:
  source: Apple TV
```

A media player's volume buttons control the display over CEC.

### Send CEC commands

```yaml
action: remote.send_command
target:
  entity_id: remote.apple_tv_cec
data:
  command: [menu, down, enter]
```

- **Inputs:** `on`, `off`, `menu`, `back`, `up`, `down`, `left`, `right`, `enter`, `play`, `pause`, `stop`, `rew`, `ff`, `previous`, `next`, `mute`, `vol-`, `vol+`
- **Outputs:** `on`, `off`, `mute`, `vol-`, `vol+`, `active`

### Other actions

| Action | What it does |
| --- | --- |
| `orei_uhd_1616.route_all` | Shows one input on every output |
| `orei_uhd_1616.get_preset` | Returns the routes stored in a preset |
| `orei_uhd_1616.get_edid_data` | Returns the raw EDID of a display |
| `orei_uhd_1616.set_network` | Changes the network settings. Press **Restart network** to apply them |
| `orei_uhd_1616.send_command` | Sends any command from the manual, such as `r status!`, and returns the reply |

## Good to know

- Routes and connections are read every 15 seconds, so front panel changes show up within that time. Other settings are read about every 5 minutes.
- While the matrix is in standby, its settings are unavailable and the media players are off.
- If something does not work, open the integration's menu and select **Download diagnostics**. The file holds the matrix's reply to each read command.

## Development

```
pip install -r requirements_test.txt
pytest
```

This project is not affiliated with OREI.
