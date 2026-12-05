"""Bridge between the Yomitan extension of the browser and Yomitan's local API (http://127.0.0.1:19633).

The browser starts this program ("native messaging") when Yomitan has the "Enable Yomitan API" option:
it talks with the extension through its standard input / output (JSON messages preceded by their length on
4 bytes) and opens the HTTP API that Ukiyomi queries. Same protocol as the yomitan-api project, rewritten here
so that Ukiyomi can install it by itself, without Python or a separate script.

    python -m ukiyomi bridge                  (started by the browser, never by hand)

The registration with browsers depends on the system: native/<system>/browsers.py (Windows: one description
file per family, Firefox and its forks such as Zen; Chrome, Edge, Brave, Chromium, and one registry key per
browser). Here: the bridge itself and the shared content of the description file (manifest).
"""
from __future__ import annotations

import http.server
import json
import logging
import os
import socket
import struct
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import BinaryIO, Optional

HOST_NAME = "yomitan_api"          # name the Yomitan extension asks the browser for
ADDR, PORT = "127.0.0.1", 19633
PROTOCOL_VERSION = 1               # answer to "serverVersion" (as yomitan-api)
FIREFOX_IDS = ["{6b733b82-9261-47ee-a595-2dda294a4d08}"]                    # Yomitan on addons.mozilla.org
CHROME_ORIGINS = ["chrome-extension://likgccmbimhjbgkjambclfkhldnlhbnn/"]   # Yomitan on the Chrome Web Store
STARTUP_WAIT_S = 5.0   # port still taken by the previous bridge (browser restarted): longest wait
QUIT_ACTION = "ukiyomiBridgeQuit"   # asked by a new bridge to the previous one, which frees the port
QUIT_HEADER = "X-Ukiyomi-Bridge"    # header required for this request (see do_POST)
LOCAL_HOSTS = ("127.0.0.1", "localhost")   # accepted Host header: the bridge is addressed from this PC only
# accepted requests: programs of this PC (no origin) and browser extensions; not web pages
EXTENSION_ORIGINS = ("chrome-extension://", "moz-extension://", "safari-web-extension://")
MAX_BODY = 1_000_000                # a lookup fits in a few hundred bytes

log = logging.getLogger("ukiyomi.bridge")


# ---------------------------------------------------------------- talking with the extension
class Extension:
    """Messages exchanged with the extension through standard input / output (one at a time)."""

    def __init__(self, inp: BinaryIO, out: BinaryIO) -> None:
        self.inp, self.out = inp, out
        self.lock = threading.Lock()

    def read(self) -> Optional[dict]:
        raw = self.inp.read(4)
        if len(raw) < 4:
            return None                      # browser closed
        size = struct.unpack("@I", raw)[0]
        return json.loads(self.inp.read(size).decode("utf-8"))

    def write(self, message: dict) -> None:
        data = json.dumps(message).encode("utf-8")
        self.out.write(struct.pack("@I", len(data)) + data)
        self.out.flush()

    def ask(self, message: dict) -> Optional[dict]:
        """The extension's answer, or None if the browser closed the channel."""
        with self.lock:
            try:
                self.write(message)
                return self.read()
            except (OSError, ValueError):   # pipe closed, truncated message
                return None


