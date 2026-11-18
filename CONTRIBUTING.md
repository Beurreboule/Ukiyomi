# Contributing to Ukiyomi

Thanks for your interest! Ukiyomi is a personal project maintained in spare time: bug reports, translations and
small, focused pull requests are the most welcome.

## Reporting a bug

Right-click the tray icon › **Copy the diagnostic**, and paste it into the issue with the steps that lead to the
problem. The diagnostic contains your Windows version, Ukiyomi's settings, the state of OCR / Yomitan / Anki and
the end of the log, without any text you read or your user name.

## Running from source

Windows 10 or 11, Python 3.11:

```
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m ukiyomi run
```

Other commands, handy while developing (`python -m ukiyomi --help`):

```
.venv\Scripts\python -m ukiyomi ocr image.png --debug check.png      # OCR an image, draw the boxes
.venv\Scripts\python -m ukiyomi lookup image.png --at 910,1148       # OCR, then a Yomitan lookup at a point
.venv\Scripts\python -m ukiyomi demo image.png --at 910,1148 --out preview
.venv\Scripts\python -m ukiyomi diagnose
```

## Tests

```
.venv\Scripts\python -m pytest
```

Tests that need OneOCR (Snipping Tool), Windows' Japanese OCR or private screenshots skip themselves when those
are missing. Please add a test with every fix or feature. `tools/make_demo.py` draws a scene with public-domain
Japanese text (`scene()`): use it for OCR tests instead of screenshots of copyrighted games or books.

## Code map

| Module | Role |
|---|---|
| `app.py` | the application: tray icon, shortcuts, hover lookups, Anki, re-reading |
| `capture.py`, `change.py` | screen capture; detecting that the text on screen changed |
| `engines.py`, `pipeline.py` | OCR engines (OneOCR, Windows OCR fallback) |
| `layout.py`, `model.py` | characters, furigana, blocks, reading order; what is under a point |
| `overlay.py`, `card.py`, `kanji.py` | the overlay, the dictionary card, the kanji readings |
| `mouse_layer.py`, `winapi.py` | holding the mouse while reading (low-level hook); Windows APIs |
| `selection.py`, `picker.py` | selecting text to copy; drawing the fixed area |
| `yomitan.py`, `bridge.py` | Yomitan API client; Ukiyomi's own bridge to the browser extension |
| `anki.py`, `anki_model.py` | AnkiConnect client, card fields, sentence, words already known; the note type |
| `config.py`, `settings_ui.py`, `setup_check.py` | settings, settings window, setup check |
| `i18n.py`, `locale/` | interface translations |
| `toast.py`, `icon.py`, `runtime.py`, `diagnose.py` | notifications, icon, source vs. installed app, diagnostic |

Code comments are mostly in French (the project started that way); new code and comments in English are welcome.

## Translations

Interface texts are written in English in the code, wrapped in `tr("…")` (or `N_("…")` for constants, translated
where they are displayed). Translations live in `ukiyomi/locale/<language>.po`, a standard gettext file that
[Poedit](https://poedit.net/) or any text editor can open.

- **New language**: copy `ukiyomi/locale/fr.po` to `de.po` (for example), translate every `msgstr`, and add the
  language's own name to `LANGUAGE_NAMES` in `ukiyomi/i18n.py`. No other code change is needed.
- **After changing texts in the code**: run `.venv\Scripts\python tools/update_po.py`, then fill in the new empty
  `msgstr`. A test fails while a text has no translation, or when its `{fields}` differ from the English.

The dictionary card itself stays in English, like the dictionaries it shows.

## Building the installer

```
.venv\Scripts\python -m pip install -e ".[build]"
winget install JRSoftware.InnoSetup
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

This builds `dist\app\Ukiyomi\` (`Ukiyomi.exe`, and `ukiyomi-bridge.exe` started by the browser), a portable
`.zip` and `Ukiyomi-<version>-setup.exe`. The recipes are `packaging/ukiyomi.spec` (PyInstaller) and
`packaging/ukiyomi.iss` (Inno Setup). Keep the version in `pyproject.toml`, `ukiyomi/__init__.py` and
`packaging/version_info.txt` in sync.

## License

By contributing, you agree that your contribution is licensed under the GNU General Public License v3.0 or later,
like the rest of Ukiyomi.
