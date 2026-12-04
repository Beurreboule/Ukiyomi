"""macOS: keys, mouse, global shortcuts, windows under the mouse, hiding windows from screen captures.

Modifier names follow Qt on a Mac, so that a shortcut typed in the settings window means the same keys
everywhere: "ctrl" is Command ⌘, "alt" is Option ⌥, "shift" is Shift ⇧ and "win" / "meta" is Control ⌃.
"Alt+S" is thus Option+S, and Windows' Ctrl+C is Command+C, as Mac users expect.

Global shortcuts use the Carbon hot key API (RegisterEventHotKey), which needs no permission and delivers the
shortcut through the app's event loop (Qt's, on the main thread). Reading whether a key is held may need
the "Input Monitoring" permission (System Settings › Privacy & Security).
"""
from __future__ import annotations

import ctypes
import fcntl
import os
import threading
from typing import Callable, Optional

import Quartz

from .system import CONFIG_DIR, letter_keycodes, to_physical, to_points

# ---------------------------------------------------------------- key codes
# Codes given by VK, read by key_down(): Mac key codes (0..127), mouse buttons, modifier keys
MOUSE, MODIFIER = 0x1000, 0x2000
MODIFIER_FLAGS = {  # Qt names on a Mac -> Quartz flag of the key
    "shift": Quartz.kCGEventFlagMaskShift, "alt": Quartz.kCGEventFlagMaskAlternate,
    "ctrl": Quartz.kCGEventFlagMaskCommand, "control": Quartz.kCGEventFlagMaskCommand,
    "win": Quartz.kCGEventFlagMaskControl, "meta": Quartz.kCGEventFlagMaskControl,
}
_FLAG_LIST = sorted(set(MODIFIER_FLAGS.values()))
SPECIAL_KEYS = {
    "backspace": 0x33, "tab": 0x30, "enter": 0x24, "return": 0x24, "esc": 0x35, "escape": 0x35,
    "space": 0x31, "pgup": 0x74, "pgdown": 0x79, "end": 0x77, "home": 0x73, "ins": 0x72, "insert": 0x72,
    "del": 0x75, "delete": 0x75, "pause": 0x71,   # no Pause key on a Mac: F15, at its place on Apple keyboards
}
FUNCTION_KEYS = (0x7A, 0x78, 0x63, 0x76, 0x60, 0x61, 0x62, 0x64, 0x65, 0x6D, 0x67, 0x6F,   # F1..F12
                 0x69, 0x6B, 0x71, 0x6A, 0x40, 0x4F, 0x50, 0x5A)                          # F13..F20
DIGIT_KEYS = {"1": 0x12, "2": 0x13, "3": 0x14, "4": 0x15, "5": 0x17, "6": 0x16, "7": 0x1A, "8": 0x1C,
              "9": 0x19, "0": 0x1D}   # by place, like Windows' VK_0..VK_9 (also on AZERTY)
ARROW_KEYS = (0x7B, 0x7C, 0x7D, 0x7E)

VK: dict[str, int] = {"lbutton": MOUSE + 0, "rbutton": MOUSE + 1, "mbutton": MOUSE + 2}
VK.update({name: MODIFIER + _FLAG_LIST.index(flag) for name, flag in MODIFIER_FLAGS.items()})
VK.update(SPECIAL_KEYS)
VK.update({f"f{i}": code for i, code in enumerate(FUNCTION_KEYS, 1)})
VK.update(DIGIT_KEYS)
VK.update(letter_keycodes())      # letters by the user's layout: "a" is the key marked A (Q's place on AZERTY)

# Carbon modifiers of RegisterEventHotKey
CMD_KEY, SHIFT_KEY, OPTION_KEY, CONTROL_KEY = 1 << 8, 1 << 9, 1 << 11, 1 << 12
MODS = {"alt": OPTION_KEY, "ctrl": CMD_KEY, "control": CMD_KEY, "shift": SHIFT_KEY, "win": CONTROL_KEY,
        "meta": CONTROL_KEY}


