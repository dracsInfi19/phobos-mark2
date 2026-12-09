"""Wiring planner + validator.

Builds a complete pin assignment for a board and a set of components, then
checks it for the mistakes students actually make: wrong I2C/SPI pins, 5V
signals into 3.3V boards, servos powered from the board, overloaded rails,
address clashes, boot strapping pins and so on.
"""

from __future__ import annotations

import re

from .boards import get_board
from .data_store import components_by_id

SHARED_TYPES = {"i2c_sda", "i2c_scl", "spi_mosi", "spi_miso", "spi_sck"}
CAP_FOR_TYPE = {
    "digital": "digital",
    "analog": "adc",
    "pwm": "pwm",
    "i2c_sda": "i2c_sda",
    "i2c_scl": "i2c_scl",
    "spi_mosi": "spi_mosi",
    "spi_miso": "spi_miso",
    "spi_sck": "spi_sck",
    "spi_cs": "digital",
    "uart_tx": "digital",
    "uart_rx": "digital",
}
SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


def _pin_matches(board: dict, info: dict, sig: dict) -> bool:
    stype = sig["type"]
    req = CAP_FOR_TYPE.get(stype)
    caps = info["caps"]
    if req and req not in caps:
        return False
    if sig.get("direction") in ("out", "bidir") and "input" in caps:
        return False
    return True


class _Builder:
    def __init__(self, board: dict):
        self.board = board
        self.used: set[str] = set()
        self.reserved: set[str] = set()
        self.shared: dict[str, str] = {}
        self.uart_count = 0
        self._pin_index = {pid: i for i, pid in enumerate(board["pin_order"])}
        self.iface = board.get("interface", {})

    # ------------------------------------------------------------------ #
    # pin selection
    # ------------------------------------------------------------------ #
    def _free(self, pid: str) -> bool:
        return pid not in self.used and pid not in self.reserved

    def _penalty(self, pid: str, info: dict, sig: dict) -> int:
        tags = info.get("tags", [])
        score = self._pin_index.get(pid, 999)
        if "strapping" in tags:
            score += 200
        if "serial" in tags:
            score += 150
        if pid in self.iface.values():
            score += 40
        if sig["type"] == "analog" and "adc2" in tags:
            score += 20
        return score

    def _candidates(self, sig: dict, allow_used: bool = False):
        out = []
        for pid in self.board["pin_order"]:
            info = self.board["pins"].get(pid)
            if not info:
                continue
            if not _pin_matches(self.board, info, sig):
                continue
            if not allow_used and not self._free(pid):
                continue
            out.append((self._penalty(pid, info, sig), pid))
        out.sort()
        return [pid for _, pid in out]

    def _alloc(self, sig: dict):
        cands = self._candidates(sig)
        if not cands:
            return None
        pid = cands[0]
        self.used.add(pid)
        return pid

    def _allowed(self, sig: dict):
        if sig["type"] == "ground":
            return ["GND"]
        if sig["type"] == "power":
            lo, hi = sig.get("voltage") or []
            pins = []
            for rail in self.board["rails"].values():
                if lo is not None and hi is not None and lo - 0.05 <= rail["voltage"] <= hi + 0.05:
                    pins.append(rail["pin"])
            return pins or [r["pin"] for r in self.board["rails"].values()]
        return self._candidates(sig, allow_used=True)

    def _pick_rail(self, comp: dict, sig: dict):
        lo, hi = sig.get("voltage") or comp.get("voltage") or [3.3, 5.0]
        rails = self.board["rails"]
        for rid in ("3V3", "5V"):
            rail = rails.get(rid)
            if rail and lo - 0.05 <= rail["voltage"] <= hi + 0.05:
                return rid, rail["pin"]
        # Nothing is in range: pick the closest rail so the validator can explain it.
        rid = min(rails, key=lambda r: abs(rails[r]["voltage"] - lo))
        return rid, rails[rid]["pin"]

    def assign(self, comp: dict, sig: dict, uart_index: int):
        stype = sig["type"]
        if stype == "power":
            rid, pin = self._pick_rail(comp, sig)
            return pin, rid
        if stype == "ground":
            return "GND", None
        if stype in SHARED_TYPES:
            if stype not in self.shared:
                preferred = self.iface.get(stype)
                pin = None
                if preferred and self._free(preferred):
                    info = self.board["pins"].get(preferred, {})
                    if _pin_matches(self.board, info, sig):
                        pin = preferred
                if pin is None:
                    pin = self._alloc(sig)
                if pin is None:
                    return None, None
                self.shared[stype] = pin
                self.reserved.add(pin)
            return self.shared[stype], None
        if stype in ("uart_tx", "uart_rx"):
            preferred = self.iface.get(stype)
            if uart_index == 0 and preferred and self._free(preferred):
                self.reserved.add(preferred)
                return preferred, None
            return self._alloc(sig), None
        return self._alloc(sig), None

    # ------------------------------------------------------------------ #
    # item construction
    # ------------------------------------------------------------------ #
    def build_item(self, comp: dict, key: str, overrides: dict):
        uart_index = self.uart_count
        conns = []
        for sig in comp["signals"]:
            override = (overrides or {}).get(sig["name"])
            rail = None
            pin = None
            if override and sig["type"] not in ("power", "ground"):
                pin = override
                if sig["type"] in SHARED_TYPES:
                    self.shared.setdefault(sig["type"], pin)
                    self.reserved.add(pin)
                else:
                    self.used.add(pin)
            else:
                pin, rail = self.assign(comp, sig, uart_index)
            conns.append({
                "signal": sig["name"],
                "type": sig["type"],
                "direction": sig.get("direction"),
                "pin": pin,
                "rail": rail,
                "voltage": sig.get("voltage"),
                "current_ma": sig.get("current_ma"),
                "drives_5v": bool(sig.get("drives_5v")),
                "note": sig.get("note"),
                "allowed_pins": self._allowed(sig),
            })
        if any(c["type"].startswith("uart") for c in conns):
            self.uart_count += 1
        return {
            "key": key,
            "component_id": comp["id"],
            "name": comp["name"],
            "category": comp.get("category"),
            "interface": comp.get("interface"),
            "voltage": comp.get("voltage"),
            "libraries": comp.get("libraries", []),
            "lib_deps": comp.get("lib_deps", []),
            "mistakes": comp.get("mistakes", []),
            "notes": comp.get("notes", []),
            "pullup": comp.get("pullup"),
            "i2c_address": comp.get("i2c_address"),
            "external": comp.get("external"),
            "not_5v_tolerant": bool(comp.get("not_5v_tolerant")),
            "connections": conns,
        }


