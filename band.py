# band.py — Band state machine and LPF relay switching
# 50W Class AB HF Linear Amplifier — RP2040 MicroPython Firmware

import time
from machine import Pin
from config import (
    BANDS, BAND_RELAYS,
    BAND_BUTTON,
    BUTTON_DEBOUNCE_MS,
)


class BandController:
    """
    Manages band selection and LPF relay switching.

    Cycle order: 40m → 20m → 10/15m → 40m (wraps).
    Band switching is inhibited while PTT is active.
    """

    def __init__(self):
        # Set up all LPF relay output pins (active high)
        self._relays = [Pin(gpio, Pin.OUT, value=0) for gpio in BAND_RELAYS]

        # Band button — active low, internal pullup
        self._btn = Pin(BAND_BUTTON, Pin.IN, Pin.PULL_UP)

        self._band_index = 0       # Start on 40m
        self._btn_last   = 1       # Last debounced button state (1 = released)
        self._btn_time   = 0       # Timestamp of last state change (ticks_ms)

        # Energise the relay for the initial band
        self._apply_band()

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def band(self):
        """Current band name string (e.g. '40m')."""
        return BANDS[self._band_index]

    @property
    def band_index(self):
        return self._band_index

    # ------------------------------------------------------------------
    # Relay control
    # ------------------------------------------------------------------

    def _apply_band(self):
        """Energise only the relay for the current band; de-energise others."""
        for i, relay in enumerate(self._relays):
            relay.value(1 if i == self._band_index else 0)

    # ------------------------------------------------------------------
    # Button polling (call from Core 0 loop)
    # ------------------------------------------------------------------

    def poll(self, ptt_active=False):
        """
        Poll the band button with software debounce.

        Args:
            ptt_active: True if PTT is currently asserted — inhibit switching.

        Returns:
            True if the band changed on this call, False otherwise.
        """
        now     = time.ticks_ms()
        current = self._btn.value()

        # Debounce: only register a change if stable for BUTTON_DEBOUNCE_MS
        if current != self._btn_last:
            self._btn_last = current
            self._btn_time = now
            return False

        # Detect falling edge (button press: 1 → 0) after debounce window
        if current == 0 and time.ticks_diff(now, self._btn_time) >= BUTTON_DEBOUNCE_MS:
            # Mark as handled by advancing time so we don't repeat
            self._btn_time = now + 0x7FFFFFFF   # Far future — wait for release

            if ptt_active:
                return False   # Inhibited during TX

            self._band_index = (self._band_index + 1) % len(BANDS)
            self._apply_band()
            return True

        # Reset hold guard when button is released
        if current == 1:
            self._btn_time = now

        return False

    # ------------------------------------------------------------------
    # Direct band selection (for initialisation or future use)
    # ------------------------------------------------------------------

    def set_band(self, index):
        """Set band by index (0=40m, 1=20m, 2=10/15m)."""
        if 0 <= index < len(BANDS):
            self._band_index = index
            self._apply_band()

    def set_band_by_name(self, name):
        """Set band by name string."""
        if name in BANDS:
            self.set_band(BANDS.index(name))
