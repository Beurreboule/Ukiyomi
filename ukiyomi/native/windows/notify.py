"""Notifications Windows au nom d'Ukiyomi : « Ukiyomi » et la lanterne en tête de la notification.

Les bulles de l'icône de la zone de notification (QSystemTrayIcon.showMessage) s'affichent au nom de « Python »,
le programme qui fait tourner Ukiyomi. Une vraie notification Windows (paquets winrt) porte le nom et l'icône du
raccourci du menu Démarrer qui déclare le même identifiant APP_ID (System.AppUserModel.ID) : Ukiyomi crée ce
raccourci au lancement s'il manque. Sans les paquets winrt, ou si Windows refuse, on revient aux bulles.
"""
from __future__ import annotations

import datetime
import html
import logging
import sys
import time
from pathlib import Path
from typing import Optional

from ...i18n import tr

APP_ID = "Ukiyomi"
FRESH_SHORTCUT_S = 15.0   # raccourci tout juste créé : Windows le prend en compte au bout de quelques secondes

log = logging.getLogger("ukiyomi")


def start_menu_shortcut() -> Path:
    import os
    return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / \
        "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Ukiyomi.lnk"


def write_shortcut(path: Path, target: str, arguments: str, workdir: str, icon: str, description: str,
                   app_id: str = APP_ID) -> None:
    """Raccourci Windows (.lnk) qui porte l'identifiant `app_id` (System.AppUserModel.ID) : dans le menu
    Démarrer, il fait connaître Ukiyomi à Windows (nom et lanterne des notifications, recherche Windows)."""
    import ctypes
    from ctypes import POINTER, byref, c_void_p, c_wchar_p, wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]

        def __init__(self, text: str) -> None:
            import uuid
            u = uuid.UUID(text)
            super().__init__(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                    ("r3", ctypes.c_ushort), ("value", c_void_p), ("pad", c_void_p)]

    def call(obj, index: int, *args, argtypes=()) -> None:
        fn = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *argtypes)(ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0][index])
        fn(obj, *args)   # HRESULT d'échec : OSError levée par ctypes

    ole32 = ctypes.OleDLL("ole32")
    try:
        ole32.CoInitialize(None)   # déjà fait dans ce fil : sans effet
    except OSError:
        pass
    link = c_void_p()
    ole32.CoCreateInstance(byref(GUID("00021401-0000-0000-C000-000000000046")), None, 1,   # CLSCTX_INPROC_SERVER
                           byref(GUID("000214F9-0000-0000-C000-000000000046")), byref(link))
    store, persist = c_void_p(), c_void_p()
    try:
        call(link, 20, target, argtypes=(c_wchar_p,))                  # SetPath
        call(link, 11, arguments, argtypes=(c_wchar_p,))               # SetArguments
        call(link, 9, workdir, argtypes=(c_wchar_p,))                  # SetWorkingDirectory
        call(link, 17, icon, 0, argtypes=(c_wchar_p, ctypes.c_int))    # SetIconLocation
        call(link, 7, description, argtypes=(c_wchar_p,))              # SetDescription
        call(link, 0, byref(GUID("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")), byref(store),
             argtypes=(c_void_p, c_void_p))                            # QueryInterface(IPropertyStore)
        key = PROPERTYKEY(GUID("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), 5)   # PKEY_AppUserModel_ID
        value = ctypes.create_unicode_buffer(app_id)
        var = PROPVARIANT(31, 0, 0, 0, ctypes.cast(value, c_void_p), None)  # VT_LPWSTR
        call(store, 6, byref(key), byref(var), argtypes=(c_void_p, c_void_p))   # SetValue
        call(store, 7)                                                  # Commit
        call(link, 0, byref(GUID("0000010B-0000-0000-C000-000000000046")), byref(persist),
             argtypes=(c_void_p, c_void_p))                            # QueryInterface(IPersistFile)
        path.parent.mkdir(parents=True, exist_ok=True)
        call(persist, 6, str(path), True, argtypes=(c_wchar_p, wintypes.BOOL))   # Save
    finally:
        for obj in (persist, store, link):
            if obj:
                call_release = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(
                    ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0][2])
                call_release(obj)


def ensure_identity(root: Path, pythonw: Path, stamp: Path, shortcut: Optional[Path] = None,
                    arguments: str = "-m ukiyomi run", icon: Optional[Path] = None) -> bool:
    """Au lancement : (re)crée le raccourci du menu Démarrer, qui donne aux notifications le nom et la lanterne
    d'Ukiyomi, s'il manque ou si le dossier du projet a changé (pas à chaque fois : il reparaîtrait sinon dans
    « Ajoutés récemment »). Renvoie True si le raccourci a été écrit."""
    import json
    if sys.platform != "win32":
        return False
    icon = icon or root / "assets" / "ukiyomi.ico"
    shortcut = shortcut or start_menu_shortcut()
    wanted = {"target": str(pythonw), "workdir": str(root), "icon": str(icon), "id": APP_ID}
    if arguments != "-m ukiyomi run":   # Ukiyomi.exe : sans argument (clé absente pour les anciennes empreintes)
        wanted["arguments"] = arguments
    try:
        done = json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        done = None
    if done == wanted and shortcut.exists():
        return False
    write_shortcut(shortcut, wanted["target"], arguments, wanted["workdir"], wanted["icon"],
                   tr("Ukiyomi: read Japanese on the screen (Alt+S)"))
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(json.dumps(wanted, ensure_ascii=False), encoding="utf-8")
    return True


def toast_xml(text: str, error: bool = False) -> str:
    """Contenu de la notification : le message (précédé de « Attention » pour une erreur), sans son."""
    title = f"<text>{html.escape(tr('Warning'), quote=False)}</text>" if error else ""
    return ('<toast><visual><binding template="ToastGeneric">' + title
            + f"<text>{html.escape(text, quote=False)}</text>"
            + '</binding></visual><audio silent="true"/></toast>')


class Toaster:
    """Envoie les notifications au nom d'Ukiyomi ; show() renvoie False si c'est impossible (paquets winrt
    absents, refus de Windows) : l'appelant affiche alors une bulle de l'icône à la place."""

    def __init__(self, app_id: str = APP_ID, fresh: bool = False) -> None:
        """`fresh` : raccourci du menu Démarrer tout juste créé ; bulles pendant FRESH_SHORTCUT_S, le temps que
        Windows le prenne en compte (sinon la notification n'apparaîtrait pas)."""
        self.app_id = app_id
        self.broken = sys.platform != "win32"
        self.start_after = time.monotonic() + FRESH_SHORTCUT_S if fresh else 0.0
        self._notifier = None

    def show(self, text: str, error: bool = False, expire_s: Optional[float] = 120.0) -> bool:
        """`expire_s` : la notification quitte le centre de notifications après ce délai (None : elle y reste)."""
        if self.broken or time.monotonic() < self.start_after:
            return False
        try:
            from winrt.windows.data.xml.dom import XmlDocument
            from winrt.windows.ui.notifications import ToastNotification, ToastNotificationManager
            if self._notifier is None:
                self._notifier = ToastNotificationManager.create_toast_notifier(self.app_id)
            doc = XmlDocument()
            doc.load_xml(toast_xml(text, error))
            toast = ToastNotification(doc)
            if expire_s:
                toast.expiration_time = (datetime.datetime.now(datetime.timezone.utc)
                                         + datetime.timedelta(seconds=expire_s))
            self._notifier.show(toast)
            return True
        except Exception:  # noqa: BLE001 — paquets absents, Windows qui refuse… : bulles de l'icône
            log.exception("notification Windows impossible : bulles de l'icône à la place")
            self.broken = True
            return False
