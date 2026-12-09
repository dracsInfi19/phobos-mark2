"""Board pin maps, capabilities and USB detection heuristics.

A pin's ``caps`` drive both the wiring planner and the code linter:
digital, adc, pwm, i2c_sda, i2c_scl, spi_mosi, spi_miso, spi_sck,
uart_tx, uart_rx, input, power, ground, reset, dac.
"""

from __future__ import annotations

import re

# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

ADC2_PINS_ESP32 = {0, 2, 4, 12, 13, 14, 15, 25, 26, 27}
ADC1_PINS_ESP32 = {32, 33, 34, 35, 36, 39}
INPUT_ONLY_ESP32 = {34, 35, 36, 39}
STRAPPING_ESP32 = {0, 2, 5, 12, 15}


def _pin(pid, caps="", code=None, note=None, tags="", label=None):
    if code is None:
        m = re.match(r"^(?:D|GP)(\d+)$", pid)
        if m:
            code = int(m.group(1))
        elif re.match(r"^A\d+$", pid):
            code = pid
    return {
        "id": pid,
        "label": label or pid,
        "caps": caps.split(),
        "code": code,
        "note": note,
        "tags": tags.split(),
    }


def _esp32_gpio(n: int) -> dict:
    caps = ["digital"]
    tags = []
    note = None
    if n in INPUT_ONLY_ESP32:
        caps += ["adc", "input"]
        note = "Input only: no OUTPUT and no PWM on this pin."
    else:
        caps += ["pwm"]
        if n in ADC1_PINS_ESP32:
            caps += ["adc"]
        elif n in ADC2_PINS_ESP32:
            caps += ["adc"]
            tags += ["adc2"]
    if n in ADC2_PINS_ESP32:
        tags += ["adc2"]
    if n in (25, 26):
        caps += ["dac"]
        tags += ["dac"]
    if n in STRAPPING_ESP32:
        tags += ["strapping"]
        note = (note + " " if note else "") + "Boot strapping pin: must be at a safe level at power-up."
    if n in (1, 3):
        tags += ["serial"]
        note = (note + " " if note else "") + "UART0 is used by the USB serial monitor."
        caps += ["uart_tx" if n == 1 else "uart_rx"]
    pid = "TX0" if n == 1 else "RX0" if n == 3 else ("VP" if n == 36 else "VN" if n == 39 else f"D{n}")
    p = _pin(pid, " ".join(caps), code=n, note=note, tags=" ".join(tags))
    return p


def _esp32_headers():
    left = [("EN", None), ("VP", 36), ("VN", 39), ("D34", 34), ("D35", 35), ("D32", 32),
            ("D33", 33), ("D25", 25), ("D26", 26), ("D27", 27), ("D14", 14), ("D12", 12),
            ("D13", 13), ("GND", 0), ("VIN", -1)]
    right = [("D23", 23), ("D22", 22), ("TX0", 1), ("RX0", 3), ("D21", 21), ("D19", 19),
             ("D18", 18), ("D5", 5), ("D17", 17), ("D16", 16), ("D4", 4), ("D0", 0),
             ("D2", 2), ("D15", 15), ("GND", 0), ("3V3", -1)]
    return left, right


