"""Pont de l'API Yomitan fourni par Ukiyomi : protocole avec l'extension, relais HTTP, installation."""
import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

from ukiyomi.bridge import CHROME_ORIGINS, FIREFOX_IDS, HOST_NAME, manifest

IS_WINDOWS = sys.platform == "win32"
if IS_WINDOWS:   # enregistrement auprès des navigateurs : propre à Windows (registre)
    from ukiyomi.native.windows.browsers import BROWSERS, launcher_text
    from ukiyomi.native.windows.browsers import bridge_registered as registered
    from ukiyomi.native.windows.browsers import install_bridge as install


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class FakeExtension:
    """Joue l'extension Yomitan : lit les demandes du pont, répond avec le mot demandé."""

    def __init__(self, proc):
        self.proc, self.seen = proc, []
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        out, inp = self.proc.stdout, self.proc.stdin
        while True:
            raw = out.read(4)
            if len(raw) < 4:
                return
            msg = json.loads(out.read(struct.unpack("@I", raw)[0]).decode("utf-8"))
            self.seen.append(msg)
            data = json.dumps({"responseStatusCode": 200,
                               "data": {"action": msg["action"], "text": json.loads(msg["body"])["term"]}})
            try:
                inp.write(struct.pack("@I", len(data.encode())) + data.encode())
                inp.flush()
            except (OSError, ValueError):     # dialogue fermé par le test (navigateur fermé)
                return


def start_bridge(port, tmp):
    env = dict(os.environ, UKIYOMI_BRIDGE_PORT=str(port), LOCALAPPDATA=str(tmp))   # journal hors du vrai dossier
    if sys.platform != "win32":
        env["HOME"] = str(tmp)                                     # macOS : journal sous ~/Library
    proc = subprocess.Popen([sys.executable, "-u", "-m", "ukiyomi", "bridge"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, env=env, cwd=os.path.dirname(os.path.dirname(__file__)))
    ext = FakeExtension(proc)
    for _ in range(100):
        try:
            if post(port, "serverVersion", {}) == {"version": 1}:
                return proc, ext
        except OSError:
            time.sleep(0.05)
    proc.kill()
    raise AssertionError("le pont n'a pas démarré")


def post(port, action, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/{action}", data=json.dumps(body).encode(), method="POST")
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.loads(r.read().decode("utf-8"))


def test_bridge_relays_requests_and_a_new_bridge_takes_over_the_port(tmp_path):
    port = free_port()
    first, ext = start_bridge(port, tmp_path)
    try:
        assert post(port, "termEntries", {"term": "食べる"}) == {"action": "termEntries", "text": "食べる"}
        assert ext.seen[0]["action"] == "termEntries" and ext.seen[0]["params"] == {}
        second, ext2 = start_bridge(port, tmp_path)                    # navigateur relancé : le nouveau pont prend le port
        try:
            assert first.wait(timeout=5) == 0                # l'ancien s'est arrêté de lui-même
            # le nouveau prend le port au plus 0,25 s plus tard (Windows réessaie seul une connexion refusée,
            # macOS non : on attend qu'il réponde)
            for _ in range(40):
                try:
                    answer = post(port, "termEntries", {"term": "読む"})
                    break
                except OSError:
                    time.sleep(0.05)
            assert answer["text"] == "読む" and ext2.seen
        finally:
            second.kill()
    finally:
        first.kill()


def test_manifests_name_the_yomitan_extension_of_each_browser_family(tmp_path):
    bat = tmp_path / "yomitan_bridge.bat"
    fx, ch = manifest("firefox", bat), manifest("chrome", bat)
    assert fx["name"] == ch["name"] == HOST_NAME and fx["type"] == "stdio" and fx["path"] == str(bat)
    assert fx["allowed_extensions"] == FIREFOX_IDS and "allowed_origins" not in fx
    assert ch["allowed_origins"] == CHROME_ORIGINS and "allowed_extensions" not in ch


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows uniquement")
def test_windows_launcher_runs_the_bridge(tmp_path):
    assert launcher_text(tmp_path / "python.exe").endswith('python.exe" -u -m ukiyomi bridge\r\n')


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows uniquement")
def test_install_registers_every_browser_and_is_read_back(tmp_path):
    import winreg
    prefix = "Software\\ukiyomi_tests_bridge\\"
    try:
        assert set(registered(prefix).values()) == {None}
        assert install(folder=tmp_path, key_prefix=prefix, python=tmp_path / "python.exe") == list(BROWSERS)
        found = registered(prefix)
        assert found["firefox"] == tmp_path / "yomitan_api_firefox.json"
        assert found["edge"] == found["chrome"] == tmp_path / "yomitan_api_chrome.json"
        assert json.loads(found["firefox"].read_text(encoding="utf-8"))["path"] == str(tmp_path / "yomitan_bridge.bat")
    finally:
        def drop(key):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                    while True:
                        try:
                            name = winreg.EnumKey(k, 0)
                        except OSError:
                            break
                        drop(key + "\\" + name)
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except OSError:
                pass
        drop(prefix.rstrip("\\"))


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows uniquement")
def test_uninstall_removes_only_ukiyomi_keys(tmp_path):
    import winreg
    from ukiyomi.native.windows.browsers import uninstall_bridge as uninstall
    prefix = "Software\\ukiyomi_tests_uninstall\\"
    other = tmp_path / "yomitan-api"
    other.mkdir()
    (other / "yomitan_api.json").write_text("{}", encoding="utf-8")
    try:
        install(("firefox", "chrome"), folder=tmp_path / "ours", key_prefix=prefix, python=tmp_path / "python.exe")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"{prefix}{BROWSERS['edge'][0]}\\{HOST_NAME}") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, str(other / "yomitan_api.json"))   # autre yomitan-api
        assert sorted(uninstall(tmp_path / "ours", prefix)) == ["chrome", "firefox"]
        found = registered(prefix)
        assert found["firefox"] is None and found["chrome"] is None and found["edge"] == other / "yomitan_api.json"
        assert not list((tmp_path / "ours").glob("*.json"))
    finally:
        def drop(key):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                    while True:
                        try:
                            name = winreg.EnumKey(k, 0)
                        except OSError:
                            break
                        drop(key + "\\" + name)
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except OSError:
                pass
        drop(prefix.rstrip("\\"))


