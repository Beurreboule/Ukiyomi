"""Vérification de l'installation (premier lancement, ou menu de l'icône) : chaque élément avec ✓ / ! / ✗,
une explication et un bouton pour réparer ou aller chercher ce qui manque.

  1. reconnaissance de texte : fichiers OneOCR copiés depuis l'Outil Capture de Windows ;
  2. Yomitan : pont de l'API installé, navigateur ouvert, « Enable Yomitan API » coché ;
  3. Anki (facultatif) : AnkiConnect et type de note Ukiyomi ;
  4. touches : rappel des raccourcis, bouton vers les réglages.

La logique (rows) est séparée de la fenêtre (SetupDialog) pour être testée sans écran.
"""
from __future__ import annotations

import webbrowser
from dataclasses import dataclass, field
from typing import Callable, Optional

from .i18n import tr

OK, WARN, BAD = "ok", "warn", "bad"
STORE_SNIPPING_TOOL = "ms-windows-store://pdp/?productid=9MZ95KL8MR0L"
YOMITAN_SITE = "https://yomitan.wiki/"
ANKICONNECT_PAGE = "https://ankiweb.net/shared/info/2055492159"


@dataclass
class Row:
    key: str
    state: str
    title: str
    detail: str
    actions: list[tuple[str, Callable[[], Optional[str]]]] = field(default_factory=list)


def ocr_row() -> Row:
    from . import engines
    if all((engines.ONEOCR_DIR / f).exists() for f in engines.ONEOCR_FILES):
        return Row("ocr", OK, tr("Text recognition"), tr("Ready (files of Windows' Snipping Tool)."))

    def copy() -> Optional[str]:
        try:
            engines.ensure_oneocr_files()
        except engines.OcrError as e:
            return str(e)
        return None

    detail = tr("Ukiyomi uses the text recognition of Windows' Snipping Tool; its files are not copied yet.")
    fallback = engines.windows_ocr_available()
    if fallback:
        detail += " " + tr("Meanwhile, Windows' own text recognition is used: it works, but makes more mistakes.")
    return Row("ocr", WARN if fallback else BAD, tr("Text recognition"), detail,
               [(tr("Copy the files"), copy),
                (tr("Get Snipping Tool"), lambda: _open(STORE_SNIPPING_TOOL))])


def yomitan_row(client, key_prefix: str = "") -> Row:
    from .bridge import install, registered
    if client.listening():
        return Row("yomitan", OK, "Yomitan", tr("The browser is open and Yomitan's API answers."))

    def setup_bridge() -> Optional[str]:
        try:
            install(key_prefix=key_prefix)
        except OSError as e:
            return tr("The bridge could not be installed: {error}").format(error=e)
        return tr("Bridge installed. Restart your browser, then check “Enable Yomitan API” in Yomitan's settings.")

    get = (tr("Get Yomitan"), lambda: _open(YOMITAN_SITE))
    if any(registered(key_prefix).values()):
        return Row("yomitan", WARN, "Yomitan",
                   tr("The bridge is installed, but Yomitan's API does not answer: open your browser, and in "
                      "Yomitan's settings check “Enable Yomitan API”."),
                   [(tr("Reinstall the bridge"), setup_bridge), get])
    return Row("yomitan", BAD, "Yomitan",
               tr("Ukiyomi looks words up with the Yomitan extension of your browser, through a small bridge "
                  "that is not installed yet (Firefox, Zen, Chrome, Edge, Brave)."),
               [(tr("Install the bridge"), setup_bridge), get])


def anki_row(adder) -> Row:
    if not adder.anki.listening():
        return Row("anki", WARN, tr("Anki (optional)"),
                   tr("Anki is closed, or the AnkiConnect add-on is missing. Only needed to add cards."),
                   [(tr("Get AnkiConnect"), lambda: _open(ANKICONNECT_PAGE))])
    from .anki import AnkiError
    names = adder._find_model()
    if adder.model_name in names:
        return Row("anki", OK, tr("Anki (optional)"),
                   tr("Anki and AnkiConnect answer; the “{model}” note type is ready.").format(model=adder.model_name))

    def create() -> Optional[str]:
        try:
            adder.ensure_model()
        except AnkiError as e:
            return str(e)
        return None

    return Row("anki", WARN, tr("Anki (optional)"),
               tr("Anki answers; the “Ukiyomi” note type will be created at the first card, or now."),
               [(tr("Create the note type"), create)])


