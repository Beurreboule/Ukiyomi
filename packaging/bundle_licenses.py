"""License texts shipped inside the built app (used by packaging/ukiyomi.spec and packaging/ukiyomi_mac.spec).

The app carries Python, Qt (through PySide6) and other libraries, whose licenses ask for their texts to travel
with it. collect() lists the files to add under licenses/ in the app:

- README.txt: each bundled component with its version and license, and where the source code of Qt and PySide6
  (LGPL) can be downloaded. Written at build time from the packages actually bundled.
- LGPL-3.0.txt: the license of Qt and PySide6, whose packages do not include its text (the GNU GPL itself is
  Ukiyomi's LICENSE, shipped next to it).
- Python/LICENSE.txt: Python's license, followed by those of the libraries it embeds (OpenSSL, libffi, SQLite…).
- <package>/…: the license files of each bundled package, and its software bill of materials (SBOM) when it has
  one (Qt's lists every third-party library inside Qt, with its license).
"""
from __future__ import annotations

import importlib.metadata as metadata
import platform
import re
import sys
import sysconfig
from pathlib import Path
from typing import Iterable, Optional

HERE = Path(__file__).resolve().parent
LGPL = HERE / "licenses" / "LGPL-3.0.txt"
# The Qt packages also carry a "LicenseRef-Qt-Commercial" file: Ukiyomi uses Qt under the LGPL, so it is left out.
SKIPPED = {"licenseref-qt-commercial.txt"}
LICENSE_NAMES = ("license", "licence", "copying", "notice", "authors")
SELF = "ukiyomi"
QT_SOURCES = "https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-{version}-src/"


def python_license() -> Path:
    """Python's own LICENSE.txt (the Pythons of python.org, Homebrew and GitHub's machines all have one)."""
    places = (Path(sys.base_prefix) / "LICENSE.txt", Path(sysconfig.get_paths()["stdlib"]) / "LICENSE.txt")
    for place in places:
        if place.is_file():
            return place
    raise FileNotFoundError("Python's LICENSE.txt was not found in " + " or ".join(map(str, places))
                            + ": the app must not be shipped without it")


def normalized(name: str) -> str:
    """Package name as pip compares them: "PySide6_Essentials" -> "pyside6-essentials"."""
    return re.sub(r"[-_.]+", "-", name).lower()


def bundled_distributions(names: Iterable[str]) -> list[metadata.Distribution]:
    """Installed packages that provide these modules or files ("PIL.Image", "PySide6\\Qt6Core.dll"…),
    Ukiyomi itself excepted, sorted by name."""
    owners = metadata.packages_distributions()
    found: dict[str, str] = {}
    for name in names:
        top = re.split(r"[./\\]", name, maxsplit=1)[0]
        for owner in owners.get(top, ()):
            if normalized(owner) != SELF:
                found.setdefault(normalized(owner), owner)
    return [metadata.distribution(found[key]) for key in sorted(found)]


def license_files(dist: metadata.Distribution) -> list[tuple[Path, str]]:
    """(file, path under licenses/<package>/) of a package's license files and of its own SBOM."""
    own = normalized(dist.metadata["Name"]) + "-"
    out: list[tuple[Path, str]] = []
    sboms: list[tuple[Path, str]] = []
    for f in dist.files or ():
        parts = f.parts
        if len(parts) < 2 or not parts[0].endswith(".dist-info"):
            continue                       # only the package's metadata folder, never its code
        rel = parts[1:]
        name = rel[-1].lower()
        if name in SKIPPED:
            continue
        if rel[0] == "sboms":
            if name.startswith(own):       # pyside6-essentials-6.12.1.spdx, not the SBOM of tools left out
                sboms.append((Path(dist.locate_file(f)), "/".join(rel)))
            continue
        if rel[0] == "licenses":
            rel = rel[1:]
        elif not name.startswith(LICENSE_NAMES):
            continue
        out.append((Path(dist.locate_file(f)), "/".join(rel)))
    # one SBOM format is enough: SPDX (plain text) when there is one, else CycloneDX
    spdx = [s for s in sboms if s[1].endswith(".spdx")]
    return out + (spdx or [s for s in sboms if s[1].endswith(".cdx.json")])


