<img src="assets/ukiyomi_512.png" alt="Ukiyomi logo: a paper lantern glowing on the water" width="96" align="right">

# Ukiyomi

*浮き読み, "floating reading"*: on-demand screen OCR for reading Japanese in games, visual novels and scanned
books on Windows. Press **Alt+S**, hover a word, and its dictionary card appears right next to it, powered by
the [Yomitan](https://github.com/yomidevs/yomitan) dictionaries you already use. One more key adds the word to
**Anki**, with the sentence it was found in.

![Ukiyomi reading a visual-novel dialogue box: hovering words shows their dictionary cards](docs/demo.gif)

*Demo scene made for this README; text: Natsume Sōseki, "Botchan" (1906, public domain, Aozora Bunko).*

## Features

- **Reads any window, even games**: the screen is read on demand (no browser extension or text hooker needed),
  horizontal and vertical text, furigana ignored.
- **Yomitan cards**: meanings from your Yomitan dictionaries, deinflection (読んだ → 読む), reading,
  estimated JLPT level, frequency, an example sentence, and other possible words. Shorten or lengthen the
  matched word with the mouse wheel.
- **Anki in one key**: Alt+A (or ＋) adds a clean card with the word, its reading with furigana, the meanings,
  the sentence you read it in, and its kanji. Words already in your collection are marked ✓.
- **Made for games**: while you read, the game underneath no longer sees the mouse; reading follows the
  dialogue (optional automatic re-read when the line changes); a fixed area can be read in a fraction of a
  second.
- **Copy text**: hold Alt and move over text to select and copy it.
- **Private**: everything runs on your PC. Nothing is sent anywhere.
- English and French interface, more languages welcome (see [CONTRIBUTING.md](CONTRIBUTING.md)).

## Requirements

- **Windows 10 or 11**, 64-bit.
- **Text recognition**: Ukiyomi uses the text recognition of Windows 11's **Snipping Tool** (fast and very
  accurate). Without it, it falls back to Windows' own text recognition (Windows 10 / 11, Japanese language with
  its *Optical character recognition* feature installed), which makes more mistakes.
- **A browser with [Yomitan](https://yomitan.wiki/)** (Firefox and forks such as Zen, Chrome, Edge, Brave) and at
  least one dictionary, for example [Jitendex](https://jitendex.org/). The browser must be open while you read.
- Optional: **[Anki](https://apps.ankiweb.net/)** with the **[AnkiConnect](https://ankiweb.net/shared/info/2055492159)**
  add-on, to add cards.

## Installation

1. Download **`Ukiyomi-<version>-setup.exe`** from the [latest release](../../releases/latest) and run it. No
   administrator rights are needed. (A portable `.zip` is also available.)
2. In your browser, open **Yomitan's settings** and turn on **Enable Yomitan API** (if you do not see it,
   enable *Advanced* at the bottom left of the settings page).
3. Start Ukiyomi: its lantern icon appears next to the clock. If something is missing, the **Setup check**
   window opens by itself; click **Install the bridge** (the small program that lets Ukiyomi talk to Yomitan),
   then restart your browser.
4. Optional: open Anki with AnkiConnect installed. The *Ukiyomi* note type and deck are created at your first
   card.
5. Press **Alt+S** over some Japanese text, then hold **Shift** and hover a word.

The setup check is also in the icon's right-click menu (**Setup check…**), with a ✓ / ! / ✗ for each piece and a
button to fix it.

## Usage

| Keys | Action |
|---|---|
| **Alt+S** | Read the screen (again) |
| **Shift** + hover | Look up the word under the mouse (or plain hover, see Settings) |
| **Alt** + move | Select text and copy it |
| **Alt+A** or **＋** | Add the word to Anki (✓: already there; **↗** shows it in Anki) |
| Mouse wheel, **Shift+A / Shift+D** | Lengthen / shorten the matched word (Q / D on AZERTY keyboards) |
| **Esc**, or a click outside the card | Close |
| **Alt+Shift+S** | Draw a fixed area to read (for example a game's dialogue box) |

All keys can be changed in **Settings**. The **left click** on the icon opens a quick menu (lookup key, mouse on
the overlay, area to read, connection status); the **right click** opens the full menu.

**Areas to read**: the window under the mouse (default), around the mouse, the whole screen, or a fixed area.

**Settings** (right-click menu): reading (area, keys, delay before the card in plain-hover mode, what happens
when the text changes), card (dictionaries, an optional line in a second language, text size, dark or light
theme), shortcuts, Anki (card model, deck, which decks count as "already known"), language, start with
Windows, silent start.

## FAQ

**The card does not appear over my game.** Games in *exclusive fullscreen* do not let any window draw over
them: switch the game to *windowed* or *borderless fullscreen*.

**Nothing happens in a game started as administrator.** Windows does not let a normal program see the mouse and
keys of an administrator one: start Ukiyomi as administrator too.

**Alt+S already does something else** (YomiNinja uses it by default). Ukiyomi tells you at startup when a
shortcut is taken; change it in **Settings › Shortcuts**.

**The game still reacts to the mouse while I read.** Ukiyomi holds the mouse while the overlay is shown, but games
that read raw mouse movements (*Raw Input*) still receive them. A click outside the card never reaches the game.

**Windows SmartScreen or my antivirus warns about Ukiyomi.** Ukiyomi is not code-signed yet, and it uses global
shortcuts and a mouse hook, which some antivirus programs flag as suspicious. The source code is here; on
SmartScreen, click *More info › Run anyway*.

**"Yomitan does not answer".** The browser must be open, with *Enable Yomitan API* turned on in Yomitan. The
icon's quick menu shows the connection state; **Setup check…** can reinstall the bridge.

**Reading is slow.** Reading the whole screen takes about half a second to a second; the window under the mouse
or a fixed area is faster.

## Privacy

Everything happens on your computer: the screen is read by Windows' own text recognition, words are looked up in
your local Yomitan, cards go to your local Anki. Ukiyomi sends nothing over the internet and collects no
statistics. Settings are in `%APPDATA%\Ukiyomi`, the log in `%LOCALAPPDATA%\Ukiyomi\logs`.

## Reporting a problem

Right-click the icon › **Copy the diagnostic**, then paste it into a
[new issue](../../issues/new/choose). The diagnostic lists your Windows version, Ukiyomi's settings and the
state of each piece; it contains no text you read and no user name.

## Building from source

See [CONTRIBUTING.md](CONTRIBUTING.md): running from source, tests, translations, building the installer.

## License and credits

Ukiyomi is free software under the **GNU General Public License v3.0 or later** ([LICENSE](LICENSE)).
It is a personal project, maintained in spare time.

- [Yomitan](https://github.com/yomidevs/yomitan) does all the dictionary work. Ukiyomi's bridge speaks the protocol
  of [yomitan-api](https://github.com/yomidevs/yomitan-api).
- Text recognition: OneOCR from Windows' Snipping Tool, through the [`oneocr`](https://pypi.org/project/oneocr/)
  library; the idea and the benchmarks owe a lot to [owocr](https://github.com/AuroraWright/owocr).
- JLPT levels: lists by Jonathan Waller ([tanos.co.uk](http://www.tanos.co.uk/jlpt/)), formatted by
  [stephenmk/yomitan-jlpt-vocab](https://github.com/stephenmk/yomitan-jlpt-vocab) (CC BY-SA 4.0).
- The demo above shows [Jitendex](https://jitendex.org/) (CC BY-SA 4.0) and is written in BIZ UDGothic (SIL Open
  Font License).

All third-party components and their licenses: [THIRD_PARTY.md](THIRD_PARTY.md).