def qt_to_spec(text: str) -> Optional[str]:
    """"Ctrl+Alt+S" (text of a QKeySequence, PortableText) -> "ctrl+alt+s", or None if not supported."""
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
    """"alt+s" -> (Carbon modifiers, Mac key code). ValueError if the combination is not valid."""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if not parts:
        raise ValueError("empty shortcut")
    *mods, key = parts
    mask = 0
    for m in mods:
        if m not in MODS:
            raise ValueError(f"unknown modifier: {m}")
        mask |= MODS[m]
    code = VK.get(key)
    if code is None or code >= MOUSE:
        raise ValueError(f"unknown key: {key}")
    return mask, code


# ---------------------------------------------------------------- keys and mouse
_STATE = Quartz.kCGEventSourceStateCombinedSessionState


def key_down(vk: int) -> bool:
    """Is this key (or mouse button) held right now, wherever the focus is?"""
    if vk >= MODIFIER:
        return bool(Quartz.CGEventSourceFlagsState(_STATE) & _FLAG_LIST[vk - MODIFIER])
    if vk >= MOUSE:
        return bool(Quartz.CGEventSourceButtonState(_STATE, vk - MOUSE))
    return bool(Quartz.CGEventSourceKeyState(_STATE, vk))


# keys whose press cancels a selection in progress (Option+Tab, Option+A…): all but modifiers and mouse
OTHER_KEYS = sorted({*SPECIAL_KEYS.values(), *FUNCTION_KEYS, *DIGIT_KEYS.values(), *ARROW_KEYS,
                     *letter_keycodes().values()})


def other_key_down() -> bool:
    return any(Quartz.CGEventSourceKeyState(_STATE, code) for code in OTHER_KEYS)


def mask_menu_key() -> None:
    """Nothing to do: on a Mac, releasing Option alone does not open the menu bar of the app below."""


def cursor_pos() -> tuple[int, int]:
    """Mouse position in physical pixels."""
    p = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return to_physical(p.x, p.y)


Rect = tuple[int, int, int, int]  # (left, top, width, height) in physical pixels


def window_rect_at(x: int, y: int) -> Optional[Rect]:
    """Frame of the app window under the point, or None (desktop, menu bar, Dock, a window of Ukiyomi)."""
    px, py, scale = to_points(x, y)
    options = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    for info in Quartz.CGWindowListCopyWindowInfo(options, Quartz.kCGNullWindowID) or []:   # front to back
        b = info.get(Quartz.kCGWindowBounds) or {}
        l, t, w, h = b.get("X", 0), b.get("Y", 0), b.get("Width", 0), b.get("Height", 0)
        if not (l <= px < l + w and t <= py < t + h) or info.get(Quartz.kCGWindowAlpha, 1) == 0:
            continue
        if info.get(Quartz.kCGWindowOwnerPID) == os.getpid():
            continue                                   # our overlay or card
        if info.get(Quartz.kCGWindowLayer, 0) != 0:
            return None                                # menu bar, Dock, a floating panel…
        return round(l * scale), round(t * scale), round(w * scale), round(h * scale)
    return None


def exclude_from_capture(hwnd: int, on: bool = True) -> bool:
    """Hides one of our windows from screen captures (`hwnd`: Qt's winId(), an NSView on a Mac)."""
    from PySide6.QtGui import QGuiApplication
    if QGuiApplication.platformName() != "cocoa":
        return False                       # Qt without macOS windows (tests: "offscreen"): winId is no NSView
    try:
        import objc
        from AppKit import NSWindowSharingNone, NSWindowSharingReadOnly
        window = objc.objc_object(c_void_p=hwnd).window()
        if window is None:
            return False
        window.setSharingType_(NSWindowSharingNone if on else NSWindowSharingReadOnly)
        return True
    except Exception:  # noqa: BLE001
        return False


