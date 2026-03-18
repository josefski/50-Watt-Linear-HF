# main.py — Entry point, startup sequence, dual-core task launch, main loop
# 50W Class AB HF Linear Amplifier — RP2040 MicroPython Firmware

import time
import _thread
from machine import Pin, I2C

import config
from adc_monitor  import ADS1115, SupplyMonitor
from bias         import BiasController
from protection   import ProtectionManager, FAULT_NONE
from display      import DisplayManager
from band         import BandController
from keying       import KeyingController
from swr          import SWRMonitor
from temp         import TempSensor

# ---------------------------------------------------------------------------
# Shared state between cores (simple globals — RP2040 word access is atomic)
# ---------------------------------------------------------------------------
_shared_swr       = 1.0
_shared_power     = 0.0
_shared_ptt       = False
_core1_running    = False
_core1_lock       = _thread.allocate_lock()


# ===========================================================================
# Startup sequence
# ===========================================================================

def startup():
    """
    Perform the full startup sequence described in the firmware specification.
    Returns a tuple of initialised objects needed by the main loop, or halts
    on fatal fault.
    """

    # ------------------------------------------------------------------
    # Step 1: Initialise all GPIOs
    # ------------------------------------------------------------------
    # All relay outputs LOW at import time (Pin objects created inside modules).
    # PMOS gate is driven HIGH (drain supply OFF) by ProtectionManager.__init__
    # but we need the supply monitor and bias controller first.

    # ------------------------------------------------------------------
    # Step 2: Initialise I2C buses
    # ------------------------------------------------------------------
    i2c0 = I2C(0, sda=Pin(config.I2C0_SDA), scl=Pin(config.I2C0_SCL), freq=400_000)
    i2c1 = I2C(1, sda=Pin(config.I2C1_SDA), scl=Pin(config.I2C1_SCL), freq=400_000)

    # ------------------------------------------------------------------
    # Step 3: Initialise MCP4725 DACs — both outputs to 0V
    # ------------------------------------------------------------------
    ads     = ADS1115(i2c0)
    supply  = SupplyMonitor()

    # Bias controller needs ads for Hall sensor reads during ramp
    bias    = BiasController(i2c0, ads)
    bias.init()   # DACs → 0V

    # ------------------------------------------------------------------
    # Step 4: Initialise ADS1115 (already instantiated above)
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Step 5: Initialise PCF8574 LCD
    # ------------------------------------------------------------------
    disp = DisplayManager(i2c1)
    disp.show_init()

    # ------------------------------------------------------------------
    # Step 6: Read temperature — abort if >60°C
    # ------------------------------------------------------------------
    try:
        temp_sensor = TempSensor()
        temp_c      = temp_sensor.read_blocking()
    except RuntimeError as e:
        disp.show_message("TEMP SENSOR ERR", str(e)[:16])
        _halt()

    if temp_c is not None and temp_c > config.TEMP_FAULT_C:
        disp.show_over_temp_abort(temp_c)
        _halt()

    # ------------------------------------------------------------------
    # Step 7: Check supply voltage
    # ------------------------------------------------------------------
    supply_v = supply.read_voltage()
    if supply_v > config.SUPPLY_OVERVOLT_V:
        disp.show_supply_fault_abort(supply_v, high=True)
        _halt()
    if supply_v < config.SUPPLY_UNDERVOLT_V:
        disp.show_supply_fault_abort(supply_v, high=False)
        _halt()

    # ------------------------------------------------------------------
    # Instantiate protection manager (drives PMOS_ENABLE pin)
    # ------------------------------------------------------------------
    prot = ProtectionManager(ads, supply, bias)

    # ------------------------------------------------------------------
    # Step 8: Enable drain supply — PMOS gate LOW
    # ------------------------------------------------------------------
    prot.enable_drain()

    # ------------------------------------------------------------------
    # Step 9: Wait 100ms, confirm Hall sensor reads ~0A
    # ------------------------------------------------------------------
    time.sleep_ms(config.PMOS_SETTLE_MS)
    v_hall = ads.read_hall_volts()
    if not (config.HALL_IDLE_MIN_V <= v_hall <= config.HALL_IDLE_MAX_V):
        disp.show_message("DRAIN CHECK FAIL",
                          "HALL={:.3f}V".format(v_hall))
        prot.disable_drain()
        _halt()

    # ------------------------------------------------------------------
    # Steps 10–11: Bias ramp FET1, then FET2
    # ------------------------------------------------------------------
    disp.show_message("BIAS RAMP FET1", "")
    try:
        fet1_counts = bias.ramp_fet1()
    except RuntimeError as e:
        disp.show_bias_error("FET1:" + str(e)[:10])
        prot.disable_drain()
        _halt()

    disp.show_message("BIAS RAMP FET2", "")
    try:
        fet2_counts = bias.ramp_fet2()
    except RuntimeError as e:
        disp.show_bias_error("FET2:" + str(e)[:10])
        prot.disable_drain()
        _halt()

    # Log bias DAC values (could optionally save to flash here)
    print("FET1 bias counts={} ({:.0f}mV)".format(
        fet1_counts, (fet1_counts / config.DAC_MAX_COUNTS) * config.DAC_VREF * 1000))
    print("FET2 bias counts={} ({:.0f}mV)".format(
        fet2_counts, (fet2_counts / config.DAC_MAX_COUNTS) * config.DAC_VREF * 1000))

    # ------------------------------------------------------------------
    # Step 13: Show ready screen
    # ------------------------------------------------------------------
    band_ctrl = BandController()
    keying    = KeyingController()
    swr_mon   = SWRMonitor(ads)

    # Trigger first async temp conversion for the main loop
    temp_sensor.trigger_conversion()

    disp.show_ready(band_ctrl.band, supply.read_voltage(), temp_c)
    time.sleep_ms(1000)

    return ads, supply, bias, prot, disp, band_ctrl, keying, swr_mon, temp_sensor