def build_plan(board_id: str, items: list[dict]):
    board = get_board(board_id)
    if not board:
        raise ValueError(f"Unknown board: {board_id}")
    builder = _Builder(board)
    result_items = []
    counters: dict[str, int] = {}
    for raw in items or []:
        comp = components_by_id().get(raw.get("component_id"))
        if not comp:
            continue
        counters[comp["id"]] = counters.get(comp["id"], 0) + 1
        key = f'{comp["id"]}#{counters[comp["id"]]}'
        result_items.append(builder.build_item(comp, key, raw.get("overrides") or {}))

    warnings = _validate(board, result_items)
    rail_usage = _rail_usage(board, result_items)
    shared_buses = _shared_buses(result_items)

    summary = {"critical": 0, "warning": 0, "info": 0, "ok": True}
    for w in warnings:
        summary[w["severity"]] = summary.get(w["severity"], 0) + 1
    summary["ok"] = summary["critical"] == 0
    summary["connections"] = sum(len(i["connections"]) for i in result_items)

    plan = {
        "board": {
            "id": board["id"], "name": board["name"], "short": board["short"],
            "mcu": board["mcu"], "family": board["family"],
            "family_label": board["family_label"],
            "logic_voltage": board["logic_voltage"], "fqbn": board["fqbn"],
            "groups": board["groups"], "pins": board["pins"], "rails": board["rails"],
            "boot_note": board.get("boot_note"), "builtin_led": board.get("builtin_led"),
        },
        "items": result_items,
        "warnings": warnings,
        "rail_usage": rail_usage,
        "shared_buses": shared_buses,
        "summary": summary,
    }
    plan["report_md"] = _report_md(plan)
    return plan


# --------------------------------------------------------------------------- #
# validation
# --------------------------------------------------------------------------- #

