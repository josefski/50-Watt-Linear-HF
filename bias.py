# bias.py — MCP4725 DAC control, startup bias ramp, bias management
# 50W Class AB HF Linear Amplifier — RP2040 MicroPython Firmware

import time
from config import (
    MCP4725_FET1_ADDR, MCP4725_FET2_ADDR,
    DAC_VREF, DAC_MAX_COUNTS,
    BIAS_RAMP_STEP_MV, BIAS_RAMP_DELAY_MS,
    BIAS_TARGET_COMBINED_MA_STEP1, BIAS_TARGET_COMBINED_MA_STEP2,
    HALL_ZERO_VOLTS, HALL_SCALE_A_PER_V,
    ADC_CH_HALL,
)


# ---------------------------------------------------------------------------
# Low-level MCP4725 helpers
# ---------------------------------------------------------------------------

def _dac_write(i2c, addr, counts):
    """Write a 12-bit value (0–4095) to an MCP4725 DAC."""
    counts = max(0, min(DAC_MAX_COUNTS, int(counts)))
    # Fast-write command: two bytes — upper 4 bits + lower 8 bits
    high = (counts >> 4) & 0xFF
    low  = (counts & 0x0F) << 4
    i2c.writeto(addr, bytes([high, low]))


def mv_to_counts(mv):
    """Convert millivolts to a 12-bit DAC count (0–4095 for 0–3300mV)."""
    v = mv / 1000.0
    counts = int((v / DAC_VREF) * DAC_MAX_COUNTS)
    return max(0, min(DAC_MAX_COUNTS, counts))


def counts_to_mv(counts):
    """Convert 12-bit DAC count to output millivolts."""
    return round((counts / DAC_MAX_COUNTS) * DAC_VREF * 1000.0, 1)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

class BiasController:
    """Manages gate bias DACs for both FETs."""

    def __init__(self, i2c, ads):
        self._i2c  = i2c
        self._ads  = ads   # ADS1115 instance from adc_monitor
        self.fet1_counts = 0
        self.fet2_counts = 0

    # ------------------------------------------------------------------
    # Basic control
    # ------------------------------------------------------------------

    def set_fet1(self, counts):
        self.fet1_counts = max(0, min(DAC_MAX_COUNTS, int(counts)))
        _dac_write(self._i2c, MCP4725_FET1_ADDR, self.fet1_counts)

    def set_fet2(self, counts):
        self.fet2_counts = max(0, min(DAC_MAX_COUNTS, int(counts)))
        _dac_write(self._i2c, MCP4725_FET2_ADDR, self.fet2_counts)

    def set_both_zero(self):
        """Drive both gate bias outputs to 0V immediately."""
        self.set_fet1(0)
        self.set_fet2(0)

    # ------------------------------------------------------------------
    # Hall sensor current helper (uses ADS1115)
    # ------------------------------------------------------------------

    def _read_current_ma(self):
        """Return combined drain current in mA from the Hall sensor."""
        v_hall = self._ads.read_voltage(ADC_CH_HALL)
        amps   = max(0.0, (v_hall - HALL_ZERO_VOLTS) * HALL_SCALE_A_PER_V)
        return amps * 1000.0  # mA

    def _read_hall_volts(self):
        return self._ads.read_voltage(ADC_CH_HALL)

    # ------------------------------------------------------------------
    # Startup bias ramp
    # ------------------------------------------------------------------

    def ramp_fet1(self):
        """
        Ramp FET1 gate bias until combined drain current reaches
        BIAS_TARGET_COMBINED_MA_STEP1 (500mA).

        Returns the final DAC count for FET1, or raises RuntimeError if
        the target is never reached before DAC is maxed out.
        """
        target_ma = BIAS_TARGET_COMBINED_MA_STEP1
        step_counts = mv_to_counts(BIAS_RAMP_STEP_MV)
        if step_counts < 1:
            step_counts = 1

        counts = 0
        while counts <= DAC_MAX_COUNTS:
            self.set_fet1(counts)
            time.sleep_ms(BIAS_RAMP_DELAY_MS)
            current_ma = self._read_current_ma()
            if current_ma >= target_ma:
                self.fet1_counts = counts
                return counts
            counts += step_counts

        # DAC maxed — could not reach target
        self.set_both_zero()
        raise RuntimeError(
            "FET1 bias ramp: target {}mA not reached".format(target_ma)
        )

    def ramp_fet2(self):
        """
        With FET1 DAC held fixed, ramp FET2 gate bias until combined
        drain current reaches BIAS_TARGET_COMBINED_MA_STEP2 (1000mA).

        Returns the final DAC count for FET2.
        """
        target_ma = BIAS_TARGET_COMBINED_MA_STEP2
        step_counts = mv_to_counts(BIAS_RAMP_STEP_MV)
        if step_counts < 1:
            step_counts = 1

        counts = 0
        while counts <= DAC_MAX_COUNTS:
            self.set_fet2(counts)
            time.sleep_ms(BIAS_RAMP_DELAY_MS)
            current_ma = self._read_current_ma()
            if current_ma >= target_ma:
                self.fet2_counts = counts
                return counts
            counts += step_counts

        self.set_both_zero()
        raise RuntimeError(
            "FET2 bias ramp: target {}mA not reached".format(target_ma)
        )

    # ------------------------------------------------------------------
    # Initialise both DACs to zero on startup
    # ------------------------------------------------------------------

    def init(self):
        """Set both DAC outputs to 0V.  Call before enabling drain supply."""
        self.set_both_zero()
