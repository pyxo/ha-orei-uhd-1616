"""Tests of the setup wizard and the forms that change it later."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from custom_components.orei_uhd_1616 import config_flow
from custom_components.orei_uhd_1616.const import DOMAIN


async def _start(hass, connection):
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": "user"})
    assert result["menu_options"] == ["network", "serial"]
    return await flow.async_configure(result["flow_id"], {"next_step_id": connection})


async def test_network_setup(hass, matrix):
    flow = hass.config_entries.flow
    result = await _start(hass, "network")
    defaults = {str(key): key.default for key in result["data_schema"].schema}
    assert defaults["port"]() == 8000

    # A hostname works as well as an IP address
    result = await flow.async_configure(
        result["flow_id"], {"host": "localhost", "port": matrix.port}
    )
    assert result["step_id"] == "inputs"
    assert matrix.log[0] == "r type"
    assert len(result["data_schema"].schema) == 16

    result = await flow.async_configure(
        result["flow_id"], {"input_1": "Apple TV", "input_2": "Apple TV"}
    )
    assert result["errors"] == {"input_2": "duplicate_name"}
    result = await flow.async_configure(result["flow_id"], {"input_1": "Apple TV"})
    result = await flow.async_configure(result["flow_id"], {"output_16": "Patio"})
    assert result["type"] == "create_entry"
    assert result["data"] == {"host": "localhost", "port": matrix.port}
    assert result["options"]["inputs"]["1"] == "Apple TV"
    assert result["options"]["inputs"]["2"] == "Input 2"
    assert result["result"].unique_id == "00:1c:91:03:80:01"
    await hass.async_block_till_done()
    assert hass.states.get("media_player.patio").attributes["source"] == "Input 16"


async def test_wrong_model_and_no_answer(hass, matrix):
    flow = hass.config_entries.flow
    address = {"host": "127.0.0.1", "port": matrix.port}
    result = await _start(hass, "network")

    matrix.model = "UHD-808"
    result = await flow.async_configure(result["flow_id"], address)
    assert result["errors"] == {"base": "wrong_model"}
    assert result["description_placeholders"]["reply"] == "UHD-808"

    await matrix.stop()
    result = await flow.async_configure(result["flow_id"], address)
    assert result["errors"] == {"base": "cannot_connect"}
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_serial_setup(hass, matrix):
    port = matrix.open_pty()
    flow = hass.config_entries.flow
    result = await _start(hass, "serial")
    with patch.object(config_flow, "_stable_path", return_value=port) as stable:
        result = await flow.async_configure(
            result["flow_id"], {"device": "/dev/ttyUSB0", "baudrate": 115200}
        )
    stable.assert_called_once_with("/dev/ttyUSB0")
    assert result["step_id"] == "inputs"
    result = await flow.async_configure(result["flow_id"], {})
    result = await flow.async_configure(result["flow_id"], {})
    assert result["data"] == {"device": port, "baudrate": 115200}
    await hass.async_block_till_done()

    await hass.services.async_call(
        "media_player",
        "select_source",
        {"entity_id": "media_player.output_1", "source": "Input 12"},
        blocking=True,
    )
    assert matrix.routes[1] == 12
    assert await hass.config_entries.async_unload(result["result"].entry_id)


BY_ID = "/dev/serial/by-id/usb-Adapter"


@pytest.mark.parametrize("picked", ["resolved", BY_ID])
@pytest.mark.parametrize(
    ("vid", "serial_number", "expected"),
    [(0x0403, "A1B2", BY_ID), (0x1A86, None, "by-path"), (None, None, "picked")],
)
def test_stable_path(tmp_path, picked, vid, serial_number, expected):
    (tmp_path / "ttyUSB0").touch()
    link = tmp_path / "pci-0-usb-1"
    link.symlink_to(tmp_path / "ttyUSB0")
    resolved = str(tmp_path / "ttyUSB0")
    port = SimpleNamespace(
        device=BY_ID, resolved_device=resolved, vid=vid, serial_number=serial_number
    )
    device = resolved if picked == "resolved" else picked
    with (
        patch.object(config_flow, "list_serial_ports", return_value=[port]),
        patch.object(config_flow, "BY_PATH", tmp_path),
    ):
        result = config_flow._stable_path(device)
    assert result == {"by-path": str(link), "picked": device}.get(expected, expected)


async def test_rename_later(hass, matrix, entry):
    options = hass.config_entries.options
    result = await options.async_init(entry.entry_id)
    suggested = {
        str(key): key.description["suggested_value"]
        for key in result["data_schema"].schema
    }
    assert suggested["input_1"] == "Apple TV" and suggested["input_3"] == "Input 3"

    result = await options.async_configure(
        result["flow_id"], suggested | {"input_1": "Roku"}
    )
    result = await options.async_configure(result["flow_id"], {"output_1": "Den"})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()

    # The entity ID stays, so automations keep working
    state = hass.states.get("media_player.living_room")
    assert state.name == "Den"
    assert state.attributes["source"] == "Roku"
    assert "Apple TV" not in state.attributes["source_list"]


async def test_switch_from_network_to_serial(hass, matrix, entry):
    port = matrix.open_pty()
    result = await entry.start_reconfigure_flow(hass)
    flow = hass.config_entries.flow
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "serial"})
    result = await flow.async_configure(
        result["flow_id"], {"device": port, "baudrate": 115200}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert dict(entry.data) == {"device": port, "baudrate": 115200}
    assert hass.states.get("media_player.living_room").state == "on"
    assert await hass.config_entries.async_unload(entry.entry_id)