def _validate(board: dict, items: list[dict]) -> list[dict]:
    warnings: list[dict] = []
    seen = set()

    def add(severity, code, title, detail, fix="", components=None, pins=None):
        key = (code, title, tuple(components or []), tuple(pins or []))
        if key in seen:
            return
        seen.add(key)
        warnings.append({
            "severity": severity, "code": code, "title": title, "detail": detail,
            "fix": fix, "components": components or [], "pins": pins or [],
        })

    comps_by_key = {i["key"]: i for i in items}
    pin_use: dict[str, list[tuple[str, str]]] = {}
    rail_current: dict[str, float] = {}
    i2c_devices = []
    uart_devices = []
    all_pins = board["pins"]

    for item in items:
        for c in item["connections"]:
            pid = c["pin"]
            if pid is None:
                add("critical", "unassigned",
                    f"No free pin for {item['name']} - {c['signal']}",
                    f"{item['name']} needs a {c['type']} pin and the board has no compatible free pin left.",
                    "Remove another component or override the pin manually.",
                    [item["key"]], [])
                continue
            if pid == "GND":
                continue
            info = all_pins.get(pid)
            if not info:
                add("critical", "unknown-pin",
                    f"Pin {pid} does not exist on the {board['short']}",
                    f"The wiring for {item['name']} points at a pin this board does not have.",
                    "Pick a pin from the board pin map.", [item["key"]], [pid])
                continue

            # Duplicate use of an exclusive pin.
            if c["type"] not in SHARED_TYPES and c["type"] not in ("power", "ground"):
                pin_use.setdefault(pid, []).append((item["key"], c["signal"]))

            # Electrical/functional compatibility.
            if not _pin_matches(board, info, c):
                add("critical", "pin-not-capable",
                    f"{pid} cannot be used for {item['name']} {c['signal']}",
                    f"On the {board['short']}, {pid} does not support {c['type']}"
                    + (f" ({info['note']})" if info.get("note") else "."),
                    "Choose a compatible pin from the drop-down.",
                    [item["key"]], [pid])

            if "input" in info["caps"] and c.get("direction") in ("out", "bidir"):
                add("critical", "input-only-pin",
                    f"{pid} is input-only but {item['name']} drives it",
                    f"{pid} cannot output a signal on this board"
                    + (f": {info['note']}" if info.get("note") else "."),
                    "Move this signal to a normal GPIO pin.", [item["key"]], [pid])

            if "serial" in info.get("tags", []):
                add("warning", "serial-pin",
                    f"{pid} is used by the USB serial port",
                    f"Using {pid} for {item['name']} blocks the Serial Monitor and can corrupt uploads.",
                    "Move the component to another pin, or stop using Serial for debugging.",
                    [item["key"]], [pid])

            if "strapping" in info.get("tags", []):
                add("warning", "strapping-pin",
                    f"{pid} is a boot strapping pin",
                    f"{pid} must be at a specific level when the board powers up. "
                    f"{item['name']} can hold it at the wrong level and stop the board from booting.",
                    "Prefer a non-strapping pin; otherwise check the pin state at power-up.",
                    [item["key"]], [pid])

            if "adc2" in info.get("tags", []) and c["type"] == "analog":
                add("info", "adc2-wifi",
                    f"{pid} uses ADC2",
                    "On the ESP32, ADC2 pins cannot be read while Wi-Fi is active. "
                    "analogRead() may return 0 or fail silently.",
                    "Use an ADC1 pin (GPIO32-39) if the sketch uses Wi-Fi.",
                    [item["key"]], [pid])

            if c.get("drives_5v") and board["logic_voltage"] <= 3.3:
                add("critical", "5v-into-3v3",
                    f"{item['name']} sends 5V into {pid}",
                    f"The {c['signal']} signal can reach 5V but the {board['short']} is a 3.3V board. "
                    "This can damage the GPIO or give unstable readings.",
                    "Use a 1k/2k voltage divider or a level shifter on this line.",
                    [item["key"]], [pid])

            if c["type"] == "power":
                rail_id = c.get("rail")
                rail = board["rails"].get(rail_id or "")
                lo, hi = (c.get("voltage") or [0, 0])[:2]
                if rail:
                    if not (lo - 0.05 <= rail["voltage"] <= hi + 0.05):
                        add("critical", "rail-voltage",
                            f"{item['name']} needs {lo}-{hi}V but {rail_id} is {rail['voltage']}V",
                            f"The planner selected the closest rail ({rail_id}), but it is outside the "
                            f"component's supply range.",
                            "Power the component from a separate supply of the correct voltage.",
                            [item["key"]], [rail["pin"]])
                    if c.get("current_ma"):
                        rail_current[rail_id] = rail_current.get(rail_id, 0) + c["current_ma"]

            if item.get("not_5v_tolerant") and board["logic_voltage"] > 3.6:
                add("critical", "3v3-only-on-5v",
                    f"{item['name']} is a 3.3V-only device on a 5V board",
                    "Its logic and power pins are not 5V tolerant. Connecting it directly will damage it.",
                    "Use a 3.3V supply and level shifters for SCK/MOSI/SS (or an RC522 module designed for 5V).",
                    [item["key"]], [])

            if item.get("external"):
                add("warning", "external-power",
                    f"{item['name']} needs its own power supply",
                    f"Recommended: {item['external']}. Powering it from the board can cause resets, "
                    "brownouts, or damage.",
                    "Connect VCC to the external supply and join the grounds together.",
                    [item["key"]], [])

            if item["component_id"] == "ws2812" and board["logic_voltage"] <= 3.3:
                add("warning", "ws2812-data-level",
                    "WS2812 data level may be too low",
                    "The strip expects a 5V data signal. 3.3V data often works on a bench but glitches "
                    "with longer strips or when the strip is powered at 5V.",
                    "Use a 74HCT245 level shifter (or a 3.3V-tolerant strip).",
                    [item["key"]], [])

            if c["type"] in ("i2c_sda", "i2c_scl") and item not in i2c_devices:
                i2c_devices.append(item)
            if c["type"].startswith("uart") and item not in uart_devices:
                uart_devices.append(item)

    # Exclusive pins used more than once (mostly from manual overrides).
    for pid, users in pin_use.items():
        unique = {(u[0], u[1]) for u in users}
        if len(unique) > 1:
            add("critical", "pin-conflict",
                f"Pin {pid} is used by more than one component",
                "Two signals cannot share a normal GPIO pin: " + ", ".join(
                    f"{k} {s}" for k, s in sorted(unique)),
                "Move one of the signals to another pin.",
                [k for k, _ in unique], [pid])

    # Rail current budget.
    for rail_id, used_ma in rail_current.items():
        rail = board["rails"].get(rail_id)
        if not rail:
            continue
        if used_ma > rail["max_ma"]:
            names = [i["name"] for i in items if any(
                c["type"] == "power" and c.get("rail") == rail_id for c in i["connections"])]
            add("critical", "rail-overload",
                f"{rail_id} rail overloaded: {used_ma:.0f} mA needed, {rail['max_ma']} mA available",
                "Powering " + ", ".join(names) + f" from {rail['pin']} exceeds the board's supply.",
                "Use an external power supply and connect the grounds together.",
                [], [rail["pin"]])

    # I2C address clashes.
    addr_map: dict[str, list[str]] = {}
    for item in i2c_devices:
        addr = item.get("i2c_address")
        if not addr:
            continue
        m = re.findall(r"0x[0-9A-Fa-f]{2}", addr)
        for a in m:
            addr_map.setdefault(a.upper(), []).append(f"{item['name']} ({item['key']})")
    for addr, users in addr_map.items():
        if len(users) > 1:
            add("warning", "i2c-address-clash",
                f"I2C address {addr.lower()} is used by {len(users)} devices",
                "These devices cannot answer on the same bus address: " + ", ".join(users),
                "Change one device address (solder/jumper AD0 or SDO), or use a second I2C bus.",
                [], [])

    # Mixed I2C voltages on one bus.
    rails_on_bus = set()
    for item in i2c_devices:
        for c in item["connections"]:
            if c["type"] == "power" and c.get("rail"):
                rails_on_bus.add(c["rail"])
    if len(rails_on_bus) > 1:
        add("warning", "i2c-mixed-voltage",
            "I2C devices are powered from different voltages",
            "Mixing 3.3V and 5V I2C devices often works because of the pull-up resistors, but the bus "
            "levels can exceed what the 3.3V device tolerates, and some modules lack pull-ups.",
            "Use a level shifter for the low-voltage device or power all devices at 3.3V when possible.",
            [], [])

    if len(uart_devices) > 1:
        add("info", "uart-multiple",
            f"{len(uart_devices)} UART devices share this board",
            "The first device uses the hardware UART pins. The others need a second hardware UART "
            "or SoftwareSerial, which is less reliable at high baud rates.",
            "Use different UARTs where the board has them, or SoftwareSerial at 9600 baud.",
            [i["key"] for i in uart_devices], [])

    if any(i["connections"] for i in items):
        add("info", "common-ground",
            "All grounds must be connected together",
            "Every component, the board, and any external supply must share a common GND, "
            "otherwise signals have no reference and readings become random.",
            "Run one GND wire from the board to the breadboard ground rail and connect every module GND to it.",
            [], [])

    warnings.sort(key=lambda w: (SEVERITY_ORDER.get(w["severity"], 9), w["title"]))
    return warnings


