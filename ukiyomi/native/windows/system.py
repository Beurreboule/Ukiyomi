"""Windows: folders, interface language, keyboard layout, start with Windows, screen scaling."""
from __future__ import annotations

import ctypes
import locale
import os
import winreg
from pathlib import Path


def _windows_dir(variable: str, fallback: str) -> Path:
    return Path(os.environ.get(variable) or Path.home() / fallback)


# Usual Windows folders: settings in AppData\Roaming (small: they may follow the user to another PC), the rest
# in AppData\Local: imported dictionaries (hundreds of MB, never roamed) and the log
CONFIG_DIR = _windows_dir("APPDATA", "AppData/Roaming") / "Ukiyomi"
DATA_DIR = _windows_dir("LOCALAPPDATA", "AppData/Local") / "Ukiyomi"
LOG_DIR = DATA_DIR / "logs"


def system_language() -> str:
    """Language of Windows' interface ("fr", "en"…)."""
    try:
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        name = locale.windows_locale.get(lcid, "")
    except (AttributeError, OSError):
        name = locale.getlocale()[0] or ""
    return name.split("_")[0].lower()


# position of the letters of a QWERTY keyboard (position codes, "scancodes")
QWERTY_SCANCODES = {c: 0x10 + i for i, c in enumerate("qwertyuiop")}
QWERTY_SCANCODES.update({c: 0x1E + i for i, c in enumerate("asdfghjkl")})
QWERTY_SCANCODES.update({c: 0x2C + i for i, c in enumerate("zxcvbnm")})


def key_at(scancode: int, fallback: str) -> str:
    """Letter of the key at this place of the keyboard, according to Windows' layout (AZERTY, QWERTY…)."""
    try:
        vk = ctypes.windll.user32.MapVirtualKeyW(scancode, 1)   # MAPVK_VSC_TO_VK
    except (AttributeError, OSError):
        vk = 0
    return chr(vk).lower() if 0x41 <= vk <= 0x5A else fallback


def physical_key(qwerty_letter: str) -> str:
    """Letter found, on the user's keyboard, at the place of this letter of a QWERTY keyboard
    ("a" -> "q" in AZERTY)."""
    return key_at(QWERTY_SCANCODES[qwerty_letter], qwerty_letter)


def open_capture():
    """mss screen capture: `mss.MSS` (mss ≥ 10.2), or the old `mss.mss` (announced as going away)."""
    import mss
    return (getattr(mss, "MSS", None) or mss.mss)()


def screen_readable() -> bool:
    """Windows asks for no permission to capture the screen."""
    return True


_AUDIO_ALIAS = "ukiyomi_audio"


def play_audio(path: Path) -> bool:
    """Plays an MP3 file without waiting (Windows' MCI, nothing to install); the previous sound stops."""
    try:
        mci = ctypes.windll.winmm.mciSendStringW
    except (AttributeError, OSError):
        return False
    mci.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
    mci(f"close {_AUDIO_ALIAS}", None, 0, None)
    if mci(f'open "{path}" type mpegvideo alias {_AUDIO_ALIAS}', None, 0, None) != 0:
        return False
    return mci(f"play {_AUDIO_ALIAS}", None, 0, None) == 0


_DPI_AWARE = False


def make_dpi_aware() -> None:
    """Coordinates in physical pixels, even with a Windows scaling ≠ 100 % (once is enough)."""
    global _DPI_AWARE
    if _DPI_AWARE:
        return
    _DPI_AWARE = True
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per screen
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- start with Windows
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "Ukiyomi"
LEGACY_RUN_VALUES = ("OCR_jpn",)


def autostart_command() -> str:
    """Command launched at sign-in, without a console (pythonw -m ukiyomi run, or Ukiyomi.exe)."""
    from ...runtime import app_command, command_line
    return command_line(*app_command("run"))


def autostart_enabled(key: str = RUN_KEY, value: str = RUN_VALUE) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            winreg.QueryValueEx(k, value)
            return True
    except OSError:
        return False


def set_autostart(on: bool, key: str = RUN_KEY, value: str = RUN_VALUE,
                  legacy: tuple[str, ...] = LEGACY_RUN_VALUES) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
        if on:
            winreg.SetValueEx(k, value, 0, winreg.REG_SZ, autostart_command())
        for name in (legacy if on else (value, *legacy)):  # the old "OCR_jpn" entry disappears
            try:
                winreg.DeleteValue(k, name)
            except FileNotFoundError:
                pass


def refresh_autostart(key: str = RUN_KEY, value: str = RUN_VALUE,
                      legacy: tuple[str, ...] = LEGACY_RUN_VALUES) -> bool:
    """At launch: if starting with Windows is enabled (under this name or the old one), rewrites the command
    with the project's current path (folder renamed or moved). Returns True if it is enabled."""
    if not any(autostart_enabled(key, v) for v in (value, *legacy)):
        return False
    set_autostart(True, key, value, legacy)
    return True
