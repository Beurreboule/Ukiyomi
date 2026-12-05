"""License texts shipped inside the built app (packaging/bundle_licenses.py, used by the PyInstaller recipes)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging"))

import bundle_licenses  # noqa: E402


class FakeAnalysis:
    """What collect() reads from a PyInstaller Analysis: (name, source, kind) entries."""

    def __init__(self, pure=(), binaries=(), datas=()):
        self.pure, self.binaries, self.datas = list(pure), list(binaries), list(datas)


def names_of(dists):
    return {bundle_licenses.normalized(d.metadata["Name"]) for d in dists}


def test_the_lgpl_text_is_in_the_repository():
    text = bundle_licenses.LGPL.read_text(encoding="utf-8")
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in text and "Version 3, 29 June 2007" in text


def test_python_license_is_found():
    text = bundle_licenses.python_license().read_text(encoding="utf-8", errors="replace")
    assert "PYTHON SOFTWARE FOUNDATION LICENSE" in text


def test_bundled_packages_come_from_the_modules_and_files():
    dists = bundle_licenses.bundled_distributions(["PIL.Image", "PySide6\\Qt6Core.dll", "os", "ukiyomi.app"])
    assert {"pillow", "pyside6-essentials"} <= names_of(dists)
    assert "ukiyomi" not in names_of(dists)                      # Ukiyomi's own license is LICENSE


def test_qt_keeps_its_bill_of_materials_but_not_the_commercial_reference():
    pyside = bundle_licenses.bundled_distributions(["PySide6.QtCore"])[0]
    files = [rel.lower() for _, rel in bundle_licenses.license_files(pyside)]
    assert not any("commercial" in f for f in files)
    assert not any("tools" in f for f in files)                  # the SBOM of Qt's tools, not bundled


def test_collect_lists_every_text_and_writes_the_index(tmp_path):
    entries = bundle_licenses.collect([FakeAnalysis(pure=[("PIL.Image", "", "PYMODULE")],
                                                    binaries=[("PySide6\\Qt6Core.dll", "", "BINARY")])],
                                      tmp_path, "9.9.9", "6.0.0")
    destinations = {Path(dest).as_posix() for dest, _, _ in entries}
    assert {"licenses/README.txt", "licenses/LGPL-3.0.txt", "licenses/Python/LICENSE.txt"} <= destinations
    assert any(d.startswith("licenses/pillow/") for d in destinations)
    assert all(Path(source).is_file() and kind == "DATA" for _, source, kind in entries)
    index = (tmp_path / "README.txt").read_text(encoding="utf-8")
    assert "Ukiyomi 9.9.9" in index and "- pillow " in index
    assert "LGPL-3.0.txt" in index and "PySide6-" in index        # where Qt's source code is
