"""Fixtures."""

from unittest.mock import patch

import pytest
import pytest_socket
from pytest_homeassistant.common import MockConfigEntry

from custom_components.orei_uhd_1616.const import DOMAIN

from .fake_matrix import FakeMatrix


@pytest.fixture(autouse=True)
def _setup(enable_custom_integrations, socket_enabled):
    """Load the integration, with short timeouts, and allow local sockets."""
    pytest_socket.socket_allow_hosts(["127.0.0.1", "::1"])
    client = "custom_components.orei_uhd_1616.client"
    with patch(f"{client}.IDLE_TIMEOUT", 0.03), patch(f"{client}.REPLY_TIMEOUT", 0.3):
        yield


@pytest.fixture
async def matrix():
    fake = FakeMatrix()
    await fake.start()
    yield fake
    await fake.stop()


@pytest.fixture
async def entry(hass, matrix):
    """Set up the integration with a few names."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="OREI UHD-1616",
        unique_id="00:1c:91:03:80:01",
        data={"host": "127.0.0.1", "port": matrix.port},
        options={
            "inputs": {"1": "Apple TV", "2": "Xbox"},
            "outputs": {"1": "Living Room"},
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
