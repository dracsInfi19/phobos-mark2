"""Phobos launcher.

Run:  python app.py
Then open http://127.0.0.1:8765 (the browser opens automatically).
"""

from __future__ import annotations

import socket
import threading
import webbrowser

import uvicorn

from backend.main import app  # noqa: F401  (lets Vercel use app.py as entrypoint)

HOST = "127.0.0.1"
PREFERRED_PORT = 8765


def _available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
            return True
        except OSError:
            return False


def pick_port() -> int:
    if _available(PREFERRED_PORT):
        return PREFERRED_PORT
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def main():
    port = pick_port()
    url = f"http://{HOST}:{port}"
    print("")
    print("  Phobos 0.2 - IoT project debugger")
    print(f"  Local server: {url}")
    print("  Press Ctrl+C to stop.")
    print("")
    threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run("backend.main:app", host=HOST, port=port, log_level="warning")


if __name__ == "__main__":
    main()
