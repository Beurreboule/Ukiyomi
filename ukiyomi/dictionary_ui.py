"""Importing dictionaries (.zip in Yomitan's format) into the built-in dictionary, with a progress bar:
the import (about a minute for Jitendex) runs in a separate thread, the interface stays responsive."""
from __future__ import annotations

import logging
import threading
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
                log.warning("import de %s : %r", name, e)
            lines.append(tr("{file}: not imported ({error})").format(file=name, error=e))
            continue
        lines.append(tr("{title}: imported").format(title=info.title))
    return lines


def import_dialog(local, parent=None) -> Optional[str]:
    """Choice of the .zip files, then import, with a progress window on screen. Returns the report (None: cancelled)."""
    from PySide6.QtCore import QEventLoop, QObject, Qt, Signal
    from PySide6.QtWidgets import QFileDialog, QProgressDialog

    paths, _ = QFileDialog.getOpenFileNames(parent, tr("Import Yomitan dictionaries"), str(Path.home()),
                                            tr("Yomitan dictionaries (*.zip)"))
    if not paths:
        return None

    class Relay(QObject):   # from the import thread to the interface
        progress = Signal(str, int, int)
        done = Signal()

    relay = Relay()
    box = QProgressDialog(tr("Importing…"), "", 0, 0, parent)
    box.setWindowTitle(tr("Import Yomitan dictionaries"))
    box.setCancelButton(None)   # a half-done import cancels itself (transaction): no button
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
