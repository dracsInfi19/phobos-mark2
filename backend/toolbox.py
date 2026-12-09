"""Optional arduino-cli integration: compile and upload from the browser.

If arduino-cli is not installed the rest of the app still works; the toolbox
endpoints return a clear install hint instead of failing.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .rules import analyze_log

FQBN_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,120}$")
PORT_RE = re.compile(r"^[A-Za-z0-9_.:/\\-]{1,120}$")
MAX_CODE_BYTES = 300_000
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

_cached_status: dict | None = None
_cached_at = 0.0


def find_cli() -> str | None:
    found = shutil.which("arduino-cli") or shutil.which("arduino-cli.exe")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(local) / "Programs" / "Arduino IDE" / "resources" / "app" / "lib" / "backend" / "resources" / "arduino-cli.exe",
        Path("C:/Program Files/Arduino IDE/resources/app/lib/backend/resources/arduino-cli.exe"),
        Path(local) / "Arduino15" / "arduino-cli.exe",
        Path.home() / ".arduino15" / "arduino-cli",
        Path("/usr/local/bin/arduino-cli"),
        Path("/opt/homebrew/bin/arduino-cli"),
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def _run(cli: str, args: list[str], timeout: int, cwd: str | None = None):
    started = time.time()
    try:
        proc = subprocess.run(
            [cli] + args, capture_output=True, text=True, errors="replace",
            timeout=timeout, cwd=cwd, creationflags=CREATE_NO_WINDOW,
        )
        output = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode, output, time.time() - started
    except subprocess.TimeoutExpired as exc:
        partial = ""
        if exc.stdout:
            partial = exc.stdout if isinstance(exc.stdout, str) else exc.stdout.decode(errors="replace")
        return 124, partial + f"\n\nTimed out after {timeout} seconds.", time.time() - started
    except FileNotFoundError:
        return 127, "arduino-cli was not found.", time.time() - started


def status(force: bool = False) -> dict:
    global _cached_status, _cached_at
    now = time.time()
    if not force and _cached_status and now - _cached_at < 30:
        return _cached_status
    cli = find_cli()
    result = {"installed": bool(cli), "path": cli, "version": None}
    if cli:
        code, output, _ = _run(cli, ["version"], timeout=8)
        if code == 0:
            result["version"] = output.strip().splitlines()[0] if output.strip() else "installed"
        else:
            result["installed"] = False
            result["error"] = output.strip()[:300]
    _cached_status, _cached_at = result, now
    return result


def _missing_issue() -> dict:
    return {
        "rule_id": "arduino-cli-missing",
        "title": "arduino-cli is not installed",
        "severity": "info",
        "category": "toolbox",
        "explanation": "Phobos can read serial logs and check code without arduino-cli, but one-click compile/upload "
                       "needs it. It is the same command-line tool the Arduino IDE uses.",
        "fixes": [
            "Download it from https://arduino.github.io/arduino-cli/latest/installation/",
            "Or run: winget install --id ArduinoSA.CLI -e",
            "Install the board core once: arduino-cli core install arduino:avr (or esp32:esp32)",
            "Restart Phobos afterwards."
        ],
        "matched": "",
    }


def compile_or_upload(code: str, fqbn: str, port: str | None, upload: bool):
    st = status()
    if not st["installed"] or not st["path"]:
        return {"ok": False, "installed": False, "output": "", "issues": [_missing_issue()],
                "seconds": 0, "fqbn": fqbn}
    if not FQBN_RE.match(fqbn or ""):
        return {"ok": False, "installed": True, "output": "", "seconds": 0, "fqbn": fqbn,
                "issues": [{"rule_id": "bad-fqbn", "title": "Invalid board id (FQBN)",
                            "severity": "critical", "category": "toolbox",
                            "explanation": "The board identifier contains unexpected characters.",
                            "fixes": ["Select the board again from the list."], "matched": fqbn}]}
    if upload and not port:
        return {"ok": False, "installed": True, "output": "", "seconds": 0, "fqbn": fqbn,
                "issues": [{"rule_id": "no-port", "title": "Select a serial port first",
                            "severity": "critical", "category": "toolbox",
                            "explanation": "Uploading needs the COM port of the connected board.",
                            "fixes": ["Pick the port in the Upload section."], "matched": ""}]}
    if port and not PORT_RE.match(port):
        return {"ok": False, "installed": True, "output": "", "seconds": 0, "fqbn": fqbn,
                "issues": [{"rule_id": "bad-port", "title": "Invalid port name",
                            "severity": "critical", "category": "toolbox",
                            "explanation": "The port name contains unexpected characters.",
                            "fixes": ["Select the port again from the list."], "matched": port}]}
    if len(code.encode("utf-8", errors="ignore")) > MAX_CODE_BYTES:
        return {"ok": False, "installed": True, "output": "", "seconds": 0, "fqbn": fqbn,
                "issues": [{"rule_id": "code-too-large", "title": "Sketch is too large",
                            "severity": "critical", "category": "toolbox",
                            "explanation": "The pasted sketch exceeds the size limit.",
                            "fixes": ["Paste only the .ino contents."], "matched": ""}]}

    cli = st["path"]
    tmp = tempfile.mkdtemp(prefix="phobos-")
    sketch_dir = os.path.join(tmp, "Sketch")
    os.makedirs(sketch_dir, exist_ok=True)
    with open(os.path.join(sketch_dir, "Sketch.ino"), "w", encoding="utf-8") as fh:
        fh.write(code)

    output = ""
    ok = True
    total = 0.0
    code_rc, out, secs = _run(cli, ["compile", "--fqbn", fqbn, sketch_dir], timeout=240)
    output += out
    total += secs
    if code_rc != 0:
        ok = False
    elif upload:
        code_rc, out, secs = _run(cli, ["upload", "-p", port, "--fqbn", fqbn, sketch_dir], timeout=180)
        output += "\n" + out
        total += secs
        ok = code_rc == 0

    issues = analyze_log(output, None)
    if not issues and not ok:
        issues = [{
            "rule_id": "toolbox-failed", "title": "arduino-cli reported an error",
            "severity": "critical", "category": "toolbox",
            "explanation": "The command failed. Read the tail of the output for the exact reason.",
            "fixes": ["Check the output above.", "Verify the board core and port are correct."],
            "matched": "",
        }]
    return {"ok": ok, "installed": True, "output": output.strip()[-20000:],
            "issues": issues, "seconds": round(total, 1), "fqbn": fqbn}
