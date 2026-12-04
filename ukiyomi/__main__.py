"""Ligne de commande (outil de développement : messages en anglais, sans traduction).

  python -m ukiyomi ocr IMAGE [--engine NAME] [--json F] [--debug F]
  python -m ukiyomi capture [--delay S] [--region L,T,W,H] [--save F] [--json F] [--debug F]
  python -m ukiyomi lookup IMAGE --at X,Y
  python -m ukiyomi run                      (application : Alt+S, Maj + survol, Échap)
  python -m ukiyomi demo IMAGE --at X,Y --out PREFIX
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from PIL import Image

from .engines import engine_names, get_engine
from .model import Page


def _print_page(page: Page) -> None:
    print(f"Engine {page.engine}: {page.ocr_ms:.0f} ms, {len(page.blocks)} blocks, "
          f"{len(page.furigana)} furigana left out")
    for i, b in enumerate(page.blocks):
        direction = "vertical" if b.vertical else "horizontal"
        print(f"[{i:2d}] ({direction}, {len(b.lines)} lines) {b.text}")


def _outputs(page: Page, image: Image.Image, args) -> None:
    if args.json:
        Path(args.json).write_text(json.dumps(page.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        print("JSON:", args.json)
    if args.debug:
        from .debug import draw_page
        draw_page(image, page).save(args.debug)
        print("Debug image:", args.debug)


def cmd_ocr(args) -> None:
    from .pipeline import ocr_image
    img = Image.open(args.image).convert("RGB")
    page = ocr_image(img, get_engine(args.engine))
    _print_page(page)
    _outputs(page, img, args)


def cmd_capture(args) -> None:
    from .pipeline import ocr_screen
    engine = get_engine(args.engine)
    if args.delay:
        print(f"Capture in {args.delay} s…")
        time.sleep(args.delay)
    region = tuple(int(v) for v in args.region.split(",")) if args.region else None
    t = time.perf_counter()
    page, cap = ocr_screen(engine, args.monitor, region)
    total = (time.perf_counter() - t) * 1000
    print(f"Capture {cap.image.width}x{cap.image.height} at ({cap.left},{cap.top}) — total {total:.0f} ms")
    _print_page(page)
    if args.save:
        cap.image.save(args.save)
    _outputs(page, cap.image, args)


def cmd_lookup(args) -> None:
    from .pipeline import ocr_image
    from .config import Settings
    from .source import builtin, make_source
    from .yomitan import YomitanError, summarize
    img = Image.open(args.image).convert("RGB")
    page = ocr_image(img, get_engine(args.engine))
    x, y = (float(v) for v in args.at.split(","))
    hit = page.hit(x, y)
    if hit is None:
        print("No text at this point.")
        return
    text = hit.text(args.len)
    source = make_source(Settings.load())   # Yomitan ou dictionnaire intégré, comme dans les réglages
    name = "the built-in dictionary" if builtin(source) else "Yomitan"
    print(f"Hovered character: “{hit.char.text}” — text sent to {name}: “{text}”")
    try:
        entries = source.term_entries(text)
    except YomitanError as e:
        print(e)
        return
    if not entries:
        print(f"{name}: no result.")
        return
    s0 = summarize(entries[0])
    span = "".join(c.text for c in hit.block.span(hit.offset, s0["length"]))
    print(f"Word matched on screen: “{span}”")
    for e in entries[:args.max]:
        s = summarize(e)
        print(f"  {s['term']} 【{s['reading']}】 ({s['dictionary']})")
        for g in s["glosses"]:
            print(f"     · {g[:110]}")


def cmd_run(args) -> None:
    from .app import run
    sys.exit(run(selftest=args.selftest or bool(args.selftest_image), image=args.selftest_image,
                 dev=args.dev))


def cmd_demo(args) -> None:
    from .app import render_demo
    points = [tuple(float(v) for v in a.split(",")) for a in args.at]
    for out in render_demo(args.image, points, args.out, show_boxes=args.boxes):
        print("Rendered:", out)


def cmd_bridge(args) -> None:
    from .bridge import main as bridge_main
    sys.exit(bridge_main())


def cmd_dict(args) -> None:
    """Dictionnaire intégré (mode hors ligne) : liste, import, recherche d'un texte."""
    import time
    from .source import local_dictionary
    from .yomitan import YomitanError, inflection_rules, summarize
    d = local_dictionary(args.db)
    for path in args.imports or []:
        t = time.perf_counter()
        info = d.store.import_zip(path, progress=lambda i, n: print(f"\r  {path}: {i}/{n}", end="", flush=True))
        print(f"\r  {info.title}: {info.terms} terms, {info.meta} frequencies, {info.kanji} kanji "
              f"({time.perf_counter() - t:.0f} s)")
    for title in args.remove or []:
        print(f"  removed: {title}" if d.store.remove(title) else f"  not found: {title}")
    for text in args.lookup or []:
        t = time.perf_counter()
        try:
            entries = d.term_entries(text)
        except YomitanError as e:
            print(e)
            continue
        print(f"{text}  ({(time.perf_counter() - t) * 1000:.0f} ms)")
        for e in entries[:args.max]:
            s = summarize(e)
            rules = " · ".join(inflection_rules(e))
            print(f"  {s['term']} 【{s['reading']}】 ← {s['deinflected_from']}{' (' + rules + ')' if rules else ''}"
                  f"  [{s['dictionary']}]")
            for g in s["glosses"]:
                print(f"     · {g[:110]}")
    if not (args.imports or args.remove or args.lookup):
        for info in d.dictionaries():
            print(f"  {info.priority + 1}. {info.title}  ({info.kind}: {info.terms or info.meta or info.kanji})"
                  + ("" if info.enabled else "  [off]"))


