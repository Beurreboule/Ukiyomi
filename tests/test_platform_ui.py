"""Noms des touches et des raccourcis tels qu'affichés, sous Windows et sur Mac (testés partout)."""
from ukiyomi.platform_ui import key_label, modifier_label


def test_windows_shortcuts_read_alt_s():
    assert key_label("alt+s", mac=False) == "Alt+S"
    assert key_label("alt+shift+s", mac=False) == "Alt+Maj+S"
    assert key_label("shift", mac=False) == "Maj" and key_label("esc", mac=False) == "Échap"
    assert key_label("ctrl+alt+f1", mac=False) == "Ctrl+Alt+F1"
    assert modifier_label("ctrl", mac=False) == "Ctrl"


def test_mac_shortcuts_use_symbols_in_apple_order():
    assert key_label("alt+s", mac=True) == "⌥S"
    assert key_label("alt+shift+s", mac=True) == "⌥⇧S"
    assert key_label("shift+alt+s", mac=True) == "⌥⇧S"              # même ordre quel que soit le réglage
    assert key_label("ctrl+alt+f1", mac=True) == "⌥⌘F1"             # ctrl : Commande (noms de Qt)
    assert key_label("win+shift+q", mac=True) == "⌃⇧Q"              # win / meta : Contrôle
    assert key_label("esc", mac=True) == "Échap" and key_label("q", mac=True) == "Q"
    assert key_label("shift", mac=True) == "⇧ Maj"                   # touche tenue seule : son nom
    assert key_label("ctrl", mac=True) == "⌘ Commande" and key_label("alt", mac=True) == "⌥ Option"
    assert modifier_label("alt", mac=True) == "⌥ Option"
