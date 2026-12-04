# Mode hors ligne : dictionnaire intégré

Ukiyomi peut chercher les mots de deux façons, au choix dans les réglages (« Source du dictionnaire ») :

- **Yomitan** (comme avant) : l'extension Yomitan du navigateur, par son API locale (`ukiyomi/yomitan.py`,
  `YomitanClient`). Le navigateur doit rester ouvert.
- **Intégré** : les dictionnaires au format Yomitan (.zip) importés une fois dans une base SQLite du dossier des
  réglages (`ukiyomi/dictionary/`, `LocalDictionary`). Aucun navigateur. Python pur : marche aussi sur Mac.

Rien n'est livré avec Ukiyomi : l'utilisateur importe ses propres .zip (Jitendex, JMdict, JMdict French,
dictionnaires de fréquence, KANJIDIC…).

## Le contrat : ce que le reste d'Ukiyomi attend d'une source

`LocalDictionary` a les mêmes méthodes que `YomitanClient` et renvoie des données **de la même forme**, pour que
la fiche (`card.py`), Anki (`anki.py`), les kanji (`kanji.py`), le JLPT (`jlpt.py`) et `app.py` ne changent
presque pas. Seuls les champs ci-dessous sont lus par Ukiyomi ; les autres champs des réponses de Yomitan
peuvent manquer.

| Méthode | Appelée par | Rôle |
|---|---|---|
| `listening() -> bool` | `app.py` (état des connexions), `setup_check.py` | réponse immédiate : la source est-elle prête ? |
| `available() -> bool` | – | idem, avec une vraie requête |
| `term_entries(text) -> list[dict]` | `app.py` (survol, liste des dictionnaires), `anki.py`, `__main__.py lookup` | plus longue correspondance au début de `text` |
| `kanji_entries(char) -> list[dict]` | `app.py` (section des kanji), `anki.py` (tuiles) | lectures et sens d'un kanji |
| `anki_fields(text, markers, kind, max_entries, include_media) -> dict` | `anki.py` | valeurs des marqueurs ; en mode intégré, seulement `{furigana}` |
| `anki_card_formats() -> list[dict]` | `anki.py`, `app.py` (réglages) | modèles de carte de Yomitan ; en mode intégré : `[]` |

Erreurs : `YomitanError` (ou une sous-classe) quand la source ne répond pas, pour que les `except` actuels
d'`app.py` et `anki.py` restent valables.

### `term_entries(text)` : une liste d'entrées, la meilleure d'abord

```python
{
  "maxOriginalTextLength": 6,          # app.py : longueur soulignée à l'écran ; __main__.py
  "headwords": [{                      # seul headwords[0] est lu
      "term": "食べる",                 # forme du dictionnaire
      "reading": "たべる",
      "sources": [{"originalText": "食べさせられなかった"}],   # texte trouvé à l'écran (ligne « ← … » de la fiche)
      "tags": [{"name": "news1"}, {"name": "ichi1"}],          # étiquettes du mot (badge « news »)
  }],
  "definitions": [{                    # une par dictionnaire, dans l'ordre de priorité
      "dictionary": "Jitendex.org [2025-01-01]",   # nom ; la version entre crochets est retirée par short_dict
      "entries": [...],                # le « glossary » du term_bank tel quel : textes ou structured-content
      "sequences": [1358280],          # numéro JMdict (jlpt.py : niveau JLPT)
  }],
  "frequencies": [{                    # card.frequency_rank : le plus petit rang, headwordIndex 0
      "headwordIndex": 0, "dictionary": "BCCWJ", "dictionaryAlias": "BCCWJ", "frequency": 1234,
  }],
  "inflectionRuleChainCandidates": [{  # ligne « ← causative · passive · negative · past » de la fiche
      "inflectionRules": [{"name": "causative"}, {"name": "passive"}, {"name": "negative"}, {"name": "past"}],
  }],
}
```

Dans `definitions[].entries`, `yomitan.extract_senses` sait lire les deux formes de « glossary » des .zip :
de simples textes (JMdict) et le contenu structuré (`{"type": "structured-content", …}` de Jitendex, avec
étiquettes, exemples, `data.content` = `glossary`, `example-sentence`…). Le mode intégré les recopie tels qu'ils
sont dans le .zip, sans les transformer.

