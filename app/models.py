"""Request models. Every string is length-limited and stripped of control characters."""

from __future__ import annotations

from datetime import date, time
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.text_tr import clean_text

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Medium = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)]
Required = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]

MAX_SPEAKERS = 10
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024
MAX_ATTACHMENT_B64 = (MAX_ATTACHMENT_BYTES * 4) // 3 + 8
MAX_POSTER_BYTES = 10 * 1024 * 1024  # afişler (ör. Canva çıktıları) özgeçmişten büyük olabilir
MAX_POSTER_B64 = (MAX_POSTER_BYTES * 4) // 3 + 8


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def _clean(cls, v):
        return clean_text(v) if isinstance(v, str) else v


class Attachment(_Base):
    """A file sent as base64 inside the JSON body (kept in memory only)."""

    filename: Short
    content_b64: Annotated[str, StringConstraints(max_length=MAX_ATTACHMENT_B64)]


class PosterFile(_Base):
    """Etkinlik afişi (PDF veya görsel); yalnızca bellekte işlenir."""

    filename: Short
    content_b64: Annotated[str, StringConstraints(max_length=MAX_POSTER_B64)]


class Speaker(_Base):
    unvan_ad: Short = ""
    gorev_kurum: Medium = ""
    iletisim: Medium = ""
    # Ege Üniversitesi mensubu değilse özgeçmiş (CV) eklenmesi gerekir.
    ege_mensubu: bool = False
    cv: Attachment | None = None

    @property
    def needs_cv(self) -> bool:
        return not self.ege_mensubu

    def is_empty(self) -> bool:
        return not (self.unvan_ad or self.gorev_kurum or self.iletisim)


class Supervisor(_Base):
    ad_soyad: Short = ""
    telefon: Annotated[str, StringConstraints(strip_whitespace=True, max_length=25)] = ""
    tc: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] = ""


class EventForm(_Base):
    etkinlik_adi: Required
    etkinlik_turu: Short = ""
    il: Short = "İzmir"
    ilce: Short = ""
    kampus: Literal["ici", "disi"] = "ici"
    yer: Required
    afis: bool = False
    afis_dosya: PosterFile | None = None
    baslama_tarihi: date
    baslama_saati: time | None = None
    bitis_tarihi: date | None = None
    bitis_saati: time | None = None
    ulasim_konaklama: Medium = ""
    amac: Long = ""
    konusmacilar: list[Speaker] = Field(default_factory=list, max_length=MAX_SPEAKERS)
    dilekce_tarihi: date
    # None: imzalayan YK üyesi boş bırakılır (elle doldurulacak)
    yk_index: int | None = Field(default=0, ge=0, le=100)
    gozetmen_var: bool = False
    gozetmen: Supervisor = Field(default_factory=Supervisor)

    @field_validator("etkinlik_adi")
    @classmethod
    def _strip_quotes(cls, v: str) -> str:
        v = v.strip().strip("'\"‘’“”").strip()
        if not v:
            raise ValueError("Etkinlik adı boş olamaz.")
        return v

    @field_validator("konusmacilar")
    @classmethod
    def _drop_empty_speakers(cls, v: list[Speaker]) -> list[Speaker]:
        return [s for s in v if not s.is_empty()]

    @model_validator(mode="after")
    def _check_dates(self) -> EventForm:
        end = self.bitis_tarihi or self.baslama_tarihi
        if end < self.baslama_tarihi:
            raise ValueError("Bitiş tarihi başlama tarihinden önce olamaz.")
        if (
            end == self.baslama_tarihi
            and self.baslama_saati
            and self.bitis_saati
            and self.bitis_saati < self.baslama_saati
        ):
            raise ValueError("Bitiş saati başlama saatinden önce olamaz.")
        return self

    @property
    def end_date(self) -> date:
        return self.bitis_tarihi or self.baslama_tarihi


class CsvUpload(_Base):
    filename: Short
    content_b64: Annotated[str, StringConstraints(max_length=3_000_000)]


OUTPUTS = (
    "dilekce_pdf", "dilekce_docx",
    "bilgilendirme_pdf", "bilgilendirme_docx",
    "imza_pdf", "imza_docx",
)


FIELD_NAMES = ("ogrenci_no", "tc", "ad_soyad", "ad", "soyad", "bolum", "telefon")


class GenerateRequest(_Base):
    event: EventForm
    csv: CsvUpload | None = None
    mapping: dict[Literal[FIELD_NAMES], Short] = Field(default_factory=dict)  # type: ignore[valid-type]
    sort_by_name: bool = False
    output: Literal[OUTPUTS] = "dilekce_docx"  # type: ignore[valid-type]


class PreviewRequest(_Base):
    csv: CsvUpload | None = None
    mapping: dict[Literal[FIELD_NAMES], Short] = Field(default_factory=dict)  # type: ignore[valid-type]
    sort_by_name: bool = False
    gozetmen: Supervisor | None = None
