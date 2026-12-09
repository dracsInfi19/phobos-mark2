"""Diagnostic engines: serial/upload log rules and a static code linter."""

from __future__ import annotations

import re
from collections import deque

from .boards import family_for, get_board, resolve_pin
from .data_store import load_json


def _compile(pattern: str):
    if pattern.startswith("re:"):
        return re.compile(pattern[3:], re.IGNORECASE)
    return re.compile(re.escape(pattern), re.IGNORECASE)


def _load_rules():
    rules = []
    for raw in load_json("rules.json")["rules"]:
        rule = dict(raw)
        rule["_patterns"] = [_compile(p) for p in raw.get("patterns", [])]
        rules.append(rule)
    return rules


def _load_code_rules():
    rules = []
    for raw in load_json("code_rules.json")["rules"]:
        rule = dict(raw)
        patterns = raw.get("patterns") or ([raw["pattern"]] if raw.get("pattern") else [])
        rule["_patterns"] = [_compile(p) for p in patterns]
        rule["_negate"] = [_compile(p) for p in raw.get("negate", [])]
        rule["_requires"] = [_compile(p) for p in raw.get("requires", [])]
        rules.append(rule)
    return rules


RULES = _load_rules()
CODE_RULES = _load_code_rules()


def _issue(rule: dict, matched: str = "") -> dict:
    return {
        "rule_id": rule["id"],
        "title": rule["title"],
        "severity": rule.get("severity", "warning"),
        "category": rule.get("category", "general"),
        "explanation": rule.get("explanation", ""),
        "fixes": rule.get("fixes", []),
        "matched": (matched or "").strip()[:180],
    }


# --------------------------------------------------------------------------- #
# log / error diagnosis
# --------------------------------------------------------------------------- #

class DiagnosisEngine:
    """Incremental diagnosis of a live serial stream or a pasted log."""

    def __init__(self, board_id: str | None = None):
        self.board_id = board_id
        self.family = family_for(board_id)
        self.fired: set[str] = set()
        self.recent: deque[str] = deque(maxlen=400)
        self.lines = 0
        self.bad_chars = 0
        self.total_chars = 0
        self.boot_banners = 0
        self._garbage_reported = False
        self._bootloop_reported = False

    def reset(self):
        self.__init__(self.board_id)

    def feed(self, text: str) -> list[dict]:
        if not text:
            return []
        self.lines += 1
        self.recent.append(text)
        self.total_chars += len(text)
        self.bad_chars += sum(1 for ch in text if ch == "\ufffd" or (ord(ch) < 9 and ch not in "\t\n\r"))
        found: list[dict] = []

        for rule in RULES:
            if rule["id"] in self.fired:
                continue
            families = rule.get("families")
            if families and self.family and self.family not in families:
                continue
            for pat in rule["_patterns"]:
                m = pat.search(text)
                if m:
                    self.fired.add(rule["id"])
                    found.append(_issue(rule, m.group(0)))
                    break

        if any(k in text for k in ("rst:0x", "ets Jun", "ESP-ROM:", "boot:0x")):
            self.boot_banners += 1
            if self.boot_banners >= 4 and not self._bootloop_reported:
                self._bootloop_reported = True
                found.append({
                    "rule_id": "boot-loop-detected",
                    "title": "Boot loop detected: the board keeps restarting",
                    "severity": "critical",
                    "category": "power",
                    "explanation": "The board printed its boot banner several times in a row. Something is resetting it before the sketch can run: "
                                   "brownout, a crash in setup(), a watchdog reset, or a component holding a boot strapping pin.",
                    "fixes": [
                        "Disconnect all components and check whether the board still reboots.",
                        "Read the rst:0x line to see the reset reason (0x1 power-on, 0x8/0x10 watchdog, 0x3 software).",
                        "Power from a 5V 2A supply and add a 100-470uF capacitor across 3V3/GND.",
                        "Remove components from GPIO0, GPIO2, GPIO5, GPIO12 and GPIO15 while booting."
                    ],
                    "matched": text.strip()[:180],
                })

        if (not self._garbage_reported and self.lines >= 8
                and self.total_chars > 40
                and self.bad_chars / max(self.total_chars, 1) > 0.08):
            self._garbage_reported = True
            found.append({
                "rule_id": "garbled-serial",
                "title": "Garbled serial data (baud rate mismatch)",
                "severity": "warning",
                "category": "serial",
                "explanation": "A large share of the incoming bytes are unreadable. The monitor is almost certainly at a different baud rate "
                               "than Serial.begin(), or the board is printing boot messages at 74880 baud.",
                "fixes": [
                    "Set the Serial Monitor baud to match Serial.begin() in the sketch.",
                    "Try 115200, 9600, 74880 and 57600.",
                    "Check that the correct board/clock speed is selected.",
                    "For an external USB-TTL adapter, connect GND to the board."
                ],
                "matched": "unreadable bytes",
            })

        return found

    def missing_output_hint(self) -> dict:
        return {
            "rule_id": "no-serial-output",
            "title": "No serial output after connecting",
            "severity": "warning",
            "category": "serial",
            "explanation": "The port opened but nothing arrived. The sketch may not be running, may never call Serial.begin(), "
                           "may be at another baud rate, or the board could be waiting in boot mode.",
            "fixes": [
                "Press EN/RESET once and watch for a boot message.",
                "Confirm Serial.begin() runs in setup() at the same baud as the monitor.",
                "Upload the Blink example to prove the toolchain and board work.",
                "Check that the selected port really belongs to the board."
            ],
            "matched": "",
        }


