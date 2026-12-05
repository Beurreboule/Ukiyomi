"""HTML preview of the Ukiyomi note type (front / back, light / dark), with the words of the demo scene.

Nothing is sent to Anki: the fields are built as Ukiyomi builds them (OCR of tools/make_demo.py's scene, then the
dictionary source of your settings: built-in dictionary or Yomitan), and the note type's templates are rendered
here.

    python tools/anki_preview.py      ->  build/anki_preview.html
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from make_demo import HOVERED, scene  # noqa: E402
from ukiyomi.anki import AnkiAdder  # noqa: E402
from ukiyomi.anki_model import BACK, CSS, FRONT  # noqa: E402
from ukiyomi.config import Settings  # noqa: E402
from ukiyomi.engines import open_engine  # noqa: E402
from ukiyomi.pipeline import ocr_image  # noqa: E402
from ukiyomi.source import make_source  # noqa: E402

OUT = ROOT / "build" / "anki_preview.html"


def render(template: str, fields: dict[str, str]) -> str:
    """The part of Anki's template syntax the note type uses: {{#F}}…{{/F}}, {{^F}}…{{/F}}, {{F}}."""
    prev = None
    while prev != template:
        prev = template
        template = re.sub(r"\{\{#(\w+)\}\}(.*?)\{\{/\1\}\}",
                          lambda m: m.group(2) if fields.get(m.group(1), "").strip() else "", template, flags=re.S)
        template = re.sub(r"\{\{\^(\w+)\}\}(.*?)\{\{/\1\}\}",
                          lambda m: "" if fields.get(m.group(1), "").strip() else m.group(2), template, flags=re.S)
    return re.sub(r"\{\{(\w+)\}\}", lambda m: fields.get(m.group(1), ""), template)


def main() -> int:
    settings = Settings.load()
    engine, _ = open_engine(settings.engine)
    page = ocr_image(scene(), engine)
    words = make_source(settings)
    adder = AnkiAdder(words)
    adder.dictionaries = (settings.main_dictionary, settings.backup_dictionary)
    cards = []
    for word in HOVERED:
        block = next((b for b in page.blocks if word in b.text), None)
        if block is None:
            print(f"{word}: not read on the scene, skipped")
            continue
        char = block.chars[block.text.index(word)].box
        hit = page.hit(char.cx, char.cy)
        text = hit.text(settings.scan_length)
        entries = words.term_entries(text)
        if not entries:
            print(f"{word}: not found in the dictionary, skipped")
            continue
        length = int(entries[0].get("maxOriginalTextLength") or 1)
        fields = adder.build_own_fields(text, hit.block, hit.offset, length, entries)
        cards.append(fields)
        print(fields["Word"], "|", re.sub("<[^>]+>", "", fields["Sentence"])[:60])
    rows = []
    for f in cards:
        sides = "".join(
            f"<div class='side'><div class='label'>{label}</div><div class='card {mode}'>{render(t, f)}</div></div>"
            for mode in ("", "nightMode") for label, t in (("Front", FRONT), ("Back", BACK)))
        rows.append(f"<h2>{html.escape(f['Word'])}</h2><div class='row'>{sides}</div>")
    text = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Ukiyomi card</title>
<style>{CSS}
body {{ margin: 0; padding: 16px; background: #e9e9e6; font-family: system-ui, sans-serif; }}
h2 {{ font: 600 15px system-ui, sans-serif; color: #555; margin: 24px 0 8px; }}
.row {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 12px; }}
.side .label {{ font: 12px system-ui, sans-serif; color: #777; margin-bottom: 4px; }}
.side .card {{ border-radius: 10px; min-height: 220px; box-shadow: 0 1px 3px rgba(0,0,0,.12); }}
</style></head><body><h1 style="font: 600 18px system-ui">Ukiyomi note type — preview (light / dark)</h1>
{''.join(rows)}</body></html>"""
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print("written:", OUT)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
