"""Document generation and preview (pure functions, no I/O besides PDF conversion)."""

from __future__ import annotations

import base64
import binascii
import io
import zipfile
from dataclasses import dataclass
from pathlib import Path

from app.attachments import collect_cvs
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
from app.fill_info_form import fill_info_form
from app.fill_signature_form import fill_signature_form
from app.models import CsvUpload, GenerateRequest, PreviewRequest, Supervisor
from app.pdf import PdfError, docx_to_pdf, soffice_path
from app.validators import is_valid_tc, mask_phone, mask_tc, normalize_phone

TEMPLATE_DIR = ROOT / "templates"
INFO_NAME = "Etkinlik-Bilgilendirme-Formu"
SIGN_NAME = "Etkinlik-Imza-Formu"
ZIP_NAME = "etkinlik-evraklari.zip"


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
MIME = {"zip": "application/zip", "docx": DOCX_MIME, "pdf": "application/pdf"}


class PdfUnavailable(RuntimeError):
    """PDF requested but LibreOffice is not installed/enabled on the server."""


@dataclass(frozen=True)
class GeneratedFile:
    data: bytes
    filename: str  # sunucu tarafından üretilir, kullanıcı girdisi içermez
    media_type: str
    notes: tuple[str, ...] = ()


def _normalise_supervisor(req: GenerateRequest) -> GenerateRequest:
    sup = req.event.gozetmen if req.event.gozetmen_var else None
    if sup is not None and sup.telefon:
        sup = sup.model_copy(update={"telefon": normalize_phone(sup.telefon) or sup.telefon})
        req = req.model_copy(update={"event": req.event.model_copy(update={"gozetmen": sup})})
    return req


def generate(
    req: GenerateRequest, club: ClubConfig, templates: Templates, enable_pdf: bool
) -> GeneratedFile:
    """Build the requested output entirely in memory.

    ``output`` is ``zip`` (both forms + PDFs when possible + speaker CVs) or a single
    document as ``bilgilendirme_docx|pdf`` / ``imza_docx|pdf``.
    """
    req = _normalise_supervisor(req)
    output = req.output

    if output.endswith("_pdf") and not pdf_available(enable_pdf):
        raise PdfUnavailable("Bu sunucuda PDF üretimi kullanılamıyor; Word (.docx) seçin.")

    if output != "zip":
        kind, fmt = output.split("_")
        if kind == "bilgilendirme":
            name, doc = INFO_NAME, fill_info_form(templates.info, req.event, club)
        else:
            result = _parse(req)
            participants = result.participants if result else []
            name = SIGN_NAME
            doc = fill_signature_form(templates.signature, req.event, club, participants)
        data = docx_to_pdf({name: doc})[name] if fmt == "pdf" else doc
        return GeneratedFile(data, f"{name}.{fmt}", MIME[fmt])

    result = _parse(req)
    participants = result.participants if result else []
    cvs, _ = collect_cvs(req.event.konusmacilar)
    docs = {
        INFO_NAME: fill_info_form(templates.info, req.event, club),
        SIGN_NAME: fill_signature_form(templates.signature, req.event, club, participants),
    }
    notes: list[str] = []
    pdfs: dict[str, bytes] = {}
    if pdf_available(enable_pdf):
        try:
            pdfs = docx_to_pdf(docs)
        except PdfError:
            notes.append("pdf-failed")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in docs.items():
            z.writestr(f"{name}.docx", data)
        for name, data in pdfs.items():
            z.writestr(f"{name}.pdf", data)
        for name, data in cvs:
            z.writestr(name, data)
    return GeneratedFile(buf.getvalue(), ZIP_NAME, MIME["zip"], tuple(notes))


def pdf_available(enable_pdf: bool) -> bool:
    return enable_pdf and soffice_path() is not None