def analyze_log(text: str, board_id: str | None = None) -> list[dict]:
    engine = DiagnosisEngine(board_id)
    issues = []
    for line in (text or "").splitlines():
        issues.extend(engine.feed(line))
    return _sort_issues(issues)


# --------------------------------------------------------------------------- #
# static code lint
# --------------------------------------------------------------------------- #

_PIN_CALL = re.compile(
    r"\b(pinMode|digitalWrite|digitalRead|analogRead|analogWrite)\s*\(\s*"
    r"([A-Za-z_][A-Za-z0-9_]*|\d+)\s*(?:,\s*([A-Za-z0-9_]+))?",
    re.IGNORECASE,
)
_SERIAL_BEGIN = re.compile(r"\bSerial\.begin\s*\(\s*(\d+)")


def _pin_desc(board: dict, pid: str) -> str:
    info = board["pins"].get(pid, {})
    label = info.get("label", pid)
    code = info.get("code")
    if isinstance(code, int) and board["family"] in ("esp32", "esp8266", "rp2040"):
        return f"{label} (GPIO{code})"
    return label


def _line_of(code: str, index: int) -> int:
    return code.count("\n", 0, index) + 1


def lint_code(code: str, board_id: str | None = None, monitor_baud: int | None = None) -> list[dict]:
    board = get_board(board_id) if board_id else None
    family = board["family"] if board else None
    issues: list[dict] = []
    seen: set[tuple] = set()

    def add(rule_id, title, severity, category, explanation, fixes, line=None, matched=""):
        key = (rule_id, line, matched)
        if key in seen:
            return
        seen.add(key)
        issues.append({
            "rule_id": rule_id, "title": title, "severity": severity,
            "category": category, "explanation": explanation, "fixes": fixes,
            "line": line, "matched": matched[:180],
        })

    for rule in CODE_RULES:
        families = rule.get("families")
        if families and family and family not in families:
            continue
        if rule.get("_requires"):
            if all(pat.search(code) for pat in rule["_requires"]):
                continue
            add(rule["id"], rule["title"], rule.get("severity", "warning"),
                rule.get("category", "code"), rule.get("explanation", ""),
                rule.get("fixes", []), None, "")
            continue
        match = None
        for pat in rule["_patterns"]:
            match = pat.search(code)
            if match:
                break
        if not match:
            continue
        if any(pat.search(code) for pat in rule["_negate"]):
            continue
        add(rule["id"], rule["title"], rule.get("severity", "warning"),
            rule.get("category", "code"), rule.get("explanation", ""),
            rule.get("fixes", []), _line_of(code, match.start()), match.group(0))

    if board:
        issues.extend(_lint_pins(code, board))
        if monitor_baud:
            issues.extend(_lint_baud(code, monitor_baud))

    issues.sort(key=lambda i: (i.get("line") or 0))
    return issues


