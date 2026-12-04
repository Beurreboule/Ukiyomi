"""Met à jour les fichiers de traduction ukiyomi/locale/*.po à partir des textes du code.

    python tools/update_po.py            # tous les .po
    python tools/update_po.py fr         # seulement fr.po

Les textes à traduire sont les tr("...") et N_("...") du dossier ukiyomi/. Les traductions existantes sont
gardées ; un texte nouveau arrive avec une traduction vide (à remplir, par exemple avec Poedit) ; un texte qui
n'est plus dans le code est retiré. Pour une nouvelle langue : copier fr.po sous le nom de la langue (de.po…),
vider les msgstr, puis traduire.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ukiyomi.i18n import LOCALE_DIR, read_po  # noqa: E402

MARKERS = ("tr", "N_")
HEADER = '''msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"
"Language: {lang}\\n"
'''


def extract(package: Path = ROOT / "ukiyomi") -> dict[str, list[str]]:
    """Textes à traduire du code -> emplacements (« app.py:42 »), dans l'ordre du code."""
    found: dict[str, list[str]] = {}
    for path in sorted(package.rglob("*.py")):     # native/<système>/ compris
        tree = ast.parse(path.read_text(encoding="utf-8"))
        where = path.relative_to(package).as_posix()
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in MARKERS
                    and node.args and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)):
                found.setdefault(node.args[0].value, []).append(f"{where}:{node.lineno}")
    return found


def quote(text: str) -> str:
    """Chaîne .po, coupée après chaque retour à la ligne."""
    esc = text.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t")
    parts = esc.split("\n")
    lines = [p + "\\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])
    if len(lines) <= 1:
        return f'"{lines[0] if lines else ""}"'
    return '""\n' + "\n".join(f'"{line}"' for line in lines)


def write_po(path: Path, texts: dict[str, list[str]], translations: dict[str, str]) -> tuple[int, int]:
    out = [HEADER.format(lang=path.stem)]
    missing = 0
    def first_place(item):
        name, line = item[1][0].split(":")
        return name, int(line)

    for text, where in sorted(texts.items(), key=first_place):
        translated = translations.get(text, "")
        missing += not translated
        out.append(f"#: {' '.join(where)}\nmsgid {quote(text)}\nmsgstr {quote(translated)}\n")
    path.write_text("\n".join(out), encoding="utf-8", newline="\n")
    return len(texts), missing


def main(languages: list[str]) -> int:
    texts = extract()
    paths = [LOCALE_DIR / f"{lang}.po" for lang in languages] if languages else sorted(LOCALE_DIR.glob("*.po"))
    for path in paths:
        old = read_po(path) if path.exists() else {}
        total, missing = write_po(path, texts, old)
        print(f"{path.name} : {total} textes, {missing} sans traduction")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
