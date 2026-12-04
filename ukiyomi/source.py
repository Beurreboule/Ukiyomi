"""Source des mots, selon le réglage « Source du dictionnaire » : l'extension Yomitan du navigateur
(YomitanClient) ou le dictionnaire intégré, hors ligne (LocalDictionary). Les deux ont les mêmes méthodes et
renvoient des réponses de même forme (docs/offline.md)."""
from __future__ import annotations

from typing import Optional

from .yomitan import YomitanClient

_local = None   # un seul dictionnaire intégré pour toute l'application (une connexion SQLite par fil)


def builtin(source) -> bool:
    """Vrai pour le dictionnaire intégré."""
    return bool(getattr(source, "builtin", False))


def local_dictionary(path=None):
    """Le dictionnaire intégré partagé (créé à la première demande)."""
    global _local
    from .dictionary import LocalDictionary
    if path is not None:
        return LocalDictionary(path)
    if _local is None:
        _local = LocalDictionary()
    return _local


def make_source(settings, timeout: float = 3.0, path=None):
    """YomitanClient ou LocalDictionary selon `settings.dictionary_source` (« yomitan » / « builtin »)."""
    if getattr(settings, "dictionary_source", "yomitan") == "builtin":
        return local_dictionary(path)
    return YomitanClient(settings.yomitan_url, timeout=timeout)


def term_dictionary_names(source) -> Optional[list[str]]:
    """Dictionnaires de mots importés (sans version : « Jitendex.org »), dans leur ordre ; None pour Yomitan,
    dont l'API ne donne pas la liste."""
    if not builtin(source):
        return None
    from .card import short_dict
    return [short_dict(d.title) for d in source.dictionaries(enabled_only=True) if d.terms]
