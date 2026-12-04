# PyInstaller recipe: builds dist/Ukiyomi/ (Ukiyomi.exe, ukiyomi-bridge.exe and their libraries).
#
#     .venv\Scripts\python -m PyInstaller packaging\ukiyomi.spec --noconfirm
#
# A folder rather than a single file: fast startup, and Qt's files (LGPL) stay replaceable.
# OneOCR's files are not included: each user copies them from their own Snipping Tool.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent
ICON = str(ROOT / "assets" / "ukiyomi.ico")

datas = [
    (str(ROOT / "assets" / "ukiyomi.ico"), "assets"),
    (str(ROOT / "data" / "jlpt"), "data/jlpt"),
    (str(ROOT / "ukiyomi" / "locale"), "ukiyomi/locale"),
    (str(ROOT / "ukiyomi" / "dictionary" / "ja_transforms.json"), "ukiyomi/dictionary"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "THIRD_PARTY.md"), "."),
]
hidden = collect_submodules("winrt") + ["oneocr"] + collect_submodules("ukiyomi.native.windows")   # loaded on demand (native/__init__.py)
excludes = ["tkinter", "owocr", "torch", "matplotlib", "pytest", "PyInstaller",
            "PySide6.QtNetwork"]   # Ukiyomi talks to Yomitan and Anki with Python, not with Qt


def useless(dest: str) -> bool:
    """Files Ukiyomi never uses (about 35 MB): software OpenGL (the interface does not use
    OpenGL), Pillow's AVIF decoder, Qt's network and TLS, Qt translations other than the buttons' ones."""
    d = dest.replace("\\", "/").lower()
    name = d.rsplit("/", 1)[-1]
    if name in ("opengl32sw.dll", "qt6network.dll") or name.startswith(("_avif.", "libcrypto-1_1", "libssl-1_1")):
        return True
    if "/plugins/tls/" in d or "/plugins/networkinformation/" in d:
        return True
    return "pyside6/translations/" in d and not name.startswith("qtbase_")


app = Analysis([str(ROOT / "packaging" / "app_main.py")], pathex=[str(ROOT)], datas=datas, hiddenimports=hidden,
               excludes=excludes)
app.binaries = [entry for entry in app.binaries if not useless(entry[0])]
app.datas = [entry for entry in app.datas if not useless(entry[0])]
bridge = Analysis([str(ROOT / "packaging" / "bridge_main.py")], pathex=[str(ROOT)], excludes=excludes + ["PySide6"],
                  hiddenimports=["ukiyomi.native.windows.browsers",    # --uninstall
                                  "ukiyomi.native.windows.system"])     # folders (bridge log)
MERGE((app, "app_main", "Ukiyomi"), (bridge, "bridge_main", "ukiyomi-bridge"))

app_exe = EXE(PYZ(app.pure), app.scripts, [], exclude_binaries=True, name="Ukiyomi", icon=ICON, console=False,
              version=str(ROOT / "packaging" / "version_info.txt"))
bridge_exe = EXE(PYZ(bridge.pure), bridge.scripts, [], exclude_binaries=True, name="ukiyomi-bridge", icon=ICON,
                 console=True)
COLLECT(app_exe, app.binaries, app.datas, bridge_exe, bridge.binaries, bridge.datas, name="Ukiyomi")
