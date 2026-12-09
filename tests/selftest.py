"""Phobos self-test suite.

Run from the project root:

    python tests/selftest.py
    python tests/selftest.py --compile   # also runs one real arduino-cli build

No hardware and no network access are needed. Every check exercises the same
code paths the web app uses.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import toolbox  # noqa: E402
from backend.boards import BOARDS, get_board  # noqa: E402
from backend.data_store import component_categories, components, load_json  # noqa: E402
from backend.rules import analyze_log, lint_code  # noqa: E402
from backend.wiring import build_plan  # noqa: E402

passed = 0
failed: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    global passed
    if condition:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed.append(name)
        print(f"  FAIL  {name}{(' -> ' + detail) if detail else ''}")


def codes(issues: list[dict]) -> set[str]:
    # wiring warnings use "code", log/lint issues use "rule_id"
    return {i.get("rule_id") or i.get("code") for i in issues}


def plan(board: str, components_: list[str], overrides: dict | None = None) -> dict:
    items = []
    for cid in components_:
        entry = {"component_id": cid}
        if overrides and cid in overrides:
            entry["overrides"] = overrides[cid]
        items.append(entry)
    return build_plan(board, items)


# --------------------------------------------------------------------------- #
# 1. knowledge base integrity
# --------------------------------------------------------------------------- #
print("\n[1] Knowledge base")
comps = components()
by_id = {c["id"]: c for c in comps}
check("6 boards are defined", len(BOARDS) == 6, str(len(BOARDS)))
check("28 components are defined", len(comps) == 28, str(len(comps)))
check("component ids are unique", len(by_id) == len(comps))
check("component categories load", len(component_categories()) >= 5)

bad_comps = [
    c["id"] for c in comps
    if not c.get("signals") or len(c.get("voltage") or []) != 2
]
check("every component has signals and a voltage range", not bad_comps, str(bad_comps))

missing_fields = []
for board in BOARDS:
    for group in board["groups"]:
        for pid in group["pins"]:
            if pid not in board["pins"]:
                missing_fields.append(f"{board['id']}:{pid}")
check("every pin group references a real pin", not missing_fields, str(missing_fields[:5]))

missing_caps = []
for board in BOARDS:
    for cap, pid in board.get("interface", {}).items():
        info = board["pins"].get(pid)
        if not info or cap not in info["caps"]:
            missing_caps.append(f"{board['id']}:{pid}:{cap}")
check("default bus pins have the matching capability", not missing_caps, str(missing_caps[:5]))

rules = load_json("rules.json")["rules"]
rule_ids = [r["id"] for r in rules]
check("serial/upload rule ids are unique", len(rule_ids) == len(set(rule_ids)))
check("rules have patterns", all(r.get("patterns") for r in rules))

code_rules = load_json("code_rules.json")["rules"]
check("code rules load", len(code_rules) == 18, str(len(code_rules)))
check("code rules have a match clause",
      all(r.get("pattern") or r.get("requires") for r in code_rules))

tree = load_json("health.json")
bad_links = []
for node_id, node in tree["nodes"].items():
    if "outcome" in node:
        continue
    if not node.get("options"):
        bad_links.append(f"{node_id}: no options")
    for option in node.get("options", []):
        if option.get("next") not in tree["nodes"]:
            bad_links.append(f"{node_id} -> {option.get('next')}")
check("health tree links are valid", not bad_links and tree["start"] in tree["nodes"],
      str(bad_links[:5]))


# --------------------------------------------------------------------------- #
# 2. serial / upload log diagnosis
# --------------------------------------------------------------------------- #
print("\n[2] Serial and upload diagnosis")

esp_log = """
rst:0x1 (POWERON_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)
Brownout detector was triggered
Guru Meditation Error: Core  1 panic'ed (LoadProhibited). Exception was unhandled.
"""
found = analyze_log(esp_log, "esp32-devkit-v1")
check("ESP32 brownout is detected", "esp32-brownout" in codes(found), str(codes(found)))
check("ESP32 Guru Meditation is detected", "esp32-panic" in codes(found))

uno_log = "avrdude: stk500_getsync() attempt 1 of 10: not in sync: resp=0x00"
found = analyze_log(uno_log, "arduino-uno")
check("AVR 'not in sync' is detected", "avr-not-in-sync" in codes(found), str(codes(found)))
check("ESP32-only rules stay silent on AVR",
      not ({"esp32-brownout", "esp32-panic"} & codes(found)))

connect_log = "A fatal error occurred: Failed to connect to ESP32: Timed out waiting for packet header"
check("esptool connect failure is detected",
      "esp32-upload-connect" in codes(analyze_log(connect_log, "esp32-devkit-v1")))

busy_log = "could not open port 'COM3': PermissionError(13, 'Access is denied.')"
check("busy port is detected",
      "port-busy" in codes(analyze_log(busy_log, "arduino-uno")))

compile_log = "Sketch uses 100 bytes.\nfoo.ino:3:1: error: 'DHT' does not name a type"
found = codes(analyze_log(compile_log, "esp32-devkit-v1"))
check("missing type/library compile error is detected",
      "compile-missing-type" in found, str(found))

boot_loop_log = "\n".join(["rst:0x1 (POWERON_RESET),boot:0x13"] * 4)
check("repeated boot banners trigger the boot-loop warning",
      "boot-loop-detected" in codes(analyze_log(boot_loop_log, "esp32-devkit-v1")))

garbage = "��#��������\n" * 10
check("garbled serial output is detected",
      "garbled-serial" in codes(analyze_log(garbage, "esp32-devkit-v1")))


# --------------------------------------------------------------------------- #
# 3. code lint
# --------------------------------------------------------------------------- #
print("\n[3] Code lint")

buggy = """#include <WiFi.h>
DHT dht(4, DHT22);
Servo myServo;
void setup() {
  Serial.begin(9600);
  myServo.attach(13);
  pinMode(34, OUTPUT);
}
void loop() {
  float t = dht.readTemperature();
  Serial.println(t);
  analogWrite(34, 128);
  delay(1000);
  String msg = "temp: " + String(t);
  int v = analogRead(4);
}"""
found = codes(lint_code(buggy, "esp32-devkit-v1", 115200))
for expected in ["dht-missing-include", "servo-missing-include", "code-input-only-output",
                 "code-input-only-write", "code-no-pwm", "code-baud-mismatch",
                 "code-adc2-wifi", "delay-heavy", "string-heap"]:
    check(f"lint flags {expected}", expected in found, str(sorted(found)))

no_begin = "void setup(){ pinMode(2, OUTPUT); }\nvoid loop(){ digitalWrite(2, HIGH); Serial.println(1); }"
check("Serial.print without Serial.begin is flagged",
      "serial-without-begin" in codes(lint_code(no_begin, "nodemcu-esp8266")))

no_loop = "void setup() { Serial.begin(9600); }"
check("missing loop() is flagged", "no-loop" in codes(lint_code(no_loop, "arduino-uno")))
check("missing setup() is flagged", "no-setup" in codes(lint_code("void loop(){}", "arduino-uno")))

check("clean sketch has no errors",
      not [i for i in lint_code("void setup(){Serial.begin(115200);}void loop(){}", "arduino-uno", 115200)
           if i["severity"] == "critical"])


# --------------------------------------------------------------------------- #
# 4. wiring planner and validator
# --------------------------------------------------------------------------- #
print("\n[4] Wiring planner")

p = plan("esp32-devkit-v1", ["hc-sr04", "servo-sg90", "mpu6050", "ds3231"])
w = codes(p["warnings"])
check("ESP32 + HC-SR04 5V echo is critical", "5v-into-3v3" in w, str(sorted(w)))
check("servo overloads the ESP32 5V rail", "rail-overload" in w)
check("MPU6050 + DS3231 address clash is warned", "i2c-address-clash" in w)
clash = [x for x in p["warnings"] if x["code"] == "i2c-address-clash"]
check("address clash shows lowercase 0x68", clash and "0x68" in clash[0]["title"])
check("plan is marked not ok", p["summary"]["ok"] is False)

p = plan("arduino-uno", ["rc522", "sd-card"])
w = codes(p["warnings"])
check("RC522 on 5V Uno is flagged 3.3V-only", "3v3-only-on-5v" in w, str(sorted(w)))
check("RC522 + SD card overload the weak Uno 3.3V pin", "rail-overload" in w)

p = plan("raspberry-pi-pico", ["servo-sg90"])
check("servo overloads the Pico 5V rail",
      "rail-overload" in codes(p["warnings"]))

p = plan("arduino-uno", ["bmp280", "ssd1306"])
check("Uno + I2C sensors is electrically clean", p["summary"]["ok"] is True,
      str(codes(p["warnings"])))
bmp = next(i for i in p["items"] if i["key"].startswith("bmp280"))
pins = {c["signal"]: c["pin"] for c in bmp["connections"]}
check("BMP280 uses Uno hardware I2C (A4/A5)",
      pins.get("SDA") == "A4" and pins.get("SCL") == "A5", str(pins))
check("I2C devices share the same bus pins",
      p["shared_buses"].get("I2C") == ["A4", "A5"], str(p["shared_buses"]))

p = plan("esp32-devkit-v1", ["hc-sr04"], {"hc-sr04": {"TRIG": "D34"}})
check("input-only override is rejected on ESP32",
      "input-only-pin" in codes(p["warnings"]),
      str(codes(p["warnings"])))

p = plan("nodemcu-esp8266", ["dht22"])
dht = p["items"][0]
data = next(c for c in dht["connections"] if c["signal"] == "DATA")
check("NodeMCU DHT data lands on a normal GPIO",
      data["pin"] and "input" not in get_board("nodemcu-esp8266")["pins"][data["pin"]]["caps"],
      str(data["pin"]))

try:
    build_plan("does-not-exist", [])
    check("unknown board raises ValueError", False)
except ValueError:
    check("unknown board raises ValueError", True)

check("report markdown is generated",
      "Wiring report" in plan("arduino-uno", ["led"])["report_md"])


# --------------------------------------------------------------------------- #
# 5. optional real compile
# --------------------------------------------------------------------------- #
print("\n[5] arduino-cli")
st = toolbox.status()
check("toolbox status is well formed", isinstance(st.get("installed"), bool), str(st))
if "--compile" in sys.argv:
    if not st.get("installed"):
        print("  SKIP  arduino-cli is not installed")
    else:
        blink = ("void setup(){pinMode(13,OUTPUT);}\n"
                 "void loop(){digitalWrite(13,HIGH);delay(200);"
                 "digitalWrite(13,LOW);delay(200);}\n")
        result = toolbox.compile_or_upload(blink, "arduino:avr:uno", None, False)
        check("Uno Blink compiles with arduino-cli", result["ok"],
              (result.get("output") or "")[-300:])
else:
    print("  SKIP  real compile (pass --compile to enable)")


# --------------------------------------------------------------------------- #
print("\n" + "=" * 66)
total = passed + len(failed)
if failed:
    print(f"RESULT: {passed}/{total} checks passed, {len(failed)} failed")
    for name in failed:
        print(f"  - {name}")
    sys.exit(1)
print(f"RESULT: all {total} checks passed")
