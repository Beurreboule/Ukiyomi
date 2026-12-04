"""Built-in dictionary (offline mode): Yomitan dictionaries (.zip) imported into an SQLite database,
looked up without a browser. Pure Python, no system-specific code. See docs/offline.md."""
from .local import LocalDictionary, LocalDictionaryError, default_path
from .store import DictionaryImportError, DictionaryInfo

__all__ = ["LocalDictionary", "LocalDictionaryError", "DictionaryImportError", "DictionaryInfo", "default_path"]
