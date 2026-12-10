# Architecture

Phobos is a single-process Python web application. A FastAPI backend exposes a REST API
and one WebSocket, and serves a static vanilla-JavaScript frontend. There is no database
and no build step. All domain knowledge lives in JSON files under `data/`.

## Runtime modes

| Mode | Trigger | Serial / USB | arduino-cli | Typical use |
| --- | --- | --- | --- | --- |
| Local | default (`python app.py`) | enabled | optional | real debugging |
| Cloud demo | `VERCEL` or `PHOBOS_CLOUD` set | disabled | disabled | read-only hosted demo |

`backend/main.py` evaluates `CLOUD_MODE` once at import. In cloud mode the serial manager is
not created, `/api/ports` returns an empty list, `/ws/serial` closes immediately after a
status message, and `/api/toolbox/build` returns an informational issue.

## Backend modules

| Module | Responsibility |
| --- | --- |
| `app.py` | Local launcher. Picks port 8765 (or a free port), opens the browser, runs uvicorn. Re-exports `app` so Vercel can use it as the entrypoint. |
| `backend/main.py` | FastAPI app, request models, REST routes, serial WebSocket, static file mount (mounted last so `/api` wins). |
| `backend/boards.py` | Pin maps for six boards. Each pin has `caps`, `tags`, `code` and `note`. Also USB VID/PID detection and pin-token resolution for the linter. |
| `backend/wiring.py` | `build_plan()`: assigns pins for selected components, then `_validate()` produces severity-ranked warnings, rail usage, shared-bus summary and a Markdown report. |
| `backend/rules.py` | `DiagnosisEngine` (incremental, line-by-line log matching) and `lint_code()` (regex rules plus pin-aware checks). |
| `backend/serial_manager.py` | Port enumeration, one live session at a time, reader thread, broadcast to WebSocket subscribers, silent-board timer. |
| `backend/toolbox.py` | Locates `arduino-cli`, runs compile/upload in a temp sketch directory with input validation and timeouts. |
| `backend/data_store.py` | Cached JSON loaders for the knowledge base. |

## Data flow

```
              +-----------------+        +----------------------+
Browser UI -> | REST /api/*     | -----> | wiring / rules /     |
              | WS /ws/serial   |        | toolbox / data_store |
              +-----------------+        +----------+-----------+
                      ^                             |
                      |                      data/*.json (knowledge base)
                      |
              SerialManager reader thread
              (pyserial -> DiagnosisEngine -> broadcast)
```

### Wiring plan

1. The UI sends `board_id` plus a list of `{component_id, overrides}`.
2. `_Builder.assign()` allocates a pin per signal. Shared buses (I2C, SPI) reuse one pin
   set; the board's default bus pins are preferred; strapping, serial and ADC2 pins are
   penalised when choosing free pins.
3. `_validate()` checks pin capability, input-only misuse, 5 V into 3.3 V logic, 3.3 V-only
   parts on 5 V boards, rail voltage and current budget, duplicate pin use, I2C address
   clashes, mixed I2C voltages, UART count and common ground.
4. The response contains items, warnings, `rail_usage`, `shared_buses`, `summary` and
   `report_md`.

### Serial diagnosis

The reader thread decodes UTF-8 incrementally and hands complete lines to the event loop.
`DiagnosisEngine.feed()` matches each line against `data/rules.json`, filtered by board
family, and fires every rule at most once per session. It also detects boot loops (four
boot banners), garbled output (more than 8 % unreadable characters over at least 8 lines)
and, from the manager, a silent port after 6 seconds.

### Code lint

`lint_code()` runs `data/code_rules.json` (regex with optional `negate`, `requires`,
`families`), then pin-aware checks (`_lint_pins`) that resolve `pinMode`, `digitalWrite`,
`digitalRead`, `analogRead` and `analogWrite` arguments against the selected board, and an
optional baud comparison against the monitor setting.

## Frontend

Scripts load in order from `index.html`: `core.js` creates `window.CD` (state, helpers,
dashboard rendering); the other modules attach to it (`CD.setup`, `CD.serial`, `CD.code`,
`CD.library`, `CD.health`); `boot.js` fetches `/api/meta`, initialises each module and
selects the tab from the URL hash. The selected board is persisted in `localStorage`
(`cd.board`). The UI escapes all dynamic strings through `CD.esc()` before inserting HTML.

## Security and limits

- Server binds to `127.0.0.1` in local mode.
- Request limits: 40 components per plan, 200,000 characters for log and code analysis,
  300,000 bytes per sketch for compile.
- arduino-cli arguments are passed as an argument list (no shell). FQBN and port values
  are validated against strict patterns before use.
- Compile and upload are time limited (240 s and 180 s).
