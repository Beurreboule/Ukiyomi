"""Import de dictionnaires (.zip au format Yomitan) dans le dictionnaire intégré, avec une barre de progression :
l'import (une minute environ pour Jitendex) tourne dans un fil à part, l'interface reste vivante."""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Callable, Optional

from .i18n import tr

log = logging.getLogger(__name__)


def run_imports(local, paths: list[str], on_progress: Callable[[str, int, int], None]) -> list[str]:
    """Importe les fichiers un par un ; renvoie une ligne par fichier (réussite ou erreur). Sans interface :
    testable, et appelé par import_dialog dans un fil à part."""
    from .dictionary import DictionaryImportError
    lines = []
    for path in paths:
        name = Path(path).name
        try:
            info = local.store.import_zip(Path(path), progress=lambda i, n, name=name: on_progress(name, i, n))
        except Exception as e:  # noqa: BLE001 — fichier abîmé ou inattendu : dit, et les suivants sont importés
            if not isinstance(e, (DictionaryImportError, OSError)):
                log.warning("import de %s : %r", name, e)
            lines.append(tr("{file}: not imported ({error})").format(file=name, error=e))
            continue
        lines.append(tr("{title}: imported").format(title=info.title))
    return lines


def import_dialog(local, parent=None) -> Optional[str]:
    """Choix des .zip puis import, fenêtre de progression à l'écran. Renvoie le compte rendu (None : annulé)."""
    from PySide6.QtCore import QEventLoop, QObject, Qt, Signal
    from PySide6.QtWidgets import QFileDialog, QProgressDialog

    paths, _ = QFileDialog.getOpenFileNames(parent, tr("Import Yomitan dictionaries"), str(Path.home()),
                                            tr("Yomitan dictionaries (*.zip)"))
    if not paths:
        return None

    class Relay(QObject):   # du fil d'import vers l'interface
        progress = Signal(str, int, int)
        done = Signal()

    relay = Relay()
    box = QProgressDialog(tr("Importing…"), "", 0, 0, parent)
    box.setWindowTitle(tr("Import Yomitan dictionaries"))
    box.setCancelButton(None)   # un import à moitié fait est annulé de lui-même (transaction) : pas de bouton
    box.setWindowModality(Qt.WindowModality.ApplicationModal)
    box.setMinimumDuration(0)
    box.setMinimumWidth(420)

    def show(name: str, i: int, n: int) -> None:
        box.setLabelText(tr("Importing {file}…").format(file=name))
        box.setMaximum(n)
        box.setValue(i)

    relay.progress.connect(show)
    loop = QEventLoop()
    relay.done.connect(loop.quit)
    result: list[str] = []

    def work() -> None:
        try:
            result.extend(run_imports(local, paths, relay.progress.emit))
        except Exception as e:  # noqa: BLE001 — base verrouillée, disque plein… : dit, jamais de plantage
            result.append(tr("Import failed: {error}").format(error=e))
        finally:
            local.store.close()   # connexion de ce fil, qui s'arrête
            relay.done.emit()

    box.show()
    threading.Thread(target=work, name="import", daemon=True).start()
    loop.exec()
    box.close()
    box.deleteLater()
    return "\n".join(result)
