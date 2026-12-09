"""FastAPI application: REST endpoints + live serial websocket + static UI."""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import toolbox
from .boards import BOARDS, get_board
from .data_store import components, component_categories, load_json
from .rules import analyze_log, lint_code
from .serial_manager import SerialManager, list_serial_ports
from .wiring import build_plan

VERSION = "0.2.0"
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

# Vercel has no USB hardware, so the app runs as a read-only demo there.
CLOUD_MODE = bool(os.environ.get("VERCEL") or os.environ.get("PHOBOS_CLOUD"))
CLOUD_NOTE = (
    "USB serial is unavailable in the hosted demo. Run Phobos locally "
    "(python app.py) to connect a real board."
)

manager: SerialManager | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global manager
    manager = None if CLOUD_MODE else SerialManager(asyncio.get_running_loop())
    yield
    if manager:
        manager.close(broadcast=False)


app = FastAPI(title="Phobos", version=VERSION, lifespan=lifespan)


@app.middleware("http")
async def no_stale_assets(request, call_next):
    """Let the browser revalidate UI files so edits show up after an update."""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.endswith((".js", ".css", ".html")):
        response.headers["Cache-Control"] = "no-cache"
    return response


# --------------------------------------------------------------------------- #
# models
# --------------------------------------------------------------------------- #

class PlanRequest(BaseModel):
    board_id: str
    items: list[dict] = []


class DiagnoseRequest(BaseModel):
    text: str = ""
    board_id: str | None = None


class LintRequest(BaseModel):
    code: str = ""
    board_id: str | None = None
    monitor_baud: int | None = None


class ToolboxRequest(BaseModel):
    code: str
    board_id: str | None = None
    fqbn: str | None = None
    port: str | None = None
    upload: bool = False


# --------------------------------------------------------------------------- #
# REST API
# --------------------------------------------------------------------------- #

@app.get("/api/meta")
def meta():
    toolbox_info = toolbox.status()
    if CLOUD_MODE:
        toolbox_info = {
            "installed": False,
            "path": "",
            "version": "",
            "note": "Compile and upload need arduino-cli on a local machine.",
        }
    return {
        "app": "Phobos",
        "version": VERSION,
        "mode": "cloud" if CLOUD_MODE else "local",
        "cloud": CLOUD_MODE,
        "serial_available": not CLOUD_MODE,
        "cloud_note": CLOUD_NOTE if CLOUD_MODE else "",
        "boards": BOARDS,
        "components": components(),
        "categories": component_categories(),
        "toolbox": toolbox_info,
        "rule_count": len(load_json("rules.json")["rules"]),
        "code_rule_count": len(load_json("code_rules.json")["rules"]),
        "component_count": len(components()),
        "board_count": len(BOARDS),
    }


@app.get("/api/ports")
def ports():
    if CLOUD_MODE:
        return {"ports": [], "mode": "cloud", "note": CLOUD_NOTE}
    try:
        return {"ports": list_serial_ports()}
    except Exception as exc:
        return JSONResponse(status_code=500, content={"ports": [], "error": str(exc)})


@app.post("/api/wiring/plan")
def wiring_plan(req: PlanRequest):
    if not get_board(req.board_id):
        return JSONResponse(status_code=400, content={"error": "Unknown board"})
    if len(req.items) > 40:
        return JSONResponse(status_code=400, content={"error": "Too many components (max 40)"})
    try:
        return build_plan(req.board_id, req.items)
    except Exception as exc:
        return JSONResponse(status_code=500, content={"error": f"Could not build plan: {exc}"})


@app.post("/api/diagnose")
def diagnose(req: DiagnoseRequest):
    text = (req.text or "")[:200_000]
    return {"issues": analyze_log(text, req.board_id), "lines": len(text.splitlines())}


@app.post("/api/code/lint")
def code_lint(req: LintRequest):
    code = (req.code or "")[:200_000]
    baud = req.monitor_baud if req.monitor_baud and 50 <= req.monitor_baud <= 4_000_000 else None
    return {
        "issues": lint_code(code, req.board_id, baud),
        "lines": len(code.splitlines()),
        "characters": len(code),
    }


@app.get("/api/health/tree")
def health_tree():
    return load_json("health.json")


@app.get("/api/toolbox/status")
def toolbox_status(force: bool = False):
    return toolbox.status(force=force)


@app.post("/api/toolbox/build")
async def toolbox_build(req: ToolboxRequest):
    if CLOUD_MODE:
        return JSONResponse(status_code=200, content={
            "ok": False, "installed": False, "output": "", "seconds": 0,
            "issues": [{"rule_id": "cloud-mode", "title": "Compile and upload need a local machine",
                        "severity": "info", "category": "toolbox",
                        "explanation": CLOUD_NOTE,
                        "fixes": ["Download the project and run python app.py on your laptop.",
                                  "Install arduino-cli to enable one-click builds."],
                        "matched": ""}],
        })
    board = get_board(req.board_id) if req.board_id else None
    fqbn = req.fqbn or (board["fqbn"] if board else "")
    if not fqbn:
        return JSONResponse(status_code=400, content={
            "ok": False, "installed": False, "output": "", "seconds": 0,
            "issues": [{"rule_id": "no-board", "title": "Pick a board first",
                        "severity": "critical", "category": "toolbox",
                        "explanation": "Compiling needs a board so Phobos knows the FQBN.",
                        "fixes": ["Choose your board in the toolbar."], "matched": ""}],
        })
    result = await asyncio.to_thread(
        toolbox.compile_or_upload, req.code, fqbn, req.port, req.upload)
    return result


# --------------------------------------------------------------------------- #
# websocket serial monitor
# --------------------------------------------------------------------------- #

@app.websocket("/ws/serial")
async def serial_ws(ws: WebSocket):
    await ws.accept()
    if CLOUD_MODE:
        await ws.send_json({"type": "status", "open": False, "error": CLOUD_NOTE})
        await ws.close(code=1000)
        return
    if manager is None:
        await ws.close(code=1011)
        return
    q = manager.subscribe()

    async def sender():
        while True:
            msg = await q.get()
            await ws.send_json(msg)

    async def receiver():
        while True:
            data = await ws.receive_json()
            action = (data or {}).get("action")
            if action == "open":
                baud = data.get("baud") or 115200
                try:
                    baud = int(baud)
                except (TypeError, ValueError):
                    baud = 115200
                manager.open(str(data.get("port") or ""), baud, data.get("board_id"))
            elif action == "close":
                manager.close()
            elif action == "ping":
                await ws.send_json({"type": "pong"})

    send_task = asyncio.create_task(sender())
    recv_task = asyncio.create_task(receiver())
    try:
        snap = manager.snapshot()
        if snap["lines"]:
            await ws.send_json({"type": "history", "lines": snap["lines"]})
        for issue in snap["issues"]:
            await ws.send_json({"type": "issue", **issue})
        await ws.send_json({"type": "status", **snap["state"]})
        done, pending = await asyncio.wait(
            {send_task, recv_task}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        send_task.cancel()
        recv_task.cancel()
        manager.unsubscribe(q)
        if not manager.clients and manager.state.get("open"):
            # Nobody is watching any more: release the port so uploads are not blocked.
            manager.close()


# --------------------------------------------------------------------------- #
# static frontend (mounted last so /api routes win)
# --------------------------------------------------------------------------- #

if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