def keep_passive(hwnd: int) -> None:
    """One of our floating windows (overlay, card, pointer, messages) becomes a non-activating panel, like the
    palettes of macOS: a click on the card (＋, a link, selecting text) leaves the app being read active, so it
    keeps scrolling without a click of its own."""
    from PySide6.QtGui import QGuiApplication
    if QGuiApplication.platformName() != "cocoa":
        return
    try:
        import objc
        from AppKit import NSWindowStyleMaskNonactivatingPanel
        window = objc.objc_object(c_void_p=hwnd).window()
        if window is None or not window.isKindOfClass_(objc.lookUpClass("NSPanel")):
            return
        window.setStyleMask_(window.styleMask() | NSWindowStyleMaskNonactivatingPanel)
        if window.respondsToSelector_("_setPreventsActivation:"):   # the style alone is read at creation only
            window._setPreventsActivation_(True)
    except Exception:  # noqa: BLE001
        pass


def bring_to_front() -> None:
    """Makes Ukiyomi the active app, for a window opened on purpose (settings, setup check, area to draw) that
    needs the keyboard. Raising a window does not do it (QT_MAC_SET_RAISE_PROCESS=0, see notify.py): the
    overlay and the card never take the focus from the app being read."""
    try:
        from AppKit import NSApplication
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    except Exception:  # noqa: BLE001
        pass


ANKI_BUNDLE = "net.ankiweb.dtop"


def allow_foreground() -> bool:
    """Lets Anki come to the front after a click on the card (macOS 14+ only lets an app take the focus if the
    active one yields it)."""
    try:
        from AppKit import NSApplication, NSRunningApplication
        apps = NSRunningApplication.runningApplicationsWithBundleIdentifier_(ANKI_BUNDLE)
        app = NSApplication.sharedApplication()
        if not apps or not hasattr(app, "yieldActivationToApplication_"):
            return False
        app.yieldActivationToApplication_(apps[0])
        return True
    except Exception:  # noqa: BLE001
        return False


_LOCK = None


