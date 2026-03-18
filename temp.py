# temp.py — DS18B20 1-Wire temperature sensor read routines
# 50W Class AB HF Linear Amplifier — RP2040 MicroPython Firmware
#
# The DS18B20 at 12-bit resolution requires ~750ms for conversion.
# This module uses an asynchronous (non-blocking) approach:
#   1. Call trigger_conversion() to start a measurement.
#   2. Wait at least 750ms.
#   3. Call read_temperature_c() to retrieve the result.
#
# The conversion is triggered as soon as possible; subsequent calls to
# read_temperature_c() within the 750ms window will return the most
# recently completed value rather than blocking.

import time
from machine import Pin
import onewire
import ds18x20
from config import ONEWIRE_PIN

# DS18B20 12-bit conversion time
_CONVERSION_MS = 750


class TempSensor:
    """Async wrapper around the ds18x20 / onewire MicroPython drivers."""

    def __init__(self):
        ow          = onewire.OneWire(Pin(ONEWIRE_PIN))
        self._ds    = ds18x20.DS18X20(ow)
        self._roms  = self._ds.scan()

        if not self._roms:
            raise RuntimeError("No DS18B20 found on 1-Wire bus (GP{})".format(ONEWIRE_PIN))

        # Use the first sensor found
        self._rom = self._roms[0]

        self._conversion_start = None   # ticks_ms when conversion was triggered
        self._last_temp        = None   # Last successfully read temperature (°C)
        self._conversion_ready = False  # True once 750ms has elapsed

    # ------------------------------------------------------------------
    # Non-blocking API
    # ------------------------------------------------------------------

    def trigger_conversion(self):
        """
        Start a temperature conversion on the DS18B20.
        Returns immediately — does NOT wait for the result.
        """
        self._ds.convert_temp()
        self._conversion_start  = time.ticks_ms()
        self._conversion_ready  = False

    def is_ready(self):
        """Return True if the conversion has had at least 750ms to complete."""
        if self._conversion_start is None:
            return False
        elapsed = time.ticks_diff(time.ticks_ms(), self._conversion_start)
        if elapsed >= _CONVERSION_MS:
            self._conversion_ready = True
        return self._conversion_ready

    def read_temperature_c(self):
        """
        Read temperature from the sensor scratchpad.

        Should only be called after is_ready() returns True.
        Returns temperature in °C as a float, or None on read error.
        Updates self._last_temp.
        """
        try:
            temp = self._ds.read_temp(self._rom)
            self._last_temp = temp
            return temp
        except Exception:
            return self._last_temp   # Return stale value on bus error

    def last_temperature_c(self):
        """Return the most recently read temperature without triggering a new read."""
        return self._last_temp

    # ------------------------------------------------------------------
    # Blocking read (startup use only)
    # ------------------------------------------------------------------

    def read_blocking(self):
        """
        Trigger a conversion, block for 750ms, and return the temperature.
        Use only during startup — blocks Core 0.
        """
        self.trigger_conversion()
        time.sleep_ms(_CONVERSION_MS + 10)  # small margin
        return self.read_temperature_c()

    # ------------------------------------------------------------------
    # Sensor info
    # ------------------------------------------------------------------

    def rom_codes(self):
        """Return list of ROM codes found on the 1-Wire bus."""
        return self._roms
