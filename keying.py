# keying.py — PTT input handling, RF path relay, attenuator logic, tune mode
# 50W Class AB HF Linear Amplifier — RP2040 MicroPython Firmware

import time
from machine import Pin
from config import (
    PTT_INPUT, RF_PATH_RELAY, ATTENUATOR_RELAY, TUNE_BUTTON,
    BUTTON_DEBOUNCE_MS,
    SWR_ATTENUATE_THRESHOLD,
)


class KeyingController:
    """
    Manages PTT input, RF path relay, attenuator relay, and tune mode.

    PTT (GP7): active low, internal pullup.
      LOW  → transmitting
      HIGH → receive

    RF path relay (GP8): LOW = bypass, HIGH = amplify.
    Attenuator relay (GP6): HIGH = attenuator in circuit.
    Tune button (GP13): active low, toggles tune_mode.
    """

    def __init__(self):
        # Inputs — active low, pulled up
        self._ptt      = Pin(PTT_INPUT,   Pin.IN, Pin.PULL_UP)
        self._tune_btn = Pin(TUNE_BUTTON, Pin.IN, Pin.PULL_UP)

        # Outputs
        self._rf_relay   = Pin(RF_PATH_RELAY,    Pin.OUT, value=0)
        self._att_relay  = Pin(ATTENUATOR_RELAY, Pin.OUT, value=0)

        # State
        self.ptt_active      = False    # True when transmitting
        self.tune_mode       = False    # True when manual tune attenuator active
        self.swr_protect     = False    # True when SWR protection attenuator active

        # Button debounce state
        self._ptt_last       = 1        # Last raw PTT pin value
        self._tune_btn_last  = 1
        self._tune_btn_time  = 0

    # ------------------------------------------------------------------
    # PTT state — called from Core 1 (fast loop)
    # ------------------------------------------------------------------

    def read_ptt_raw(self):
        """Return raw PTT pin value (0 = asserted/TX, 1 = released/RX)."""
        return self._ptt.value()

    def process_ptt(self, fault_latched, last_swr):
        """
        Detect PTT transitions and drive the RF path / attenuator relays.

        Args:
            fault_latched: bool — if True, PTT is ignored.
            last_swr:      float — last known SWR reading.

        Returns:
            True if PTT is currently active (transmitting), False otherwise.
        """
        current = self._ptt.value()   # 0 = TX active

        if current == self._ptt_last:
            return self.ptt_active   # No change

        self._ptt_last = current

        if current == 0:
            # --- TX START ---
            if fault_latched:
                return False   # Ignore PTT while faulted

            # Ensure attenuator is in if tune mode or high SWR
            if self.tune_mode or last_swr > SWR_ATTENUATE_THRESHOLD:
                self._att_relay.value(1)
                self.swr_protect = (last_swr > SWR_ATTENUATE_THRESHOLD)

            self._rf_relay.value(1)   # Amplify mode
            self.ptt_active = True

        else:
            # --- TX END ---
            self._rf_relay.value(0)   # Bypass mode

            # Release SWR protection attenuator (but not if tune mode is active)
            if self.swr_protect:
                self.swr_protect = False
                if not self.tune_mode:
                    self._att_relay.value(0)

            self.ptt_active = False

        return self.ptt_active

    # ------------------------------------------------------------------
    # SWR protection — called from Core 1
    # ------------------------------------------------------------------

    def update_swr_protection(self, swr):
        """
        Engage or release the attenuator relay based on SWR.
        Called continuously during TX.

        Args:
            swr: current SWR float
        """
        if not self.ptt_active:
            return

        if swr > SWR_ATTENUATE_THRESHOLD and not self.swr_protect:
            self._att_relay.value(1)
            self.swr_protect = True

        elif swr <= SWR_ATTENUATE_THRESHOLD and self.swr_protect and not self.tune_mode:
            self._att_relay.value(0)
            self.swr_protect = False

    # ------------------------------------------------------------------
    # Tune mode — called from Core 0
    # ------------------------------------------------------------------

    def poll_tune_button(self):
        """
        Poll tune button with debounce; toggle tune_mode on press.

        Returns:
            True if tune_mode changed on this call, False otherwise.
        """
        now     = time.ticks_ms()
        current = self._tune_btn.value()

        if current != self._tune_btn_last:
            self._tune_btn_last = current
            self._tune_btn_time = now
            return False

        # Detect falling edge after debounce window
        if current == 0 and time.ticks_diff(now, self._tune_btn_time) >= BUTTON_DEBOUNCE_MS:
            # Advance timer to prevent repeat
            self._tune_btn_time = now + 0x7FFFFFFF

            self.tune_mode = not self.tune_mode

            # Apply attenuator relay immediately
            if self.tune_mode:
                self._att_relay.value(1)
            else:
                # Only release if SWR protection is also clear
                if not self.swr_protect:
                    self._att_relay.value(0)

            return True

        if current == 1:
            self._tune_btn_time = now

        return False

    # ------------------------------------------------------------------
    # Forced relay states (used by protection / startup)
    # ------------------------------------------------------------------

    def force_bypass(self):
        """Force RF path to bypass and release attenuator (called on fault)."""
        self._rf_relay.value(0)
        self.ptt_active = False

    def all_relays_off(self):
        """De-energise both relays — called during startup initialisation."""
        self._rf_relay.value(0)
        self._att_relay.value(0)
