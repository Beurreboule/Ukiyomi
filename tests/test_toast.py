"""Notifications au nom d'Ukiyomi : raccourci du menu Démarrer, contenu, retour aux bulles."""
import json
import sys

import pytest

from ukiyomi.native.windows.notify import APP_ID, Toaster, ensure_identity, toast_xml


def test_toast_content_is_escaped_and_silent():
    xml = toast_xml("Prêt. Alt+S : lire <écran> & chercher")
    assert "&lt;écran&gt; &amp; chercher" in xml and '<audio silent="true"/>' in xml
    assert "<text>Attention</text>" in toast_xml("Échec", error=True)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows uniquement")
def test_fresh_shortcut_waits_before_windows_notifications(monkeypatch):
    from ukiyomi.native.windows import notify as toast
    now = [1000.0]
    monkeypatch.setattr(toast.time, "monotonic", lambda: now[0])
    t = Toaster(fresh=True)
    t._notifier = None
    assert not t.show("Prêt") and not t.broken          # bulles en attendant que Windows voie le raccourci


def test_notify_falls_back_to_the_tray_bubble():
    from ukiyomi.app import App
    app = App.__new__(App)
    shown = []
    app.tray = type("Tray", (), {"showMessage": lambda self, *a: shown.append(a), "icon": lambda self: "lanterne"})()
    app.toaster = type("T", (), {"show": lambda self, *a, **k: False})()
    app.notify("Prêt")
    assert shown and shown[0][:3] == ("Ukiyomi", "Prêt", "lanterne")
    shown.clear()
    app.toaster = type("T", (), {"show": lambda self, *a, **k: True})()
    app.notify("Prêt")
    assert not shown                                      # notification Windows envoyée : pas de bulle


@pytest.mark.skipif(sys.platform != "win32", reason="raccourci Windows")
def test_start_menu_shortcut_is_written_once_with_the_app_id(tmp_path):
    import subprocess
    root, lnk, stamp = tmp_path / "projet", tmp_path / "menu" / "Ukiyomi.lnk", tmp_path / "raccourci.json"
    (root / "assets").mkdir(parents=True)
    pythonw = root / ".venv" / "Scripts" / "pythonw.exe"
    assert ensure_identity(root, pythonw, stamp, lnk) and lnk.exists()
    assert json.loads(stamp.read_text(encoding="utf-8"))["id"] == APP_ID
    assert not ensure_identity(root, pythonw, stamp, lnk)             # déjà là : pas réécrit
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          f"$f=(New-Object -ComObject Shell.Application).NameSpace('{lnk.parent}').ParseName('{lnk.name}');"
                          "$f.ExtendedProperty('System.AppUserModel.ID')"], capture_output=True, text=True)
    assert out.stdout.strip() == APP_ID
    moved = tmp_path / "ailleurs"
    (moved / "assets").mkdir(parents=True)
    assert ensure_identity(moved, pythonw, stamp, lnk)               # dossier déplacé : raccourci refait