# --------------------------------------------------------------------------- #
# summaries / report
# --------------------------------------------------------------------------- #

def _rail_usage(board: dict, items: list[dict]):
    usage: dict[str, dict] = {}
    for rail_id, rail in board["rails"].items():
        usage[rail_id] = {"voltage": rail["voltage"], "max_ma": rail["max_ma"],
                          "used_ma": 0, "pin": rail["pin"], "note": rail.get("note"),
                          "devices": []}
    for item in items:
        for c in item["connections"]:
            if c["type"] == "power" and c.get("rail") in usage:
                if c.get("current_ma"):
                    usage[c["rail"]]["used_ma"] += c["current_ma"]
                if item["name"] not in [d["name"] for d in usage[c["rail"]]["devices"]]:
                    usage[c["rail"]]["devices"].append({
                        "name": item["name"], "ma": c.get("current_ma") or 0})
    return usage


def _shared_buses(items: list[dict]):
    buses: dict[str, set] = {}
    labels = {"i2c_sda": "I2C", "i2c_scl": "I2C", "spi_mosi": "SPI",
              "spi_miso": "SPI", "spi_sck": "SPI", "uart_tx": "UART", "uart_rx": "UART"}
    for item in items:
        for c in item["connections"]:
            label = labels.get(c["type"])
            if label and c["pin"]:
                buses.setdefault(label, set()).add(c["pin"])
    return {k: sorted(v) for k, v in buses.items()}


