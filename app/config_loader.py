"""Load and validate the club configuration (``config/yk.yaml``).

If the real config is missing the bundled example (fake data) is used and a warning is
returned so the UI can show it.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.text_tr import clean_text, tr_title, tr_upper
from app.validators import normalize_phone

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "yk.yaml"
EXAMPLE_CONFIG = ROOT / "config" / "yk.example.yaml"
MAX_CONFIG_BYTES = 64 * 1024


class ConfigError(ValueError):
    """The configuration file is unusable."""


@dataclass(frozen=True)
class Person:
    ad: str
    gorev: str
    telefon: str


@dataclass(frozen=True)
class Advisor:
    unvan_ad: str
    telefon: str


@dataclass(frozen=True)
class ClubConfig:
    topluluk_adi: str
    topluluk_adi_metin: str
    danisman: Advisor
    yonetim_kurulu: tuple[Person, ...]
    using_example: bool = False
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def title_name(self) -> str:
        """Club name for form titles, guaranteed to end with ``TOPLULUĞU``."""
        name = tr_upper(self.topluluk_adi).strip()
        return name if name.endswith("TOPLULUĞU") else f"{name} TOPLULUĞU"


def _require_str(data: dict, key: str, where: str, errors: list[str]) -> str:
    value = data.get(key) if isinstance(data, dict) else None
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{where}: '{key}' alanı eksik veya boş.")
        return ""
    return clean_text(value).strip()


def _phone(raw: str, where: str, errors: list[str]) -> str:
    if not raw:
        return ""
    normalized = normalize_phone(raw)
    if normalized is None:
        # Numaranın kendisini mesaja koymuyoruz (loglara düşebilir)
        errors.append(f"{where}: telefon biçimi geçersiz (beklenen: +90 5XX XXX XX XX).")
        return raw
    return normalized


# Başlık biçimine çevrilirken korunacak bilinen kısaltmalar. Daha karmaşık adlar için
# yapılandırmada `topluluk_adi_metin` alanını kullanın.
KNOWN_ACRONYMS = frozenset({"IEEE", "ACM", "AIESEC", "IAESTE", "ESN", "TEDx", "AI", "IT", "BEST"})


def _default_metin(name: str) -> str:
    return tr_title(name, keep=KNOWN_ACRONYMS)


def parse_config(text: str, *, using_example: bool = False) -> ClubConfig:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError("Yapılandırma dosyası okunamadı (YAML hatası).") from exc
    if not isinstance(data, dict):
        raise ConfigError("Yapılandırma dosyası bir sözlük (mapping) olmalı.")
    return config_from_data(data, using_example=using_example)


def config_from_data(data: dict, *, using_example: bool = False) -> ClubConfig:
    """Validate an already-parsed config mapping (YAML file or database rows)."""
    errors: list[str] = []
    warnings: list[str] = []

    topluluk_adi = _require_str(data, "topluluk_adi", "topluluk_adi", errors)
    metin = data.get("topluluk_adi_metin")
    topluluk_adi_metin = (
        clean_text(metin).strip() if isinstance(metin, str) and metin.strip()
        else _default_metin(topluluk_adi)
    )

    d = data.get("danisman")
    if not isinstance(d, dict):
        errors.append("danisman: bölüm eksik.")
        d = {}
    advisor = Advisor(
        unvan_ad=_require_str(d, "unvan_ad", "danisman", errors),
        telefon=_phone(_require_str(d, "telefon", "danisman", errors), "danisman", errors),
    )

    members_raw = data.get("yonetim_kurulu")
    members: list[Person] = []
    if not isinstance(members_raw, list) or not members_raw:
        errors.append("yonetim_kurulu: en az bir üye olmalı.")
        members_raw = []
    for i, m in enumerate(members_raw, start=1):
        where = f"yonetim_kurulu[{i}]"
        if not isinstance(m, dict):
            errors.append(f"{where}: geçersiz kayıt.")
            continue
        members.append(
            Person(
                ad=_require_str(m, "ad", where, errors),
                gorev=_require_str(m, "gorev", where, errors),
                telefon=_phone(_require_str(m, "telefon", where, errors), where, errors),
            )
        )

    if errors:
        raise ConfigError(" ".join(errors))

    # Aynı telefon birden fazla kişide → uyarı (engellemez)
    owners: dict[str, list[str]] = defaultdict(list)
    owners[advisor.telefon].append("danışman")
    for m in members:
        owners[m.telefon].append(m.ad)
    for people in owners.values():
        if len(people) > 1:
            warnings.append(
                "Aynı telefon numarası birden fazla kişide görünüyor: " + ", ".join(people)
            )

    if using_example:
        warnings.insert(
            0,
            "config/yk.yaml bulunamadı; ÖRNEK (sahte) yapılandırma kullanılıyor. "
            "Gerçek bilgilerle config/yk.yaml oluşturun.",
        )

    return ClubConfig(
        topluluk_adi=topluluk_adi,
        topluluk_adi_metin=topluluk_adi_metin,
        danisman=advisor,
        yonetim_kurulu=tuple(members),
        using_example=using_example,
        warnings=tuple(warnings),
    )


def load_config(path: Path | None = None, example: Path = EXAMPLE_CONFIG) -> ClubConfig:
    path = path or DEFAULT_CONFIG
    using_example = not path.exists()
    target = example if using_example else path
    if target.stat().st_size > MAX_CONFIG_BYTES:
        raise ConfigError("Yapılandırma dosyası çok büyük.")
    return parse_config(target.read_text(encoding="utf-8"), using_example=using_example)
