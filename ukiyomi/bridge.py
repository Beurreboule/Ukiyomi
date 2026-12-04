"""Pont entre l'extension Yomitan du navigateur et l'API locale de Yomitan (http://127.0.0.1:19633).

Le navigateur lance ce programme (« native messaging ») quand Yomitan a l'option « Enable Yomitan API » :
il dialogue avec l'extension par son entrée / sa sortie standard (messages JSON précédés de leur longueur sur
4 octets) et ouvre l'API HTTP qu'Ukiyomi interroge. Même protocole que le projet yomitan-api, réécrit ici
pour qu'Ukiyomi puisse l'installer lui-même, sans Python ni script à part.

    python -m ukiyomi bridge                  (lancé par le navigateur, jamais à la main)

L'enregistrement auprès des navigateurs dépend du système : native/<système>/browsers.py (Windows : un fichier
de description par famille, Firefox et ses dérivés comme Zen ; Chrome, Edge, Brave, Chromium, et une clé de
registre par navigateur). Ici : le pont lui-même et le contenu commun du fichier de description (manifest).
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

HOST_NAME = "yomitan_api"          # nom que l'extension Yomitan demande au navigateur
ADDR, PORT = "127.0.0.1", 19633
PROTOCOL_VERSION = 1               # réponse à « serverVersion » (comme yomitan-api)
FIREFOX_IDS = ["{6b733b82-9261-47ee-a595-2dda294a4d08}"]                    # Yomitan sur addons.mozilla.org
CHROME_ORIGINS = ["chrome-extension://likgccmbimhjbgkjambclfkhldnlhbnn/"]   # Yomitan sur le Chrome Web Store
STARTUP_WAIT_S = 5.0   # port encore pris par le pont d'avant (navigateur relancé) : attente maximale
QUIT_ACTION = "ukiyomiBridgeQuit"   # demandé par un nouveau pont à celui d'avant, qui libère le port
QUIT_HEADER = "X-Ukiyomi-Bridge"    # en-tête exigé pour cette demande (voir do_POST)
LOCAL_HOSTS = ("127.0.0.1", "localhost")   # en-tête Host accepté : le pont n'est adressé que de ce PC
# requêtes acceptées : programmes de ce PC (aucune origine) et extensions du navigateur ; pas les pages web
EXTENSION_ORIGINS = ("chrome-extension://", "moz-extension://", "safari-web-extension://")
MAX_BODY = 1_000_000                # une recherche tient en quelques centaines d'octets

log = logging.getLogger("ukiyomi.bridge")


# ---------------------------------------------------------------- dialogue avec l'extension
class Extension:
    """Messages échangés avec l'extension par l'entrée / la sortie standard (un à la fois)."""

    def __init__(self, inp: BinaryIO, out: BinaryIO) -> None:
        self.inp, self.out = inp, out
        self.lock = threading.Lock()

    def read(self) -> Optional[dict]:
        raw = self.inp.read(4)
        if len(raw) < 4:
            return None                      # navigateur fermé
        size = struct.unpack("@I", raw)[0]
        return json.loads(self.inp.read(size).decode("utf-8"))

    def write(self, message: dict) -> None:
        data = json.dumps(message).encode("utf-8")
        self.out.write(struct.pack("@I", len(data)) + data)
        self.out.flush()

    def ask(self, message: dict) -> Optional[dict]:
        """Réponse de l'extension, ou None si le navigateur a fermé le dialogue."""
        with self.lock:
            try:
                self.write(message)
                return self.read()
            except (OSError, ValueError):   # tuyau fermé, message tronqué
                return None


def make_handler(extension: Extension, stop):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:   # pas de sortie console (elle sert au dialogue)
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
            """Requête d'un programme de ce PC (Ukiyomi, un script, une extension), pas d'une page web : un
            navigateur joint l'origine de la page à chacune de ses requêtes POST, et une page qui fait pointer
            son propre nom vers 127.0.0.1 (« DNS rebinding ») le garde dans l'en-tête Host. Une page web ne
            peut donc ni lire les dictionnaires de Yomitan par ce pont, ni savoir qu'il existe."""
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
                # seulement à la demande d'un autre pont : une page web ne peut pas ajouter cet en-tête sans
                # l'autorisation préalable du serveur (refusée), elle ne peut donc pas couper le pont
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
            if answer is None:                   # navigateur fermé pendant la requête
                self._reply(503, {"error": "browser closed"})
                stop()
                return
            self._reply(int(answer.get("responseStatusCode", 500)), answer.get("data"))

        def _not_allowed(self) -> None:
            self.send_error(405, "only POST is accepted")

        do_GET = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = _not_allowed

    return Handler


def ask_previous_to_quit(port: int) -> None:
    """Navigateur relancé : le pont d'avant tient peut-être encore le port ; on lui demande de le libérer
    (sans rien tuer : le numéro d'un ancien processus a pu être repris par un autre programme)."""
    try:
        req = urllib.request.Request(f"http://{ADDR}:{port}/{QUIT_ACTION}", data=b"", method="POST",
                                     headers={QUIT_HEADER: "quit"})
        urllib.request.urlopen(req, timeout=1.0).close()
    except OSError:
        pass                                  # pas de pont d'avant, ou un autre programme : on attend


class ExclusiveServer(http.server.HTTPServer):
    """Serveur qui a le port pour lui seul. (Sous Windows, la réutilisation d'adresse, active par défaut,
    laisserait deux ponts écouter le même port.)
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
    """Relaie l'API HTTP vers l'extension jusqu'à la fermeture du navigateur."""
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
                log.exception("port %d déjà pris", port)
                return 1
            time.sleep(0.25)

    def stop() -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    log.info("pont Yomitan prêt (port %d, processus %d)", port, os.getpid())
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
    except Exception:  # noqa: BLE001 — rien ne doit aller sur la sortie standard
        log.exception("pont Yomitan arrêté")
        return 1


# ---------------------------------------------------------------- description du pont (commune)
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
