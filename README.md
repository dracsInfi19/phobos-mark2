# Phobos Mark 2

**A local IoT project debugger for engineering students.** Connect an Arduino, ESP32,
ESP8266/NodeMCU or Raspberry Pi Pico, and Phobos helps you find wrong pins,
voltage and power mistakes, missing libraries, upload failures, garbled serial output,
and whether the board or a component is actually damaged.

Everything runs on your own laptop at `http://127.0.0.1:8765`. No account, no cloud,
nothing is uploaded anywhere. An optional read-only demo can also be deployed to Vercel
(see below), but live USB debugging always needs the local app.

| | |
| --- | --- |
| Version | 0.2.0 |
| Backend | Python 3.10+, FastAPI, uvicorn, pyserial |
| Frontend | Vanilla JavaScript, no build step |
| Tests | `python tests/selftest.py` (offline) |

Documentation: [Architecture](docs/ARCHITECTURE.md) | [REST and WebSocket API](docs/API.md) | [Extending the knowledge base](docs/EXTENDING.md) | [Changelog](CHANGELOG.md)

---

## Quick start

Requirements: **Python 3.10+** (tested on 3.14), a Chromium/Firefox browser, and a USB
cable that carries data (many cheap cables are charge-only).

```powershell
# 1. install the Python packages (once)
python -m pip install -r requirements.txt

# 2. start the app
python app.py
```

The browser opens automatically. If port 8765 is busy, the launcher picks a free port
and prints the address. Stop the server with `Ctrl+C`.

