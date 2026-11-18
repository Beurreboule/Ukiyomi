"""Fenêtre de réglages (ouverte depuis l'icône de la zone de notification), en quatre onglets :
Lecture, Fiche, Raccourcis, Anki."""
from __future__ import annotations

import copy
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QKeySequenceEdit,
                               QLabel, QMessageBox, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from .config import (AROUND_SIZES, AUTO_DICT, CAPTURE_MODES, CARD_SCALES, CARD_THEMES, CURSOR_RETURNS,
                     HOVER_DELAYS, LOOKUP_KEYS, NO_DICT, SELECT_KEYS, SHORTER_KEY, TEXT_CHANGES, Settings,
                     decks_query, follow_lookup_key, query_decks)
from .i18n import AUTO_LANGUAGE, LANGUAGE_NAMES, available_languages, tr
from .winapi import qt_to_spec

QT_NAMES = {"win": "Meta", "esc": "Esc", "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "del": "Del", "ins": "Ins"}


def spec_to_qt(spec: str) -> str:
    return "+".join(QT_NAMES.get(p, p.upper() if len(p) == 1 else p.capitalize()) for p in spec.split("+"))


def region_text(region) -> str:
    if not region:
        return tr("none (choose it with the shortcut or from the icon)")
    l, t, w, h = region
    return tr("{w} × {h} pixels, corner at ({l}, {t})").format(w=w, h=h, l=l, t=t)


class DeckTree(QTreeWidget):
    """Paquets Anki à cocher, en arbre (« Japanese::Vocab » sous « Japanese »). Cocher un paquet compte ses
    sous-paquets : ils sont cochés et grisés. Aucun paquet coché : toute la collection."""

    def __init__(self, decks: list[str], checked: list[str]) -> None:
        super().__init__()
        self.setHeaderHidden(True)
        self.setMinimumHeight(190)
        self._items: dict[str, QTreeWidgetItem] = {}
        self._busy = False
        for name in sorted(set(decks) | set(checked), key=str.lower):
            self._item(name)
        self.itemChanged.connect(self._on_changed)
        for name in checked:
            self._items[name].setCheckState(0, Qt.CheckState.Checked)
            parent = self._items[name].parent()
            while parent is not None:      # paquet coché visible sans déplier tout l'arbre
                parent.setExpanded(True)
                parent = parent.parent()

    def _item(self, name: str) -> QTreeWidgetItem:
        if name in self._items:
            return self._items[name]
        parent_name, _, short = name.rpartition("::")
        parent = self._item(parent_name) if parent_name else None
        item = QTreeWidgetItem([short])
        item.setData(0, Qt.ItemDataRole.UserRole, name)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(0, Qt.CheckState.Unchecked)
        (parent.addChild(item) if parent is not None else self.addTopLevelItem(item))
        self._items[name] = item
        return item

    def _on_changed(self, item: QTreeWidgetItem, _column: int) -> None:
        if self._busy:
            return
        self._busy = True
        on = item.checkState(0) == Qt.CheckState.Checked
        stack = [item.child(i) for i in range(item.childCount())]
        while stack:
            child = stack.pop()
            child.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            child.setDisabled(on)
            stack += [child.child(i) for i in range(child.childCount())]
        self._busy = False

    def checked_decks(self) -> list[str]:
        """Paquets cochés, sans ceux déjà compris dans un paquet parent coché."""
        out = []
        for name, item in self._items.items():
            parent = item.parent()
            if item.checkState(0) == Qt.CheckState.Checked and not (
                    parent is not None and parent.checkState(0) == Qt.CheckState.Checked):
                out.append(name)
        return out


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet("color: gray;")
    return label


class SettingsDialog(QDialog):
    # Réglages modifiés par cette fenêtre : seuls ceux-là sont repris à sa validation (pas la zone fixe choisie,
    # ni un mode changé depuis l'icône pendant qu'elle était ouverte)
    FIELDS = ("hotkey", "region_hotkey", "anki_hotkey", "shorter_hotkey", "longer_hotkey", "wheel_adjust",
              "anki_format", "anki_deck", "anki_check_duplicates", "anki_known_query", "kanji_always",
              "main_dictionary", "backup_dictionary", "lookup_key", "select_key", "capture_mode", "around_size",
              "hover_delay_ms", "mouse_layer", "cursor_return", "close_on_click", "text_change", "language",
              "startup_notice", "card_scale", "card_theme")

    def __init__(self, settings: Settings, autostart: bool, anki_formats: Optional[list[str]] = None,
                 anki_decks: Optional[list[str]] = None, dictionaries: Optional[list[str]] = None,
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Ukiyomi — Settings"))
        self.setMinimumWidth(560)
        self._s = copy.deepcopy(settings)
        tabs = QTabWidget()
        tabs.addTab(self._reading_tab(settings), tr("Reading"))
        tabs.addTab(self._card_tab(settings, dictionaries or []), tr("Card"))
        tabs.addTab(self._keys_tab(settings), tr("Shortcuts"))
        tabs.addTab(self._anki_tab(settings, anki_formats or [], anki_decks or []), "Anki")
        self.autostart = QCheckBox(tr("Start Ukiyomi when signing in to Windows"))
        self.autostart.setChecked(autostart)
        self.startup_notice = QCheckBox(tr("Show the “Ready” notification at startup (errors are always shown)"))
        self.startup_notice.setChecked(settings.startup_notice)
        self.language = QComboBox()
        self.language.addItem(tr("Automatic (Windows language)"), AUTO_LANGUAGE)
        for code in available_languages():
            self.language.addItem(LANGUAGE_NAMES.get(code, code), code)
        self.language.setCurrentIndex(max(self.language.findData(settings.language), 0))
        language_row = QFormLayout()
        language_row.addRow(tr("Language (at next start):"), self.language)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(self.autostart)
        layout.addWidget(self.startup_notice)
        layout.addLayout(language_row)
        layout.addWidget(buttons)
        self._lookup_prev = settings.lookup_key
        self.lookup.currentIndexChanged.connect(self._on_lookup_changed)
        self.mouse_layer.toggled.connect(self.cursor_return.setEnabled)   # sans objet sans le calque souris
        self.cursor_return.setEnabled(settings.mouse_layer)
        self.mode.currentIndexChanged.connect(self._sync_enabled)
        self._sync_enabled()

    # ------------------------------------------------------------ onglets
    def _reading_tab(self, settings: Settings) -> QWidget:
        self.mode = QComboBox()
        for k, label in CAPTURE_MODES.items():
            self.mode.addItem(tr(label), k)
        self.mode.setCurrentIndex(list(CAPTURE_MODES).index(settings.capture_mode))
        self.around = QComboBox()
        for k, (label, _fraction) in AROUND_SIZES.items():
            self.around.addItem(tr(label), k)
        self.around.setCurrentIndex(list(AROUND_SIZES).index(settings.around_size))
        self.around.setToolTip(tr("The smaller the area, the faster the reading; text cut at the edge of the "
                                  "area is not read."))
        self.lookup = QComboBox()
        for k, label in LOOKUP_KEYS.items():
            self.lookup.addItem(tr(label), k)
        self.lookup.setCurrentIndex(list(LOOKUP_KEYS).index(settings.lookup_key))
        self.select = QComboBox()
        for k, label in SELECT_KEYS.items():
            self.select.addItem(tr(label), k)
        self.select.setCurrentIndex(list(SELECT_KEYS).index(settings.select_key))
        self.select.setToolTip(tr("Hold the key at the start of the text, move the mouse to the end (without "
                                  "clicking), release: the text is copied."))
        self.hover_delay = QComboBox()
        for ms in HOVER_DELAYS:
            self.hover_delay.addItem(tr("None") if not ms else f"{ms} ms", ms)
        self.hover_delay.setCurrentIndex(max(self.hover_delay.findData(settings.hover_delay_ms), 0))
        self.hover_delay.setToolTip(tr("The card only appears once the mouse stops on the word: it no longer "
                                       "flickers when the mouse crosses the text."))
        self.mouse_layer = QCheckBox(tr("Mouse on the overlay: the game or program underneath no longer sees the "
                                        "mouse\n(no hover, no click, no wheel)"))
        self.mouse_layer.setChecked(settings.mouse_layer)
        self.cursor_return = QComboBox()
        for k, label in CURSOR_RETURNS.items():
            self.cursor_return.addItem(tr(label), k)
        self.cursor_return.setCurrentIndex(list(CURSOR_RETURNS).index(settings.cursor_return))
        self.close_click = QCheckBox(tr("A click outside the card closes the overlay"))
        self.close_click.setChecked(settings.close_on_click)
        self.text_change = QComboBox()
        for k, label in TEXT_CHANGES.items():
            self.text_change.addItem(tr(label), k)
        self.text_change.setCurrentIndex(list(TEXT_CHANGES).index(settings.text_change))
        self.text_change.setToolTip(tr("“Read again”: at each new line of dialogue (once the text is still), the "
                                       "same area is read again, without Alt+S."))

        form = QFormLayout()
        form.addRow(tr("Default captured area:"), self.mode)
        form.addRow(tr("Current fixed area:"), QLabel(region_text(settings.region)))
        form.addRow(tr("Size around the mouse:"), self.around)
        form.addRow(tr("Key to hold to look up:"), self.lookup)
        form.addRow(tr("Delay before the card (simple hover):"), self.hover_delay)
        form.addRow(tr("Key to hold to copy:"), self.select)
        form.addRow(self.mouse_layer)
        form.addRow(tr("After reading, the mouse goes back:"), self.cursor_return)
        form.addRow(self.close_click)
        form.addRow(tr("When the text changes on screen:"), self.text_change)
        return self._page(form)

    def _card_tab(self, settings: Settings, dictionaries: list[str]) -> QWidget:
        self.main_dict = QComboBox()
        self.main_dict.addItem(tr("Automatic (the first in Yomitan's order)"), AUTO_DICT)
        self.backup_dict = QComboBox()
        self.backup_dict.addItem(tr("Automatic (a dictionary in the interface language)"), AUTO_DICT)
        self.backup_dict.addItem(tr("No second language line"), NO_DICT)
        names = list(dictionaries)
        for chosen in (settings.main_dictionary, settings.backup_dictionary):
            if chosen not in (AUTO_DICT, NO_DICT) and chosen not in names:
                names.append(chosen)   # choisi plus tôt, absent de la liste (navigateur fermé…)
        for n in names:
            self.main_dict.addItem(n, n)
            self.backup_dict.addItem(n, n)
        self.main_dict.setCurrentIndex(max(self.main_dict.findData(settings.main_dictionary), 0))
        self.backup_dict.setCurrentIndex(max(self.backup_dict.findData(settings.backup_dictionary), 0))
        self.kanji_always = QCheckBox(tr("Always show the readings of the word's kanji\n"
                                         "(otherwise: click a kanji on the card)"))
        self.kanji_always.setChecked(settings.kanji_always)
        self.card_scale = QComboBox()
        for pct in CARD_SCALES:
            self.card_scale.addItem(f"{pct} %", pct)
        self.card_scale.setCurrentIndex(max(self.card_scale.findData(settings.card_scale), 0))
        self.card_theme = QComboBox()
        for k, label in CARD_THEMES.items():
            self.card_theme.addItem(tr(label), k)
        self.card_theme.setCurrentIndex(max(self.card_theme.findData(settings.card_theme), 0))

        form = QFormLayout()
        form.addRow(tr("Text size:"), self.card_scale)
        form.addRow(tr("Theme:"), self.card_theme)
        form.addRow(tr("Dictionary for the meanings:"), self.main_dict)
        form.addRow(tr("Second language line:"), self.backup_dict)
        form.addRow(_hint(tr("The card and the Anki cards created by Ukiyomi use these dictionaries; if the chosen "
                             "dictionary does not know the word, the automatic choice takes over.") + " "
                          + ("" if dictionaries else tr("Incomplete list: the browser (Yomitan API) is closed."))))
        form.addRow(self.kanji_always)
        return self._page(form)

    def _keys_tab(self, settings: Settings) -> QWidget:
        K = SHORTER_KEY.upper()
        self.read_key = self._key_edit(settings.hotkey)
        self.region_key = self._key_edit(settings.region_hotkey)
        self.anki_key = self._key_edit(settings.anki_hotkey)
        self.shorter_key = self._key_edit(settings.shorter_hotkey)
        self.longer_key = self._key_edit(settings.longer_hotkey)
        form = QFormLayout()
        form.addRow(tr("Read the screen:"), self.read_key)
        form.addRow(tr("Choose the fixed area:"), self.region_key)
        form.addRow(tr("Add the word to Anki:"), self.anki_key)
        form.addRow(tr("Card: shorten the word:"), self.shorter_key)
        form.addRow(tr("Card: lengthen the word:"), self.longer_key)
        self.wheel_adjust = QCheckBox(tr("Wheel on the word: up lengthens it, down shortens it"))
        self.wheel_adjust.setToolTip(tr("Without the mouse on the overlay, the wheel is only taken while a card is "
                                        "shown; the rest of the time, it scrolls the page as usual."))
        self.wheel_adjust.setChecked(settings.wheel_adjust)
        form.addRow(self.wheel_adjust)
        form.addRow(_hint(tr("To change a shortcut: click in the field, then press the key combination you want. "
                             "Shorten / lengthen follow the lookup key (Reading tab): {shift}+{k} becomes Ctrl+{k} "
                             "if you look up with Ctrl, and {k} alone with simple hover; they are only taken while "
                             "a card is shown, like the wheel. Emptied field (cross): no shortcut, for example if "
                             "these keys are already used in a game (the wheel stays).").format(
            shift=tr("Shift"), k=K)))
        return self._page(form)

    def _anki_tab(self, settings: Settings, anki_formats: list[str], anki_decks: list[str]) -> QWidget:
        self._anki_open = bool(anki_decks)
        self.anki_format = QComboBox()
        self.anki_format.addItem(tr("Ukiyomi — minimal card with kanji (recommended)"), "ukiyomi")
        names = [n for n in anki_formats if n]
        if settings.anki_format not in names + ["ukiyomi"]:
            names.append(settings.anki_format)
        for n in names:
            self.anki_format.addItem(tr("Yomitan card model “{name}”").format(name=n), n)
        self.anki_format.setCurrentIndex(max(self.anki_format.findData(settings.anki_format), 0))
        self.anki_deck = QComboBox()
        self.anki_deck.setEditable(True)
        self.anki_deck.addItem(tr("(deck of the Yomitan card model)"), "")
        for d in anki_decks:
            self.anki_deck.addItem(d, d)
        i = self.anki_deck.findData(settings.anki_deck)
        if i < 0:
            self.anki_deck.addItem(settings.anki_deck, settings.anki_deck)
            i = self.anki_deck.count() - 1
        self.anki_deck.setCurrentIndex(i)
        known = query_decks(settings.anki_known_query)
        self._custom_query = settings.anki_known_query if known is None else None   # recherche tapée à la main
        self.known_decks = DeckTree(anki_decks, known or [])
        self.known_decks.itemChanged.connect(self._on_known_changed)
        self.known_label = _hint("")
        self._on_known_changed()
        self.anki_dupes = QCheckBox(tr("Show on the card whether the word is already in Anki (all note types)"))
        self.anki_dupes.setChecked(settings.anki_check_duplicates)
        form = QFormLayout()
        form.addRow(tr("Card model:"), self.anki_format)
        form.addRow(tr("Deck to add to:"), self.anki_deck)
        form.addRow(self.anki_dupes)
        form.addRow(QLabel(tr("Words already known: search these decks (subdecks included)")))
        form.addRow(self.known_decks)
        form.addRow(self.known_label)
        return self._page(form)

    def _known_query(self) -> str:
        decks = self.known_decks.checked_decks()
        if self._custom_query is not None and not decks:
            return self._custom_query          # recherche personnalisée d'avant : gardée tant qu'on ne coche rien
        return decks_query(decks)

    def _on_known_changed(self, *_args) -> None:
        q = self._known_query()
        text = (tr("No deck checked: the whole collection.") if q == "deck:*"
                else tr("Anki search: {query}").format(query=q))
        if self.known_decks.topLevelItemCount() == 0 or not self._anki_open:
            text += " " + tr("Anki is closed: open it to see all your decks.")
        self.known_label.setText(text)

    @staticmethod
    def _page(form: QFormLayout) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.addLayout(form)
        box.addStretch(1)
        return page

    @staticmethod
    def _key_edit(spec: str) -> QKeySequenceEdit:
        edit = QKeySequenceEdit(QKeySequence(spec_to_qt(spec)))
        if hasattr(edit, "setMaximumSequenceLength"):
            edit.setMaximumSequenceLength(1)
        if hasattr(edit, "setClearButtonEnabled"):
            edit.setClearButtonEnabled(True)
        return edit

    @staticmethod
    def _spec(edit: QKeySequenceEdit) -> Optional[str]:
        return qt_to_spec(edit.keySequence().toString(QKeySequence.SequenceFormat.PortableText))

    def _sync_enabled(self, *_args) -> None:
        """Réglages sans objet grisés : taille hors du mode « autour de la souris », délai avec une touche."""
        self.around.setEnabled(self.mode.currentData() == "around")
        self.hover_delay.setEnabled(self.lookup.currentData() == "none")

    def _on_lookup_changed(self, _index: int) -> None:
        """Touche de recherche changée : raccourcir / rallonger la suivent (modifiables ensuite)."""
        self._sync_enabled()
        new = self.lookup.currentData()
        for edit in (self.shorter_key, self.longer_key):
            spec = self._spec(edit)
            moved = follow_lookup_key(spec, self._lookup_prev, new)
            if moved != spec:
                edit.setKeySequence(QKeySequence(spec_to_qt(moved)))
        self._lookup_prev = new

    def _accept(self) -> None:
        spec = self._spec
        read, region, anki = spec(self.read_key), spec(self.region_key), spec(self.anki_key)
        # raccourcir / rallonger peuvent rester vides (désactivés) ; les autres sont obligatoires
        shorter = "" if self.shorter_key.keySequence().isEmpty() else spec(self.shorter_key)
        longer = "" if self.longer_key.keySequence().isEmpty() else spec(self.longer_key)
        if not all((read, region, anki)) or shorter is None or longer is None:
            QMessageBox.warning(self, tr("Invalid shortcut"),
                                tr("Choose a simple combination, for example Alt+S or Ctrl+Alt+F1."))
            return
        used = [read, region, anki, self._s.close_key] + [k for k in (shorter, longer) if k]
        if len(set(used)) < len(used):
            QMessageBox.warning(self, tr("Identical shortcuts"), tr("Each shortcut must be different."))
            return
        lookup, select = self.lookup.currentData(), self.select.currentData()
        if select != "none" and select == lookup:
            QMessageBox.warning(self, tr("Identical keys"),
                                tr("The key to copy must be different from the key to look up."))
            return
        s = self._s
        s.hotkey, s.region_hotkey, s.anki_hotkey = read, region, anki
        s.shorter_hotkey, s.longer_hotkey = shorter, longer
        s.wheel_adjust = self.wheel_adjust.isChecked()
        s.anki_format = self.anki_format.currentData() or "ukiyomi"
        deck = self.anki_deck.currentText().strip()
        s.anki_deck = "" if not deck or deck.startswith("(") else deck
        s.anki_check_duplicates = self.anki_dupes.isChecked()
        s.anki_known_query = self._known_query()
        s.kanji_always = self.kanji_always.isChecked()
        s.main_dictionary = self.main_dict.currentData() or AUTO_DICT
        s.backup_dictionary = self.backup_dict.currentData() or AUTO_DICT
        s.lookup_key, s.select_key = lookup, select
        s.capture_mode = self.mode.currentData()
        s.around_size = self.around.currentData()
        s.hover_delay_ms = int(self.hover_delay.currentData())
        s.mouse_layer = self.mouse_layer.isChecked()
        s.cursor_return = self.cursor_return.currentData()
        s.close_on_click = self.close_click.isChecked()
        s.text_change = self.text_change.currentData()
        s.language = self.language.currentData() or AUTO_LANGUAGE
        s.startup_notice = self.startup_notice.isChecked()
        s.card_scale = int(self.card_scale.currentData())
        s.card_theme = self.card_theme.currentData()
        self.accept()

    def result_settings(self) -> tuple[Settings, bool]:
        return self._s, self.autostart.isChecked()
