"""Windows: registering the Yomitan bridge with the browsers ("native messaging"): one description file per
family in Ukiyomi's folder, and one registry key per browser that points to it."""
from __future__ import annotations

import json
import winreg
from pathlib import Path
from typing import Optional

from ... import bridge
from ...bridge import HOST_NAME, manifest

# navigateur -> (clé du registre sous HKEY_CURRENT_USER, famille du fichier de description)
BROWSERS = {
    "firefox": (r"Software\Mozilla\NativeMessagingHosts", "firefox"),   # aussi Zen (dérivés qui lisent la clé de Firefox)
    "chrome": (r"Software\Google\Chrome\NativeMessagingHosts", "chrome"),
    "edge": (r"Software\Microsoft\Edge\NativeMessagingHosts", "chrome"),
    "brave": (r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts", "chrome"),
    "chromium": (r"Software\Chromium\NativeMessagingHosts", "chrome"),
}


def launcher_text(python: Path, arguments: str = "-u -m ukiyomi bridge") -> str:
    """Fichier .bat lancé par le navigateur (depuis les sources : le Python d'Ukiyomi, en mode pont)."""
    return f'@echo off\r\n"{python}" {arguments}\r\n'


def install_bridge(browsers=tuple(BROWSERS), folder: Optional[Path] = None, key_prefix: str = "",
                   python: Optional[Path] = None) -> list[str]:
    """Installe le pont pour ces navigateurs (remplace une autre installation de yomitan-api). Renvoie la
    liste des navigateurs enregistrés. `key_prefix` : pour les tests (clé de registre à part)."""
    from ...runtime import FROZEN, bridge_command
    folder = folder or bridge.host_dir()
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


def bridge_registered(key_prefix: str = "") -> dict[str, Optional[Path]]:
    """Navigateur -> fichier de description du pont enregistré (le nôtre ou celui de yomitan-api), ou None."""
    out: dict[str, Optional[Path]] = {}
    for browser, (key, _family) in BROWSERS.items():
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{key_prefix}{key}\\{HOST_NAME}") as k:
                value = winreg.QueryValueEx(k, "")[0]
            out[browser] = Path(value) if value and Path(value).exists() else None
        except OSError:
            out[browser] = None
    return out


def uninstall_bridge(folder: Optional[Path] = None, key_prefix: str = "") -> list[str]:
    """Retire le pont d'Ukiyomi (désinstallation) : seulement les clés qui pointent vers ses propres fichiers,
    pour ne pas casser une autre installation de yomitan-api. Renvoie les navigateurs concernés."""
    folder = (folder or bridge.host_dir()).resolve()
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
