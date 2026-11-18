# Third-party components and credits

Ukiyomi is free software, licensed under the **GNU General Public License v3.0 or later** (see `LICENSE`).

## Programs Ukiyomi works with (not included)

Ukiyomi talks to these programs through their local APIs. They are installed separately by the user and are
not part of Ukiyomi.

| Program | Role | License |
|---|---|---|
| [Yomitan](https://github.com/yomidevs/yomitan) | Dictionary lookups, in the browser | GPL-3.0 |
| [Anki](https://apps.ankiweb.net/) and [AnkiConnect](https://ankiweb.net/shared/info/2055492159) | Flashcards | AGPL-3.0 / GPL-3.0 |
| OneOCR, the text recognition of Windows' Snipping Tool | Reading the screen | Microsoft; copied from the user's own Snipping Tool, never distributed with Ukiyomi |

Ukiyomi's Yomitan API bridge (`ukiyomi/bridge.py`) speaks the same protocol as
[yomitan-api](https://github.com/yomidevs/yomitan-api) (GPL-3.0). It is a separate implementation written for
Ukiyomi.

## Python libraries

| Library | License |
|---|---|
| [PySide6](https://pypi.org/project/PySide6-Essentials/) (Qt for Python) | LGPL-3.0 |
| [oneocr](https://pypi.org/project/oneocr/) | MIT |
| [mss](https://pypi.org/project/mss/) | MIT |
| [Pillow](https://pypi.org/project/pillow/) | MIT-CMU |
| [NumPy](https://pypi.org/project/numpy/) | BSD-3-Clause |
| [winrt](https://pypi.org/project/winrt-runtime/) (Windows notifications) | MIT |

## Data

- **JLPT vocabulary lists** (`data/jlpt/`): original lists by Jonathan Waller, <http://www.tanos.co.uk/jlpt/>
  (Creative Commons BY); formatting and JMdict numbers from
  [yomitan-jlpt-vocab](https://github.com/stephenmk/yomitan-jlpt-vocab) by stephenmk (CC BY-SA 4.0).
  These files keep their own license. There is no official JLPT list: the level shown is an estimate.
- **Dictionaries** (JMdict, Jitendex, KANJIDIC, frequency lists…) are not included: they come from the user's
  own Yomitan installation, under their own licenses.

## Icon

The lantern icon (`assets/`) was made for Ukiyomi. Its title lettering uses the
[Kaisei Decol](https://fonts.google.com/specimen/Kaisei+Decol) font (SIL Open Font License 1.1).
