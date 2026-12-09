"""Serial port enumeration, live monitor sessions and issue streaming."""

from __future__ import annotations

import asyncio
import codecs
import threading
import time
from collections import deque

import serial
from serial.tools import list_ports

from .boards import detect_candidates
from .rules import DiagnosisEngine


def list_serial_ports():
    ports = []
    for p in list_ports.comports():
        info = {
            "device": p.device,
            "description": p.description or "",
            "manufacturer": p.manufacturer or "",
            "product": getattr(p, "product", None) or "",
            "serial_number": p.serial_number,
            "vid": f"{p.vid:04X}" if p.vid is not None else None,
            "pid": f"{p.pid:04X}" if p.pid is not None else None,
        }
        info["candidates"] = detect_candidates(info)
        ports.append(info)
    ports.sort(key=lambda p: (len(p["device"]), p["device"]))
    return ports


def _friendly_serial_error(port: str, exc: Exception) -> str:
    """Turn low-level pyserial errors into something a student can act on."""
    text = str(exc)
    low = text.lower()
    if isinstance(exc, FileNotFoundError) or "could not open port" in low or "not found" in low:
        return (f"{port} was not found. Plug the board in, check the USB cable, "
                "and refresh the port list.")
    if isinstance(exc, PermissionError) or "access is denied" in low or "busy" in low or "in use" in low:
        return (f"{port} is busy - another program is using it. Close the Arduino Serial "
                "Monitor or any other serial terminal, then try again.")
    if "access" in low and "denied" in low:
        return f"Windows denied access to {port}. Replug the board and try another USB port."
    return f"Could not open {port}: {text}"


class SerialManager:
    """One serial session at a time, broadcast to every connected websocket."""

    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.ser: serial.Serial | None = None
        self.thread: threading.Thread | None = None
        self.clients: set[asyncio.Queue] = set()
        self.lines: deque[str] = deque(maxlen=1500)
        self.issues: deque[dict] = deque(maxlen=60)
        self.engine: DiagnosisEngine | None = None
        self._stop = threading.Event()
        self._silent_task: asyncio.Task | None = None
        self._last_line = 0.0
        self.state = {
            "open": False, "port": None, "baud": None, "board_id": None,
            "error": None, "opened_at": None,
        }

    # ------------------------------------------------------------------ #
    # subscriptions
    # ------------------------------------------------------------------ #
    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=4000)
        self.clients.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue):
        self.clients.discard(q)

    def snapshot(self):
        return {
            "state": dict(self.state),
            "lines": list(self.lines)[-300:],
            "issues": list(self.issues)[-40:],
        }

    def _broadcast(self, msg: dict):
        for q in list(self.clients):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(msg)
                except Exception:
                    pass

    def _set_state(self, **kw):
        self.state.update(kw)
        self._broadcast({"type": "status", **self.state})

    # ------------------------------------------------------------------ #
    # session control
    # ------------------------------------------------------------------ #
    def open(self, port: str, baud: int = 115200, board_id: str | None = None):
        self.close(broadcast=False)
        baud = int(baud)
        if not port:
            self._set_state(open=False, port=None, baud=None, board_id=board_id,
                            error="No serial port selected")
            return
        self._stop.clear()
        try:
            ser = serial.Serial(port=port, baudrate=baud, timeout=0.15)
        except Exception as exc:  # port busy, missing, driver error
            self._set_state(open=False, port=port, baud=baud, board_id=board_id,
                            error=_friendly_serial_error(port, exc), opened_at=None)
            return

        self.ser = ser
        self.lines.clear()
        self.issues.clear()
        self.engine = DiagnosisEngine(board_id)
        self._last_line = time.monotonic()
        self.thread = threading.Thread(target=self._reader, args=(ser,), daemon=True,
                                       name="phobos-serial")
        self.thread.start()
        self._set_state(open=True, port=port, baud=baud, board_id=board_id,
                        error=None, opened_at=time.time())
        self._schedule_silent_check()

    def close(self, broadcast: bool = True):
        self._stop.set()
        ser = self.ser
        self.ser = None
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass
        if self._silent_task and not self._silent_task.done():
            self._silent_task.cancel()
        self._silent_task = None
        if broadcast:
            self._set_state(open=False, port=None, baud=None, board_id=None,
                            error=None, opened_at=None)

    # ------------------------------------------------------------------ #
    # reader thread
    # ------------------------------------------------------------------ #
    def _reader(self, ser: serial.Serial):
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        pending = ""
        while not self._stop.is_set():
            try:
                if not ser.is_open:
                    break
                waiting = ser.in_waiting
                chunk = ser.read(waiting or 1)
            except Exception as exc:
                if self._stop.is_set() or self.ser is not ser:
                    break
                self.loop.call_soon_threadsafe(self._on_serial_error, str(exc))
                break
            if chunk:
                pending += decoder.decode(chunk)
                while "\n" in pending:
                    line, pending = pending.split("\n", 1)
                    line = line.rstrip("\r")
                    if line.strip():
                        self.loop.call_soon_threadsafe(self._on_line, line)
            elif pending:
                line = pending.strip()
                pending = ""
                if line:
                    self.loop.call_soon_threadsafe(self._on_line, line)

    # ------------------------------------------------------------------ #
    # event loop side
    # ------------------------------------------------------------------ #
    def _on_line(self, line: str):
        line = line[:2000]
        self.lines.append(line)
        self._last_line = time.monotonic()
        if self._silent_task and not self._silent_task.done():
            self._silent_task.cancel()
            self._silent_task = None
        self._broadcast({"type": "line", "text": line, "ts": time.time()})
        if not self.engine:
            return
        for issue in self.engine.feed(line):
            self.issues.append(issue)
            self._broadcast({"type": "issue", **issue, "ts": time.time()})

    def _on_serial_error(self, message: str):
        self._broadcast({"type": "issue", "rule_id": "serial-disconnected",
                         "title": "Serial connection lost", "severity": "critical",
                         "category": "connection",
                         "explanation": f"The serial port stopped responding: {message}. "
                                        "The USB cable may have been unplugged or the board reset.",
                         "fixes": ["Reconnect the board and open the port again."],
                         "matched": ""})
        self.close(broadcast=True)

    def _schedule_silent_check(self):
        if self._silent_task and not self._silent_task.done():
            self._silent_task.cancel()
        self._silent_task = self.loop.create_task(self._silent_after(6.0))

    async def _silent_after(self, delay: float):
        try:
            await asyncio.sleep(delay)
            if not self.state.get("open") or not self.engine:
                return
            if time.monotonic() - self._last_line < delay - 0.5:
                return
            issue = self.engine.missing_output_hint()
            self.issues.append(issue)
            self._broadcast({"type": "issue", **issue, "ts": time.time()})
        except asyncio.CancelledError:
            pass
