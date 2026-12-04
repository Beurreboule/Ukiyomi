> *"Claude : recode Yomininja from scratch and make it better. Make no mistake."*

<p align="center">
  <img src="assets/ukiyomi_512.png" alt="Ukiyomi logo: a paper lantern glowing on the water" width="96">
</p>

<h1 align="center">Ukiyomi</h1>

**You're playing a Japanese game, or reading a scanned manga. A kanji you don't know appears. Now what?**
Copy it? You can't, it's an image. Draw it in a handwriting app? Alt-tab out of fullscreen, lose your place, come
back, forget the sentence…

**With Ukiyomi:** press **Alt+S**, rest your mouse on the word, and its meaning appears right next to it. One more
key sends it to **Anki**, with the sentence you found it in.

Think of it as **Yomitan, but everywhere**: no longer stuck in a browser tab, waiting for text a computer can
select. If you can see it on your screen, you can look it up.

- 🏮 **Works anywhere**: games, visual novels, manga, scanned PDFs, any window, even text in images.
- 🔒 **100% local**: the screen is read on your PC and words are looked up in dictionaries stored on your PC. No
  account, no cloud, no internet needed, nothing leaves your computer.
- ⚡ **Instant**: a fraction of a second from key press to card.

![Ukiyomi reading a visual-novel dialogue box: hovering words shows their dictionary cards](docs/demo.gif)

*Demo scene made for this README; text: Natsume Sōseki, "Botchan" (1906, public domain, Aozora Bunko).*

## Features

- **Reads any window, even games**: the screen is read on demand (no browser extension or text hooker needed),
  horizontal and vertical text, furigana ignored.
- **Dictionary cards, offline**: import Yomitan dictionaries (.zip) once, no browser needed: meanings,
  deinflection (読んだ → 読む), reading, estimated JLPT level, frequency, an example sentence, kanji readings and
  other possible words. Shorten or lengthen the matched word with the mouse wheel. Already a Yomitan user? Ukiyomi
  can look words up through Yomitan in your browser instead.
- **Anki in one key**: Alt+A (or ＋) adds a clean card with the word, its reading with furigana, the meanings,
  the sentence you read it in, its kanji and, if you turn it on, its pronunciation (JapanesePod101). Words
  already in your collection are marked ✓.
- **Made for games**: reading follows the dialogue (optional automatic re-read when the line changes); a fixed
  area can be read in a fraction of a second; optionally, the game underneath stops seeing the mouse while you
  read (*Mouse on the overlay*).
- **Copy text**: hold Alt and move over text to select and copy it.
- **Optional pronunciation**: a ▶ button on the card and an audio field on Anki cards (JapanesePod101, off by
  default).
- **Private**: everything runs on your PC. Only the pronunciation needs the internet, and only if you turn it on.
- English and French interface (**Settings › General**), more languages welcome (see
  [CONTRIBUTING.md](CONTRIBUTING.md)).

## Requirements

- **Windows 10 or 11**, 64-bit.
- **Text recognition**: Ukiyomi uses the text recognition of Windows 11's **Snipping Tool** (fast and very
  accurate). Without it, it falls back to Windows' own text recognition (Windows 10 / 11, Japanese language with
  its *Optical character recognition* feature installed), which makes more mistakes.
