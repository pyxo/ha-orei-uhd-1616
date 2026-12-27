"""Actions for commands that do not fit an entity."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from . import protocol as p
from .const import DOMAIN
from .coordinator import OreiCoordinator

ATTR_ENTRY = "config_entry_id"
_PORT = vol.All(vol.Coerce(int), vol.Range(min=1, max=16))
_TCP_PORT = vol.All(vol.Coerce(int), vol.Range(min=1, max=65535))
_IPV4 = vol.All(
    cv.string, vol.Match(r"^(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?!$)|$)){4}$")
)
_IP_MODES = {"static": 0, "dhcp": 1}


def _schema(fields: dict[Any, Any]) -> vol.Schema:
    return vol.Schema({vol.Optional(ATTR_ENTRY): cv.string, **fields})


SEND_COMMAND_SCHEMA = _schema(
    {vol.Required("command"): vol.All(cv.string, vol.Match(r"^[ -~]*[^!]!$"))}
)
ROUTE_ALL_SCHEMA = _schema({vol.Required("input"): _PORT})
GET_PRESET_SCHEMA = _schema(
    {vol.Required("preset"): vol.All(vol.Coerce(int), vol.Range(min=1, max=8))}
)
GET_EDID_SCHEMA = _schema({vol.Required("output"): _PORT})
SET_NETWORK_SCHEMA = _schema(
    {
        vol.Optional(p.IP_MODE): vol.In(_IP_MODES),
        vol.Optional(p.IP_ADDRESS): _IPV4,
        vol.Optional(p.SUBNET): _IPV4,
        vol.Optional(p.GATEWAY): _IPV4,
        vol.Optional(p.TCP_PORT): _TCP_PORT,
        vol.Optional(p.TELNET_PORT): _TCP_PORT,
    }
)


def _coordinator(call: ServiceCall) -> OreiCoordinator:
    """Return the matrix the call is for, which may be left out if there is one."""
    entries = [
        entry
        for entry in call.hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
        and call.data.get(ATTR_ENTRY) in (None, entry.entry_id)
    ]
    if not entries:
        raise ServiceValidationError("The matrix was not found or is not connected")
    if len(entries) > 1:
        raise ServiceValidationError(f"Set {ATTR_ENTRY} to say which matrix to use")
    return entries[0].runtime_data


async def _send_command(call: ServiceCall) -> ServiceResponse:
    coordinator = _coordinator(call)
    reply = await coordinator.async_call(coordinator.client.send(call.data["command"]))
    if not call.data["command"].startswith("r "):
        await coordinator.async_refresh_all()
    return {"reply": reply.strip()}


async def _route_all(call: ServiceCall) -> None:
    await _coordinator(call).async_set(p.ROUTE, call.data["input"])


async def _get_preset(call: ServiceCall) -> ServiceResponse:
    coordinator = _coordinator(call)
    routes = await coordinator.async_call(
        coordinator.client.get_preset(call.data["preset"])
    )
    return {
        "routes": [
            {
                "output": output,
                "output_name": coordinator.output_name(output),
                "input": source,
                "input_name": coordinator.input_name(source),
            }
            for output, source in sorted(routes.items())
        ]
    }


async def _get_edid_data(call: ServiceCall) -> ServiceResponse:
    coordinator = _coordinator(call)
    reply = await coordinator.async_call(
        coordinator.client.send(f"r edid data hdmi {call.data['output']}!")
    )
    return {"edid": p.clean_edid(reply)}


async def _set_network(call: ServiceCall) -> None:
    coordinator = _coordinator(call)
    changes = {key: call.data[key] for key in p.NETWORK_COMMANDS if key in call.data}
    if not changes:
        raise ServiceValidationError("Give at least one network setting to change")
    if p.IP_MODE in changes:
        changes[p.IP_MODE] = _IP_MODES[changes[p.IP_MODE]]
    await coordinator.async_call(coordinator.client.set_network(changes))


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions."""
    async_register_admin_service(
        hass,
        DOMAIN,
        "send_command",
        _send_command,
        SEND_COMMAND_SCHEMA,
        SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass, DOMAIN, "set_network", _set_network, SET_NETWORK_SCHEMA
    )
    hass.services.async_register(DOMAIN, "route_all", _route_all, ROUTE_ALL_SCHEMA)
    hass.services.async_register(
        DOMAIN, "get_preset", _get_preset, GET_PRESET_SCHEMA, SupportsResponse.ONLY
    )
    hass.services.async_register(
        DOMAIN, "get_edid_data", _get_edid_data, GET_EDID_SCHEMA, SupportsResponse.ONLY
    )
