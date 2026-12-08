"""Importing dictionaries (.zip in Yomitan's format) into the built-in dictionary, with a progress bar:
the import (about a minute for Jitendex) runs in a separate thread, the interface stays responsive."""
from __future__ import annotations

import logging
import threading
import tempfile
import urllib.request
import webbrowser
from pathlib import Path
from typing import Callable, Optional

from .i18n import tr

log = logging.getLogger(__name__)


def run_imports(local, paths: list[str], on_progress: Callable[[str, int, int], None]) -> list[str]:
    """Imports the files one by one; returns one line per file (success or error). Without an interface:
    testable, and called by import_dialog in a separate thread."""
    from .dictionary import DictionaryImportError
    lines = []
    for path in paths:
        name = Path(path).name
        try:
            info = local.store.import_zip(Path(path), progress=lambda i, n, name=name: on_progress(name, i, n))
        except Exception as e:  # noqa: BLE001 — damaged or unexpected file: reported, and the next ones are imported
            if not isinstance(e, (DictionaryImportError, OSError)):
                log.warning("import of %s: %r", name, e)
            lines.append(tr("{file}: not imported ({error})").format(file=name, error=e))
            continue
        lines.append(tr("{title}: imported").format(title=info.title))
    return lines


DICTIONARY_BASE = "https://github.com/yomidevs/jmdict-yomitan/releases/latest/download/"
LANGUAGES = {"English": "english", "Français": "french", "Deutsch": "german",
             "Español": "spanish", "Nederlands": "dutch", "Magyar": "hungarian",
             "Русский": "russian", "Slovenščina": "slovenian", "Svenska": "swedish"}


def recommended_dictionaries(language):
    choices = [(tr("JMdict — vocabulary"), f"JMdict_{language}.zip")]
    if language == "english":
        choices.append((tr("JMdict — vocabulary with examples"), "JMdict_english_with_examples.zip"))
    if language in {"english", "french", "spanish"}:
        choices.append((tr("KANJIDIC — kanji readings and meanings"), f"KANJIDIC_{language}.zip"))
    choices.append((tr("JMnedict — Japanese proper names (English)"), "JMnedict.zip"))
    return choices


def recommended_dialog(local, parent=None):
    from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                                   QMenu, QToolButton, QVBoxLayout)
    from .i18n import current_language
    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("Recommended dictionaries"))
    layout = QVBoxLayout(dialog)
    form = QFormLayout()
    layout.addLayout(form)
    language = QComboBox()
    language.addItems(list(LANGUAGES))
    language.setCurrentText("Français" if current_language() == "fr" else "English")
    dictionary = QComboBox()
    form.addRow(tr("Definition language"), language)
    form.addRow(tr("Dictionary"), dictionary)

    def update_choices():
        dictionary.clear()
        for title, filename in recommended_dictionaries(LANGUAGES[language.currentText()]):
            dictionary.addItem(title, filename)

    language.currentTextChanged.connect(update_choices)
    update_choices()
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
    install = buttons.addButton(tr("Download and import"), QDialogButtonBox.ButtonRole.AcceptRole)
    install.setDefault(True)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    tools = QToolButton()
    tools.setText(tr("More options"))
    tools.setAutoRaise(True)
    tools.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    menu = QMenu(tools)
    direct = menu.addAction(tr("Download ZIP in browser"))
    direct.triggered.connect(lambda: webbrowser.open(DICTIONARY_BASE + dictionary.currentData()))
    tools.setMenu(menu)
    footer = QHBoxLayout()
    footer.addWidget(tools)
    footer.addStretch()
    footer.addWidget(buttons)
    layout.addLayout(footer)
    if dialog.exec():
        return progress_dialog(local, [], parent, dictionary.currentData())
    return None


def download_dictionary(name, folder, progress):
    path = Path(folder) / name
    with urllib.request.urlopen(DICTIONARY_BASE + name, timeout=30) as response, path.open("wb") as target:
        total = int(response.headers.get("Content-Length", 0))
        received = 0
        while chunk := response.read(256 * 1024):
            target.write(chunk)
            received += len(chunk)
            progress(tr("Downloading {file}…").format(file=name), received, total)
        if total and received != total:
            raise OSError(tr("Incomplete download."))
    return str(path)


def import_dialog(local, parent=None) -> Optional[str]:
    """Choice of the .zip files, then import, with a progress window on screen. Returns the report (None: cancelled)."""
    from PySide6.QtWidgets import QFileDialog

    paths, _ = QFileDialog.getOpenFileNames(parent, tr("Import Yomitan dictionaries"), str(Path.home()),
                                            tr("Yomitan dictionaries (*.zip)"))
    if not paths:
        return None

    return progress_dialog(local, paths, parent)


def progress_dialog(local, paths, parent, download=None):
    from PySide6.QtCore import QEventLoop, QObject, Qt, Signal
    from PySide6.QtWidgets import QProgressDialog

    class Relay(QObject):   # from the import thread to the interface
        progress = Signal(str, int, int)
        done = Signal()

    relay = Relay()
    box = QProgressDialog(tr("Importing…"), "", 0, 0, parent)
    box.setWindowTitle(tr("Import Yomitan dictionaries"))
    box.setAutoClose(False)
    box.setAutoReset(False)
    box.setCancelButton(None)   # a half-done import cancels itself (transaction): no button
    box.setWindowModality(Qt.WindowModality.ApplicationModal)
    box.setMinimumDuration(0)
    box.setMinimumWidth(420)

    def show(name: str, i: int, n: int) -> None:
        box.setLabelText(name)
        box.setMaximum(n)
        box.setValue(i)

    relay.progress.connect(show)
    loop = QEventLoop()
    relay.done.connect(loop.quit)
    result: list[str] = []

    def work() -> None:
        try:
            def importing(name, i, n):
                relay.progress.emit(tr("Importing {file}…").format(file=name), i, n)
            if download:
                with tempfile.TemporaryDirectory() as folder:
                    path = download_dictionary(download, folder, relay.progress.emit)
                    result.extend(run_imports(local, [path], importing))
            else:
                result.extend(run_imports(local, paths, importing))
        except Exception as e:  # noqa: BLE001 — locked database, full disk…: reported, never a crash
            result.append(tr("Import failed: {error}").format(error=e))
        finally:
            local.store.close()   # connection of this thread, which ends
            relay.done.emit()

    box.show()
    threading.Thread(target=work, name="import", daemon=True).start()
    loop.exec()
    box.close()
    box.deleteLater()
    return "\n".join(result)