def license_name(dist: metadata.Distribution) -> str:
    """Short license of a package: its SPDX expression, else its classifier, else its License field."""
    meta = dist.metadata
    if meta.get("License-Expression"):
        return meta["License-Expression"]
    classifiers = [c.split(" :: ")[-1] for c in meta.get_all("Classifier") or () if c.startswith("License ::")]
    if classifiers:
        return " / ".join(classifiers)
    text = (meta.get("License") or "").strip()
    return text if text and "\n" not in text and len(text) <= 60 else "see its license file"


def homepage(dist: metadata.Distribution) -> Optional[str]:
    meta = dist.metadata
    for entry in meta.get_all("Project-URL") or ():
        label, _, url = entry.partition(",")
        if label.strip().lower() in ("homepage", "home", "source", "repository", "source code"):
            return url.strip()
    return meta.get("Home-page") or None


def index_text(dists: list[metadata.Distribution], app_version: str, qt_version: Optional[str] = None) -> str:
    """licenses/README.txt: what is inside the app, under which license, and where each text is."""
    lines = [f"Ukiyomi {app_version}: licenses of the components inside this app", "",
             "Ukiyomi is free software under the GNU General Public License v3.0 or later: LICENSE (the text of",
             "the GNU GPL) and THIRD_PARTY.md are next to this folder.", "",
             f"Python {platform.python_version()}: PSF License, in Python/LICENSE.txt, followed by the licenses of the",
             "libraries Python embeds (OpenSSL, libffi, zlib, SQLite…).", ""]
    pyside = next((d for d in dists if normalized(d.metadata["Name"]).startswith("pyside6")), None)
    if pyside is not None:
        lines += [f"Qt {qt_version or pyside.version} and PySide6 {pyside.version}: GNU Lesser General Public License "
                  "v3.0, in LGPL-3.0.txt,",
                  "with the GNU GPL v3 in LICENSE. Qt's libraries are separate files of this app: you may replace them",
                  "with your own build of the same version. Source code of PySide6 and of the Qt it was built with:",
                  "    " + QT_SOURCES.format(version=pyside.version),
                  "The libraries inside Qt and their licenses are listed in its software bill of materials (.spdx).", ""]
    lines += ["Packages (license files in the folder of the same name):", ""]
    for dist in dists:
        name, url = dist.metadata["Name"], homepage(dist)
        lines.append(f"- {name} {dist.version}: {license_name(dist)}" + (f", {url}" if url else ""))
        if not license_files(dist):
            lines.append("    (this package carries no license file of its own)")
    return "\n".join(lines) + "\n"


def collect(analyses: Iterable, workdir: Path, app_version: str,
            qt_version: Optional[str] = None) -> list[tuple[str, str, str]]:
    """PyInstaller TOC entries (destination, source, "DATA") of everything under licenses/, for the modules,
    libraries and files gathered by these Analysis objects. workdir: where README.txt is written."""
    names: list[str] = []
    for analysis in analyses:
        names += [entry[0] for entry in (*analysis.pure, *analysis.binaries, *analysis.datas)]
    dists = bundled_distributions(names)
    files = [(Path("licenses", "Python", "LICENSE.txt"), python_license()),
             (Path("licenses", "LGPL-3.0.txt"), LGPL)]
    for dist in dists:
        files += [(Path("licenses", dist.metadata["Name"], *rel.split("/")), src) for src, rel in license_files(dist)]
    workdir.mkdir(parents=True, exist_ok=True)
    index = workdir / "README.txt"
    index.write_text(index_text(dists, app_version, qt_version), encoding="utf-8")
    files.append((Path("licenses", "README.txt"), index))
    return [(str(dest), str(src), "DATA") for dest, src in files]