def single_instance(name: str = "instance.lock") -> bool:
    """True if no other copy of Ukiyomi runs (a file lock kept until the end)."""
    global _LOCK
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        _LOCK = open(CONFIG_DIR / name, "w")   # noqa: SIM115 — kept open on purpose
    except OSError:
        return True                          # no lock file (folder not writable): run rather than refuse
    try:
        fcntl.flock(_LOCK, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- scrolling closes the overlay
class ScrollWatcher:
    """Calls `callback()` once the user scrolls (trackpad, wheel), over any app or over Ukiyomi's card: the page
    moves, the text read is no longer where it was. Started while the overlay is shown; needs no permission
    (macOS asks one only to watch the keyboard). start() / stop() on the main thread; the callback comes there.

    The inertia of a scroll begun before the overlay (momentum) and a finger merely resting on the trackpad do
    not count: MIN_POINTS of real scrolling are needed."""

    MIN_POINTS = 4.0
    POINTS_PER_LINE = 10.0     # mouse wheel without fine steps: one notch = one line

    def __init__(self, callback: Callable[[], None]) -> None:
        self.callback = callback
        self._monitors: list = []
        self._moved = 0.0

    def _seen(self, event) -> None:
        if event.momentumPhase():
            return
        dx, dy = abs(event.scrollingDeltaX()), abs(event.scrollingDeltaY())
        self._moved += (dx + dy) * (1.0 if event.hasPreciseScrollingDeltas() else self.POINTS_PER_LINE)
        if self._moved >= self.MIN_POINTS and self._monitors:
            self._moved = 0.0
            try:
                self.callback()
            except Exception:  # noqa: BLE001 — never break the event loop
                pass

    def start(self) -> None:
        if self._monitors:
            return
        from AppKit import NSEvent, NSEventMaskScrollWheel
        self._moved = 0.0

        def local(event):              # scrolling over Ukiyomi's own windows (the card)
            self._seen(event)
            return event

        self._monitors = [m for m in (
            NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(NSEventMaskScrollWheel, self._seen),
            NSEvent.addLocalMonitorForEventsMatchingMask_handler_(NSEventMaskScrollWheel, local)) if m is not None]

    def stop(self) -> None:
        from AppKit import NSEvent
        monitors, self._monitors = self._monitors, []
        for m in monitors:
            NSEvent.removeMonitor_(m)


# ---------------------------------------------------------------- global shortcuts (Carbon)
class _HotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


class _EventTypeSpec(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


def _fourcc(text: str) -> int:
    return int.from_bytes(text.encode("ascii"), "big")


SIGNATURE = _fourcc("ukyo")
_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
_carbon = None


def _carbon_lib():
    global _carbon
    if _carbon is None:
        lib = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
        lib.GetApplicationEventTarget.restype = ctypes.c_void_p
        lib.InstallEventHandler.argtypes = [ctypes.c_void_p, _HANDLER, ctypes.c_uint32,
                                            ctypes.POINTER(_EventTypeSpec), ctypes.c_void_p,
                                            ctypes.POINTER(ctypes.c_void_p)]
        lib.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, _HotKeyID, ctypes.c_void_p,
                                            ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
        lib.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
        lib.GetEventParameter.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                          ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
        _carbon = lib
    return _carbon


class HotkeyThread(threading.Thread):
    """Global shortcuts: register(id, "alt+s"), unregister(id); `callback(id)` when one is pressed.

    Same interface as the Windows version, which needs a thread of its own. Here the shortcuts arrive through
    Qt's event loop, on the main thread: the thread only waits for stop(), and register() / unregister() must be
    called from the main thread (they are: the app calls them from Qt)."""

    def __init__(self, callback: Callable[[int], None]) -> None:
        super().__init__(name="shortcuts", daemon=True)
        self.callback = callback
        self._refs: dict[int, ctypes.c_void_p] = {}
        self._stopped = threading.Event()
        self._handler = None        # kept alive as long as Carbon may call it

    def run(self) -> None:
        self._stopped.wait()

    def _install(self) -> None:
        if self._handler is not None:
            return
        lib = _carbon_lib()

        def on_hotkey(_call, event, _data) -> int:
            hk = _HotKeyID()
            lib.GetEventParameter(event, _fourcc("----"), _fourcc("hkid"), None, ctypes.sizeof(hk), None,
                                  ctypes.byref(hk))
            if hk.signature == SIGNATURE:
                try:
                    self.callback(int(hk.id))
                except Exception:  # noqa: BLE001 — never break the event loop
                    pass
            return 0

        self._handler = _HANDLER(on_hotkey)
        spec = _EventTypeSpec(_fourcc("keyb"), 5)        # kEventClassKeyboard, kEventHotKeyPressed
        ref = ctypes.c_void_p()
        lib.InstallEventHandler(lib.GetApplicationEventTarget(), self._handler, 1, ctypes.byref(spec), None,
                                ctypes.byref(ref))

    def register(self, hid: int, spec: str, timeout: float = 2.0) -> bool:
        mods, code = parse_hotkey(spec)
        self.unregister(hid)
        self._install()
        lib = _carbon_lib()
        ref = ctypes.c_void_p()
        status = lib.RegisterEventHotKey(code, mods, _HotKeyID(SIGNATURE, hid), lib.GetApplicationEventTarget(),
                                         0, ctypes.byref(ref))
        if status != 0 or not ref.value:
            return False                                   # taken by another app (eventHotKeyExistsErr)
        self._refs[hid] = ref
        return True

    def unregister(self, hid: int) -> None:
        ref = self._refs.pop(hid, None)
        if ref is not None:
            _carbon_lib().UnregisterEventHotKey(ref)

    def simulate(self, hid: int) -> None:
        """For the tests: as if the combination had been pressed."""
        self.callback(hid)

    def stop(self) -> None:
        for hid in list(self._refs):
            self.unregister(hid)
        self._stopped.set()