def test_a_web_page_cannot_stop_the_bridge_and_a_closed_browser_frees_the_port(tmp_path):
    port = free_port()
    proc, ext = start_bridge(port, tmp_path)
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/ukiyomiBridgeQuit", data=b"", method="POST")
        with pytest.raises(urllib.error.HTTPError) as refused:     # requête « simple » d'une page web : refusée
            urllib.request.urlopen(req, timeout=3)
        assert refused.value.code == 403 and proc.poll() is None
        proc.stdin.close()                                          # le navigateur ferme le dialogue
        with pytest.raises(OSError):
            post(port, "termEntries", {"term": "猫"})
        assert proc.wait(timeout=5) == 0                            # pont arrêté : port libéré
    finally:
        proc.kill()


def test_web_pages_cannot_use_the_bridge(tmp_path):
    """Une page web (origine http(s), « null », ou nom qui pointe vers 127.0.0.1) ne lit rien et n'apprend
    même pas que le pont existe ; programmes de ce PC et extensions du navigateur : acceptés."""
    port = free_port()
    proc, ext = start_bridge(port, tmp_path)
    try:
        def ask(headers):
            req = urllib.request.Request(f"http://127.0.0.1:{port}/termEntries", method="POST", headers=headers,
                                         data=json.dumps({"term": "猫"}).encode())
            try:
                with urllib.request.urlopen(req, timeout=3) as r:
                    return r.status
            except urllib.error.HTTPError as e:
                return e.code
        for headers in ({"Origin": "https://example.com"}, {"Origin": "null"},
                        {"Host": f"evil.example:{port}"}, {"Host": f"[::1]:{port}"},
                        {"Content-Length": "99999999"}):
            assert ask(headers) in (403, 413), headers
        assert ext.seen == []                                       # rien n'est arrivé à l'extension
        assert ask({}) == 200 and ask({"Host": f"localhost:{port}"}) == 200
        assert ask({"Origin": "chrome-extension://abcdefghijklmnop"}) == 200
    finally:
        proc.kill()
