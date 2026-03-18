# protection.py — Fault detection, PMOS shutoff, fault latch logic
# 50W Class AB HF Linear Amplifier — RP2040 MicroPython Firmware
#
# All PMOS-shutoff faults are LATCHED.  Recovery requires power cycle.
# The shutdown sequence runs on Core 1 at interrupt priority.

from machine import Pin
from config import (
    PMOS_ENABLE, RF_PATH_RELAY, FAULT_LED,
    TEMP_FAULT_C,
    OVERCURRENT_AMPS, OVERCURRENT_HALL_VOLTS,
    DRAIN_OVERVOLT_V,
    SUPPLY_OVERVOLT_V, SUPPLY_UNDERVOLT_V,
    ADC_CH_HALL, ADC_CH_DRAIN_VOLT,
    HALL_ZERO_VOLTS, HALL_SCALE_A_PER_V,
)

# ---------------------------------------------------------------------------
# Fault type codes
# ---------------------------------------------------------------------------
FAULT_NONE          = 0
FAULT_OVER_TEMP     = 1
FAULT_OVER_CURRENT  = 2
FAULT_DRAIN_VOLT    = 3
FAULT_SUPPLY_HIGH   = 4
FAULT_SUPPLY_LOW    = 5

_FAULT_LABELS = {
    FAULT_OVER_TEMP:    "OVER TEMP",
    FAULT_OVER_CURRENT: "OVER CURRENT",
    FAULT_DRAIN_VOLT:   "DRAIN VOLT",
    FAULT_SUPPLY_HIGH:  "SUPPLY VOLT HIGH",
    FAULT_SUPPLY_LOW:   "SUPPLY VOLT LOW",
}


def fault_label(fault_code):
    """Return a human-readable string for a fault code."""
    return _FAULT_LABELS.get(fault_code, "UNKNOWN FAULT")


# ---------------------------------------------------------------------------
# Protection manager
# ---------------------------------------------------------------------------

class ProtectionManager:
    """
    Monitors all fault conditions and executes the PMOS shutoff sequence.

    Designed to be called from Core 1 (fast loop) for time-critical checks,
    and also from Core 0 for temperature and supply voltage checks.

    Shared state uses simple Python booleans/ints; on RP2040 with
    MicroPython, cross-core variable access is safe for single-word reads/
    writes (no byte-tearing on aligned 32-bit values).
    """

    def __init__(self, ads, supply_monitor, bias_controller):
        self._ads     = ads
        self._supply  = supply_monitor
        self._bias    = bias_controller

        # GPIO outputs
        self._pmos   = Pin(PMOS_ENABLE,  Pin.OUT, value=1)   # HIGH = drain OFF
        self._rf_rel = Pin(RF_PATH_RELAY, Pin.OUT, value=0)
        self._led    = Pin(FAULT_LED,    Pin.OUT, value=0)

        # Fault state
        self.fault_latched = False
        self.fault_code    = FAULT_NONE
        self.fault_value   = 0.0        # Numeric value at time of fault

    # ------------------------------------------------------------------
    # Fast checks — called continuously from Core 1
    # ------------------------------------------------------------------

    def check_overcurrent(self):
        """Return fault code if over-current, else FAULT_NONE."""
        v_hall = self._ads.read_voltage(ADC_CH_HALL)
        if v_hall >= OVERCURRENT_HALL_VOLTS:
            amps = (v_hall - HALL_ZERO_VOLTS) * HALL_SCALE_A_PER_V
            self._latch(FAULT_OVER_CURRENT, amps)
            return FAULT_OVER_CURRENT
        return FAULT_NONE

    def check_drain_voltage(self):
        """Return fault code if drain over-voltage, else FAULT_NONE."""
        v_drain = self._ads.read_drain_voltage()
        if v_drain > DRAIN_OVERVOLT_V:
            self._latch(FAULT_DRAIN_VOLT, v_drain)
            return FAULT_DRAIN_VOLT
        return FAULT_NONE

    # ------------------------------------------------------------------
    # Slow checks — called from Core 0 (supply, temperature)
    # ------------------------------------------------------------------

    def check_supply_voltage(self):
        """Return fault code if supply out of range, else FAULT_NONE."""
        v = self._supply.read_voltage()
        if v > SUPPLY_OVERVOLT_V:
            self._latch(FAULT_SUPPLY_HIGH, v)
            return FAULT_SUPPLY_HIGH
        if v < SUPPLY_UNDERVOLT_V:
            self._latch(FAULT_SUPPLY_LOW, v)
            return FAULT_SUPPLY_LOW
        return FAULT_NONE

    def check_temperature(self, temp_c):
        """
        Check temperature read externally (DS18B20 is async).
        temp_c: float or None (if no valid reading yet).
        """
        if temp_c is not None and temp_c > TEMP_FAULT_C:
            self._latch(FAULT_OVER_TEMP, temp_c)
            return FAULT_OVER_TEMP
        return FAULT_NONE

    # ------------------------------------------------------------------
    # Supply voltage range check for startup (non-latching)
    # ------------------------------------------------------------------

    def startup_supply_ok(self):
        """Return (True, voltage) if supply is in range, else (False, voltage)."""
        v = self._supply.read_voltage()
        ok = SUPPLY_UNDERVOLT_V <= v <= SUPPLY_OVERVOLT_V
        return ok, v

    # ------------------------------------------------------------------
    # PMOS enable / disable
    # ------------------------------------------------------------------

    def enable_drain(self):
        """Pull PMOS gate LOW → drain supply ON."""
        self._pmos.value(0)

    def disable_drain(self):
        """Pull PMOS gate HIGH → drain supply OFF."""
        self._pmos.value(1)

    # ------------------------------------------------------------------
    # Fault latch / shutdown sequence
    # ------------------------------------------------------------------

    def _latch(self, fault_code, fault_value=0.0):
        """
        Execute the PMOS shutoff sequence and latch the fault.
        Safe to call multiple times — subsequent calls are ignored.
        """
        if self.fault_latched:
            return  # Already faulted

        # 1. Disable drain supply immediately
        self._pmos.value(1)

        # 2. Zero both gate bias DACs
        self._bias.set_both_zero()

        # 3. RF path to bypass
        self._rf_rel.value(0)

        # 4. Light fault LED
        self._led.value(1)

        # 5. Record fault state
        self.fault_code    = fault_code
        self.fault_value   = fault_value
        self.fault_latched = True

    def trigger_fault(self, fault_code, fault_value=0.0):
        """Public interface to trigger a fault (e.g. from Core 0 temp check)."""
        self._latch(fault_code, fault_value)

    # ------------------------------------------------------------------
    # Formatted fault value string for display
    # ------------------------------------------------------------------

    def fault_value_str(self):
        """Return a formatted string with the fault value and units."""
        fc = self.fault_code
        fv = self.fault_value
        if fc == FAULT_OVER_TEMP:
            return "{:.1f}C".format(fv)
        elif fc == FAULT_OVER_CURRENT:
            return "{:.1f}A".format(fv)
        elif fc == FAULT_DRAIN_VOLT:
            return "{:.1f}V".format(fv)
        elif fc in (FAULT_SUPPLY_HIGH, FAULT_SUPPLY_LOW):
            return ""   # Label is self-explanatory
        return ""
