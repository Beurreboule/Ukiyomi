"""What the interface says differently on Windows and on a Mac: key names, and the few texts that name the
system (they test IS_MAC where they are shown). Shared code: no system call, only sys.platform.

On a Mac the shortcuts keep Qt's names (see native/macos/input.py): "ctrl" is Command ⌘, "alt" is Option ⌥,
"win" / "meta" is Control ⌃. They are shown the Mac way: symbols in Apple's order, without "+" (⌥⇧S).
"""
from __future__ import annotations

import sys

from .i18n import N_, tr

IS_MAC = sys.platform == "darwin"

# Windows: "Alt+S", "Maj+Q"
KEY_LABELS = {"shift": N_("Shift"), "ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt", "esc": N_("Esc"),
              "escape": N_("Esc")}
# Mac: modifiers in Apple's order (Control, Option, Shift, Command), their symbol, and their name when alone
MAC_SYMBOLS = {"win": "⌃", "meta": "⌃", "alt": "⌥", "shift": "⇧", "ctrl": "⌘", "control": "⌘"}
MAC_ORDER = ("win", "meta", "alt", "shift", "ctrl", "control")
MAC_MODIFIER_NAMES = {"shift": N_("⇧ Shift"), "alt": "⌥ Option", "ctrl": N_("⌘ Command"),
                      "control": N_("⌘ Command"), "win": N_("⌃ Control"), "meta": N_("⌃ Control")}


def _key_name(key: str) -> str:
    if key in ("esc", "escape"):
        return tr(KEY_LABELS[key])
    return key.upper() if len(key) == 1 else key.capitalize()


def key_label(spec: str, mac: bool = IS_MAC) -> str:
    """Shortcut or key as shown to the user: "alt+s" -> "Alt+S" on Windows, "⌥S" on a Mac; a modifier alone
    ("shift", the key held to look up) -> "Maj" / "⇧ Maj"."""
    parts = spec.lower().split("+")
    if not mac:
        return "+".join(tr(KEY_LABELS[p]) if p in KEY_LABELS else p.upper() if len(p) == 1 else p.capitalize()
                        for p in parts)
    if len(parts) == 1 and parts[0] in MAC_MODIFIER_NAMES:
        return tr(MAC_MODIFIER_NAMES[parts[0]])
    *mods, key = parts
    mods = sorted(mods, key=lambda m: MAC_ORDER.index(m) if m in MAC_ORDER else len(MAC_ORDER))
    return "".join(MAC_SYMBOLS.get(m, m.capitalize()) for m in mods) + _key_name(key)


def modifier_label(key: str, mac: bool = IS_MAC) -> str:
    """Name of a key held with the mouse (lists of the settings and of the menu); not translated here."""
    if mac and key in MAC_MODIFIER_NAMES:
        return MAC_MODIFIER_NAMES[key]
    return KEY_LABELS.get(key, key)
