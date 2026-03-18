# adc_monitor.py — ADS1115 and Pico onboard ADC reading / scaling
# 50W Class AB HF Linear Amplifier — RP2040 MicroPython Firmware

from machine import ADC, Pin
from config import (
    ADS1115_ADDR,
    ADC_CH_SWR_FWD, ADC_CH_SWR_REF, ADC_CH_HALL, ADC_CH_DRAIN_VOLT,
    ADS1115_PGA_2V048, ADS1115_PGA_4V096,
    SUPPLY_VOLT_ADC, SUPPLY_DIVIDER_RATIO, PICO_ADC_VREF, PICO_ADC_COUNTS,
    HALL_ZERO_VOLTS, HALL_SCALE_A_PER_V,
)

# ---------------------------------------------------------------------------
# ADS1115 register / command constants
# ---------------------------------------------------------------------------
_REG_CONVERSION = 0x00
_REG_CONFIG     = 0x01

# Config register bit fields
_OS_SINGLE      = 0x8000   # Start single conversion
_MUX_AIN0_GND  = 0x4000   # AIN0 vs GND
_MUX_AIN1_GND  = 0x5000   # AIN1 vs GND
_MUX_AIN2_GND  = 0x6000   # AIN2 vs GND
_MUX_AIN3_GND  = 0x7000   # AIN3 vs GND
_MUX = [_MUX_AIN0_GND, _MUX_AIN1_GND, _MUX_AIN2_GND, _MUX_AIN3_GND]

# PGA (gain) settings
_PGA_4V096  = 0x0000   # ±4.096V → LSB = 125µV
_PGA_2V048  = 0x0200   # ±2.048V → LSB = 62.5µV
_PGA = {
    ADS1115_PGA_4V096: (_PGA_4V096, 4.096),
    ADS1115_PGA_2V048: (_PGA_2V048, 2.048),
}

_MODE_SINGLE    = 0x0100   # Single-shot mode
_DR_128SPS      = 0x0080   # 128 samples/second
_COMP_DISABLE   = 0x0003   # Disable comparator

_CONVERSION_DELAY_MS = 9   # >8ms for 128 SPS

# Per-channel PGA selection (0 = ±4.096V, 1 = ±2.048V)
_CHANNEL_PGA = {
    ADC_CH_SWR_FWD:    ADS1115_PGA_2V048,
    ADC_CH_SWR_REF:    ADS1115_PGA_2V048,
    ADC_CH_HALL:       ADS1115_PGA_2V048,
    ADC_CH_DRAIN_VOLT: ADS1115_PGA_4V096,
}

# Drain voltage divider: 100kΩ + 9.1kΩ → Vout = Vin × 9.1/109.1
_DRAIN_DIVIDER_RATIO = (100.0 + 9.1) / 9.1   # ~11.99


class ADS1115:
    """Minimal single-shot ADS1115 driver over I2C."""

    def __init__(self, i2c, addr=ADS1115_ADDR):
        self._i2c  = i2c
        self._addr = addr
        self._buf4 = bytearray(4)
        self._buf3 = bytearray(3)

    def _write_reg(self, reg, value):
        self._buf3[0] = reg
        self._buf3[1] = (value >> 8) & 0xFF
        self._buf3[2] = value & 0xFF
        self._i2c.writeto(self._addr, self._buf3)

    def _read_reg(self, reg):
        self._i2c.writeto(self._addr, bytes([reg]))
        self._i2c.readfrom_into(self._addr, self._buf4, 2)
        return (self._buf4[0] << 8) | self._buf4[1]

    def read_raw(self, channel):
        """Return signed 16-bit raw conversion result for the given channel."""
        import time
        pga_key   = _CHANNEL_PGA[channel]
        pga_bits, _ = _PGA[pga_key]
        config = (
            _OS_SINGLE
            | _MUX[channel]
            | pga_bits
            | _MODE_SINGLE
            | _DR_128SPS
            | _COMP_DISABLE
        )
        self._write_reg(_REG_CONFIG, config)
        time.sleep_ms(_CONVERSION_DELAY_MS)
        raw = self._read_reg(_REG_CONVERSION)
        # Convert from unsigned 16-bit to signed
        if raw > 32767:
            raw -= 65536
        return raw

    def read_voltage(self, channel):
        """Return voltage in volts for the given channel (single-ended vs GND)."""
        pga_key        = _CHANNEL_PGA[channel]
        _, full_scale  = _PGA[pga_key]
        raw            = self.read_raw(channel)
        voltage        = (raw / 32767.0) * full_scale
        return max(0.0, voltage)  # clamp negatives (noise at 0V)

    def read_drain_voltage(self):
        """Return actual drain voltage in volts (after divider correction)."""
        v_adc = self.read_voltage(ADC_CH_DRAIN_VOLT)
        return v_adc * _DRAIN_DIVIDER_RATIO

    def read_current_amps(self):
        """Return drain current in amps from the Hall sensor channel."""
        v_hall = self.read_voltage(ADC_CH_HALL)
        return max(0.0, (v_hall - HALL_ZERO_VOLTS) * HALL_SCALE_A_PER_V)

    def read_hall_volts(self):
        """Return raw Hall sensor voltage."""
        return self.read_voltage(ADC_CH_HALL)


# ---------------------------------------------------------------------------
# Pico onboard ADC — supply voltage
# ---------------------------------------------------------------------------

class SupplyMonitor:
    """Reads the supply voltage via Pico's onboard ADC on GP26."""

    def __init__(self):
        self._adc = ADC(Pin(SUPPLY_VOLT_ADC))

    def read_voltage(self):
        """Return supply rail voltage in volts."""
        raw_u16 = self._adc.read_u16()
        v_pin   = (raw_u16 / PICO_ADC_COUNTS) * PICO_ADC_VREF
        return v_pin * SUPPLY_DIVIDER_RATIO

    def read_raw_pin_voltage(self):
        """Return the actual voltage seen at GP26 (after divider)."""
        raw_u16 = self._adc.read_u16()
        return (raw_u16 / PICO_ADC_COUNTS) * PICO_ADC_VREF


# ---------------------------------------------------------------------------
# Pico internal temperature sensor (die temperature, ADC4)
# ---------------------------------------------------------------------------

def read_pico_temp_c():
    """Return the RP2040 die temperature in °C (for diagnostic use)."""
    sensor = ADC(4)
    raw    = sensor.read_u16()
    v      = (raw / 65535.0) * 3.3
    # Conversion from RP2040 datasheet
    return 27.0 - (v - 0.706) / 0.001721