- **At least one dictionary** in Yomitan's format (a `.zip` file), for example [Jitendex](https://jitendex.org/)
  (Japanese → English). Free dictionaries are listed on [Yomitan's dictionary page](https://yomitan.wiki/dictionaries/):
  also KANJIDIC (kanji readings and meanings), frequency lists, JMdict in other languages.
- Optional: **[Anki](https://apps.ankiweb.net/)** with the **[AnkiConnect](https://ankiweb.net/shared/info/2055492159)**
  add-on, to add cards.
- Optional: **a browser with [Yomitan](https://yomitan.wiki/)** (Firefox and forks such as Zen, Chrome, Edge, Brave),
  only if you prefer looking words up through it (see below).

## Installation

1. Download **`Ukiyomi-<version>-setup.exe`** from the [latest release](../../releases/latest) and run it. No
   administrator rights are needed. (A portable `.zip` is also available.)
2. Start Ukiyomi: its lantern icon appears next to the clock, and the **Setup check** window opens by itself the
   first time.
3. Click **Get dictionaries** and download the `.zip` of at least one dictionary (Jitendex, for example; KANJIDIC
   and a frequency list are nice additions). Do not unzip it. Back in the setup check, click
   **Import dictionaries…** and choose the `.zip` files: about a minute for Jitendex, once.
4. Optional: open Anki with AnkiConnect installed. The *Ukiyomi* note type and deck are created at your first
   card.
5. Press **Alt+S** over some Japanese text, then rest the mouse on a word: its card appears after 0.2 s.

The setup check is also in the icon's right-click menu (**Setup check…**), with a ✓ / ! / ✗ for each piece and a
button to fix it. More dictionaries can be imported, ordered or removed in **Settings › Dictionary**.

### Using Yomitan in your browser instead

If you already use Yomitan with your own dictionaries and settings, Ukiyomi can ask it instead (the browser must
then be open while you read):

1. In **Settings › Dictionary**, choose **Yomitan (browser)**.
2. In your browser, open **Yomitan's settings** and turn on **Enable Yomitan API** (if you do not see it, enable
   *Advanced* at the bottom left of the settings page).
3. Open **Setup check…**, click **Install the bridge** (the small program that lets Ukiyomi talk to Yomitan),
   then restart your browser.

### macOS (from source)

macOS 13 Ventura or later. Text is read by Live Text, built into macOS (vertical text included): nothing to
install. There is no packaged app yet:

1. `python3 -m venv .venv && .venv/bin/python -m pip install -e .` in the project folder.
2. `sh packaging/make_mac_launcher.sh` makes **Ukiyomi.app** in `~/Applications`, to open from Spotlight,
   Launchpad or the Dock (it needs Apple's command line tools: `xcode-select --install`).
3. Open Ukiyomi.app and allow **Screen Recording** for Ukiyomi when the setup check asks, restart it, then
   follow steps 3 to 5 above. The lantern is in the menu bar; Alt is the Option key (**⌥S** reads the screen).

Scrolling the page (trackpad or wheel) closes the overlay (an option, off by default, keeps the wheel on a
highlighted word to change its length; it needs the Accessibility permission); Ukiyomi's messages appear briefly
under the menu bar. **Mouse on the overlay** (for games) needs the *Accessibility* permission too, asked when you
turn it on; its two options in **Settings › Mouse** then decide what the click and the wheel do, as on Windows.

## Usage

| Keys | Action |
|---|---|
| **Alt+S** | Read the screen (again) |
| Rest the mouse on a word | Look up the word (after 0.2 s; or hold a key instead, such as Shift: **Settings › Reading**) |
| **Alt** + move | Select text and copy it |
| **Alt+A** or **＋** | Add the word to Anki (✓: already there; **↗** shows it in Anki) |
| Mouse wheel, **A / D** | Lengthen / shorten the matched word, while a card is shown (Q / D on AZERTY keyboards) |
| **Esc**, or a click outside the card | Close |
| **Alt+Shift+S** | Draw a fixed area to read (for example a game's dialogue box) |

All keys can be changed in **Settings**. The **left click** on the icon opens a quick menu (lookup key, mouse on
the overlay, area to read, connection status); the **right click** opens the full menu.

**Areas to read**: the window under the mouse (default), around the mouse, the whole screen, or a fixed area.

**Settings** (right-click menu), in tabs: **Reading** (area, lookup key, delay before the card, what happens when
the text changes), **Mouse** (click and wheel, mouse on the overlay for games), **Dictionary** (built-in or
Yomitan, imported dictionaries), **Card** (dictionaries, an optional line in a second language, text size, dark
or light theme, ▶ button), **Shortcuts**, **Anki** (card model, deck, which decks count as "already known",
pronunciation), **General** (language, start with Windows, silent start).

## FAQ

**The card does not appear over my game.** Games in *exclusive fullscreen* do not let any window draw over
them: switch the game to *windowed* or *borderless fullscreen*.

**Nothing happens in a game started as administrator.** Windows does not let a normal program see the mouse and
keys of an administrator one: start Ukiyomi as administrator too.

**Alt+S already does something else** (YomiNinja uses it by default). Ukiyomi tells you at startup when a
shortcut is taken; change it in **Settings › Shortcuts**.

**The game reacts to the mouse while I read** (hovering a word moves the game's cursor or camera). Turn on
**Mouse on the overlay** (**Settings › Mouse**, or the icon's quick menu): while the overlay is shown, the game
no longer sees the mouse. A click outside the card, or the wheel outside the highlighted word, then closes the
overlay and goes straight to the game, where Ukiyomi's pointer was (two options turn this off). Games that read
raw mouse movements (*Raw Input*) may still receive them.

**Which dictionaries should I import?** [Jitendex](https://jitendex.org/) for meanings and example sentences,
KANJIDIC for the kanji readings, and a frequency list (shown as a colored badge). Other languages: JMdict exists
in French, German, Spanish, Russian… (listed on [Yomitan's dictionary page](https://yomitan.wiki/dictionaries/));
choose which one fills the card, and an optional second-language line, in **Settings › Card**.

**Windows SmartScreen or my antivirus warns about Ukiyomi.** Ukiyomi is not code-signed yet, and it uses global
shortcuts and a mouse hook, which some antivirus programs flag as suspicious. The source code is here; on
SmartScreen, click *More info › Run anyway*.

**"Yomitan does not answer"** (only when Ukiyomi looks words up through Yomitan). The browser must be open, with
*Enable Yomitan API* turned on in Yomitan. The icon's quick menu shows the connection state; **Setup check…** can
reinstall the bridge.

**Reading is slow.** Reading the whole screen takes about half a second to a second; the window under the mouse
or a fixed area is faster.

## Privacy

Everything happens on your computer: the screen is read by the system's own text recognition, words are looked up
in Ukiyomi's built-in dictionary (or your local Yomitan), cards go to your local Anki. Ukiyomi collects no
statistics and never checks anything online by itself. The only thing that can be sent over the internet is a
word's writing and reading, to JapanesePod101, to fetch its pronunciation, and only if you turn it on: the ▶
button (**Settings › Card**) sends the word when you click it, the Anki pronunciation (**Settings › Anki**) when
you add a card. Both are off by default. Ukiyomi's bridge to Yomitan only answers programs of your own computer,
never web pages. Settings are in `%APPDATA%\Ukiyomi`, the log in `%LOCALAPPDATA%\Ukiyomi\logs` (on a Mac:
`~/Library/Application Support/Ukiyomi`).

## Reporting a problem

Right-click the icon › **Copy the diagnostic**, then paste it into a
[new issue](../../issues/new/choose). The diagnostic lists your Windows version, Ukiyomi's settings and the
state of each piece; it contains no text you read and no user name.

## Support Ukiyomi

Ukiyomi is free and open source, and it will stay that way: no paid version, no account, no ads. It is built by one
learner of Japanese, in spare time, for everyone who got tired of alt-tabbing to a dictionary every time a game
threw a kanji at them.

If it helps you read, you can buy me a coffee on **[Ko-fi](https://ko-fi.com/josiolamenace)** ☕

Not in a tipping mood? A ⭐ on this page, a bug report, or a word to a fellow learner helps just as much.
頑張りましょう！

[![Support Ukiyomi on Ko-fi](https://img.shields.io/badge/Ko--fi-Buy%20me%20a%20coffee-FF5E5B?logo=kofi&logoColor=white)](https://ko-fi.com/josiolamenace)

## Building from source

See [CONTRIBUTING.md](CONTRIBUTING.md): running from source, tests, translations, building the installer.

## License and credits

Ukiyomi is free software under the **GNU General Public License v3.0 or later** ([LICENSE](LICENSE)).
It is a personal project, maintained in spare time.

Ukiyomi would not exist without the people who built the tools it learned from. Thank you to the
[Yomitan](https://github.com/yomidevs/yomitan) developers, who keep alive the popup dictionary that so many of us
read Japanese with, and whose dictionary format and deinflection rules Ukiyomi follows; to
[YomiNinja](https://github.com/matt-m-o/YomiNinja), which showed that reading games and any window on screen with
OCR and a hover dictionary could be simple, and inspired this project; and to the whole immersion-learning
community: the people who compile and share free dictionaries like Jitendex, JMdict and KANJIDIC, frequency lists
and JLPT lists, who write tools like owocr and AnkiConnect, and who answer questions for newcomers. Ukiyomi is
our small way of giving back.

- [Yomitan](https://github.com/yomidevs/yomitan): its dictionary format, its deinflection rules (used by the
  built-in dictionary) and, in browser mode, its lookups. Ukiyomi's bridge speaks the protocol of
  [yomitan-api](https://github.com/yomidevs/yomitan-api).
- Text recognition: OneOCR from Windows' Snipping Tool, through the [`oneocr`](https://pypi.org/project/oneocr/)
  library, and Live Text on macOS; the idea and the benchmarks owe a lot to
  [owocr](https://github.com/AuroraWright/owocr).
- JLPT levels: lists by Jonathan Waller ([tanos.co.uk](http://www.tanos.co.uk/jlpt/)), formatted by
  [stephenmk/yomitan-jlpt-vocab](https://github.com/stephenmk/yomitan-jlpt-vocab) (CC BY-SA 4.0).
- The demo above shows [Jitendex](https://jitendex.org/) (CC BY-SA 4.0) and a BCCWJ frequency list, imported in
  the built-in dictionary, and is written in BIZ UDGothic (SIL Open Font License).

All third-party components and their licenses: [THIRD_PARTY.md](THIRD_PARTY.md).