def cmd_diagnose(args) -> None:
    from .diagnose import main as diagnose_main
    sys.exit(diagnose_main(args.out))


def main(argv=None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["bridge"]:   # la sortie standard sert au dialogue avec le navigateur : rien d'autre dessus
        cmd_bridge(None)
    if sys.stdout is not None:  # absent sous pythonw
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="ukiyomi", description="Japanese screen OCR + Yomitan")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--engine", default=engine_names()[0], choices=engine_names())
        sp.add_argument("--json", help="save the detailed result (JSON)")
        sp.add_argument("--debug", help="save a debug image (PNG)")

    sp = sub.add_parser("ocr", help="OCR an image")
    sp.add_argument("image")
    common(sp)
    sp.set_defaults(func=cmd_ocr)

    sp = sub.add_parser("capture", help="capture the screen, then OCR it")
    sp.add_argument("--delay", type=float, default=0)
    sp.add_argument("--monitor", type=int, default=1)
    sp.add_argument("--region", help="left,top,width,height")
    sp.add_argument("--save", help="save the capture (PNG)")
    common(sp)
    sp.set_defaults(func=cmd_capture)

    sp = sub.add_parser("lookup", help="OCR an image, then look up at X,Y (Yomitan or built-in dictionary)")
    sp.add_argument("image")
    sp.add_argument("--at", required=True, help="X,Y in image pixels")
    sp.add_argument("--len", type=int, default=20, help="number of characters sent")
    sp.add_argument("--max", type=int, default=3, help="number of entries shown")
    sp.add_argument("--engine", default=engine_names()[0], choices=engine_names())
    sp.set_defaults(func=cmd_lookup)

    sp = sub.add_parser("run", help="start the application (icon next to the clock or in the Mac menu bar, Alt+S)")
    sp.add_argument("--selftest", action="store_true", help="read the screen, look up a word, then quit")
    sp.add_argument("--selftest-image", help="same, showing this image full screen first")
    sp.add_argument("--dev", action="store_true",
                    help="test run from source: leave the autostart entry and the Start menu shortcut "
                         "to the installed Ukiyomi")
    sp.set_defaults(func=cmd_run)

    sp = sub.add_parser("demo", help="render the overlay on an image for hovered points (PNG)")
    sp.add_argument("image")
    sp.add_argument("--at", action="append", required=True, help="hovered X,Y (repeatable)")
    sp.add_argument("--out", required=True, help="prefix of the output images")
    sp.add_argument("--boxes", action="store_true", help="also draw every OCR box")
    sp.set_defaults(func=cmd_demo)

    sp = sub.add_parser("bridge", help="Yomitan API bridge (started by the browser, not by hand)")
    sp.set_defaults(func=cmd_bridge)

    sp = sub.add_parser("dict", help="built-in dictionary (offline mode): list, import, look up")
    sp.add_argument("--import", dest="imports", action="append", help="import a Yomitan dictionary (.zip)")
    sp.add_argument("--remove", action="append", help="remove an imported dictionary (its title)")
    sp.add_argument("--lookup", action="append", help="look up a text")
    sp.add_argument("--max", type=int, default=3, help="number of entries shown")
    sp.add_argument("--db", help="database file (default: the one in Ukiyomi's settings folder)")
    sp.set_defaults(func=cmd_dict)

    sp = sub.add_parser("diagnose", help="installation report for a bug report (nothing personal)")
    sp.add_argument("--out", help="write the report to this file (needed with Ukiyomi.exe, which has no console)")
    sp.set_defaults(func=cmd_diagnose)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