def _report_md(plan: dict) -> str:
    b = plan["board"]
    s = plan["summary"]
    lines = [
        f"# Wiring report - {b['name']}",
        "",
        "_Generated by Phobos_",
        "",
        "## Summary",
        "",
        f"- Components: {len(plan['items'])}",
        f"- Connections: {s['connections']}",
        f"- Critical issues: {s['critical']}",
        f"- Warnings: {s['warning']}",
        f"- Notes: {s['info']}",
        "",
        "## Wiring",
        "",
    ]
    if not plan["items"]:
        lines.append("_No components selected yet._")
    for item in plan["items"]:
        lines += [f"### {item['name']} (`{item['key']}`)", "",
                  "| Signal | Board pin | Notes |", "| --- | --- | --- |"]
        for c in item["connections"]:
            note = c.get("note") or ""
            if c["type"] == "power" and c.get("rail"):
                note = (note + " " if note else "") + f"powered from {c['rail']}"
            lines.append(f"| {c['signal']} | {c['pin'] or 'UNASSIGNED'} | {note} |")
        if item["libraries"]:
            lines += ["", "Libraries: " + ", ".join(
                f"{lib['name']} ({lib.get('author', '')})" for lib in item["libraries"])]
        if item.get("pullup"):
            lines += ["", f"Pull-up: {item['pullup']}"]
        if item["notes"]:
            lines += ["", "Notes:"] + [f"- {n}" for n in item["notes"]]
        lines.append("")

    if plan["warnings"]:
        lines += ["## Issues found", ""]
        for w in plan["warnings"]:
            lines += [f"### [{w['severity'].upper()}] {w['title']}", "", w["detail"]]
            if w.get("fix"):
                lines += ["", f"**Fix:** {w['fix']}"]
            lines.append("")

    if plan["shared_buses"]:
        lines += ["## Shared buses", ""]
        for name, pins in plan["shared_buses"].items():
            lines.append(f"- {name}: {', '.join(pins)}")
        lines.append("")

    lines += ["## Power budget", ""]
    for rid, u in plan["rail_usage"].items():
        lines.append(f"- {rid} ({u['pin']}, {u['voltage']}V): "
                     f"{u['used_ma']:.0f} / {u['max_ma']} mA")
    lines += ["", "Always connect all grounds together (common ground).", ""]
    return "\n".join(lines)
