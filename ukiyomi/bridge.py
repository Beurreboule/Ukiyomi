"""Pont entre l'extension Yomitan du navigateur et l'API locale de Yomitan (http://127.0.0.1:19633).

Le navigateur lance ce programme (« native messaging ») quand Yomitan a l'option « Enable Yomitan API » :
il dialogue avec l'extension par son entrée / sa sortie standard (messages JSON précédés de leur longueur sur
4 octets) et ouvre l'API HTTP qu'Ukiyomi interroge. Même protocole que le projet yomitan-api, réécrit ici
pour qu'Ukiyomi puisse l'installer lui-même, sans Python ni script à part.

    python -m ukiyomi bridge                  (lancé par le navigateur, jamais à la main)

install() l'enregistre auprès des navigateurs : un fichier de description par famille (Firefox et ses
dérivés comme Zen ; Chrome, Edge, Brave, Chromium) et une clé de registre par navigateur.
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
# navigateur -> (clé du registre sous HKEY_CURRENT_USER, famille du fichier de description)
BROWSERS = {
    "firefox": (r"Software\Mozilla\NativeMessagingHosts", "firefox"),   # aussi Zen (dérivés qui lisent la clé de Firefox)
    "chrome": (r"Software\Google\Chrome\NativeMessagingHosts", "chrome"),
    "edge": (r"Software\Microsoft\Edge\NativeMessagingHosts", "chrome"),
    "brave": (r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts", "chrome"),
    "chromium": (r"Software\Chromium\NativeMessagingHosts", "chrome"),
}
STARTUP_WAIT_S = 5.0   # port encore pris par le pont d'avant (navigateur relancé) : attente maximale
QUIT_ACTION = "ukiyomiBridgeQuit"   # demandé par un nouveau pont à celui d'avant, qui libère le port
QUIT_HEADER = "X-Ukiyomi-Bridge"    # en-tête exigé pour cette demande (voir do_POST)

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

        def do_POST(self) -> None:
            url = urllib.parse.urlparse(self.path)
            action = url.path.lstrip("/")
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8")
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
    laisserait deux ponts écouter le même port.)"""
    allow_reuse_address = False

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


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


# ---------------------------------------------------------------- installation auprès des navigateurs
def host_dir() -> Path:
    from .config import LOG_DIR
    return LOG_DIR.parent / "yomitan_bridge"


def launcher_text(python: Path, arguments: str = "-u -m ukiyomi bridge") -> str:
    """Fichier .bat lancé par le navigateur (depuis les sources : le Python d'Ukiyomi, en mode pont)."""
    return f'@echo off\r\n"{python}" {arguments}\r\n'


def manifest(family: str, launcher: Path) -> dict:
    data = {"name": HOST_NAME, "description": "Yomitan API (Ukiyomi)", "type": "stdio", "path": str(launcher)}
    if family == "firefox":
        data["allowed_extensions"] = list(FIREFOX_IDS)
    else:
        data["allowed_origins"] = list(CHROME_ORIGINS)
    return data


def install(browsers=tuple(BROWSERS), folder: Optional[Path] = None, key_prefix: str = "",
            python: Optional[Path] = None) -> list[str]:
    """Installe le pont pour ces navigateurs (remplace une autre installation de yomitan-api). Renvoie la
    liste des navigateurs enregistrés. `key_prefix` : pour les tests (clé de registre à part)."""
    import winreg
    from .runtime import FROZEN, bridge_command
    folder = folder or host_dir()
    folder.mkdir(parents=True, exist_ok=True)
    if FROZEN and python is None:            # application installée : le navigateur lance ukiyomi-bridge.exe
        launcher = bridge_command()[0]
    else:
        launcher = folder / "yomitan_bridge.bat"
        target, arguments = (python, "-u -m ukiyomi bridge") if python else bridge_command()
        launcher.write_text(launcher_text(target, arguments), encoding="utf-8", newline="")
    done = []
    for browser in browsers:
        key, family = BROWSERS[browser]
        path = folder / f"{HOST_NAME}_{family}.json"
        path.write_text(json.dumps(manifest(family, launcher), indent=2), encoding="utf-8")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"{key_prefix}{key}\\{HOST_NAME}") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, str(path))
        done.append(browser)
    return done


def registered(key_prefix: str = "") -> dict[str, Optional[Path]]:
    """Navigateur -> fichier de description du pont enregistré (le nôtre ou celui de yomitan-api), ou None."""
    import winreg
    out: dict[str, Optional[Path]] = {}
    for browser, (key, _family) in BROWSERS.items():
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{key_prefix}{key}\\{HOST_NAME}") as k:
                value = winreg.QueryValueEx(k, "")[0]
            out[browser] = Path(value) if value and Path(value).exists() else None
        except OSError:
            out[browser] = None
    return out


def uninstall(folder: Optional[Path] = None, key_prefix: str = "") -> list[str]:
    """Retire le pont d'Ukiyomi (désinstallation) : seulement les clés qui pointent vers ses propres fichiers,
    pour ne pas casser une autre installation de yomitan-api. Renvoie les navigateurs concernés."""
    import winreg
    folder = (folder or host_dir()).resolve()
    removed = []
    for browser, (key, _family) in BROWSERS.items():
        name = f"{key_prefix}{key}\\{HOST_NAME}"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, name) as k:
                value = winreg.QueryValueEx(k, "")[0]
        except OSError:
            continue
        if value and Path(value).resolve().parent == folder:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, name)
                removed.append(browser)
            except OSError:
                pass
    for f in folder.glob(f"{HOST_NAME}_*.json"):
        f.unlink(missing_ok=True)
    (folder / "yomitan_bridge.bat").unlink(missing_ok=True)
    return removed
