"""Dictionnaire intégré (mode hors ligne) : dictionnaires Yomitan (.zip) importés dans une base SQLite,
recherchés sans navigateur. Python pur, sans code propre au système. Voir docs/offline.md."""
from .local import LocalDictionary, LocalDictionaryError, default_path
from .store import DictionaryImportError, DictionaryInfo

__all__ = ["LocalDictionary", "LocalDictionaryError", "DictionaryImportError", "DictionaryInfo", "default_path"]
