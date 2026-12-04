"""Comment Ukiyomi tourne : depuis ses sources (Python du projet, dossier .venv) ou en application installée
(Ukiyomi.exe construit par PyInstaller, voir packaging/). Seul ce module fait la différence : le reste du code
lui demande où sont ses fichiers et quelle commande relance l'application ou le pont Yomitan.
"""
from __future__ import annotations

import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
APP_EXE, BRIDGE_EXE = "Ukiyomi.exe", "ukiyomi-bridge.exe"
SOURCE_ROOT = Path(__file__).resolve().parent.parent


def resources() -> Path:
    """Dossier des fichiers fournis avec Ukiyomi (assets/, data/) : celui du projet, ou celui de l'exe."""
    return Path(getattr(sys, "_MEIPASS", SOURCE_ROOT)) if FROZEN else SOURCE_ROOT


def app_dir() -> Path:
    """Dossier de l'application : celui du projet, ou celui où Ukiyomi.exe est installé."""
    return Path(sys.executable).resolve().parent if FROZEN else SOURCE_ROOT


def _venv_python(windowed: bool) -> Path:
    if sys.platform != "win32":                   # macOS, Linux: no console window to avoid, one python
        exe = Path(sys.prefix) / "bin" / "python"
        return exe if exe.exists() else Path(sys.executable)
    name = "pythonw.exe" if windowed else "python.exe"
    exe = Path(sys.prefix) / "Scripts" / name     # environnement du projet (.venv)
    return exe if exe.exists() else Path(sys.executable).with_name(name)


def app_command(args: str = "run") -> tuple[Path, str]:
    """(programme, arguments) qui lancent Ukiyomi sans fenêtre de console : démarrage avec Windows, raccourcis."""
    if FROZEN:
        return app_dir() / APP_EXE, "" if args == "run" else args
    return _venv_python(windowed=True), f"-m ukiyomi {args}".strip()


def bridge_command() -> tuple[Path, str]:
    """(programme, arguments) du pont Yomitan, lancé par le navigateur (programme console : il dialogue par
    l'entrée et la sortie standard ; le navigateur ne montre pas de fenêtre)."""
    if FROZEN:
        return app_dir() / BRIDGE_EXE, ""
    return _venv_python(windowed=False), "-u -m ukiyomi bridge"


def command_line(target: Path, args: str) -> str:
    return f'"{target}" {args}'.strip()
