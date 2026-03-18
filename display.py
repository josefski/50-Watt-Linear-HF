# display.py — LCD update routines and screen layouts
# 50W Class AB HF Linear Amplifier — RP2040 MicroPython Firmware
#
# LCD: 16×2 character display via PCF8574 I2C backpack (I2C1, 0x27)
# Uses i2c_lcd.py / lcd_api.py from the standard MicroPython LCD library.

import time
from config import PCF8574_ADDR
from protection import (
    FAULT_NONE, FAULT_OVER_TEMP, FAULT_OVER_CURRENT,
    FAULT_DRAIN_VOLT, FAULT_SUPPLY_HIGH, FAULT_SUPPLY_LOW,
    fault_label,
)

# ---------------------------------------------------------------------------
# Display layout constants
# ---------------------------------------------------------------------------
LCD_COLS = 16
LCD_ROWS = 2


class DisplayManager:
    """
    Manages all LCD screen layouts.

    The i2c_lcd / lcd_api libraries must be available on the Pico filesystem.
    Import is deferred to __init__ so that the module can be imported on a
    host PC for unit-testing without the hardware library present.
    """

    def __init__(self, i2c):
        from i2c_lcd import I2cLcd
        self._lcd = I2cLcd(i2c, PCF8574_ADDR, LCD_ROWS, LCD_COLS)
        self._last_line1 = ""
        self._last_line2 = ""
        self._fault_flash_state = False
        self._fault_flash_tick  = 0

    # ------------------------------------------------------------------
    # Low-level helpers
    # ------------------------------------------------------------------

    def _write_line(self, row, text):
        """Write a padded/truncated string to the specified row."""
        text = text[:LCD_COLS].ljust(LCD_COLS)
        self._lcd.move_to(0, row)
        self._lcd.putstr(text)

    def _update_if_changed(self, line1, line2):
        """Only redraw lines that have changed (reduces flicker)."""
        if line1 != self._last_line1:
            self._write_line(0, line1)
            self._last_line1 = line1
        if line2 != self._last_line2:
            self._write_line(1, line2)
            self._last_line2 = line2

    # ------------------------------------------------------------------
    # Screen layouts
    # ------------------------------------------------------------------

    def show_init(self):
        """Startup — 'INITIALIZING...'"""
        self._lcd.clear()
        self._write_line(0, "INITIALIZING...")
        self._write_line(1, "")
        self._last_line1 = "INITIALIZING..."
        self._last_line2 = ""

    def show_over_temp_abort(self, temp_c):
        """Startup abort — over-temperature."""
        self._lcd.clear()
        self._write_line(0, "STARTUP ABORTED")
        self._write_line(1, "OVER TEMP {:.1f}C".format(temp_c))

    def show_supply_fault_abort(self, voltage, high=True):
        """Startup abort — supply out of range."""
        self._lcd.clear()
        self._write_line(0, "STARTUP ABORTED")
        label = "HIGH" if high else "LOW"
        self._write_line(1, "SUP VOLT {} {:.1f}V".format(label, voltage))

    def show_bias_error(self, msg):
        """Startup abort — bias ramp failure."""
        self._lcd.clear()
        self._write_line(0, "BIAS RAMP FAIL")
        self._write_line(1, msg[:LCD_COLS])

    def show_ready(self, band, supply_v, temp_c):
        """
        Ready screen shown at end of startup.

        Line 1: band + supply voltage
        Line 2: temperature
        """
        line1 = "BAND:{} {:.1f}V".format(band, supply_v)
        line2 = "TEMP: {:.1f}C".format(temp_c) if temp_c is not None else "TEMP: ---"
        self._update_if_changed(line1, line2)

    def show_idle(self, band, supply_v, swr=None):
        """
        Idle / receive screen.

        Line 1: PW: ---W SWR:---
        Line 2: BAND:40m  13.6V
        """
        pw_str  = "PW: ---W"
        swr_str = "SWR:---"
        if swr is not None and swr > 1.0:
            swr_str = "SWR:{:.1f}".format(swr)
        line1 = "{} {}".format(pw_str, swr_str)
        line2 = "BAND:{} {:.1f}V".format(band, supply_v)
        self._update_if_changed(line1, line2)

    def show_tx(self, band, power_w, swr, tune_mode=False, high_swr=False):
        """
        Transmitting screen.

        Line 1: PW:  45W SWR:1.8
        Line 2: BAND:40m [     ]  or  [TUNE ]  or  [HSWR ]
        """
        pw_str  = "PW:{:4.0f}W".format(power_w)
        swr_str = "SWR:{:.1f}".format(swr)
        line1   = "{} {}".format(pw_str, swr_str)

        if tune_mode:
            tag = "[TUNE ]"
        elif high_swr:
            tag = "[HSWR ]"
        else:
            tag = "[     ]"

        line2 = "BAND:{} {}".format(band, tag)
        self._update_if_changed(line1, line2)

    def show_fault(self, protection, temp_c=None):
        """
        Fault screen — flashing fault type on line 2.

        Line 1: ** FAULT LATCHED
        Line 2: (fault description, flashing)
        """
        line1 = "** FAULT LATCHED"

        label = fault_label(protection.fault_code)
        value = protection.fault_value_str()
        if value:
            detail = "{} {}".format(label, value)
        else:
            detail = label

        # Flash by toggling line 2 between the text and blank
        now = time.ticks_ms()
        if time.ticks_diff(now, self._fault_flash_tick) >= 500:
            self._fault_flash_state = not self._fault_flash_state
            self._fault_flash_tick  = now

        line2 = detail if self._fault_flash_state else ""

        # Force redraw on every call for fault screen (flashing)
        self._write_line(0, line1)
        self._write_line(1, line2)
        self._last_line1 = line1
        self._last_line2 = line2

    def show_tune_mode(self, band):
        """Tune mode indicator on a static screen (RX, tune active)."""
        line1 = "TUNE MODE ACTIVE"
        line2 = "BAND:{}          ".format(band)
        self._update_if_changed(line1, line2)

    def show_message(self, line1, line2=""):
        """Generic two-line message."""
        self._update_if_changed(line1[:LCD_COLS], line2[:LCD_COLS])