def _build_esp32():
    left, right = _esp32_headers()
    pins, left_ids, right_ids = {}, [], []
    for pid, gpio in left + right:
        if pid == "GND":
            pins["GND"] = _pin("GND", "ground")
        elif pid in ("VIN", "3V3"):
            pins[pid] = _pin(pid, "power", note="Power pin")
        elif pid == "EN":
            pins["EN"] = _pin("EN", "reset", note="Reset (EN) - pull LOW to reset the board")
        elif gpio is None:
            pins[pid] = _pin(pid, "digital")
        else:
            pins[pid] = _esp32_gpio(gpio)
    # Mark the default hardware buses so the planner can recognise them.
    for pid, cap in {"D21": "i2c_sda", "D22": "i2c_scl", "D23": "spi_mosi",
                     "D19": "spi_miso", "D18": "spi_sck",
                     "D17": "uart_tx", "D16": "uart_rx"}.items():
        if cap not in pins[pid]["caps"]:
            pins[pid]["caps"].append(cap)
    left_ids = [p for p, _ in left]
    right_ids = [p for p, _ in right]
    return {
        "id": "esp32-devkit-v1",
        "name": "ESP32 DevKit V1 (30-pin)",
        "short": "ESP32 DevKit",
        "mcu": "ESP32-WROOM-32",
        "family": "esp32",
        "family_label": "ESP32",
        "logic_voltage": 3.3,
        "fqbn": "esp32:esp32:esp32",
        "usb": [
            {"vid": "10C4", "pid": "EA60", "label": "CP2102 USB bridge", "ambiguous": True},
            {"vid": "1A86", "pid": "7523", "label": "CH340 USB bridge", "ambiguous": True},
            {"vid": "0403", "pid": "6001", "label": "FTDI USB bridge", "ambiguous": True},
            {"vid": "303A", "pid": "1001", "label": "Espressif native USB"},
        ],
        "groups": [
            {"name": "Left header", "pins": left_ids},
            {"name": "Right header", "pins": right_ids},
        ],
        "pins": pins,
        "rails": {
            "3V3": {"pin": "3V3", "voltage": 3.3, "max_ma": 600,
                    "note": "Onboard regulator. Do not power motors or servos from 3V3."},
            "5V": {"pin": "VIN", "voltage": 5.0, "max_ma": 500,
                   "note": "5V arrives from USB through the board. Limited current; external loads need their own supply."},
        },
        "interface": {"i2c_sda": "D21", "i2c_scl": "D22", "spi_mosi": "D23",
                      "spi_miso": "D19", "spi_sck": "D18",
                      "uart_tx": "D17", "uart_rx": "D16"},
        "builtin_led": "D2",
        "boot_note": "Hold BOOT (GPIO0) while pressing EN to force download mode if uploads fail.",
        "pin_order": left_ids + right_ids,
    }


def _build_uno():
    pins, digital, analog = {}, [], []
    for n in range(14):
        caps = ["digital"]
        if n in (3, 5, 6, 9, 10, 11):
            caps.append("pwm")
        tags, note = [], None
        if n in (0, 1):
            tags.append("serial")
            note = "USB serial port (Serial). Avoid using this pin for components."
        pins[f"D{n}"] = _pin(f"D{n}", " ".join(caps), note=note, tags=" ".join(tags))
        digital.append(f"D{n}")
    for n in range(6):
        caps = ["digital", "adc"]
        tags = []
        if n in (4, 5):
            caps.append("i2c_sda" if n == 4 else "i2c_scl")
            tags.append("i2c")
        pins[f"A{n}"] = _pin(f"A{n}", " ".join(caps), tags=" ".join(tags))
        analog.append(f"A{n}")
    for pid, caps, note in [
        ("VIN", "power", "7-12V DC input"),
        ("5V", "power", "5V from USB or regulator"),
        ("3.3V", "power", "50 mA max from the onboard regulator"),
        ("GND", "ground", None),
        ("AREF", "reset", None),
        ("RESET", "reset", None),
        ("IOREF", "power", None),
    ]:
        pins[pid] = _pin(pid, caps, note=note)
    digital += ["GND", "AREF"]
    for pid, cap in {"D11": "spi_mosi", "D12": "spi_miso", "D13": "spi_sck"}.items():
        pins[pid]["caps"].append(cap)
    return {
        "id": "arduino-uno",
        "name": "Arduino Uno R3",
        "short": "Arduino Uno",
        "mcu": "ATmega328P",
        "family": "avr",
        "family_label": "Arduino AVR",
        "logic_voltage": 5.0,
        "fqbn": "arduino:avr:uno",
        "usb": [
            {"vid": "2341", "pid": "0043", "label": "Arduino Uno R3"},
            {"vid": "2341", "pid": "0001", "label": "Arduino Uno"},
            {"vid": "2A03", "pid": "0043", "label": "Arduino Uno (arduino.org)"},
            {"vid": "1A86", "pid": "7523", "label": "CH340 clone", "ambiguous": True},
            {"vid": "10C4", "pid": "EA60", "label": "CP2102 clone", "ambiguous": True},
            {"vid": "0403", "pid": "6001", "label": "FTDI clone", "ambiguous": True},
        ],
        "groups": [
            {"name": "Digital", "pins": digital},
            {"name": "Analog", "pins": analog},
            {"name": "Power", "pins": ["VIN", "GND", "5V", "3.3V", "RESET", "IOREF"]},
        ],
        "pins": pins,
        "rails": {
            "5V": {"pin": "5V", "voltage": 5.0, "max_ma": 500,
                   "note": "USB port limits this to about 500 mA, including the board itself."},
            "3V3": {"pin": "3.3V", "voltage": 3.3, "max_ma": 50,
                    "note": "Very weak regulator, sensors only."},
        },
        "interface": {"i2c_sda": "A4", "i2c_scl": "A5", "spi_mosi": "D11",
                      "spi_miso": "D12", "spi_sck": "D13"},
        "builtin_led": "D13",
        "boot_note": "If uploads fail, try the loopback test or burn the bootloader with another programmer.",
        "pin_order": digital + analog,
    }


