"""Fonctions Windows utilisées par l'interface : touches, souris, raccourcis globaux, capture."""
from __future__ import annotations

import ctypes
import sys
import threading
from ctypes import wintypes
from typing import Callable, Optional

IS_WINDOWS = sys.platform == "win32"

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY, WM_QUIT, WM_APP = 0x0312, 0x0012, 0x8000
WM_APP_REGISTER, WM_APP_UNREGISTER = WM_APP + 1, WM_APP + 2
WDA_NONE, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x11

VK = {
    "lbutton": 0x01, "rbutton": 0x02, "mbutton": 0x04, "backspace": 0x08, "tab": 0x09,
    "enter": 0x0D, "shift": 0x10, "ctrl": 0x11, "control": 0x11, "alt": 0x12, "pause": 0x13,
    "esc": 0x1B, "escape": 0x1B, "space": 0x20, "pgup": 0x21, "pgdown": 0x22, "end": 0x23,
    "home": 0x24, "ins": 0x2D, "insert": 0x2D, "del": 0x2E, "delete": 0x2E, "return": 0x0D,
}
VK.update({f"f{i}": 0x6F + i for i in range(1, 25)})
VK.update({c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"})
MODS = {"alt": MOD_ALT, "ctrl": MOD_CONTROL, "control": MOD_CONTROL, "shift": MOD_SHIFT, "win": MOD_WIN,
        "meta": MOD_WIN}


def qt_to_spec(text: str) -> Optional[str]:
    """« Ctrl+Alt+S » (texte d'un QKeySequence) -> « ctrl+alt+s », ou None si la combinaison n'est pas gérée."""
    if not text or "," in text:
        return None
    parts = [p.strip().lower() for p in text.split("+") if p.strip()]
    spec = "+".join("win" if p == "meta" else p for p in parts)
    try:
        parse_hotkey(spec)
    except ValueError:
        return None
    return spec


def parse_hotkey(spec: str) -> tuple[int, int]:
    """« alt+s » -> (MOD_ALT, VK_S). Lève ValueError si la combinaison est invalide."""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if not parts:
        raise ValueError("raccourci vide")
    *mods, key = parts
    mask = 0
    for m in mods:
        if m not in MODS:
            raise ValueError(f"modificateur inconnu : {m}")
        mask |= MODS[m]
    if key not in VK:
        raise ValueError(f"touche inconnue : {key}")
    return mask, VK[key]


if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = ctypes.c_int
    user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
    user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    kernel32.GetCurrentProcessId.restype = wintypes.DWORD
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    dwmapi = ctypes.WinDLL("dwmapi")
    dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    _MUTEX = None


def key_down(vk: int) -> bool:
    return bool(user32.GetAsyncKeyState(vk) & 0x8000) if IS_WINDOWS else False


def cursor_pos() -> tuple[int, int]:
    """Position de la souris en pixels physiques (le processus doit être « DPI aware »)."""
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


Rect = tuple[int, int, int, int]  # (gauche, haut, largeur, hauteur) en pixels physiques

_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


def window_rect_at(x: int, y: int) -> Optional[Rect]:
    """Cadre (sans ombre) de la fenêtre principale sous le point, ou None (bureau, barre des tâches,
    fenêtre de ce programme)."""
    if not IS_WINDOWS:
        return None
    hwnd = user32.WindowFromPoint(wintypes.POINT(x, y))
    if not hwnd:
        return None
    root = user32.GetAncestor(hwnd, 2)  # GA_ROOT
    if not root:
        return None
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(root, cls, 64)
    if cls.value in _SHELL_CLASSES:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(root, ctypes.byref(pid))
    if pid.value == kernel32.GetCurrentProcessId():
        return None
    r = wintypes.RECT()
    if dwmapi.DwmGetWindowAttribute(root, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:  # cadre étendu
        if not user32.GetWindowRect(root, ctypes.byref(r)):
            return None
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def intersect(a: Rect, b: Rect) -> Optional[Rect]:
    l, t = max(a[0], b[0]), max(a[1], b[1])
    r, bt = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return (l, t, r - l, bt - t) if r > l and bt > t else None


def single_instance(name: str = "Local\\ukiyomi_instance") -> bool:
    """Vrai si aucune autre copie du programme ne tourne (verrou nommé gardé jusqu'à la fin)."""
    if not IS_WINDOWS:
        return True
    global _MUTEX
    _MUTEX = kernel32.CreateMutexW(None, False, name)
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


# Touches dont l'appui annule une sélection en cours (Alt+Tab, Alt+F4, Alt+S, Alt+A…) : tout sauf
# les modificateurs et les boutons de la souris.
OTHER_KEYS = ([0x08, 0x09, 0x0D, 0x1B, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E]
              + list(range(0x30, 0x3A)) + list(range(0x41, 0x5B)) + list(range(0x70, 0x88)))
MENU_MASK_KEY = 0xE8   # touche sans fonction (comme la « MenuMaskKey » d'AutoHotkey)


def other_key_down() -> bool:
    """Vrai si une touche autre qu'un modificateur est enfoncée."""
    return IS_WINDOWS and any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in OTHER_KEYS)


def mask_menu_key() -> None:
    """Appuie sur une touche neutre : en relâchant Alt, le logiciel au premier plan n'ouvrira pas sa barre
    de menus (Windows ne le fait que si Alt a été pressé seul)."""
    if IS_WINDOWS:
        user32.keybd_event(MENU_MASK_KEY, 0, 0, 0)
        user32.keybd_event(MENU_MASK_KEY, 0, 0x0002, 0)  # KEYEVENTF_KEYUP


def allow_foreground() -> bool:
    """Autorise un autre programme (Anki) à passer au premier plan : Windows ne le permet qu'avec
    l'accord du programme actif, ici la fiche sur laquelle on vient de cliquer."""
    return bool(user32.AllowSetForegroundWindow(wintypes.DWORD(0xFFFFFFFF))) if IS_WINDOWS else False  # ASFW_ANY


def keep_passive(hwnd: int) -> None:
    """Rien à faire : WA_ShowWithoutActivating suffit sous Windows."""


def bring_to_front() -> None:
    """Rien à faire : activateWindow() suffit sous Windows pour une fenêtre ouverte depuis l'icône."""


def exclude_from_capture(hwnd: int, on: bool = True) -> bool:
    """Rend la fenêtre invisible aux captures d'écran (Windows 10 2004 et plus récent)."""
    if not IS_WINDOWS:
        return False
    return bool(user32.SetWindowDisplayAffinity(wintypes.HWND(hwnd), WDA_EXCLUDEFROMCAPTURE if on else WDA_NONE))


class HotkeyThread(threading.Thread):
    """Raccourcis globaux (RegisterHotKey) gérés dans un fil dédié avec sa propre boucle de messages.

    `callback(id)` est appelé depuis ce fil : relayer vers l'interface par un signal Qt.
    """

    def __init__(self, callback: Callable[[int], None]) -> None:
        super().__init__(name="raccourcis", daemon=True)
        self.callback = callback
        self._tid = 0
        self._ready = threading.Event()
        self._results: dict[int, tuple[threading.Event, list[bool]]] = {}
        self._registered: set[int] = set()

    def run(self) -> None:
        self._tid = kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # crée la file de messages
        self._ready.set()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                try:
                    self.callback(int(msg.wParam))
                except Exception:  # noqa: BLE001 — ne jamais tuer la boucle
                    pass
            elif msg.message == WM_APP_REGISTER:
                hid, packed = int(msg.wParam), int(msg.lParam)
                ok = bool(user32.RegisterHotKey(None, hid, (packed >> 16) | MOD_NOREPEAT, packed & 0xFFFF))
                if ok:
                    self._registered.add(hid)
                ev, box = self._results.get(hid, (None, None))
                if ev is not None:
                    box.append(ok)
                    ev.set()
            elif msg.message == WM_APP_UNREGISTER:
                hid = int(msg.wParam)
                user32.UnregisterHotKey(None, hid)
                self._registered.discard(hid)
        for hid in list(self._registered):
            user32.UnregisterHotKey(None, hid)

    def start(self) -> None:
        super().start()
        self._ready.wait(2)

    def register(self, hid: int, spec: str, timeout: float = 2.0) -> bool:
        mods, vk = parse_hotkey(spec)
        ev, box = threading.Event(), []
        self._results[hid] = (ev, box)
        user32.PostThreadMessageW(self._tid, WM_APP_REGISTER, hid, (mods << 16) | vk)
        ev.wait(timeout)
        self._results.pop(hid, None)
        return bool(box and box[0])

    def unregister(self, hid: int) -> None:
        user32.PostThreadMessageW(self._tid, WM_APP_UNREGISTER, hid, 0)

    def simulate(self, hid: int) -> None:
        """Pour les tests : envoie un WM_HOTKEY comme si la combinaison avait été pressée."""
        user32.PostThreadMessageW(self._tid, WM_HOTKEY, hid, 0)

    def stop(self) -> None:
        if self._tid:
            user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
