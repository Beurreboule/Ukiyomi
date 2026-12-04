"""Prononciation des mots : enregistrements de JapanesePod101, la source audio par défaut de Yomitan, téléchargés
par Ukiyomi lui-même (avec ou sans Yomitan), pour le bouton ▶ de la fiche et le champ Audio des cartes Anki.

Internet est nécessaire, et le mot (écriture et lecture) est envoyé à JapanesePod101, seulement quand on clique
sur ▶ ou qu'on ajoute une carte avec l'option audio. Un mot sans enregistrement y renvoie toujours le même petit
message « audio non disponible » : on le reconnaît à son empreinte (le mot n'a alors pas d'audio, comme dans
Yomitan).
"""
from __future__ import annotations

import collections
import hashlib
import logging
import re
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional

from .textutil import is_kana

log = logging.getLogger(__name__)

JPOD_URL = "https://assets.languagepod101.com/dictionary/japanese/audiomp3.php"
# empreinte (MD5) du message « The audio for this clip is currently not available » de JapanesePod101
JPOD_MISSING_MD5 = "7e2c2f954ef6051373ba916f000168dc"
SOURCE_NAME = "JapanesePod101"
MAX_BYTES = 2_000_000   # un mot dure une ou deux secondes : au-delà, ce n'est pas un enregistrement de mot
CACHE_SIZE = 200        # mots gardés en mémoire (quelques Ko chacun) : ▶ puis Alt+A ne téléchargent qu'une fois

FOUND, MISSING, UNREACHABLE = "found", "missing", "unreachable"


def jpod_url(term: str, reading: str) -> str:
    """Adresse de l'enregistrement : écriture et lecture (食べる / たべる) ; un mot tout en kana (テレビ) n'est
    cherché que par sa lecture, comme le fait Yomitan."""
    if term and all(is_kana(c) for c in term):
        params = {"kana": term}
    else:
        params = {"kanji": term, "kana": reading or term}
    return JPOD_URL + "?" + urllib.parse.urlencode(params)


def media_filename(term: str, reading: str) -> str:
    """Nom du fichier dans la collection d'Anki (le même mot garde le même fichier)."""
    def safe(text: str) -> str:
        return re.sub(r'[\\/:*?"<>|\s\[\]]+', "", text)[:40]
    parts = [safe(term)] + ([safe(reading)] if reading and reading != term else [])
    return "ukiyomi_jpod_" + "_".join(p for p in parts if p) + ".mp3"


def download(term: str, reading: str, timeout: float = 6.0, opener=None) -> tuple[str, Optional[bytes]]:
    """(FOUND, MP3), (MISSING, None) si JapanesePod101 n'a pas ce mot, ou (UNREACHABLE, None) s'il ne répond pas."""
    if not term:
        return MISSING, None
    req = urllib.request.Request(jpod_url(term, reading), headers={"User-Agent": "Ukiyomi"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
            data = r.read(MAX_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError) as e:
        log.warning("audio du mot indisponible (%s) : %s", SOURCE_NAME, e)
        return UNREACHABLE, None
    if not data or len(data) > MAX_BYTES or hashlib.md5(data).hexdigest() == JPOD_MISSING_MD5:
        return MISSING, None
    return FOUND, data


def fetch_word_audio(term: str, reading: str, timeout: float = 6.0, opener=None) -> Optional[bytes]:
    """L'enregistrement du mot (MP3), ou None s'il n'y en a pas ou que JapanesePod101 ne répond pas : l'audio
    n'empêche jamais d'ajouter la carte."""
    return download(term, reading, timeout, opener)[1]


_cache: "collections.OrderedDict[tuple[str, str], tuple[str, Optional[bytes]]]" = collections.OrderedDict()
_cache_lock = threading.Lock()


def word_audio(term: str, reading: str, timeout: float = 6.0) -> tuple[str, Optional[bytes]]:
    """Comme download(), en gardant les réponses sûres (trouvé, absent) : un mot écouté puis ajouté à Anki n'est
    demandé qu'une fois. « Ne répond pas » n'est pas gardé : on réessaie au clic suivant."""
    key = (term, reading or term)
    with _cache_lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    status, data = download(term, reading or term, timeout)
    if status != UNREACHABLE:
        with _cache_lock:
            _cache[key] = (status, data)
            while len(_cache) > CACHE_SIZE:
                _cache.popitem(last=False)
    return status, data


def audio_file(term: str, reading: str, data: bytes, folder: Optional[Path] = None) -> Path:
    """Fichier MP3 temporaire à faire jouer par le système (dossier temporaire d'Ukiyomi, réutilisé)."""
    folder = folder or Path(tempfile.gettempdir()) / "ukiyomi_audio"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / media_filename(term, reading)
    if not path.exists() or path.stat().st_size != len(data):
        path.write_bytes(data)
    return path
