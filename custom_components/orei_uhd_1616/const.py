"""Constants for the OREI UHD-1616 integration."""

from datetime import timedelta

DOMAIN = "orei_uhd_1616"
MODEL = "UHD-1616"
DEFAULT_PORT = 8000
DEFAULT_BAUDRATE = 115200
PORTS = range(1, 17)  # both the inputs and the outputs
PRESETS = range(1, 9)

CONF_BAUDRATE = "baudrate"
CONF_INPUTS = "inputs"
CONF_OUTPUTS = "outputs"

SCAN_INTERVAL = timedelta(seconds=15)
# Slow-changing settings (EDID, scaler, network...) are read every Nth poll
SETTINGS_EVERY = 20
