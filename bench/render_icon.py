"""Images de l'icône d'Ukiyomi à partir du dessin assets/ukiyomi.svg, rendu par Microsoft Edge (avec la police
Kaisei Decol de Google Fonts, comme sur la planche des logos).

    .venv/Scripts/python.exe bench/render_icon.py
    ->  assets/ukiyomi.ico (une image nette par taille, 16 à 256 px) et assets/ukiyomi_512.png

Le fond transparent est retrouvé en rendant l'icône deux fois, sur fond blanc puis sur fond noir.
"""
from __future__ import annotations

import io
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ukiyomi.icon import ASSETS, ICO_FILE, ICO_SIZES, ico_bytes  # noqa: E402

SVG = ASSETS / "ukiyomi.svg"
BIG = ASSETS / "ukiyomi_512.png"
SIZES = (512, *sorted(ICO_SIZES, reverse=True))
GAP = 8
FONT = "https://fonts.googleapis.com/css2?family=Kaisei+Decol:wght@700&display=block"
EDGES = (Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
         Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"))


def page(svg: str, background: str) -> str:
    body = re.sub(r"<!--.*?-->|<style>.*?</style>", "", svg, flags=re.S)
    icons = "".join(body.replace("<svg ", f'<svg width="{s}" height="{s}" ', 1) for s in SIZES)
    return (f'<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="{FONT}">'
            f"<style>html,body{{margin:0;background:{background}}}"
            f"div{{display:flex;gap:{GAP}px;align-items:flex-start}}svg{{flex:none}}</style></head>"
            f"<body><div>{icons}</div></body></html>")


def shoot(html: Path, out: Path, width: int, height: int) -> np.ndarray:
    edge = next(p for p in EDGES if p.exists())
    for attempt in range(3):  # le tout premier lancement d'Edge sans profil échoue parfois
        profile = Path(tempfile.mkdtemp(prefix="edge_"))
        subprocess.run([str(edge), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=1", f"--window-size={width},{height}",
                        "--virtual-time-budget=15000", f"--user-data-dir={profile}",
                        f"--screenshot={out}", html.as_uri()], timeout=120, capture_output=True)
        if out.exists() and out.stat().st_size:
            return np.asarray(Image.open(out).convert("RGB"), dtype=np.float64)
    raise RuntimeError("Edge n'a pas produit de capture")


def main() -> None:
    svg = SVG.read_text(encoding="utf-8")
    width, height = sum(SIZES) + GAP * (len(SIZES) - 1), SIZES[0]
    with tempfile.TemporaryDirectory() as tmp:
        shots = []
        for name, bg in (("blanc", "#ffffff"), ("noir", "#000000")):
            html = Path(tmp) / f"{name}.html"
            html.write_text(page(svg, bg), encoding="utf-8")
            shots.append(shoot(html, Path(tmp) / f"{name}.png", width, height))
    white, black = shots
    alpha = np.clip(1 - (white - black).mean(axis=2) / 255, 0, 1)
    color = np.where(alpha[..., None] > 0, black / np.maximum(alpha[..., None], 1e-6), 0)
    rgba = np.dstack([np.clip(color, 0, 255), alpha * 255]).round().astype(np.uint8)
    pngs, x = {}, 0
    for s in SIZES:
        img = Image.fromarray(rgba[:s, x:x + s], "RGBA")
        x += s + GAP
        if s == 512:
            img.save(BIG)
        else:
            buf = io.BytesIO()
            img.save(buf, "PNG")
            pngs[s] = buf.getvalue()
    ICO_FILE.write_bytes(ico_bytes(pngs))
    print(f"{ICO_FILE} ({len(pngs)} tailles) et {BIG}")


if __name__ == "__main__":
    main()
