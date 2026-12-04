"""How Ukiyomi runs: from its source (the project's Python, .venv folder) or as an installed application
(Ukiyomi.exe built by PyInstaller, see packaging/). Only this module makes the difference: the rest of the code
asks it where its files are and which command relaunches the application or the Yomitan bridge.
"""
from __future__ import annotations

import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
APP_EXE, BRIDGE_EXE = "Ukiyomi.exe", "ukiyomi-bridge.exe"
SOURCE_ROOT = Path(__file__).resolve().parent.parent


def resources() -> Path:
    """Folder of the files shipped with Ukiyomi (assets/, data/): the project's, or the exe's."""
    return Path(getattr(sys, "_MEIPASS", SOURCE_ROOT)) if FROZEN else SOURCE_ROOT


def app_dir() -> Path:
    """Application folder: the project's, or the one where Ukiyomi.exe is installed."""
    return Path(sys.executable).resolve().parent if FROZEN else SOURCE_ROOT


def _venv_python(windowed: bool) -> Path:
    if sys.platform != "win32":                   # macOS, Linux: no console window to avoid, one python
        exe = Path(sys.prefix) / "bin" / "python"
        return exe if exe.exists() else Path(sys.executable)
    name = "pythonw.exe" if windowed else "python.exe"
    exe = Path(sys.prefix) / "Scripts" / name     # project environment (.venv)
    return exe if exe.exists() else Path(sys.executable).with_name(name)


def app_command(args: str = "run") -> tuple[Path, str]:
    """(program, arguments) that launch Ukiyomi without a console window: start with Windows, shortcuts."""
    if FROZEN:
        return app_dir() / APP_EXE, "" if args == "run" else args
    return _venv_python(windowed=True), f"-m ukiyomi {args}".strip()


def bridge_command() -> tuple[Path, str]:
    """(program, arguments) of the Yomitan bridge, launched by the browser (console program: it talks through
    standard input and output; the browser shows no window)."""
    if FROZEN:
        return app_dir() / BRIDGE_EXE, ""
    return _venv_python(windowed=False), "-u -m ukiyomi bridge"


def command_line(target: Path, args: str) -> str:
    return f'"{target}" {args}'.strip()
