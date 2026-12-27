"""The setup wizard: connection, input names, output names."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from serialx import is_non_unique_serial, list_serial_ports
import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_DEVICE, CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import SerialPortSelector

from .client import OreiError
from .const import (
    CONF_BAUDRATE,
    CONF_INPUTS,
    CONF_OUTPUTS,
    DEFAULT_BAUDRATE,
    DEFAULT_PORT,
    DOMAIN,
    MODEL,
    PORTS,
)
from .coordinator import create_client
from .protocol import MAC

NETWORK_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): vol.All(cv.string, vol.Strip, vol.Length(min=1)),
        vol.Required(CONF_PORT, default=DEFAULT_PORT): cv.port,
    }
)
SERIAL_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_DEVICE): SerialPortSelector(),
        vol.Required(CONF_BAUDRATE, default=DEFAULT_BAUDRATE): vol.All(
            vol.Coerce(int), vol.Range(min=1)
        ),
    }
)
CONNECTIONS = ["network", "serial"]
BY_PATH = Path("/dev/serial/by-path")


def _stable_path(device: str) -> str:
    """Return a path to a serial port that stays the same after a reboot.

    Names such as /dev/ttyUSB0 depend on the order adapters are found in. A
    by-id link follows the adapter, even to another USB socket, but only when
    the adapter has a serial number of its own. Otherwise use the by-path link,
    which follows the USB socket.
    """
    for port in list_serial_ports():
        if device not in (port.device, port.resolved_device):
            continue
        if port.vid is None:
            break  # a built-in port, whose name does not change
        if not is_non_unique_serial(port.serial_number):
            return port.device
        for link in sorted(BY_PATH.glob("*")):
            if os.path.realpath(link) == os.path.realpath(port.resolved_device):
                return str(link)
        return port.device
    return device


def _names_schema(kind: str) -> vol.Schema:
    return vol.Schema({vol.Optional(f"{kind}_{port}"): cv.string for port in PORTS})


def _to_fields(kind: str, names: dict[str, str]) -> dict[str, str]:
    """Fill a form with the current names. A new form starts with the defaults."""
    return {
        f"{kind}_{port}": names.get(str(port), f"{kind.capitalize()} {port}")
        for port in PORTS
    }


def _to_names(kind: str, user_input: dict[str, str]) -> dict[str, str]:
    """Read the names from a form. An empty field goes back to the default."""
    return {
        str(port): user_input.get(f"{kind}_{port}", "").strip()
        or f"{kind.capitalize()} {port}"
        for port in PORTS
    }


def _check_inputs(user_input: dict[str, str]) -> dict[str, str]:
    """Sources are picked by name, so two inputs cannot share one."""
    seen: set[str] = set()
    errors = {}
    for port, name in _to_names("input", user_input).items():
        if name in seen:
            errors[f"input_{port}"] = "duplicate_name"
        seen.add(name)
    return errors


class OreiConfigFlow(ConfigFlow, domain=DOMAIN):
    """Sets up a matrix."""

    def __init__(self) -> None:
        """Initialize the flow."""
        self._connection: dict[str, Any] = {}
        self._inputs: dict[str, str] = {}
        self._reply = ""

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OreiOptionsFlow:
        """Return the flow that changes the names."""
        return OreiOptionsFlow()

    async def _async_check(self, connection: dict[str, Any]) -> dict[str, str]:
        """Check with "r type!" that a UHD-1616 answers."""
        client = create_client(connection)
        try:
            self._reply = await client.get_model()
        except OreiError:
            return {"base": "cannot_connect"}
        if MODEL not in self._reply.upper():
            return {"base": "wrong_model"}
        try:
            mac = (await client.get_network()).get(MAC)
        except OreiError:
            mac = None
        if mac:
            await self.async_set_unique_id(format_mac(mac))
        return {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask how the matrix is connected."""
        return self.async_show_menu(step_id="user", menu_options=CONNECTIONS)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the connection of a matrix that is already set up."""
        return self.async_show_menu(step_id="reconfigure", menu_options=CONNECTIONS)

    async def async_step_network(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the address."""
        return await self._async_connection_step("network", NETWORK_SCHEMA, user_input)

    async def async_step_serial(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the serial port."""
        if user_input is not None:
            device = await self.hass.async_add_executor_job(
                _stable_path, user_input[CONF_DEVICE]
            )
            user_input = {**user_input, CONF_DEVICE: device}
        return await self._async_connection_step("serial", SERIAL_SCHEMA, user_input)

    async def _async_connection_step(
        self, step_id: str, schema: vol.Schema, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        entry = (
            self._get_reconfigure_entry() if self.source == SOURCE_RECONFIGURE else None
        )
        errors: dict[str, str] = {}
        if user_input is not None:
            if not entry:
                self._async_abort_entries_match(user_input)
            errors = await self._async_check(user_input)
            if not errors and entry:
                if self.unique_id and entry.unique_id:
                    self._abort_if_unique_id_mismatch(reason="different_matrix")
                return self.async_update_reload_and_abort(entry, data=user_input)
            if not errors:
                self._abort_if_unique_id_configured()
                self._connection = user_input
                return await self.async_step_inputs()
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or (entry.data if entry else None)
            ),
            errors=errors,
            description_placeholders={"model": MODEL, "reply": self._reply},
        )

    async def async_step_inputs(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        """Ask for the input names."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check_inputs(user_input)
            if not errors:
                self._inputs = _to_names("input", user_input)
                return await self.async_step_outputs()
        return self.async_show_form(
            step_id="inputs",
            data_schema=self.add_suggested_values_to_schema(
                _names_schema("input"), user_input or _to_fields("input", {})
            ),
            errors=errors,
        )

    async def async_step_outputs(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        """Ask for the output names, then finish."""
        if user_input is not None:
            return self.async_create_entry(
                title=f"OREI {MODEL}",
                data=self._connection,
                options={
                    CONF_INPUTS: self._inputs,
                    CONF_OUTPUTS: _to_names("output", user_input),
                },
            )
        return self.async_show_form(
            step_id="outputs",
            data_schema=self.add_suggested_values_to_schema(
                _names_schema("output"), _to_fields("output", {})
            ),
        )


class OreiOptionsFlow(OptionsFlowWithReload):
    """Changes the names of the inputs and outputs."""

    def __init__(self) -> None:
        """Initialize the flow."""
        self._inputs: dict[str, str] = {}

    async def async_step_init(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        """Ask for the input names."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check_inputs(user_input)
            if not errors:
                self._inputs = _to_names("input", user_input)
                return await self.async_step_outputs()
        current = _to_fields("input", self.config_entry.options.get(CONF_INPUTS, {}))
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                _names_schema("input"), user_input or current
            ),
            errors=errors,
        )

    async def async_step_outputs(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        """Ask for the output names, then save."""
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_INPUTS: self._inputs,
                    CONF_OUTPUTS: _to_names("output", user_input),
                }
            )
        current = _to_fields("output", self.config_entry.options.get(CONF_OUTPUTS, {}))
        return self.async_show_form(
            step_id="outputs",
            data_schema=self.add_suggested_values_to_schema(
                _names_schema("output"), current
            ),
        )