def _build_nano():
    pins, digital, analog = {}, [], []
    for n in range(14):
        caps = ["digital"]
        if n in (3, 5, 6, 9, 10, 11):
            caps.append("pwm")
        tags, note = [], None
        if n in (0, 1):
            tags.append("serial")
            note = "USB serial port (Serial). Avoid using this pin."
        pins[f"D{n}"] = _pin(f"D{n}", " ".join(caps), note=note, tags=" ".join(tags))
        digital.append(f"D{n}")
    for n in range(8):
        if n >= 6:
            pins[f"A{n}"] = _pin(f"A{n}", "adc", note="Analog-only pin, cannot be used as a digital pin")
        else:
            caps = ["digital", "adc"]
            if n in (4, 5):
                caps.append("i2c_sda" if n == 4 else "i2c_scl")
            pins[f"A{n}"] = _pin(f"A{n}", " ".join(caps))
        analog.append(f"A{n}")
    for pid, caps, note in [
        ("VIN", "power", "7-12V DC input"),
        ("5V", "power", None),
        ("3.3V", "power", "50 mA max"),
        ("GND", "ground", None),
        ("RESET", "reset", None),
    ]:
        pins[pid] = _pin(pid, caps, note=note)
    for pid, cap in {"D11": "spi_mosi", "D12": "spi_miso", "D13": "spi_sck"}.items():
        pins[pid]["caps"].append(cap)
    return {
        "id": "arduino-nano",
        "name": "Arduino Nano (classic)",
        "short": "Arduino Nano",
        "mcu": "ATmega328P",
        "family": "avr",
        "family_label": "Arduino AVR",
        "logic_voltage": 5.0,
        "fqbn": "arduino:avr:nano",
        "usb": [
            {"vid": "0403", "pid": "6001", "label": "FTDI", "ambiguous": True},
            {"vid": "1A86", "pid": "7523", "label": "CH340 clone", "ambiguous": True},
            {"vid": "2341", "pid": "0043", "label": "Arduino Nano clone", "ambiguous": True},
        ],
        "groups": [
            {"name": "Digital", "pins": digital},
            {"name": "Analog", "pins": analog},
            {"name": "Power", "pins": ["VIN", "GND", "5V", "3.3V", "RESET"]},
        ],
        "pins": pins,
        "rails": {
            "5V": {"pin": "5V", "voltage": 5.0, "max_ma": 500, "note": "From USB."},
            "3V3": {"pin": "3.3V", "voltage": 3.3, "max_ma": 50, "note": "Sensors only."},
        },
        "interface": {"i2c_sda": "A4", "i2c_scl": "A5", "spi_mosi": "D11",
                      "spi_miso": "D12", "spi_sck": "D13"},
        "builtin_led": "D13",
        "boot_note": "Many Nano clones use the old bootloader: select Tools > Processor > ATmega328P (Old Bootloader).",
        "pin_order": digital + analog,
    }


