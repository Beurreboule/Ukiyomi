# Offline mode: the built-in dictionary

Ukiyomi can look words up in two ways, chosen in the settings ("Dictionary source"):

- **Yomitan** (as before): the Yomitan browser extension, through its local API (`ukiyomi/yomitan.py`,
  `YomitanClient`). The browser must stay open.
- **Built-in**: dictionaries in Yomitan's format (.zip), imported once into an SQLite database
  (`ukiyomi/dictionary/`, `LocalDictionary`). No browser. Pure Python: works on a Mac too.

Nothing comes with Ukiyomi: users import their own .zip files (Jitendex, JMdict, JMdict French, frequency
dictionaries, KANJIDIC…).

## The contract: what the rest of Ukiyomi expects from a source

`LocalDictionary` has the same methods as `YomitanClient` and returns data **of the same shape**, so that the card
(`card.py`), Anki (`anki.py`), the kanji (`kanji.py`), the JLPT levels (`jlpt.py`) and `app.py` hardly change. Only
the fields below are read by Ukiyomi; the other fields of Yomitan's answers may be missing.

| Method | Called by | Role |
|---|---|---|
| `listening() -> bool` | `app.py` (connection state), `setup_check.py` | immediate answer: is the source ready? |
| `available() -> bool` | – | the same, with a real request |
| `term_entries(text) -> list[dict]` | `app.py` (hover, list of dictionaries), `anki.py`, `__main__.py lookup` | longest match at the start of `text` |
| `kanji_entries(char) -> list[dict]` | `app.py` (kanji section), `anki.py` (tiles) | readings and meanings of a kanji |
| `anki_fields(text, markers, kind, max_entries, include_media) -> dict` | `anki.py` | values of the markers; in built-in mode, only `{furigana}` |
| `anki_card_formats() -> list[dict]` | `anki.py`, `app.py` (settings) | Yomitan's card formats; in built-in mode: `[]` |

Errors: `YomitanError` (or a subclass) when the source does not answer, so that the existing `except` clauses of
`app.py` and `anki.py` stay valid.

### `term_entries(text)`: a list of entries, the best first

```python
{
  "maxOriginalTextLength": 6,          # app.py: length underlined on the screen; __main__.py
  "headwords": [{                      # only headwords[0] is read
      "term": "食べる",                 # dictionary form
      "reading": "たべる",
      "sources": [{"originalText": "食べさせられなかった"}],   # text found on the screen (the card's "← …" line)
      "tags": [{"name": "news1"}, {"name": "ichi1"}],          # tags of the word ("news" badge)
  }],
  "definitions": [{                    # one per dictionary, in order of priority
      "dictionary": "Jitendex.org [2025-01-01]",   # name; short_dict removes the version in brackets
      "entries": [...],                # the term bank's "glossary" as it is: texts or structured content
      "sequences": [1358280],          # JMdict number (jlpt.py: JLPT level)
  }],
  "frequencies": [{                    # card.frequency_rank: the smallest rank, headwordIndex 0
      "headwordIndex": 0, "dictionary": "BCCWJ", "dictionaryAlias": "BCCWJ", "frequency": 1234,
  }],
  "inflectionRuleChainCandidates": [{  # the card's "← causative · passive · negative · past" line
      "inflectionRules": [{"name": "causative"}, {"name": "passive"}, {"name": "negative"}, {"name": "past"}],
  }],
}
```

In `definitions[].entries`, `yomitan.extract_senses` reads both kinds of "glossary" found in the .zip files: plain
texts (JMdict) and structured content (`{"type": "structured-content", …}` in Jitendex, with tags, examples,
`data.content` = `glossary`, `example-sentence`…). The built-in mode copies them as they are in the .zip, without
changing them.

### `kanji_entries(char)`

```python
[{"character": "食", "onyomi": ["ショク", "ジキ"], "kunyomi": ["く.う", "た.べる"],
  "definitions": ["eat", "food"]}]
```

### `anki_fields(text, ["furigana"])`

`{"fields": [{"furigana": "<ruby>食<rt>た</rt></ruby>べる"}]}`: the only marker used by the "Ukiyomi" note type
(`anki_model.py`). All the other fields of the note (word, reading, meanings, second language, sentence, example,
kanji, JLPT, frequency) are already computed by Ukiyomi from the entry (`anki.ocr_fields`). Yomitan's own card
formats (`{glossary}`, `{audio}`…) are only for the Yomitan mode: in built-in mode, the list of formats is empty and
only the Ukiyomi note type is offered.

## Importing .zip files (Yomitan's format)

| File in the .zip | Content (JSON arrays) | Stored in |
|---|---|---|
| `index.json` | `title`, `revision`, `format`/`version`, `frequencyMode` | `dictionaries` table |
| `term_bank_*.json` | `[written form, reading, definition tags, rules, score, glossary, sequence, term tags]` | `terms` table (indexed by written form and reading) |
| `term_meta_bank_*.json` | `[written form, "freq", value]` (value: number, text, `{value, displayValue}` or `{reading, frequency}`) | `term_meta` table |
| `kanji_bank_*.json` | `[kanji, on, kun, tags, meanings, stats]` | `kanji` table |
| `tag_bank_*.json` | `[name, category, order, notes, score]` | `tags` table |

Database: `dictionaries.sqlite` in `native.DATA_DIR` (Windows: `%LOCALAPPDATA%\Ukiyomi`; Mac:
`~/Library/Application Support/Ukiyomi`). A dictionary already imported (same title) is replaced. Dictionaries can
be removed and reordered (priority, as in Yomitan).

## Lookup (as in Yomitan)

1. For each prefix of the text, from the longest to the shortest: variants (katakana → hiragana, full-width
   digits…), then **deinflection**: Yomitan's Japanese rules (`japanese-transforms`), keeping the chain of
   transformations applied.
2. Each candidate form is looked up in `terms` (written form or reading); only the entries whose rules (`v1`,
   `v5`, `adj-i`…) accept the last transformation are kept.
3. Sorting, as in Yomitan with its default settings: longest original text, fewer conversions (katakana →
   hiragana…), fewer transformations, word found by its written form rather than its reading, dictionary
   priority, dictionary score. Frequency is not a sorting criterion (Yomitan uses it only when a "sort
   dictionary" is chosen): it is only shown. With BCCWJ-LUW, sorting by frequency would put 日本語 【にっぽんご】
   before 【にほんご】. Entries with the same word and reading are grouped (one `definition` per dictionary entry).

## Measurements (December 2026, real dictionaries)

- Importing Jitendex (301,765 entries): 28 s, 241 MB; with JMdict French, BCCWJ-LUW and KANJIDIC: 342 MB.
- Looking up a 16-character text: 3 to 12 ms.
- Compared with Yomitan (same .zip files) on 32 words, inflected or not: same word, same reading, same text found
  and same chain of transformations for all 32.

From the command line: `python -m ukiyomi dict` (list), `--import file.zip`, `--remove title`, `--lookup text`.

## What changes in the interface

- Settings: "Dictionary source: Yomitan / built-in" and, in built-in mode, the list of imported dictionaries with
  "Import…" and "Remove".
- Installation check: the Yomitan line becomes "Dictionaries: N imported", with an import button.
- Lists of dictionaries (main / second language): in built-in mode, read directly from the database.
