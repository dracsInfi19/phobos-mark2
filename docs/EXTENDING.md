# Extending the knowledge base

Most changes need only JSON edits. Run `python tests/selftest.py` after every change; it
validates ids, references and decision-tree links.

## Add a component (`data/components.json`)

Append an object to `components`:

```json
{
  "id": "my-sensor",
  "name": "Display name",
  "category": "Sensor",
  "interface": "I2C",
  "voltage": [3.3, 5.0],
  "signals": [
    {"name": "VCC", "type": "power", "voltage": [3.3, 5.0], "current_ma": 10},
    {"name": "SDA", "type": "i2c_sda", "direction": "bidir"},
    {"name": "SCL", "type": "i2c_scl", "direction": "in"},
    {"name": "GND", "type": "ground"}
  ],
  "i2c_address": "0x40",
  "libraries": [{"name": "Library name", "author": "Author"}],
  "lib_deps": ["author/Library name"],
  "mistakes": ["Common beginner mistake"],
  "notes": ["Practical note"]
}
```

Signal types: `power`, `ground`, `digital`, `analog`, `pwm`, `i2c_sda`, `i2c_scl`,
`spi_mosi`, `spi_miso`, `spi_sck`, `spi_cs`, `uart_tx`, `uart_rx`.

Optional fields:

- `direction` (`in`, `out`, `bidir`) - outputs and bidirectional signals are rejected on
  input-only pins.
- `drives_5v: true` on a signal - raises a critical warning on 3.3 V boards.
- `not_5v_tolerant: true` on the component - raises a critical warning on 5 V boards.
- `external` - text describing a required separate supply (triggers a warning).
- `pullup` - pull-up requirement shown in the UI and report.
- `current_ma` on a power signal - counted against the board rail budget.

The component count in `tests/selftest.py` (`28`) is an explicit assertion; update it when
adding components.

## Add a serial / upload / compile rule (`data/rules.json`)

```json
{
  "id": "unique-rule-id",
  "title": "Short title",
  "severity": "critical",
  "category": "upload",
  "families": ["esp32"],
  "patterns": ["literal text", "re:regex\\d+"],
  "explanation": "Why it happens.",
  "fixes": ["First thing to try", "Second thing to try"]
}
```

- A pattern starting with `re:` is a case-insensitive regular expression; any other string
  is matched literally (also case-insensitive).
- `families` is optional (`esp32`, `esp8266`, `avr`, `rp2040`). Without it the rule applies
  to every board.
- Rule ids must be unique. Each rule fires at most once per session.

## Add a code lint rule (`data/code_rules.json`)

Use `pattern` (or `patterns`) to flag a match, `negate` to suppress the rule when another
pattern is present, or `requires` to flag code in which a required pattern is missing.
The selftest expects every rule to define `pattern` or `requires` and asserts the total
rule count (`18`).

## Add a board (`backend/boards.py`)

1. Write a `_build_<board>()` function returning the same structure as the existing ones:
   `id`, `name`, `short`, `mcu`, `family`, `family_label`, `logic_voltage`, `fqbn`, `usb`,
   `groups`, `pins`, `rails`, `interface`, `builtin_led`, `boot_note`, `pin_order`.
2. Give every pin its capability list (`digital`, `adc`, `pwm`, `input`, `i2c_sda`, ...)
   and tags (`strapping`, `serial`, `adc2`).
3. Append it to `BOARDS` and add its keyword list to `detect_candidates()`.
4. Update the board count assertion in `tests/selftest.py`.

## Add a triage branch (`data/health.json`)

Nodes are either questions (`question`, optional `hint`, `options[]` with `label` and
`next`) or outcomes (`outcome` with `title`, `severity`, `summary`, `likely_causes[]`,
`steps[]`). The selftest verifies that every `next` points to an existing node.