def _build_mega():
    pins = {}
    digital = []
    pwm = {2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 44, 45, 46}
    serial_pairs = {0: "USB serial", 1: "USB serial", 14: "Serial3", 15: "Serial3",
                    16: "Serial2", 17: "Serial2", 18: "Serial1", 19: "Serial1"}
    for n in range(54):
        caps = ["digital"]
        tags = []
        if n in pwm:
            caps.append("pwm")
        if n in serial_pairs:
            tags.append("serial")
        if n in (20, 21):
            caps.append("i2c_sda" if n == 20 else "i2c_scl")
        if n in (50, 51, 52):
            caps.append({50: "spi_miso", 51: "spi_mosi", 52: "spi_sck"}[n])
        note = f"Hardware UART used by {serial_pairs[n]}" if n in serial_pairs else None
        pins[f"D{n}"] = _pin(f"D{n}", " ".join(caps), note=note, tags=" ".join(tags))
        digital.append(f"D{n}")
    analog = []
    for n in range(16):
        pins[f"A{n}"] = _pin(f"A{n}", "digital adc")
        analog.append(f"A{n}")
    for pid, caps, note in [
        ("VIN", "power", "7-12V DC input"), ("5V", "power", "From USB or regulator"),
        ("3.3V", "power", "50 mA max"), ("GND", "ground", None), ("RESET", "reset", None),
    ]:
        pins[pid] = _pin(pid, caps, note=note)
    for pid, cap in {"D20": "i2c_sda", "D21": "i2c_scl", "D50": "spi_miso",
                     "D51": "spi_mosi", "D52": "spi_sck",
                     "D18": "uart_tx", "D19": "uart_rx"}.items():
        if cap not in pins[pid]["caps"]:
            pins[pid]["caps"].append(cap)
    groups = [
        {"name": "Digital 2-13", "pins": [f"D{n}" for n in range(2, 14)]},
        {"name": "Digital 14-29", "pins": [f"D{n}" for n in range(14, 30)]},
        {"name": "Digital 30-53", "pins": [f"D{n}" for n in range(30, 54)]},
        {"name": "Analog A0-A15", "pins": analog},
        {"name": "Power", "pins": ["VIN", "GND", "5V", "3.3V", "RESET"]},
    ]
    return {
        "id": "arduino-mega",
        "name": "Arduino Mega 2560",
        "short": "Arduino Mega",
        "mcu": "ATmega2560",
        "family": "avr",
        "family_label": "Arduino AVR",
        "logic_voltage": 5.0,
        "fqbn": "arduino:avr:mega",
        "usb": [
            {"vid": "2341", "pid": "0010", "label": "Arduino Mega 2560"},
            {"vid": "2341", "pid": "0042", "label": "Arduino Mega 2560 R3"},
            {"vid": "1A86", "pid": "7523", "label": "CH340 clone", "ambiguous": True},
        ],
        "groups": groups,
        "pins": pins,
        "rails": {
            "5V": {"pin": "5V", "voltage": 5.0, "max_ma": 500, "note": "From USB."},
            "3V3": {"pin": "3.3V", "voltage": 3.3, "max_ma": 50, "note": "Sensors only."},
        },
        "interface": {"i2c_sda": "D20", "i2c_scl": "D21", "spi_mosi": "D51",
                      "spi_miso": "D50", "spi_sck": "D52",
                      "uart_tx": "D18", "uart_rx": "D19"},
        "builtin_led": "D13",
        "boot_note": "Serial1 on D18/D19 is free for GPS/Bluetooth.",
        "pin_order": digital + analog,
    }