def keys_row(settings, open_settings: Callable[[], None]) -> Row:
    from .app import key_label
    look = (tr("{key} + hover").format(key=key_label(settings.lookup_key)) if settings.lookup_key != "none"
            else tr("hover"))
    text = tr("Read the screen: {read} · Look up: {look} · Add to Anki: {anki} · Close: {close}").format(
        read=key_label(settings.hotkey), look=look, anki=key_label(settings.anki_hotkey),
        close=key_label(settings.close_key))

    def change() -> Optional[str]:
        open_settings()
        return None

    return Row("keys", OK, tr("Keys"), text, [(tr("Change…"), change)])


def rows(client, adder, settings, open_settings, key_prefix: str = "") -> list[Row]:
    return [ocr_row(), yomitan_row(client, key_prefix), anki_row(adder), keys_row(settings, open_settings)]


def needs_setup(client, key_prefix: str = "") -> bool:
    """Vrai s'il manque une pièce indispensable (fichiers OCR ou pont Yomitan) : la fenêtre s'ouvre alors au
    premier lancement. Un navigateur simplement fermé ne compte pas."""
    from .bridge import registered
    from .engines import ONEOCR_DIR, ONEOCR_FILES
    if not all((ONEOCR_DIR / f).exists() for f in ONEOCR_FILES):
        return True
    return not client.listening() and not any(registered(key_prefix).values())


def _open(url: str) -> Optional[str]:
    webbrowser.open(url)
    return None


# ---------------------------------------------------------------- fenêtre
STATE_MARKS = {OK: ("✓", "#2E7D32"), WARN: ("!", "#B26A00"), BAD: ("✗", "#C62828")}


def SetupDialog(make_rows: Callable[[], list[Row]], parent=None):
    """Fenêtre de vérification ; `make_rows` est rappelé à chaque « Vérifier à nouveau » et après une réparation."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QGridLayout, QLabel, QPushButton, QVBoxLayout,
                                   QWidget)

    class Dialog(QDialog):
        def __init__(self) -> None:
            super().__init__(parent)
            self.setWindowTitle(tr("Ukiyomi — Setup check"))
            self.setMinimumWidth(620)
            self.body = QWidget()
            self.grid = QGridLayout(self.body)
            self.grid.setColumnStretch(1, 1)
            self.grid.setVerticalSpacing(14)
            intro = QLabel(tr("Ukiyomi needs these pieces. Each one can be repaired from here."))
            intro.setWordWrap(True)
            buttons = QDialogButtonBox()
            again = buttons.addButton(tr("Check again"), QDialogButtonBox.ButtonRole.ActionRole)
            again.clicked.connect(self.refresh)
            buttons.addButton(QDialogButtonBox.StandardButton.Close).clicked.connect(self.accept)
            layout = QVBoxLayout(self)
            layout.addWidget(intro)
            layout.addWidget(self.body)
            layout.addStretch(1)
            layout.addWidget(buttons)
            self.message: dict[str, str] = {}
            self.refresh()

        def refresh(self) -> None:
            while self.grid.count():
                w = self.grid.takeAt(0).widget()
                if w is not None:
                    w.setParent(None)   # retiré tout de suite (sinon encore trouvé jusqu'à sa destruction)
                    w.deleteLater()
            self.rows = make_rows()
            for i, row in enumerate(self.rows):
                mark, color = STATE_MARKS[row.state]
                icon = QLabel(mark)
                icon.setStyleSheet(f"color: {color}; font-size: 20px; font-weight: bold;")
                icon.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
                extra = self.message.get(row.key)
                text = QLabel(f"<b>{row.title}</b><br>{row.detail}" + (f"<br><i>{extra}</i>" if extra else ""))
                text.setWordWrap(True)
                text.setObjectName(f"row_{row.key}")
                self.grid.addWidget(icon, i, 0)
                self.grid.addWidget(text, i, 1)
                box = QWidget()
                col = QVBoxLayout(box)
                col.setContentsMargins(0, 0, 0, 0)
                for label, action in row.actions:
                    b = QPushButton(label)
                    b.clicked.connect(lambda _=False, k=row.key, a=action: self._run(k, a))
                    col.addWidget(b)
                col.addStretch(1)
                self.grid.addWidget(box, i, 2)

        def _run(self, key: str, action) -> None:
            note = action()
            if note:
                self.message[key] = note
            else:
                self.message.pop(key, None)
            self.refresh()

    return Dialog()
