"""Tests of the entities and actions against the fake matrix."""

import re

import pytest

from custom_components.orei_uhd_1616 import protocol as p
from custom_components.orei_uhd_1616.const import DOMAIN
from custom_components.orei_uhd_1616.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er

PLAYER = "media_player.living_room"


async def call(hass, domain, service, entity_id=None, response=False, **data):
    target = {"entity_id": entity_id} if entity_id else {}
    return await hass.services.async_call(
        domain, service, target | data, blocking=True, return_response=response
    )


async def test_media_players(hass, matrix, entry):
    players = hass.states.async_entity_ids("media_player")
    assert len(players) == 16
    state = hass.states.get(PLAYER)
    assert state.state == "on"
    assert state.attributes["source"] == "Apple TV"
    assert state.attributes["source_list"][:3] == ["Apple TV", "Xbox", "Input 3"]
    assert len(state.attributes["source_list"]) == 16

    await call(hass, "media_player", "select_source", PLAYER, source="Input 16")
    assert matrix.routes[1] == 16
    assert hass.states.get(PLAYER).attributes["source"] == "Input 16"

    await call(hass, "media_player", "select_source", players, source="Xbox")
    assert set(matrix.routes.values()) == {2}

    with pytest.raises(ServiceValidationError, match="Unknown source"):
        await call(hass, "media_player", "select_source", PLAYER, source="Nope")

    await call(hass, "media_player", "volume_up", PLAYER)
    assert matrix.log[-1] == "s cec hdmi out 1 vol+"


async def test_refused_switch_is_an_error(hass, matrix, entry):
    matrix.refuse = "s in"
    with pytest.raises(HomeAssistantError, match="did not confirm"):
        await call(hass, "media_player", "select_source", PLAYER, source="Xbox")
    assert hass.states.get(PLAYER).attributes["source"] == "Apple TV"


async def test_front_panel_changes_and_outages(hass, matrix, entry):
    coordinator = entry.runtime_data
    matrix.routes[1] = 2
    await coordinator.async_refresh()
    assert hass.states.get(PLAYER).attributes["source"] == "Xbox"

    await matrix.stop()
    await coordinator.async_refresh()
    assert hass.states.get(PLAYER).state == "unavailable"
    await matrix.start()
    await coordinator.async_refresh()
    assert hass.states.get(PLAYER).state == "on"


async def test_power(hass, matrix, entry):
    power = "switch.orei_uhd_1616_power"
    await call(hass, "switch", "turn_off", power)
    assert matrix.power == 0
    assert hass.states.get(PLAYER).state == "off"
    assert hass.states.get("switch.living_room_arc").state == "unavailable"
    with pytest.raises(ServiceValidationError, match="standby"):
        await call(hass, "media_player", "select_source", PLAYER, source="Xbox")
    await call(hass, "switch", "turn_on", power)
    assert matrix.power == 1
    assert hass.states.get(PLAYER).state == "on"


async def test_settings(hass, matrix, entry):
    for entity, attribute in (
        ("switch.living_room_arc", "arc"),
        ("switch.living_room_video_output", "stream"),
    ):
        for service, value in (("turn_on", 1), ("turn_off", 0)):
            await call(hass, "switch", service, entity)
            assert getattr(matrix, attribute)[1] == value
            assert hass.states.get(entity).state == ("on" if value else "off")
    for entity, attribute in (
        ("switch.orei_uhd_1616_beep", "beep"),
        ("switch.orei_uhd_1616_front_panel_lock", "lock"),
    ):
        for service, value in (("turn_off", 0), ("turn_on", 1)):
            await call(hass, "switch", service, entity)
            assert getattr(matrix, attribute) == value

    for number, option in p.SCALER_MODES.items():
        entity = "select.living_room_scaler_mode"
        await call(hass, "select", "select_option", entity, option=option)
        assert matrix.scaler[1] == number
        assert hass.states.get(entity).state == option
    for number, option in p.LCD_MODES.items():
        entity = "select.orei_uhd_1616_front_display"
        await call(hass, "select", "select_option", entity, option=option)
        assert matrix.lcd == number
        assert hass.states.get(entity).state == option
    for number, option in p.EDID_MODES.items():
        entity = "select.apple_tv_edid"
        await call(hass, "select", "select_option", entity, option=option)
        assert matrix.edid[1] == number
        assert hass.states.get(entity).state == option

    # What was set is also what a full read reports
    await entry.runtime_data.async_refresh_all()
    await hass.async_block_till_done()
    assert hass.states.get("select.apple_tv_edid").state == "Copy HDMI Out 16"
    assert hass.states.get("switch.living_room_video_output").state == "off"


