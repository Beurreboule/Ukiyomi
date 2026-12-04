"""Source of words, according to the "Dictionary source" setting: the browser's Yomitan extension
(YomitanClient) or the built-in dictionary, offline (LocalDictionary). Both have the same methods and
return answers of the same shape (docs/offline.md)."""
from __future__ import annotations

from typing import Optional

from .yomitan import YomitanClient

_local = None   # a single built-in dictionary for the whole application (one SQLite connection per thread)


def builtin(source) -> bool:
    """True for the built-in dictionary."""
    return bool(getattr(source, "builtin", False))


def local_dictionary(path=None):
    """The shared built-in dictionary (created on first request)."""
    global _local
    from .dictionary import LocalDictionary
    if path is not None:
        return LocalDictionary(path)
    if _local is None:
        _local = LocalDictionary()
    return _local


def make_source(settings, timeout: float = 3.0, path=None):
    """YomitanClient or LocalDictionary according to `settings.dictionary_source` ("yomitan" / "builtin")."""
    if getattr(settings, "dictionary_source", "yomitan") == "builtin":
        return local_dictionary(path)
    return YomitanClient(settings.yomitan_url, timeout=timeout)


def term_dictionary_names(source) -> Optional[list[str]]:
    """Imported word dictionaries (without version: "Jitendex.org"), in their order; None for Yomitan,
    whose API does not give the list."""
    if not builtin(source):
        return None
    from .card import short_dict
    return [short_dict(d.title) for d in source.dictionaries(enabled_only=True) if d.terms]