def make_handler(extension: Extension, stop):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:   # no console output (it is the channel to the browser)
            pass

        def _reply(self, status: int, data) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "*")
            self.send_header("Access-Control-Allow-Headers", "*")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _from_this_pc(self) -> bool:
            """Request from a program of this PC (Ukiyomi, a script, an extension), not from a web page: a
            browser attaches the page's origin to each of its POST requests, and a page that points
            its own name to 127.0.0.1 ("DNS rebinding") keeps it in the Host header. So a web page
            can neither read Yomitan's dictionaries through this bridge nor know that it exists."""
            origin = self.headers.get("Origin")
            if origin is not None and not origin.startswith(EXTENSION_ORIGINS):
                return False
            host = (self.headers.get("Host") or "").strip().lower()
            if host.startswith("["):
                return False
            return host.rsplit(":", 1)[0] in LOCAL_HOSTS

        def do_POST(self) -> None:
            if not self._from_this_pc():
                self._reply(403, {})
                return
            try:
                size = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                size = -1
            if not 0 <= size <= MAX_BODY:
                self._reply(413, {})
                return
            url = urllib.parse.urlparse(self.path)
            action = url.path.lstrip("/")
            body = self.rfile.read(size).decode("utf-8", errors="replace")
            if action in ("", "serverVersion"):
                self._reply(200, {"version": PROTOCOL_VERSION})
                return
            if action == QUIT_ACTION:
                # only when asked by another bridge: a web page cannot add this header without
                # the server's prior permission (refused), so it cannot stop the bridge
                if self.headers.get(QUIT_HEADER) != "quit":
                    self._reply(403, {})
                    return
                self._reply(200, {})
                stop()
                return
            if action == "favicon.ico":
                self._reply(400, {})
                return
            answer = extension.ask({"action": action, "params": urllib.parse.parse_qs(url.query), "body": body})
            if answer is None:                   # browser closed during the request
                self._reply(503, {"error": "browser closed"})
                stop()
                return
            self._reply(int(answer.get("responseStatusCode", 500)), answer.get("data"))

        def _not_allowed(self) -> None:
            self.send_error(405, "only POST is accepted")

        do_GET = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = _not_allowed

    return Handler


def ask_previous_to_quit(port: int) -> None:
    """Browser restarted: the previous bridge may still hold the port; it is asked to free it
    (without killing anything: the number of an old process may have been reused by another program)."""
    try:
        req = urllib.request.Request(f"http://{ADDR}:{port}/{QUIT_ACTION}", data=b"", method="POST",
                                     headers={QUIT_HEADER: "quit"})
        urllib.request.urlopen(req, timeout=1.0).close()
    except OSError:
        pass                                  # no previous bridge, or another program: wait


class ExclusiveServer(http.server.HTTPServer):
    """Server that has the port to itself. (On Windows, address reuse, on by default,
    would let two bridges listen on the same port.)
    On macOS and Linux, address reuse never lets two servers listen on one port; it is needed there so that a
    new bridge can take the port as soon as the old one leaves it (not a minute later, TIME_WAIT)."""
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # Not HTTPServer.server_bind(): its socket.getfqdn() looks the address up on the network, which
        # blocks for seconds on a Mac (the browser gives up on the bridge meanwhile). The name is not used.
        super(http.server.HTTPServer, self).server_bind()
        self.server_name, self.server_port = self.server_address[:2]


def serve(inp: BinaryIO, out: BinaryIO, port: int = PORT) -> int:
    """Relays the HTTP API to the extension until the browser closes."""
    deadline = time.monotonic() + STARTUP_WAIT_S
    asked = False
    while True:
        try:
            server = ExclusiveServer((ADDR, port), make_handler(Extension(inp, out), lambda: stop()))
            break
        except OSError:
            if not asked:
                ask_previous_to_quit(port)
                asked = True
            if time.monotonic() > deadline:
                log.exception("port %d already taken", port)
                return 1
            time.sleep(0.25)

    def stop() -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    log.info("Yomitan bridge ready (port %d, process %d)", port, os.getpid())
    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0


def main() -> int:
    from .config import LOG_DIR
    try:
        from logging.handlers import RotatingFileHandler
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(LOG_DIR / "bridge.log", maxBytes=200_000, backupCount=1, encoding="utf-8")
        logging.basicConfig(handlers=[handler], level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    except OSError:
        pass
    try:
        return serve(sys.stdin.buffer, sys.stdout.buffer, int(os.environ.get("UKIYOMI_BRIDGE_PORT") or PORT))
    except Exception:  # noqa: BLE001 — nothing may go to standard output
        log.exception("Yomitan bridge stopped")
        return 1


# ---------------------------------------------------------------- description of the bridge (shared)
def host_dir() -> Path:
    from .config import LOG_DIR
    return LOG_DIR.parent / "yomitan_bridge"


def manifest(family: str, launcher: Path) -> dict:
    data = {"name": HOST_NAME, "description": "Yomitan API (Ukiyomi)", "type": "stdio", "path": str(launcher)}
    if family == "firefox":
        data["allowed_extensions"] = list(FIREFOX_IDS)
    else:
        data["allowed_origins"] = list(CHROME_ORIGINS)
    return data