def _build_nodemcu():
    mapping = [("D0", 16), ("D1", 5), ("D2", 4), ("D3", 0), ("D4", 2),
               ("D5", 14), ("D6", 12), ("D7", 13), ("D8", 15)]
    pins, gpio_ids = {}, []
    for pid, gpio in mapping:
        caps = ["digital"]
        # GPIO16 has no PWM; GPIO0/2/15 are boot strapping pins.
        if gpio != 16:
            caps.append("pwm")
        tags = []
        note = None
        if gpio in (0, 2, 15):
            tags.append("strapping")
            note = "Boot strapping pin: must be at the right level at power-up."
        if pid in ("D1", "D2"):
            caps.append("i2c_scl" if pid == "D1" else "i2c_sda")
        if pid in ("D5", "D6", "D7"):
            caps.append({"D5": "spi_sck", "D6": "spi_miso", "D7": "spi_mosi"}[pid])
        if pid == "D4":
            note = (note + " " if note else "") + "Onboard LED on D4 is active LOW."
        if pid == "D0":
            note = "GPIO16: no PWM and no interrupt support."
        pins[pid] = _pin(pid, " ".join(caps), code=gpio, note=note, tags=" ".join(tags))
        gpio_ids.append(pid)
    pins["A0"] = _pin("A0", "adc", note="Analog input only (0-1.0V on the bare chip, 0-3.3V on most boards)")
    pins["RX"] = _pin("RX", "digital uart_rx", code=3, note="UART0 RX used by USB serial", tags="serial")
    pins["TX"] = _pin("TX", "digital uart_tx", code=1, note="UART0 TX used by USB serial", tags="serial")
    for pid, caps, note in [("3V3", "power", "600 mA max"), ("VIN", "power", "5V from USB"),
                            ("GND", "ground", None), ("RST", "reset", None), ("EN", "reset", None)]:
        pins[pid] = _pin(pid, caps, note=note)
    return {
        "id": "nodemcu-esp8266",
        "name": "NodeMCU ESP8266 (ESP-12E)",
        "short": "NodeMCU",
        "mcu": "ESP8266EX",
        "family": "esp8266",
        "family_label": "ESP8266",
        "logic_voltage": 3.3,
        "fqbn": "esp8266:esp8266:nodemcuv2",
        "usb": [
            {"vid": "1A86", "pid": "7523", "label": "CH340 USB bridge", "ambiguous": True},
            {"vid": "10C4", "pid": "EA60", "label": "CP2102 USB bridge", "ambiguous": True},
            {"vid": "0403", "pid": "6001", "label": "FTDI USB bridge", "ambiguous": True},
        ],
        "groups": [
            {"name": "GPIO header", "pins": gpio_ids},
            {"name": "Analog + UART", "pins": ["A0", "TX", "RX"]},
            {"name": "Power", "pins": ["3V3", "VIN", "GND", "RST", "EN"]},
        ],
        "pins": pins,
        "rails": {
            "3V3": {"pin": "3V3", "voltage": 3.3, "max_ma": 500,
                    "note": "Onboard regulator. Servos and motors need their own supply."},
            "5V": {"pin": "VIN", "voltage": 5.0, "max_ma": 500,
                   "note": "5V from USB. Do not feed 5V here while USB is connected."},
        },
        "interface": {"i2c_sda": "D2", "i2c_scl": "D1", "spi_mosi": "D7",
                      "spi_miso": "D6", "spi_sck": "D5"},
        "builtin_led": "D4",
        "boot_note": "Hold FLASH (GPIO0) while resetting to enter the bootloader.",
        "pin_order": gpio_ids,
    }


def _build_pico():
    pins = {}
    gpio_ids, analog_ids = [], []
    for n in list(range(23)) + [26, 27, 28]:
        caps = ["digital", "pwm"]
        tags = []
        if n in (26, 27, 28):
            caps.append("adc")
            analog_ids.append(f"GP{n}")
        if n in (4, 5):
            caps.append("i2c_sda" if n == 4 else "i2c_scl")
        if n in (16, 19):
            caps.append("spi_miso" if n == 16 else "spi_mosi")
        if n == 18:
            caps.append("spi_sck")
        if n == 0:
            caps.append("uart_tx")
            tags.append("uart0")
        if n == 1:
            caps.append("uart_rx")
            tags.append("uart0")
        pins[f"GP{n}"] = _pin(f"GP{n}", " ".join(caps), tags=" ".join(tags))
        gpio_ids.append(f"GP{n}")
    for pid, caps, note in [("3V3", "power", "300 mA max from the onboard regulator"),
                            ("VBUS", "power", "5V from USB"), ("VSYS", "power", "2-5V input"),
                            ("GND", "ground", None), ("RUN", "reset", None)]:
        pins[pid] = _pin(pid, caps, note=note)
    return {
        "id": "raspberry-pi-pico",
        "name": "Raspberry Pi Pico / Pico W",
        "short": "Pico",
        "mcu": "RP2040",
        "family": "rp2040",
        "family_label": "RP2040",
        "logic_voltage": 3.3,
        "fqbn": "rp2040:rp2040:rpipico",
        "usb": [
            {"vid": "2E8A", "pid": "000A", "label": "Raspberry Pi Pico (USB CDC)"},
            {"vid": "2E8A", "pid": "0003", "label": "RP2040 bootloader (UF2)"},
        ],
        "groups": [
            {"name": "GPIO 0-15", "pins": [f"GP{n}" for n in range(16)]},
            {"name": "GPIO 16-22", "pins": [f"GP{n}" for n in range(16, 23)]},
            {"name": "GPIO 26-28 (ADC)", "pins": analog_ids},
            {"name": "Power", "pins": ["VBUS", "VSYS", "3V3", "GND", "RUN"]},
        ],
        "pins": pins,
        "rails": {
            "3V3": {"pin": "3V3", "voltage": 3.3, "max_ma": 300,
                    "note": "From the onboard SMPS. Motors need a separate supply."},
            "5V": {"pin": "VBUS", "voltage": 5.0, "max_ma": 500, "note": "5V from USB."},
        },
        "interface": {"i2c_sda": "GP4", "i2c_scl": "GP5", "spi_mosi": "GP19",
                      "spi_miso": "GP16", "spi_sck": "GP18",
                      "uart_tx": "GP0", "uart_rx": "GP1"},
        "builtin_led": None,
        "boot_note": "Hold BOOTSEL while plugging in USB to get the RPI-RP2 drive for UF2 uploads.",
        "pin_order": gpio_ids,
    }


