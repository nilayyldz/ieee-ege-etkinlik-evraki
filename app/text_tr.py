"""Turkish-aware text helpers (casing, dates, suffixes, collation).

Python's ``str.upper()`` maps ``i`` to ``I`` and ``str.lower()`` maps ``I`` to ``i``,
which is wrong for Turkish (i↔İ, ı↔I). Always use these helpers for user-facing text.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, time

_UPPER_MAP = str.maketrans({"i": "İ", "ı": "I"})
_LOWER_MAP = str.maketrans({"I": "ı", "İ": "i"})
_ASCII_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")

# Bağlaçlar başlık biçiminde küçük kalır
_LOWER_WORDS = {"ve", "ile", "veya", "de", "da"}

_BACK_VOWELS = set("aıouâû")
_FRONT_VOWELS = set("eiöüî")
_VOWELS = _BACK_VOWELS | _FRONT_VOWELS
_HARD_CONSONANTS = set("fstkçşhp")
_HIGH_VOWELS = set("ıiuü")

_ALPHABET = "abcçdefgğhıijklmnoöprsştuüvyz"
_ORDER = {ch: i for i, ch in enumerate(_ALPHABET)}

_ONES = ["sıfır", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
_TENS = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]

# XML 1.0'da geçersiz kontrol karakterleri (python-docx bunları reddeder)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def tr_upper(s: str) -> str:
    return s.translate(_UPPER_MAP).upper()


def tr_lower(s: str) -> str:
    return s.translate(_LOWER_MAP).lower()


def tr_title(s: str, keep: frozenset[str] | set[str] = frozenset()) -> str:
    """Turkish title case. Words in ``keep`` (e.g. ``{"IEEE"}``) are left as-is."""
    out = []
    for i, word in enumerate(s.split()):
        if word in keep:
            out.append(word)
            continue
        low = tr_lower(word)
        if i > 0 and low in _LOWER_WORDS:
            out.append(low)
            continue
        out.append(tr_upper(low[:1]) + low[1:])
    return " ".join(out)


def fold(s: str) -> str:
    """Lowercase, strip Turkish diacritics and non-alphanumerics (for fuzzy matching)."""
    s = tr_lower(s).translate(_ASCII_FOLD)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", s)


def clean_text(s: str) -> str:
    """Remove control characters that are invalid in XML; normalise newlines."""
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    return _CONTROL_RE.sub("", s)


def format_date(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def format_time(t: time) -> str:
    return t.strftime("%H:%M")


def _number_last_word(n: int) -> str:
    if n % 10:
        return _ONES[n % 10]
    if n % 100:
        return _TENS[(n % 100) // 10]
    if n % 1000:
        return "yüz"
    if n == 0:
        return "sıfır"
    return "bin"


def locative(name: str) -> str:
    """Append the Turkish locative suffix with an apostrophe: ``İzmir'de``, ``Salonu'nda``.

    Heuristics: vowel harmony on the last vowel, ``t`` after a hard consonant, and a
    buffer ``n`` after a multi-word name ending in a possessive high vowel
    (``Konferans Salonu'nda``, ``Mühendislik Fakültesi'nde``). Numbers are read aloud
    (``D-101'de``, ``Salon 40'ta``).
    """
    name = name.strip()
    if not name:
        return name
    m = re.search(r"(\d+)\W*$", name)
    word = _number_last_word(int(m.group(1)[-6:])) if m else tr_lower(name.split()[-1])
    letters = [c for c in word if c.isalpha()]
    if not letters:
        return name
    last_vowel = next((c for c in reversed(letters) if c in _VOWELS), "e")
    vowel = "a" if last_vowel in _BACK_VOWELS else "e"
    last = letters[-1]
    buffer = ""
    if not m and last in _HIGH_VOWELS and len(name.split()) > 1:
        buffer = "n"
    consonant = "t" if (last in _HARD_CONSONANTS and not buffer) else "d"
    return f"{name}'{buffer}{consonant}{vowel}"


def tr_sort_key(s: str) -> tuple:
    """Collation key using the Turkish alphabet order (ç after c, ı before i, ...)."""
    low = tr_lower(s)
    return tuple(_ORDER.get(c, 100 + ord(c)) for c in low)
