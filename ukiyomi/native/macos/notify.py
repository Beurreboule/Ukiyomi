"""macOS: Ukiyomi's messages, and what makes the system know the app.

Ukiyomi's messages ("Ready…", "Fixed area saved", errors) are shown by Ukiyomi itself: a small discreet message
at the top of the screen, under the menu bar, that fades away (overlay.NoticeWindow). macOS notifications would
need a signed app with its own identifier, and stay hidden in full screen or with a Focus mode on.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional


def ensure_identity(root: Path, pythonw: Path, stamp: Path, shortcut: Optional[Path] = None,
                    arguments: str = "-m ukiyomi run", icon: Optional[Path] = None) -> bool:
    """At launch: Ukiyomi lives in the menu bar, like the icon next to the clock on Windows; no icon in the
    Dock nor in Command-Tab (without this, a Python rocket would show there). Returns False: nothing created."""
    # Qt would otherwise turn the process into an ordinary app with a Dock icon when it starts
    os.environ.setdefault("QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM", "1")
    # Qt makes the whole app active when it raises a window: the card, raised at each word, would take the focus
    # from the PDF reader (some readers then no longer scroll until clicked). Windows opened on purpose call
    # native.bring_to_front() instead.
    os.environ.setdefault("QT_MAC_SET_RAISE_PROCESS", "0")
    try:
        from AppKit import NSApplication, NSApplicationActivationPolicyAccessory
        NSApplication.sharedApplication().setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    except Exception:  # noqa: BLE001 — no window server (tests)
        pass
    return False


class Toaster:
    """Same interface as the Windows version: show() returns False when it cannot show the message (no Qt
    application yet), and the caller shows a bubble of the menu bar icon instead."""

    SHOWN_MS, ERROR_MS = 4000, 8000   # long enough to read a sentence; errors a little longer

    def __init__(self, app_id: str = "Ukiyomi", fresh: bool = False) -> None:
        self.app_id = app_id
        self.broken = False

    def show(self, text: str, error: bool = False, expire_s: Optional[float] = 120.0) -> bool:
        from PySide6.QtWidgets import QApplication

        from ...overlay import show_notice
        if QApplication.instance() is None:
            return False
        show_notice(text, warn=error, ms=self.ERROR_MS if error else self.SHOWN_MS)
        return True