Optional: install [arduino-cli](https://arduino.github.io/arduino-cli/latest/installation/)
to compile and upload sketches from the browser. Without it, every other feature still
works.

---

## Deploy the demo on Vercel

The project ships with a Vercel entrypoint (`app.py`) and `vercel.json`, so you can
import the repository at [vercel.com/new](https://vercel.com/new) or run `vercel` from
the project folder. No environment variables are required.

**Important:** a Vercel deployment is a **read-only hosted demo**, not a replacement for
the local app. Serverless functions have no USB port, so the following work:

- wiring and power checks (Setup Check)
- static sketch lint and paste-an-error decoding (Code Doctor)
- pasted serial log diagnosis
- Library Guide and Board Health

These need the local app and are disabled with a clear banner in the cloud:

- live serial monitor over USB
- listing COM ports
- one-click compile / upload (also needs arduino-cli)

Phobos detects Vercel through the `VERCEL` environment variable and switches to this
demo mode automatically. Set `PHOBOS_CLOUD=1` to force demo mode locally for testing.

---

## What it does

### 1. Setup Check - wiring, pins and power
Pick your board and the components you connected. Phobos assigns every signal
to a real pin and validates the result:

- pin capabilities (digital, ADC, PWM, I2C, SPI, UART, input-only, DAC)
- **5 V signals into 3.3 V boards** (HC-SR04 echo, MQ-2 output, 5 V logic modules)
- **3.3 V-only parts on 5 V boards** (RC522, nRF24L01, SIM800L)
- **rail current budget** (servos, relays, LED strips, motors vs. the board's regulator)
- boot strapping pins, serial/UART0 pins, ESP32 ADC2 + Wi-Fi conflict
- I2C address clashes (for example MPU6050 and DS3231 both at `0x68`)
- missing common ground and components that need their own supply
- shared I2C/SPI buses and UART count

Every issue is written in plain language with a concrete fix. You can override any
assigned pin from a drop-down and the plan is re-checked instantly. The **Download
report** button saves a Markdown wiring report for your project documentation.

### 2. Serial Doctor - live diagnosis
Open the COM port at the sketch's baud rate and watch the log. Every line is checked
against 45 known failure signatures:

- ESP32 brownout, Guru Meditation / core panic, watchdog resets, invalid header,
  failed uploads, MD5 mismatches, PSRAM mismatch, flash errors
- ESP8266 watchdog and fatal exceptions
- AVR `not in sync`, missing bootloader, wrong device signature, low SRAM
- port busy / access denied, missing CH340/CP210x drivers, USB not recognised
- sensor failures (DHT, BMP280, MPU6050, SSD1306, SD, RC522, nRF24L01)
- Wi-Fi connection failures

It also detects **boot loops**, **garbled output** (baud mismatch) and a **silent board**
(after 6 seconds with no output). Each alert explains the likely cause and lists the
fixes in order.

### 3. Code Doctor - sketch lint + upload errors
Paste a `.ino` file and get static checks without any hardware:

- library used without its `#include` (DHT, Servo, Wire, SPI, WiFi, SD, OLED, MPU6050...)
- `Serial.print()` without `Serial.begin()`
- `delay()`-heavy code, `while(1)` freezes, `String` heap fragmentation
- input-only pins used as outputs, non-PWM pins driven with `analogWrite()`,
  non-ADC pins read with `analogRead()`, ESP32 ADC2 pins used with Wi-Fi
- boot strapping and USB-serial pins
- baud mismatch between `Serial.begin()` and the monitor
- missing `setup()` / `loop()`, assignment inside `if()`, empty Wi-Fi credentials

Paste a **compile or upload error** and it decodes the first real cause instead of the
generic `exit status 1` line. If arduino-cli is installed you can also **Compile** or
**Compile & upload** directly from this tab, with decoded errors.

### 4. Library Guide
Exact Arduino Library Manager names, authors, dependencies (Unified Sensor, BusIO, GFX)
and a copy-ready PlatformIO `lib_deps` line for every supported component, plus that
component's most common beginner mistakes.

### 5. Board Health - guided triage
A decision tree for "my board does not work": not detected, driver problems, upload
failures, boot mode, blank or garbled serial, random resets, dead sensors, and how to
tell a damaged board from a wiring problem. Ends with a likely cause and ordered steps.

### 6. Dashboard
Detected serial ports with a best-guess board, arduino-cli status, quick links to the
six most common student problems, and live counts from the knowledge base.

---

## Supported hardware

**Boards:** Arduino Uno R3, Arduino Nano (classic), Arduino Mega 2560, ESP32 DevKit V1
(30-pin), NodeMCU ESP8266 (ESP-12E), Raspberry Pi Pico / Pico W.

Pin maps include capabilities, notes, header layout, logic voltage, default I2C/SPI/UART
pins, onboard LED and the board's boot-mode trick.

**Components (28):** DHT11, DHT22/AM2302, DS18B20, BMP280, MPU6050, DS3231, HC-SR04,
HC-SR501 PIR, capacitive soil moisture, MQ-2, LDR module, VS1838B IR receiver, push
button, potentiometer, RC522 RFID, nRF24L01+, microSD module, SSD1306 OLED, LCD1602 I2C,
SG90/MG90S servo, relay module, buzzer, WS2812B strip, LED, HC-05/HC-06, SIM800L,
28BYJ-48 + ULN2003, NEO-6M GPS.

Each component carries: supply range, per-signal direction and voltage, pull-up
requirements, I2C address, external-supply notes, libraries and common mistakes.

---

## How honest is the diagnosis?

Important limitation: **the laptop cannot see your breadboard.** There is no pin sensing
over USB. Phobos combines three sources of evidence:

1. **Board pin maps** - what each pin can electrically do.
2. **Component signal models** - what each module needs (voltage, current, bus, address).
3. **Real serial logs and compile output** - what the board actually reports.

So wiring results mean "this combination is electrically wrong / risky / valid",
not "I measured your wires". Serial rules fire on real text from the board. Code checks
are static. The health tree is expert guidance, not a multimeter. When in doubt, the app
tells you the next measurement to take.

---

## Optional: arduino-cli setup

Phobos finds arduino-cli automatically, including the copy bundled with the
Arduino IDE 2.x on Windows. To install it separately:

```powershell
winget install --id ArduinoSA.CLI -e
```

Then install the core for your board once:

```powershell
arduino-cli core install arduino:avr        # Uno, Nano, Mega
arduino-cli core install esp32:esp32        # ESP32
arduino-cli core install esp8266:esp8266    # NodeMCU
arduino-cli core install rp2040:rp2040      # Pico (Earle Philhower core)
```

Sketch libraries are not installed automatically. Use the Library Guide for names, then
`arduino-cli lib install "DHT sensor library"` or the Arduino IDE Library Manager.

> On AVR boards close the Serial Monitor before uploading: only one program can own the
> COM port. Phobos releases the port when you leave the Serial tab.

---

## Safety notes

- **Disconnect USB and external power before rewiring.**
- Never feed 5 V into a 3.3 V-only module (RC522, nRF24L01, SIM800L, bare sensors).
- Use a 1k/2k divider or level shifter for 5 V signals into ESP32/ESP8266/Pico.
- Power servos, relays, motors and LED strips from a **separate supply with a shared
  ground**. Do not run them from the board's 5 V or 3V3 pin.
- Never switch mains voltage on a breadboard.
- A hot regulator or a USB port that shuts down means the load is too big - stop.

---

## Project layout

```
app.py                     launcher + Vercel entrypoint (exports the FastAPI app)
vercel.json                Vercel function config (maxDuration, bundled files)
requirements.txt           fastapi, uvicorn, pyserial
CHANGELOG.md               release history
docs/
  ARCHITECTURE.md          module responsibilities and data flow
  API.md                   REST endpoints and WebSocket protocol
  EXTENDING.md             adding boards, components and rules
backend/
  main.py                  FastAPI routes, serial websocket, static frontend
  boards.py                board pin maps, capabilities, USB detection
  wiring.py                pin planner + electrical validator + Markdown report
  rules.py                 serial log engine + static code linter
  serial_manager.py        port listing, live reader thread, websocket broadcast
  toolbox.py               optional arduino-cli compile/upload
  data_store.py            JSON knowledge-base loader
data/
  components.json          28 components with signals, libraries, mistakes
  rules.json               45 serial/upload rules
  code_rules.json          18 static code rules
  health.json              guided triage decision tree
frontend/
  index.html, styles.css, views.css
  js/core.js               shared state, API helpers, dashboard
  js/setup.js              wiring UI, pin map, overrides, report download
  js/serial.js             terminal, websocket session, live issue cards
  js/code.js               lint UI, error decoder, build/upload
  js/library.js            library guide
  js/health.js             triage wizard
  js/boot.js               startup
samples/                   example logs, errors and a buggy sketch
tests/selftest.py          51 offline checks + optional real compile
```

---

## Tests

```powershell
python tests/selftest.py            # fast, offline
python tests/selftest.py --compile  # also builds Uno Blink with arduino-cli
```

The suite checks knowledge-base integrity, log diagnosis (brownout, panic, upload
failures, boot loops, garbage), code lint rules, wiring warnings for several board +
component combinations, pin overrides, report generation and the health tree links.

---

## Troubleshooting the app

- **No serial port listed** - try another USB cable (data-capable), plug directly into
  the laptop, and install the CH340 or CP210x driver. Most cheap boards use a clone
  USB-serial chip.
- **"Port is busy"** - close the Arduino Serial Monitor, other IDE windows, PuTTY or any
  Python script using the port, then reconnect.
- **UI looks stale after an update** - hard-refresh the browser (`Ctrl+F5`). The server
  caches nothing, but the browser does.
- **arduino-cli not found** - install it as shown above, or keep using the static checks
  and serial diagnosis. Restart `app.py` after installing.
- **Wrong board detected** - USB-serial bridges are shared between boards. Pick the
  board manually in the toolbar; detection is a hint, not a guarantee.

---

## Privacy

In the local app all processing happens on your machine. The server binds to `127.0.0.1`
only, logs stay in memory, and reports are downloaded as files by your browser. Nothing
leaves the machine.

The optional Vercel demo receives only the text you paste into the wiring, code or log
forms. It keeps nothing: every request is handled in memory and discarded. It never gets
access to a USB device.
