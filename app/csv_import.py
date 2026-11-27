"""Parse participant CSV exports (Google Forms) entirely in memory.

* Encodings: UTF-8 (with/without BOM), UTF-16 (BOM), Windows-1254.
* Delimiters: comma, semicolon, tab.
* Header matching tolerant to Turkish characters, case and punctuation.
* CSV-injection: leading ``= + - @`` (and tab/CR) are stripped from every cell.
* Duplicates are removed by student number; optional Turkish alphabetical sort.

Error messages never contain cell values (they may be personal data).
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from app.text_tr import clean_text, fold, tr_sort_key
from app.validators import is_valid_tc, normalize_phone

MAX_CSV_BYTES = 2 * 1024 * 1024
MAX_ROWS = 2000
MAX_COLUMNS = 60
MAX_CELL_CHARS = 300
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

FIELDS = ("ogrenci_no", "tc", "ad_soyad", "ad", "soyad", "bolum", "telefon")
FIELD_LABELS = {
    "ogrenci_no": "Öğrenci No",
    "tc": "TC Kimlik No",
    "ad_soyad": "Ad Soyad",
    "ad": "Ad (ayrı sütun)",
    "soyad": "Soyad (ayrı sütun)",
    "bolum": "Fakülte / Bölüm",
    "telefon": "Telefon",
}


class CsvError(ValueError):
    """User-facing CSV problem (message is safe to show and log)."""


@dataclass
class Participant:
    ogrenci_no: str = ""
    tc: str = ""
    ad_soyad: str = ""
    bolum: str = ""
    telefon: str = ""


@dataclass
class ParseResult:
    headers: list[str]
    mapping: dict[str, str]
    participants: list[Participant]
    duplicates_removed: int = 0
    invalid_tc_count: int = 0
    warnings: list[str] = field(default_factory=list)

    @property
    def unmapped_required(self) -> list[str]:
        missing = []
        if "ad_soyad" not in self.mapping and not {"ad", "soyad"} <= self.mapping.keys():
            missing.append("ad_soyad")
        for f in ("ogrenci_no", "tc", "bolum", "telefon"):
            if f not in self.mapping:
                missing.append(f)
        return missing


def sanitize_cell(value: str) -> str:
    value = clean_text(value).strip()
    while value.startswith(FORMULA_PREFIXES):
        value = value[1:].lstrip()
    return value[:MAX_CELL_CHARS]


def decode(data: bytes) -> str:
    if len(data) > MAX_CSV_BYTES:
        raise CsvError("CSV dosyası çok büyük (en fazla 2 MB).")
    if not data.strip():
        raise CsvError("CSV dosyası boş.")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError as exc:
            raise CsvError("CSV dosyasının karakter kodlaması çözülemedi.") from exc
    if b"\x00" in data:
        raise CsvError("Dosya bir metin/CSV dosyası gibi görünmüyor.")
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return data.decode("cp1254")
        except UnicodeDecodeError as exc:
            raise CsvError("CSV dosyasının karakter kodlaması çözülemedi.") from exc


def _sniff_delimiter(text: str) -> str:
    first = text.split("\n", 1)[0]
    counts = {d: first.count(d) for d in (",", ";", "\t")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] else ","


# --- Header matching -------------------------------------------------------

def _score(field_name: str, h: str) -> int:
    """How well a folded header matches a field (0 = no match)."""
    if not h:
        return 0
    if field_name == "tc":
        if "kimlik" in h or h.startswith("tc") or h in {"tckn", "tcno"}:
            return 3
        return 0
    if field_name == "ogrenci_no":
        if "ogrenci" in h and ("no" in h or "numara" in h):
            return 3
        if h in {"numara", "numaraniz", "okulno", "ogrno", "studentid", "studentno", "no"}:
            return 2
        return 0
    if field_name == "telefon":
        if any(k in h for k in ("telefon", "gsm", "cep")) or h in {"tel", "telno", "phone"}:
            return 3
        return 0
    if field_name == "bolum":
        if any(k in h for k in ("fakulte", "bolum", "program", "birim", "department")):
            return 3
        return 0
    if field_name == "ad_soyad":
        if ("soyad" in h and "ad" in h.replace("soyad", "")) or (
            "soyisim" in h and "isim" in h.replace("soyisim", "")
        ):
            return 3
        if h in {"adisoyadi", "adsoyad", "isimsoyisim", "fullname", "name", "katilimci"}:
            return 3
        return 0
    if field_name == "soyad":
        if h in {"soyad", "soyadi", "soyadiniz", "soyisim", "soyisminiz", "surname", "lastname"}:
            return 3
        return 0
    if field_name == "ad":
        if h in {"ad", "adi", "adiniz", "isim", "isminiz", "firstname"}:
            return 3
        return 0
    return 0


def auto_map(headers: list[str]) -> dict[str, str]:
    folded = [fold(h) for h in headers]
    mapping: dict[str, str] = {}
    used: set[int] = set()
    for f in ("tc", "ogrenci_no", "telefon", "bolum", "ad_soyad", "soyad", "ad"):
        best, best_i = 0, -1
        for i, h in enumerate(folded):
            if i in used:
                continue
            s = _score(f, h)
            if s > best:
                best, best_i = s, i
        if best_i >= 0:
            mapping[f] = headers[best_i]
            used.add(best_i)
    if "ad_soyad" in mapping:
        mapping.pop("ad", None)
        mapping.pop("soyad", None)
    return mapping


def _digits(s: str) -> str:
    return "".join(c for c in s if c.isdigit())


def parse_csv(
    data: bytes,
    mapping_override: dict[str, str] | None = None,
    sort_by_name: bool = False,
) -> ParseResult:
    text = decode(data)
    delimiter = _sniff_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        rows = []
        for i, row in enumerate(reader):
            if i > MAX_ROWS:
                raise CsvError(f"CSV en fazla {MAX_ROWS} satır olabilir.")
            if len(row) > MAX_COLUMNS:
                raise CsvError(f"CSV en fazla {MAX_COLUMNS} sütun olabilir.")
            rows.append(row)
    except csv.Error as exc:
        raise CsvError("CSV dosyası okunamadı (bozuk biçim).") from exc

    if not rows:
        raise CsvError("CSV dosyası boş.")
    headers = [sanitize_cell(h) for h in rows[0]]
    if not any(headers):
        raise CsvError("CSV dosyasında başlık satırı bulunamadı.")

    mapping = auto_map(headers)
    for key, header in (mapping_override or {}).items():
        if key not in FIELDS:
            continue
        if header == "":
            mapping.pop(key, None)
        elif header in headers:
            mapping[key] = header
        else:
            raise CsvError(f"Eşleştirilen sütun CSV'de yok ({FIELD_LABELS[key]}).")
    if "ad_soyad" in mapping:
        mapping.pop("ad", None)
        mapping.pop("soyad", None)

    index = {k: headers.index(v) for k, v in mapping.items()}

    def get(row: list[str], key: str) -> str:
        i = index.get(key)
        return sanitize_cell(row[i]) if i is not None and i < len(row) else ""

    participants: list[Participant] = []
    seen: set[str] = set()
    duplicates = invalid_tc = 0
    for row in rows[1:]:
        if not any(c.strip() for c in row):
            continue
        name = get(row, "ad_soyad") or " ".join(
            x for x in (get(row, "ad"), get(row, "soyad")) if x
        )
        p = Participant(
            ogrenci_no=get(row, "ogrenci_no"),
            tc=_digits(get(row, "tc")) or get(row, "tc"),
            ad_soyad=" ".join(name.split()),
            bolum=get(row, "bolum"),
            telefon=get(row, "telefon"),
        )
        if p.telefon:
            p.telefon = normalize_phone(p.telefon) or p.telefon
        if not any((p.ogrenci_no, p.tc, p.ad_soyad)):
            continue
        key = _digits(p.ogrenci_no) or p.ogrenci_no.casefold()
        if key:
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
        if p.tc and not is_valid_tc(p.tc):
            invalid_tc += 1
        participants.append(p)

    if sort_by_name:
        participants.sort(key=lambda p: tr_sort_key(p.ad_soyad))

    result = ParseResult(
        headers=headers,
        mapping=mapping,
        participants=participants,
        duplicates_removed=duplicates,
        invalid_tc_count=invalid_tc,
    )
    if duplicates:
        result.warnings.append(f"Öğrenci numarasına göre {duplicates} tekrar eden kayıt çıkarıldı.")
    if invalid_tc:
        result.warnings.append(f"{invalid_tc} kayıtta TC kimlik numarası geçersiz görünüyor.")
    missing = result.unmapped_required
    if missing:
        result.warnings.append(
            "Eşleşmeyen alanlar: " + ", ".join(FIELD_LABELS[m] for m in missing)
            + ". Gerekirse sütunları elle eşleştirin."
        )
    return result
