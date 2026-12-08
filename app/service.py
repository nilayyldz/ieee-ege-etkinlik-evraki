"""Document generation and preview (pure functions, no I/O besides PDF conversion)."""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from pathlib import Path

from app.config_loader import ROOT, ClubConfig
from app.csv_import import (
    FIELD_LABELS,
    FIELDS,
    MAX_CSV_BYTES,
    CsvError,
    ParseResult,
    Participant,
    parse_csv,
)
from app.dilekce import dilekce_docx, dilekce_pdf, merge_docx
from app.fill_info_form import fill_info_form
from app.fill_signature_form import fill_signature_form
from app.models import CsvUpload, GenerateRequest, PreviewRequest, Supervisor
from app.pdf import docx_to_pdf, soffice_path
from app.validators import is_valid_tc, mask_phone, mask_tc, normalize_phone

TEMPLATE_DIR = ROOT / "templates"
INFO_NAME = "Etkinlik-Bilgilendirme-Formu"
SIGN_NAME = "Etkinlik-Imza-Formu"
DILEKCE_NAME = "Dilekçe"


@dataclass(frozen=True)
class Templates:
    info: bytes
    signature: bytes

    @classmethod
    def load(cls, directory: Path = TEMPLATE_DIR) -> Templates:
        return cls(
            info=(directory / "Etkinlik-Bilgilendirme-Formu dolu hali.docx").read_bytes(),
            signature=(directory / "Etkinlik imza formu.docx").read_bytes(),
        )


def decode_upload(upload: CsvUpload) -> bytes:
    if not upload.filename.lower().endswith((".csv", ".txt")):
        raise CsvError("Yalnızca .csv dosyaları kabul edilir.")
    try:
        data = base64.b64decode(upload.content_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise CsvError("Dosya içeriği okunamadı.") from exc
    if len(data) > MAX_CSV_BYTES:
        raise CsvError("CSV dosyası çok büyük (en fazla 2 MB).")
    return data


def _parse(req: GenerateRequest | PreviewRequest) -> ParseResult | None:
    if req.csv is None:
        return None
    return parse_csv(decode_upload(req.csv), dict(req.mapping), req.sort_by_name)


def supervisor_warnings(sup: Supervisor | None) -> list[str]:
    if sup is None:
        return []
    warnings = []
    if sup.tc and not is_valid_tc(sup.tc):
        warnings.append(
            "Gözetmen TC kimlik numarası geçersiz görünüyor (11 hane ve algoritma kontrolü). "
            "Belge yine de üretilecek."
        )
    if sup.telefon and normalize_phone(sup.telefon) is None:
        warnings.append("Gözetmen telefon numarası beklenen biçimde değil.")
    return warnings


def preview(req: PreviewRequest, club: ClubConfig) -> dict:
    result = _parse(req)
    participants: list[Participant] = result.participants if result else []
    return {
        "headers": result.headers if result else [],
        "mapping": result.mapping if result else {},
        "fields": [{"key": f, "label": FIELD_LABELS[f]} for f in FIELDS],
        "unmapped": result.unmapped_required if result else [],
        "count": len(participants),
        "duplicates_removed": result.duplicates_removed if result else 0,
        "rows": [
            {
                "sira": i,
                "ogrenci_no": p.ogrenci_no,
                "tc": mask_tc(p.tc) if p.tc else "",
                "ad_soyad": p.ad_soyad,
                "bolum": p.bolum,
                "telefon": mask_phone(p.telefon) if p.telefon else "",
            }
            for i, p in enumerate(participants, 1)
        ],
        "warnings": [
            *club.warnings,
            *(result.warnings if result else []),
            *supervisor_warnings(req.gozetmen),
        ],
    }


DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MIME = {"docx": DOCX_MIME, "pdf": "application/pdf"}


class PdfUnavailable(RuntimeError):
    """PDF requested but LibreOffice is not installed/enabled on the server."""


@dataclass(frozen=True)
class GeneratedFile:
    data: bytes
    filename: str  # sunucu tarafından üretilir, kullanıcı girdisi içermez
    media_type: str


def _normalise_supervisor(req: GenerateRequest) -> GenerateRequest:
    sup = req.event.gozetmen if req.event.gozetmen_var else None
    if sup is not None and sup.telefon:
        sup = sup.model_copy(update={"telefon": normalize_phone(sup.telefon) or sup.telefon})
        req = req.model_copy(update={"event": req.event.model_copy(update={"gozetmen": sup})})
    return req


def generate(
    req: GenerateRequest, club: ClubConfig, templates: Templates, enable_pdf: bool
) -> GeneratedFile:
    """Build the requested document entirely in memory.

    ``output`` is ``<kind>_<fmt>``: kind ``dilekce`` (both forms in one file; the PDF also
    contains the speaker CVs and poster as EK-1, EK-2…; the Word file gets an EK page
    for each, with images embedded), ``bilgilendirme`` or ``imza``; fmt ``docx`` or ``pdf``.
    """
    req = _normalise_supervisor(req)
    kind, fmt = req.output.rsplit("_", 1)
    if fmt == "pdf" and not pdf_available(enable_pdf):
        raise PdfUnavailable("Bu sunucuda PDF üretimi kullanılamıyor; Word (.docx) seçin.")

    info = sign = None
    if kind in ("bilgilendirme", "dilekce"):
        info = fill_info_form(templates.info, req.event, club)
    if kind in ("imza", "dilekce"):
        result = _parse(req)
        participants = result.participants if result else []
        sign = fill_signature_form(templates.signature, req.event, club, participants)

    if kind == "dilekce":
        name, doc = DILEKCE_NAME, merge_docx(info, sign)
    elif kind == "bilgilendirme":
        name, doc = INFO_NAME, info
    else:
        name, doc = SIGN_NAME, sign

    poster = req.event.afis_dosya if req.event.afis else None
    if fmt == "docx":
        if kind == "dilekce":  # ekler (EK-1, EK-2…) Word dilekçenin sonuna
            doc = dilekce_docx(doc, req.event.konusmacilar, poster)
        return GeneratedFile(doc, f"{name}.docx", MIME["docx"])
    if kind == "dilekce":
        pdf = dilekce_pdf(doc, req.event.konusmacilar, poster)
        return GeneratedFile(pdf, f"{name}.pdf", MIME["pdf"])
    return GeneratedFile(docx_to_pdf({name: doc})[name], f"{name}.pdf", MIME["pdf"])


def pdf_available(enable_pdf: bool) -> bool:
    return enable_pdf and soffice_path() is not None