def _halt():
    """Infinite halt loop — reached only on unrecoverable startup fault."""
    while True:
        time.sleep_ms(500)


# ===========================================================================
# Core 1 — fast protection and SWR monitoring loop
# ===========================================================================

def core1_task(prot, keying, swr_mon):
    """
    Runs on Core 1.  Handles time-critical monitoring:
      - SWR monitoring (continuous during TX)
      - Drain voltage fault detection
      - Over-current fault detection
      - PTT input response and RF relay control
      - Attenuator relay (SWR protection path)
      - PMOS fault shutoff execution
    """
    global _shared_swr, _shared_power, _shared_ptt

    while True:
        # --- Abort immediately if already faulted ---
        if prot.fault_latched:
            time.sleep_ms(10)
            continue

        # --- Fast fault checks ---
        prot.check_overcurrent()
        if prot.fault_latched:
            keying.force_bypass()
            continue

        prot.check_drain_voltage()
        if prot.fault_latched:
            keying.force_bypass()
            continue

        # --- PTT processing ---
        with _core1_lock:
            last_swr = _shared_swr

        ptt_now = keying.process_ptt(prot.fault_latched, last_swr)

        with _core1_lock:
            _shared_ptt = ptt_now

        # --- SWR monitoring during TX ---
        if ptt_now:
            swr, power = swr_mon.update()
            keying.update_swr_protection(swr)
            with _core1_lock:
                _shared_swr   = swr
                _shared_power = power
        else:
            swr_mon.reset()
            with _core1_lock:
                _shared_swr   = 1.0
                _shared_power = 0.0


# ===========================================================================
# Core 0 — main loop (housekeeping / display / band / temp / supply)
# ===========================================================================

def main():
    global _core1_running

    # Run startup sequence
    ads, supply, bias, prot, disp, band_ctrl, keying, swr_mon, temp_sensor = startup()

    # ------------------------------------------------------------------
    # Step 12: Launch Core 1 protection loop
    # ------------------------------------------------------------------
    _thread.start_new_thread(core1_task, (prot, keying, swr_mon))
    _core1_running = True

    # ------------------------------------------------------------------
    # Main loop timing
    # ------------------------------------------------------------------
    last_display_ms  = time.ticks_ms()
    last_temp_ms     = time.ticks_ms()
    last_supply_ms   = time.ticks_ms()
    temp_c           = temp_sensor.last_temperature_c()

    while True:
        now = time.ticks_ms()

        # ------------------------------------------------------------------
        # Temperature monitoring (async, every TEMP_POLL_MS)
        # ------------------------------------------------------------------
        if time.ticks_diff(now, last_temp_ms) >= config.TEMP_POLL_MS:
            last_temp_ms = now
            if temp_sensor.is_ready():
                new_temp = temp_sensor.read_temperature_c()
                if new_temp is not None:
                    temp_c = new_temp
                    # Check fault
                    if not prot.fault_latched:
                        prot.check_temperature(temp_c)
            # Always re-trigger conversion so the next poll has a fresh result
            temp_sensor.trigger_conversion()

        # ------------------------------------------------------------------
        # Supply voltage monitoring (piggybacked on display tick)
        # ------------------------------------------------------------------
        if time.ticks_diff(now, last_supply_ms) >= config.DISPLAY_UPDATE_MS:
            last_supply_ms = now
            if not prot.fault_latched:
                prot.check_supply_voltage()

        # ------------------------------------------------------------------
        # Band button polling (inhibited during TX)
        # ------------------------------------------------------------------
        with _core1_lock:
            ptt_now = _shared_ptt

        band_ctrl.poll(ptt_active=ptt_now)

        # ------------------------------------------------------------------
        # Tune button polling
        # ------------------------------------------------------------------
        keying.poll_tune_button()

        # ------------------------------------------------------------------
        # Display update (every DISPLAY_UPDATE_MS)
        # ------------------------------------------------------------------
        if time.ticks_diff(now, last_display_ms) >= config.DISPLAY_UPDATE_MS:
            last_display_ms = now

            with _core1_lock:
                swr   = _shared_swr
                power = _shared_power
                ptt   = _shared_ptt

            if prot.fault_latched:
                disp.show_fault(prot, temp_c)

            elif ptt:
                disp.show_tx(
                    band_ctrl.band,
                    power,
                    swr,
                    tune_mode=keying.tune_mode,
                    high_swr=keying.swr_protect,
                )

            else:
                supply_v = supply.read_voltage()
                disp.show_idle(band_ctrl.band, supply_v, swr if swr > 1.0 else None)

        # Yield to allow Core 1 to run (MicroPython cooperative hint)
        time.sleep_ms(1)


# ===========================================================================
# Entry point
# ===========================================================================

if __name__ == "__main__":
    main()
