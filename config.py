# config.py — Pin constants, thresholds, and tuning parameters
# 50W Class AB HF Linear Amplifier — RP2040 MicroPython Firmware

# ---------------------------------------------------------------------------
# I2C bus pin assignments
# ---------------------------------------------------------------------------
I2C0_SDA = 0    # GP0 — I2C0 data  (ADS1115, MCP4725 x2)
I2C0_SCL = 1    # GP1 — I2C0 clock
I2C1_SDA = 2    # GP2 — I2C1 data  (PCF8574 LCD)
I2C1_SCL = 3    # GP3 — I2C1 clock

# ---------------------------------------------------------------------------
# 1-Wire bus
# ---------------------------------------------------------------------------
ONEWIRE_PIN = 4  # GP4 — DS18B20 (4.7kΩ pullup to 3.3V)

# ---------------------------------------------------------------------------
# Power control
# ---------------------------------------------------------------------------
PMOS_ENABLE = 5  # GP5 — PMOS gate drive via N-ch MOSFET; active LOW = drain on

# ---------------------------------------------------------------------------
# Relay outputs (active high via MOSFET/transistor)
# ---------------------------------------------------------------------------
ATTENUATOR_RELAY  = 6   # GP6
RF_PATH_RELAY     = 8   # GP8  — LOW = bypass, HIGH = amplify
LPF_40M_RELAY     = 9   # GP9
LPF_20M_RELAY     = 10  # GP10
LPF_1015M_RELAY   = 11  # GP11

# ---------------------------------------------------------------------------
# Button / control inputs (active low, internal pullup)
# ---------------------------------------------------------------------------
PTT_INPUT   = 7   # GP7  — PTT from radio; LOW = transmitting
BAND_BUTTON = 12  # GP12 — cycle band
TUNE_BUTTON = 13  # GP13 — toggle tune mode (debounced)

# ---------------------------------------------------------------------------
# Indicators
# ---------------------------------------------------------------------------
FAULT_LED = 14  # GP14 — active high fault indicator LED

# ---------------------------------------------------------------------------
# Onboard ADC channels
# ---------------------------------------------------------------------------
SUPPLY_VOLT_ADC = 26  # GP26 / ADC0 — supply voltage via resistor divider

# Supply voltage divider: 10kΩ top + 2.7kΩ bottom → ~3.05V at 13.6V
# Full-scale: ~16V → 3.3V
SUPPLY_DIVIDER_RATIO = (10.0 + 2.7) / 2.7  # ~4.704
PICO_ADC_VREF = 3.3
PICO_ADC_COUNTS = 65535  # 16-bit representation from machine.ADC (read_u16)

# ---------------------------------------------------------------------------
# I2C device addresses
# ---------------------------------------------------------------------------
ADS1115_ADDR      = 0x48
MCP4725_FET1_ADDR = 0x60  # A0 tied low
MCP4725_FET2_ADDR = 0x61  # A0 tied high
PCF8574_ADDR      = 0x27

# ---------------------------------------------------------------------------
# ADS1115 channel assignments
# ---------------------------------------------------------------------------
ADC_CH_SWR_FWD   = 0  # A0 — SWR forward voltage (PGA ±2.048V)
ADC_CH_SWR_REF   = 1  # A1 — SWR reflected voltage (PGA ±2.048V)
ADC_CH_HALL      = 2  # A2 — Hall effect current sensor (PGA ±2.048V)
ADC_CH_DRAIN_VOLT = 3  # A3 — Rectified drain voltage (PGA ±4.096V)

# ADS1115 PGA gain codes (from ads1x15 driver)
ADS1115_PGA_2V048 = 1   # ±2.048V — used for A0, A1, A2
ADS1115_PGA_4V096 = 0   # ±4.096V — used for A3

# ---------------------------------------------------------------------------
# Fault thresholds
# ---------------------------------------------------------------------------
TEMP_FAULT_C            = 60.0   # °C — over-temperature shutdown
OVERCURRENT_AMPS        = 9.0    # A  — over-current shutdown
OVERCURRENT_HALL_VOLTS  = 1.40   # V  — Hall voltage at 9A
DRAIN_OVERVOLT_V        = 35.0   # V  — drain over-voltage shutdown
SUPPLY_OVERVOLT_V       = 15.0   # V  — supply over-voltage shutdown
SUPPLY_UNDERVOLT_V      = 11.0   # V  — supply under-voltage shutdown

# ---------------------------------------------------------------------------
# SWR protection
# ---------------------------------------------------------------------------
SWR_ATTENUATE_THRESHOLD = 3.0    # SWR ratio — engage attenuator above this

# ---------------------------------------------------------------------------
# Hall effect current sensor scaling
# ---------------------------------------------------------------------------
HALL_ZERO_VOLTS    = 0.5   # V at 0A
HALL_SCALE_A_PER_V = 10.0  # A per V above zero offset (0.1V/A)

# ---------------------------------------------------------------------------
# Supply voltage reference
# ---------------------------------------------------------------------------
SUPPLY_NOMINAL_V = 13.6  # V

# ---------------------------------------------------------------------------
# Bias ramp parameters
# ---------------------------------------------------------------------------
BIAS_TARGET_COMBINED_MA_STEP1 = 500   # mA — stop FET1 ramp here
BIAS_TARGET_COMBINED_MA_STEP2 = 1000  # mA — stop FET2 ramp here
BIAS_RAMP_STEP_MV  = 10               # mV per DAC step during ramp
BIAS_RAMP_DELAY_MS = 50               # ms between steps

# MCP4725 full-scale (12-bit, 3.3V reference)
DAC_VREF = 3.3
DAC_MAX_COUNTS = 4095

# ---------------------------------------------------------------------------
# Band definitions
# ---------------------------------------------------------------------------
BANDS = ['40m', '20m', '10/15m']
BAND_RELAYS = [LPF_40M_RELAY, LPF_20M_RELAY, LPF_1015M_RELAY]

# ---------------------------------------------------------------------------
# Timing constants
# ---------------------------------------------------------------------------
DISPLAY_UPDATE_MS = 250   # ms between display refreshes (Core 0)
TEMP_POLL_MS      = 1000  # ms between temperature reads (Core 0)
BUTTON_DEBOUNCE_MS = 20   # ms debounce window for all buttons

# Startup Hall sensor check — expected idle voltage range
HALL_IDLE_MIN_V = 0.45
HALL_IDLE_MAX_V = 0.55

# Drain supply settle time after PMOS enable
PMOS_SETTLE_MS = 100