def _lint_pins(code: str, board: dict) -> list[dict]:
    issues: list[dict] = []
    seen: set[tuple] = set()

    def add(rule_id, title, severity, explanation, fixes, match, matched, line):
        key = (rule_id, matched, line)
        if key in seen:
            return
        seen.add(key)
        issues.append({
            "rule_id": rule_id, "title": title, "severity": severity,
            "category": "wiring", "explanation": explanation, "fixes": fixes,
            "line": line, "matched": matched[:180],
        })

    wifi_used = bool(re.search(r"\bWiFi\.", code))
    for m in _PIN_CALL.finditer(code):
        func = m.group(1).lower()
        token = m.group(2)
        mode = (m.group(3) or "").upper()
        pid = resolve_pin(board, token)
        if not pid:
            continue
        info = board["pins"].get(pid)
        if not info:
            continue
        caps = info["caps"]
        tags = info.get("tags", [])
        line = _line_of(code, m.start())
        label = _pin_desc(board, pid)
        call = m.group(0)

        if func == "pinmode" and mode == "OUTPUT" and "input" in caps:
            add("code-input-only-output",
                f"{label} is input-only but set as OUTPUT",
                "critical",
                f"{label} has no output driver on this board, so pinMode(OUTPUT) and any digitalWrite "
                "will silently do nothing. The board is not damaged, but the output never changes.",
                ["Use a normal GPIO pin that supports output.", "Pins 34-39 on the ESP32 are input-only."],
                m, call, line)

        if "input" in caps and func in ("digitalwrite", "analogwrite"):
            add("code-input-only-write",
                f"{label} is input-only but written by the sketch",
                "critical",
                f"{func}({token}) targets an input-only pin. The pin has no output driver.",
                ["Move this signal to a normal output-capable GPIO."],
                m, call, line)

        if "strapping" in tags and func in ("pinmode", "digitalwrite", "analogwrite", "analogread"):
            add("code-strapping-pin",
                f"{label} is a boot strapping pin",
                "warning",
                f"{label} must be at a specific level when the board powers up. Using it here can stop the board from booting "
                "or force the wrong boot mode.",
                ["Prefer a non-strapping pin.", "Do not hold it at the opposite level at power-up."],
                m, call, line)

        if "serial" in tags and func in ("pinmode", "digitalwrite", "analogwrite"):
            add("code-serial-pin",
                f"{label} is used by USB serial",
                "warning",
                f"Driving {label} fights with the USB serial port, so uploads and the Serial Monitor can break.",
                ["Move the component to another pin."],
                m, call, line)

        if func == "analogread" and "adc" not in caps:
            add("code-not-adc",
                f"{label} is not an analog input",
                "warning",
                f"analogRead({token}) on {label} cannot measure a voltage: this pin has no ADC channel.",
                ["Use a pin marked ADC/A0-A5 on the pin map."],
                m, call, line)

        if func == "analogread" and wifi_used and "adc2" in tags:
            add("code-adc2-wifi",
                f"{label} is ADC2 and Wi-Fi is used",
                "warning",
                f"The ESP32 cannot use ADC2 pins while Wi-Fi is active, so analogRead({token}) can return 0 or fail.",
                ["Use an ADC1 pin (GPIO32-39).", "Or stop the Wi-Fi radio while sampling."],
                m, call, line)

        if func == "analogwrite" and "pwm" not in caps:
            add("code-no-pwm",
                f"{label} has no PWM output",
                "warning",
                f"analogWrite({token}) expects a PWM-capable pin; {label} cannot generate it.",
                ["Use a pin marked PWM on the pin map."],
                m, call, line)

    return issues


def _lint_baud(code: str, monitor_baud: int) -> list[dict]:
    m = _SERIAL_BEGIN.search(code)
    if not m:
        return []
    baud = int(m.group(1))
    if baud == monitor_baud:
        return []
    return [{
        "rule_id": "code-baud-mismatch",
        "title": f"Serial.begin({baud}) does not match the monitor at {monitor_baud}",
        "severity": "info",
        "category": "serial",
        "explanation": f"The sketch opens the serial port at {baud} baud but the monitor is set to {monitor_baud}. "
                       "The output will look blank or garbled.",
        "fixes": [f"Set the Serial Monitor to {baud}, or change Serial.begin({baud}) to {monitor_baud}."],
        "line": _line_of(code, m.start()),
        "matched": m.group(0),
    }]


def _sort_issues(issues: list[dict]) -> list[dict]:
    order = {"critical": 0, "warning": 1, "info": 2}
    return sorted(issues, key=lambda i: order.get(i.get("severity"), 9))
