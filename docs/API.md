# API reference

Base URL (local): `http://127.0.0.1:8765`. All bodies are JSON. Interactive OpenAPI docs
are served by FastAPI at `/docs`.

## REST

### `GET /api/meta`
Application metadata and the full knowledge base used by the UI.

Response fields: `app`, `version`, `mode` (`local` or `cloud`), `cloud`, `serial_available`,
`cloud_note`, `boards[]`, `components[]`, `categories[]`, `toolbox`, `rule_count`,
`code_rule_count`, `component_count`, `board_count`.

### `GET /api/ports`
Lists serial ports with a best-guess board per port.

```json
{ "ports": [ { "device": "COM3", "description": "USB-SERIAL CH340", "vid": "1A86",
               "pid": "7523", "candidates": [ { "board_id": "arduino-uno",
               "name": "Arduino Uno R3", "confidence": 0.45, "reason": "..." } ] } ] }
```

In cloud mode returns `{ "ports": [], "mode": "cloud", "note": "..." }`.

### `POST /api/wiring/plan`
Request:

```json
{ "board_id": "esp32-devkit-v1",
  "items": [ { "component_id": "hc-sr04", "overrides": { "TRIG": "D27" } } ] }
```

Errors: `400` for an unknown board or more than 40 items; `500` if planning fails.

Response: `board`, `items[]` (connections with `pin`, `rail`, `allowed_pins`), `warnings[]`
(`severity`, `code`, `title`, `detail`, `fix`, `components`, `pins`), `rail_usage`,
`shared_buses`, `summary` (`critical`, `warning`, `info`, `ok`, `connections`) and
`report_md`.

### `POST /api/diagnose`
Request: `{ "text": "<log or error output>", "board_id": "arduino-uno" }`
(`board_id` optional; text truncated to 200,000 characters).

Response: `{ "issues": [ ... ], "lines": <int> }`. Each issue has `rule_id`, `title`,
`severity`, `category`, `explanation`, `fixes[]`, `matched`.

### `POST /api/code/lint`
Request: `{ "code": "<sketch>", "board_id": "esp32-devkit-v1", "monitor_baud": 115200 }`
(`monitor_baud` is accepted between 50 and 4,000,000).

Response: `{ "issues": [ ... ], "lines": <int>, "characters": <int> }`. Issues additionally
carry `line`.

### `GET /api/health/tree`
Returns `data/health.json` (`start` node id and `nodes` map of questions and outcomes).

### `GET /api/toolbox/status?force=false`
Reports whether arduino-cli is available: `installed`, `path`, `version`. Cached for 30 s
unless `force=true`.

### `POST /api/toolbox/build`
Request: `{ "code": "...", "board_id": "arduino-uno", "fqbn": null, "port": "COM3", "upload": false }`.

Response: `ok`, `installed`, `output` (last 20,000 characters), `issues[]` (decoded by the
diagnosis engine), `seconds`, `fqbn`. Returns `400` when no board or FQBN is available and
an informational result in cloud mode.

## WebSocket `/ws/serial`

One serial session exists at a time; every connected client receives the same stream.

### Client messages

| Message | Effect |
| --- | --- |
| `{"action":"open","port":"COM3","baud":115200,"board_id":"esp32-devkit-v1"}` | Open the port and start diagnosis. |
| `{"action":"close"}` | Close the port. |
| `{"action":"ping"}` | Server answers `{"type":"pong"}`. |

### Server messages

| `type` | Payload |
| --- | --- |
| `status` | `open`, `port`, `baud`, `board_id`, `error`, `opened_at` |
| `line` | `text`, `ts` |
| `history` | `lines[]` (last 300 buffered lines, sent on connect) |
| `issue` | issue fields plus `ts` |
| `pong` | reply to `ping` |

When the last client disconnects while a port is open, the server closes the port so that
uploads are not blocked.
