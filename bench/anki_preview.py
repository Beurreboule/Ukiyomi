"""Aperçu HTML du type de note Ukiyomi (recto / verso, clair / sombre) avec de vrais mots des captures.

Rien n'est envoyé à Anki : les champs sont construits avec Yomitan, puis les modèles sont rendus ici.
Usage : .venv/Scripts/python.exe bench/anki_preview.py  ->  bench/out/anki_preview.html
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ukiyomi.anki import AnkiAdder  # noqa: E402
from ukiyomi.anki_model import BACK, CSS, FRONT  # noqa: E402
from ukiyomi.engines import get_engine  # noqa: E402
from ukiyomi.pipeline import ocr_image  # noqa: E402
from ukiyomi.yomitan import YomitanClient  # noqa: E402

SAMPLES = [(9, (910, 1148)), (12, (1194, 388)), (2, (1857, 738)), (4, (1158, 531))]


def render(template: str, fields: dict[str, str]) -> str:
    """Moustache minimal d'Anki : {{#F}}…{{/F}}, {{^F}}…{{/F}}, {{F}}."""
    prev = None
    while prev != template:
        prev = template
        template = re.sub(r"\{\{#(\w+)\}\}(.*?)\{\{/\1\}\}",
                          lambda m: m.group(2) if fields.get(m.group(1), "").strip() else "", template, flags=re.S)
        template = re.sub(r"\{\{\^(\w+)\}\}(.*?)\{\{/\1\}\}",
                          lambda m: "" if fields.get(m.group(1), "").strip() else m.group(2), template, flags=re.S)
    return re.sub(r"\{\{(\w+)\}\}", lambda m: fields.get(m.group(1), ""), template)


def main() -> None:
    eng, yt = get_engine(), YomitanClient()
    adder = AnkiAdder(yt)
    cards = []
    for n, (x, y) in SAMPLES:
        page = ocr_image(Image.open(ROOT / "samples" / f"Capture d’écran ({n}).png").convert("RGB"), eng)
        hit = page.hit(x, y)
        text = hit.text(20)
        entries = yt.term_entries(text)
        length = int(entries[0].get("maxOriginalTextLength") or 1)
        fields = adder.build_own_fields(text, hit.block, hit.offset, length, entries)
        cards.append(fields)
        print(fields["Word"], "|", re.sub("<[^>]+>", "", fields["Sentence"])[:60])
    rows = []
    for f in cards:
        sides = "".join(
            f"<div class='side'><div class='label'>{label}</div><div class='card {mode}'>{render(t, f)}</div></div>"
            for mode in ("", "nightMode") for label, t in (("Recto", FRONT), ("Verso", BACK)))
        rows.append(f"<h2>{html.escape(f['Word'])}</h2><div class='row'>{sides}</div>")
    page = f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Carte Ukiyomi</title>
<style>{CSS}
body {{ margin: 0; padding: 16px; background: #e9e9e6; font-family: system-ui, sans-serif; }}
h2 {{ font: 600 15px system-ui, sans-serif; color: #555; margin: 24px 0 8px; }}
.row {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 12px; }}
.side .label {{ font: 12px system-ui, sans-serif; color: #777; margin-bottom: 4px; }}
.side .card {{ border-radius: 10px; min-height: 220px; box-shadow: 0 1px 3px rgba(0,0,0,.12); }}
</style></head><body><h1 style="font: 600 18px system-ui">Type de note Ukiyomi — aperçu (clair / sombre)</h1>
{''.join(rows)}</body></html>"""
    out = ROOT / "bench" / "out" / "anki_preview.html"
    out.write_text(page, encoding="utf-8")
    print("écrit :", out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
