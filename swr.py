# swr.py — SWR and power calculation from Tandem Match bridge voltages
# 50W Class AB HF Linear Amplifier — RP2040 MicroPython Firmware

from config import ADC_CH_SWR_FWD, ADC_CH_SWR_REF


# ---------------------------------------------------------------------------
# Calculations
# ---------------------------------------------------------------------------

def calculate_swr(v_fwd, v_ref):
    """
    Compute SWR from forward and reflected detector voltages.

    Args:
        v_fwd: Forward voltage (V) from ADS1115 A0
        v_ref: Reflected voltage (V) from ADS1115 A1

    Returns:
        SWR as a float rounded to 1 decimal place.
        Returns 1.0 when there is no meaningful forward power.
        Returns 99.9 for open/short circuit conditions.
    """
    if v_fwd < 0.01:
        return 1.0                      # No meaningful forward power

    gamma = v_ref / v_fwd               # Voltage reflection coefficient

    if gamma >= 1.0:
        return 99.9                     # Open or short circuit

    swr = (1.0 + gamma) / (1.0 - gamma)
    return round(swr, 1)


def calculate_power(v_fwd, k=50.0):
    """
    Estimate forward power in watts from the detector diode voltage.

    The calibration constant K must be determined empirically against a
    calibrated wattmeter.  The default K=50.0 is a placeholder.

    Args:
        v_fwd: Forward detector voltage (V) from ADS1115 A0
        k:     Empirical calibration constant (W/V²)

    Returns:
        Power estimate in watts, rounded to 1 decimal place.
    """
    return round((v_fwd ** 2) * k, 1)


# ---------------------------------------------------------------------------
# SWR monitor — reads ADS1115 and returns current SWR and power
# ---------------------------------------------------------------------------

class SWRMonitor:
    """Wraps ADS1115 reads and SWR/power calculations."""

    def __init__(self, ads):
        self._ads   = ads
        self.swr    = 1.0
        self.power  = 0.0
        self.v_fwd  = 0.0
        self.v_ref  = 0.0

    def update(self):
        """
        Read forward/reflected voltages and update swr and power.
        Returns (swr, power_watts).
        """
        self.v_fwd  = self._ads.read_voltage(ADC_CH_SWR_FWD)
        self.v_ref  = self._ads.read_voltage(ADC_CH_SWR_REF)
        self.swr    = calculate_swr(self.v_fwd, self.v_ref)
        self.power  = calculate_power(self.v_fwd)
        return self.swr, self.power

    def reset(self):
        """Reset to idle state."""
        self.swr   = 1.0
        self.power = 0.0
        self.v_fwd = 0.0
        self.v_ref = 0.0
