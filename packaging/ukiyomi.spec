# Recette PyInstaller : construit dist/Ukiyomi/ (Ukiyomi.exe, ukiyomi-bridge.exe et leurs bibliothèques).
#
#     .venv\Scripts\python -m PyInstaller packaging\ukiyomi.spec --noconfirm
#
# Un dossier plutôt qu'un seul fichier : démarrage rapide, et les fichiers de Qt (LGPL) restent remplaçables.
# Les fichiers OneOCR ne sont pas inclus : chaque utilisateur les copie depuis son propre Outil Capture.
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
hidden = collect_submodules("winrt") + ["oneocr"] + collect_submodules("ukiyomi.native.windows")   # chargés à la demande (native/__init__.py)
excludes = ["tkinter", "owocr", "torch", "matplotlib", "pytest", "PyInstaller",
            "PySide6.QtNetwork"]   # Ukiyomi parle à Yomitan et Anki avec Python, pas avec Qt


def useless(dest: str) -> bool:
    """Fichiers dont Ukiyomi ne se sert jamais (environ 35 Mo) : OpenGL logiciel (l'interface n'utilise pas
    OpenGL), décodeur AVIF de Pillow, réseau et TLS de Qt, traductions de Qt autres que celles des boutons."""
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
                                  "ukiyomi.native.windows.system"])     # dossiers (journal du pont)
MERGE((app, "app_main", "Ukiyomi"), (bridge, "bridge_main", "ukiyomi-bridge"))

app_exe = EXE(PYZ(app.pure), app.scripts, [], exclude_binaries=True, name="Ukiyomi", icon=ICON, console=False,
              version=str(ROOT / "packaging" / "version_info.txt"))
bridge_exe = EXE(PYZ(bridge.pure), bridge.scripts, [], exclude_binaries=True, name="ukiyomi-bridge", icon=ICON,
                 console=True)
COLLECT(app_exe, app.binaries, app.datas, bridge_exe, bridge.binaries, bridge.datas, name="Ukiyomi")
