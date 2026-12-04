"""Convertit les règles de désinflexion japonaises de Yomitan en JSON pour Ukiyomi (mode hors ligne).

Source : ext/js/language/ja/japanese-transforms.js de Yomitan (https://github.com/yomidevs/yomitan),
GPL-3.0-or-later, comme Ukiyomi. Le fichier JavaScript est lu comme du texte (jamais exécuté) : chaque règle
y est un appel suffixInflection('…', '…', […], […]) (ou wholeWordInflection / prefixInflection), plus deux
fonctions d'aide dont on refait ici le calcul.

À relancer quand Yomitan change ses règles :
    python tools/yomitan_transforms.py chemin/vers/japanese-transforms.js
écrit ukiyomi/dictionary/ja_transforms.json.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "ukiyomi" / "dictionary" / "ja_transforms.json"
STR = r"'((?:[^'\\]|\\.)*)'"
LIST = r"\[([^\]]*)\]"
RULE = re.compile(rf"^\s+(suffix|wholeWord|prefix)Inflection\({STR}, {STR}, {LIST}, {LIST}\),?\s*$")
IRREGULAR = re.compile(rf"^\s+\.\.\.irregularVerbSuffixInflections\({STR}, {LIST}, {LIST}\),?\s*$")
HONORIFIC = re.compile(rf"^\s+\.\.\.specialHonorificMasuInflections\({LIST}, {LIST}\),?\s*$")


def unquote(s: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n"}.get(m.group(1), m.group(1)), s)


def strings(src: str) -> list[str]:
    return [unquote(m) for m in re.findall(STR, src)]


def const_list(js: str, name: str) -> list:
    """Valeur d'une constante tableau du fichier (tableau de textes, ou de paires de textes)."""
    m = re.search(rf"^const {name} = \[(.*?)\];", js, re.S | re.M)
    if not m:
        raise ValueError(f"constante introuvable : {name}")
    body = m.group(1)
    pairs = re.findall(rf"\[{STR}, {STR}\]", body)
    return [[unquote(a), unquote(b)] for a, b in pairs] if pairs else strings(body)


def convert(js: str) -> dict:
    iku, godan_u = const_list(js, "ikuVerbs"), const_list(js, "godanUSpecialVerbs")
    honorific, fu_te = const_list(js, "specialHonorificMasuVerbs"), const_list(js, "fuVerbTeConjugations")

    def irregular(suffix: str, cin: list, cout: list) -> list:   # irregularVerbSuffixInflections
        rules = [["suffix", f"{v[0]}っ{suffix}", v, cin, cout] for v in iku]
        rules += [["suffix", f"{v}{suffix}", v, cin, cout] for v in godan_u]
        rules += [["suffix", f"{root}{suffix}", v, cin, cout] for v, root in fu_te]
        return rules

    lines = js.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("const conditions = {"))
    conditions: dict[str, dict] = {}
    current = None
    for line in lines[start + 1:]:
        if line.startswith("};"):
            break
        m = re.match(rf"^    {STR}: \{{$", line)
        if m:
            current = conditions.setdefault(unquote(m.group(1)), {})
        elif current is not None and (m := re.match(r"^        isDictionaryForm: (true|false),", line)):
            current["isDictionaryForm"] = m.group(1) == "true"
        elif current is not None and (m := re.match(rf"^        subConditions: {LIST},", line)):
            current["subConditions"] = strings(m.group(1))

    start = next(i for i, l in enumerate(lines) if l.strip() == "transforms: {")
    transforms: list[dict] = []
    for line in lines[start + 1:]:
        if m := re.match(rf"^        {STR}: \{{$", line):
            transforms.append({"id": unquote(m.group(1)), "name": "", "rules": []})
        elif transforms and not transforms[-1]["name"] and (m := re.match(rf"^            name: {STR},$", line)):
            transforms[-1]["name"] = unquote(m.group(1))
        elif m := RULE.match(line):
            kind, a, b, cin, cout = m.groups()
            transforms[-1]["rules"].append([kind, unquote(a), unquote(b), strings(cin), strings(cout)])
        elif m := IRREGULAR.match(line):
            transforms[-1]["rules"] += irregular(unquote(m.group(1)), strings(m.group(2)), strings(m.group(3)))
        elif m := HONORIFIC.match(line):
            cin, cout = strings(m.group(1)), strings(m.group(2))
            transforms[-1]["rules"] += [["wholeWord", f"{v[:-1]}います", v, cin, cout] for v in honorific]
        elif "Inflection" in line:
            raise ValueError(f"règle non reconnue : {line.strip()}")
    return {"source": "Yomitan, ext/js/language/ja/japanese-transforms.js (GPL-3.0-or-later)",
            "rule_format": ["type", "inflected", "deinflected", "conditionsIn", "conditionsOut"],
            "conditions": conditions, "transforms": transforms}


def main() -> None:
    data = convert(Path(sys.argv[1]).read_text(encoding="utf-8"))
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{OUT}: {len(data['transforms'])} transformations, "
          f"{sum(len(t['rules']) for t in data['transforms'])} règles, {len(data['conditions'])} conditions")


if __name__ == "__main__":
    main()