### `kanji_entries(char)`

```python
[{"character": "食", "onyomi": ["ショク", "ジキ"], "kunyomi": ["く.う", "た.べる"],
  "definitions": ["eat", "food"]}]
```

### `anki_fields(text, ["furigana"])`

`{"fields": [{"furigana": "<ruby>食<rt>た</rt></ruby>べる"}]}` : seul marqueur utilisé par la note « Ukiyomi »
(`anki_model.py`). Tous les autres champs de la note (mot, lecture, sens, seconde langue, phrase, exemple,
kanji, JLPT, fréquence) sont déjà calculés par Ukiyomi à partir de l'entrée (`anki.ocr_fields`). Les modèles de
carte propres à Yomitan (`{glossary}`, `{audio}`…) restent réservés au mode Yomitan : en mode intégré, la liste
des modèles est vide et seule la note Ukiyomi est proposée.

## Import des .zip (format Yomitan)

| Fichier du .zip | Contenu (tableaux JSON) | Rangé dans |
|---|---|---|
| `index.json` | `title`, `revision`, `format`/`version`, `frequencyMode` | table `dictionaries` |
| `term_bank_*.json` | `[écriture, lecture, étiquettes de définition, règles, score, glossary, séquence, étiquettes du mot]` | table `terms` (index sur l'écriture et la lecture) |
| `term_meta_bank_*.json` | `[écriture, "freq", valeur]` (valeur : nombre, texte, `{value, displayValue}` ou `{reading, frequency}`) | table `term_meta` |
| `kanji_bank_*.json` | `[kanji, on, kun, étiquettes, sens, stats]` | table `kanji` |
| `tag_bank_*.json` | `[nom, catégorie, ordre, notes, score]` | table `tags` |

Base : `CONFIG_DIR / "dictionaries.sqlite"` (`native.CONFIG_DIR`). Un dictionnaire déjà importé (même titre)
est remplacé. On peut en supprimer un et changer leur ordre (priorité, comme dans Yomitan).

## Recherche (comme Yomitan)

1. Pour chaque préfixe du texte, du plus long au plus court : variantes (katakana → hiragana, chiffres pleine
   chasse…), puis **désinflexion** : règles japonaises de Yomitan (`japanese-transforms`), avec la chaîne de
   transformations appliquées.
2. Chaque forme candidate est cherchée dans `terms` (écriture ou lecture) ; on ne garde que les entrées dont les
   règles (`v1`, `v5`, `adj-i`…) acceptent la dernière transformation.
3. Tri, comme Yomitan avec ses réglages par défaut : texte d'origine le plus long, moins de conversions
   (katakana → hiragana…), moins de transformations, mot trouvé par son écriture plutôt que sa lecture,
   priorité du dictionnaire, score du dictionnaire. La fréquence n'est pas un critère de tri (Yomitan ne
   l'utilise que si on choisit un « dictionnaire de tri ») : elle est seulement affichée. Avec BCCWJ-LUW, un tri
   par fréquence mettrait 日本語 【にっぽんご】 avant 【にほんご】. Les entrées de même mot et même lecture sont
   regroupées (une `definition` par entrée de dictionnaire).

## Mesures (décembre 2026, dictionnaires réels)

- Import de Jitendex (301 765 entrées) : 28 s, 241 Mo ; avec JMdict French, BCCWJ-LUW et KANJIDIC : 342 Mo.
- Recherche d'un texte de 16 caractères : 3 à 12 ms.
- Comparaison avec Yomitan (mêmes .zip) sur 32 mots conjugués ou non : même mot, même lecture, même texte
  trouvé et même chaîne de transformations pour les 32.

En ligne de commande : `python -m ukiyomi dict` (liste), `--import fichier.zip`, `--remove titre`,
`--lookup texte`.

## Ce qui change dans l'interface

- Réglages : « Dictionary source: Yomitan / built-in » et, en mode intégré, la liste des dictionnaires importés
  avec « Import… » et « Remove ».
- Vérification de l'installation : la ligne Yomitan devient « Dictionaries: N imported » avec un bouton
  d'import.
- Liste des dictionnaires (principal / seconde langue) : en mode intégré, lue directement dans la base.