BOARDS = [_build_esp32(), _build_uno(), _build_nodemcu(), _build_nano(),
          _build_mega(), _build_pico()]
BOARDS_BY_ID = {b["id"]: b for b in BOARDS}


def get_board(board_id: str):
    return BOARDS_BY_ID.get(board_id)


def resolve_pin(board: dict, token: str):
    """Resolve a pin token used in code/pin mode to a board pin id."""
    if token is None:
        return None
    t = str(token).strip().strip('"').strip("'")
    if not t:
        return None
    t = t.replace(" ", "")
    if t == "LED_BUILTIN":
        return board.get("builtin_led")
    # direct id match (D4, A0, GP5, 3V3 ...)
    if t in board["pins"]:
        return t
    # numeric GPIO / Arduino pin number
    if t.isdigit():
        num = int(t)
        for pid, info in board["pins"].items():
            if info.get("code") == num:
                return pid
    # analog names
    if re.match(r"^A\d+$", t) and t in board["pins"]:
        return t
    return None


def pin_by_code(board: dict, number: int):
    for pid, info in board["pins"].items():
        if info.get("code") == number:
            return pid
    return None


def detect_candidates(port: dict):
    """Score boards for a serial port description.

    Cheap USB-serial bridges (CH340, CP2102, FTDI) are used by many different
    boards, so those matches stay ambiguous on purpose. The UI lets the
    student confirm which board they actually have.
    """
    vid = (port.get("vid") or "").upper()
    pid = (port.get("pid") or "").upper()
    desc = " ".join(str(port.get(k) or "") for k in ("description", "manufacturer", "product"))
    low = desc.lower()
    out = []

    for board in BOARDS:
        score = 0.0
        reason = None
        for entry in board["usb"]:
            if entry["vid"] == vid and entry["pid"] == pid:
                if entry.get("ambiguous"):
                    score = max(score, 0.45)
                    reason = f"{entry['label']} (shared by several boards)"
                else:
                    score = max(score, 0.9)
                    reason = entry["label"]
        keyword_hits = {
            "arduino-uno": ["uno", "arduino uno"],
            "arduino-nano": ["nano"],
            "arduino-mega": ["mega", "2560"],
            "esp32-devkit-v1": ["esp32", "wroom", "devkit"],
            "nodemcu-esp8266": ["nodemcu", "esp8266", "esp-12"],
            "raspberry-pi-pico": ["pico", "rp2040", "rp2", "raspberry"],
        }[board["id"]]
        for kw in keyword_hits:
            if kw in low:
                score = max(score, 0.95)
                reason = f'USB description mentions "{kw}"'
                break
        if score > 0:
            out.append({
                "board_id": board["id"],
                "name": board["name"],
                "confidence": round(min(score, 0.97), 2),
                "reason": reason,
            })
    out.sort(key=lambda x: -x["confidence"])
    return out[:4]


def family_for(board_id: str | None):
    b = get_board(board_id) if board_id else None
    return b["family"] if b else None


# Common USB IDs used by "device not recognised" troubleshooting.
SERIAL_BRIDGES = {
    ("1A86", "7523"): "CH340/CH341 (needs the WCH driver on Windows 10/11)",
    ("10C4", "EA60"): "CP2102 (needs the Silicon Labs CP210x driver)",
    ("0403", "6001"): "FTDI FT232 (driver is built into Windows)",
    ("2341", "0043"): "Arduino Uno R3 (official)",
    ("2E8A", "000A"): "Raspberry Pi Pico (no driver needed)",
}