async def test_sensors(hass, matrix, entry):
    assert hass.states.get("binary_sensor.apple_tv_connectivity").state == "on"
    assert hass.states.get("binary_sensor.input_5_connectivity").state == "off"
    assert hass.states.get("binary_sensor.living_room_connectivity").state == "on"
    assert hass.states.get("binary_sensor.output_16_connectivity").state == "off"
    assert hass.states.get("sensor.orei_uhd_1616_ip_address").state == "192.168.1.72"
    assert hass.states.get("sensor.orei_uhd_1616_telnet_port").state == "10"
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    main = [d for d in devices if d.sw_version]
    assert [d.sw_version for d in main] == ["V1.02.03"]
    assert sum(d.via_device_id == main[0].id for d in devices) == 32


async def test_cec_remotes(hass, matrix, entry):
    for entity, prefix, commands in (
        ("remote.apple_tv_cec", "s cec in 1", p.CEC_INPUT_COMMANDS),
        ("remote.living_room_cec", "s cec hdmi out 1", p.CEC_OUTPUT_COMMANDS),
    ):
        matrix.log.clear()
        await call(
            hass, "remote", "send_command", entity, command=list(commands), delay_secs=0
        )
        assert matrix.log == [f"{prefix} {command}" for command in commands]
        await call(hass, "remote", "turn_off", entity)
        assert matrix.log[-1] == f"{prefix} off"
    with pytest.raises(ServiceValidationError, match="Unknown CEC"):
        await call(hass, "remote", "send_command", entity, command="play")


async def test_buttons(hass, matrix, entry):
    registry = er.async_get(hass)
    buttons = [e for e in registry.entities.values() if e.domain == "button"]
    assert len(buttons) == 27
    assert sum(e.disabled for e in buttons) == 17
    for button in buttons:
        registry.async_update_entity(button.entity_id, disabled_by=None)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    name = "button.orei_uhd_1616_{}".format
    await call(hass, "button", "press", name("save_preset_3"))
    await call(hass, DOMAIN, "route_all", input=7)
    assert set(matrix.routes.values()) == {7}
    preset = await call(hass, DOMAIN, "get_preset", response=True, preset=3)
    assert preset["routes"][0] == {
        "output": 1,
        "output_name": "Living Room",
        "input": 1,
        "input_name": "Apple TV",
    }
    await call(hass, "button", "press", name("recall_preset_3"))
    await hass.async_block_till_done()
    assert matrix.routes[1] == 1
    await call(hass, "button", "press", name("clear_preset_3"))
    assert not matrix.presets
    for button, command in (
        ("restart", "s reboot"),
        ("restart_network", "s net reboot"),
        ("factory_reset", "s reset"),
    ):
        await call(hass, "button", "press", name(button))
        assert command in matrix.log


async def test_actions(hass, matrix, entry):
    result = await call(hass, DOMAIN, "send_command", response=True, command="r type!")
    assert result == {"reply": "UHD-1616"}
    result = await call(hass, DOMAIN, "get_edid_data", response=True, output=1)
    assert result == {"edid": "00 FF FF FF FF FF FF 00 4C 2D"}

    matrix.log.clear()
    await call(
        hass,
        DOMAIN,
        "set_network",
        telnet_port=23,
        tcp_port=8000,
        gateway="10.0.0.1",
        subnet_mask="255.255.255.0",
        ip_address="10.0.0.5",
        ip_mode="static",
    )
    assert matrix.log == [
        "s ip mode 0",
        "s ip addr 10.0.0.5",
        "s subnet 255.255.255.0",
        "s gateway 10.0.0.1",
        "s tcp/ip port 8000",
        "s telnet port 23",
    ]
    matrix.dhcp = 1
    with pytest.raises(HomeAssistantError, match="DHCP on"):
        await call(hass, DOMAIN, "set_network", ip_address="10.0.0.5")


async def test_diagnostics(hass, matrix, entry):
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["replies"]["r type!"].strip() == "UHD-1616"
    assert not re.search("error", str(result["replies"]))
