"""Windows: folders, interface language, keyboard layout, start with Windows, screen scaling."""
from __future__ import annotations

import ctypes
import locale
import os
import winreg
from pathlib import Path


def _windows_dir(variable: str, fallback: str) -> Path:
    return Path(os.environ.get(variable) or Path.home() / fallback)


# Dossiers habituels de Windows : réglages dans AppData\Roaming, journal dans AppData\Local
CONFIG_DIR = _windows_dir("APPDATA", "AppData/Roaming") / "Ukiyomi"
LOG_DIR = _windows_dir("LOCALAPPDATA", "AppData/Local") / "Ukiyomi" / "logs"


def system_language() -> str:
    """Langue de l'interface de Windows (« fr », « en »…)."""
    try:
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        name = locale.windows_locale.get(lcid, "")
    except (AttributeError, OSError):
        name = locale.getlocale()[0] or ""
    return name.split("_")[0].lower()


# place des lettres d'un clavier QWERTY (codes de position, « scancodes »)
QWERTY_SCANCODES = {c: 0x10 + i for i, c in enumerate("qwertyuiop")}
QWERTY_SCANCODES.update({c: 0x1E + i for i, c in enumerate("asdfghjkl")})
QWERTY_SCANCODES.update({c: 0x2C + i for i, c in enumerate("zxcvbnm")})


def key_at(scancode: int, fallback: str) -> str:
    """Lettre de la touche à cette place du clavier, selon la disposition de Windows (AZERTY, QWERTY…)."""
    try:
        vk = ctypes.windll.user32.MapVirtualKeyW(scancode, 1)   # MAPVK_VSC_TO_VK
    except (AttributeError, OSError):
        vk = 0
    return chr(vk).lower() if 0x41 <= vk <= 0x5A else fallback


def physical_key(qwerty_letter: str) -> str:
    """Lettre qui se trouve, sur le clavier de l'utilisateur, à la place de cette lettre d'un clavier QWERTY
    (« a » -> « q » en AZERTY)."""
    return key_at(QWERTY_SCANCODES[qwerty_letter], qwerty_letter)


def open_capture():
    """Capture d'écran mss : `mss.MSS` (mss ≥ 10.2), ou l'ancien `mss.mss` (annoncé comme retiré à venir)."""
    import mss
    return (getattr(mss, "MSS", None) or mss.mss)()


def screen_readable() -> bool:
    """Windows ne demande aucune autorisation pour capturer l'écran."""
    return True


_AUDIO_ALIAS = "ukiyomi_audio"


def play_audio(path: Path) -> bool:
    """Joue un fichier MP3 sans attendre (MCI de Windows, sans rien à installer) ; le son précédent s'arrête."""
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
    """Coordonnées en pixels physiques, même avec une mise à l'échelle Windows ≠ 100 % (une fois suffit)."""
    global _DPI_AWARE
    if _DPI_AWARE:
        return
    _DPI_AWARE = True
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # par écran
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- démarrage avec Windows
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "Ukiyomi"
LEGACY_RUN_VALUES = ("OCR_jpn",)


def autostart_command() -> str:
    """Commande lancée à l'ouverture de session, sans console (pythonw -m ukiyomi run, ou Ukiyomi.exe)."""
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
        for name in (legacy if on else (value, *legacy)):  # l'ancienne entrée « OCR_jpn » disparaît
            try:
                winreg.DeleteValue(k, name)
            except FileNotFoundError:
                pass


def refresh_autostart(key: str = RUN_KEY, value: str = RUN_VALUE,
                      legacy: tuple[str, ...] = LEGACY_RUN_VALUES) -> bool:
    """Au lancement : si le démarrage avec Windows est activé (sous ce nom ou l'ancien), réécrit la commande
    avec le chemin actuel du projet (dossier renommé ou déplacé). Renvoie True s'il est activé."""
    if not any(autostart_enabled(key, v) for v in (value, *legacy)):
        return False
    set_autostart(True, key, value, legacy)
    return True
