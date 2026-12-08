"""Build the single "Dilekçe" document: info form + attendance form (+ CVs in the PDF).

* Word: the attendance form's body is appended to the info form after a section break,
  so the first part stays portrait and the second stays landscape.
* PDF: the merged Word file is converted with LibreOffice, then speaker CVs are appended
  (PDF pages as-is, images placed on A4 pages, sanitised .docx converted to PDF).

Everything happens in memory; LibreOffice uses the private temp dir in ``app.pdf``.
"""

from __future__ import annotations

import copy
import io
import zipfile

from docx.oxml.ns import qn
from lxml import etree
from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError

from app import docx_utils as du
from app.attachments import (
    MAX_DOCX_ENTRIES,
    MAX_TOTAL_ATTACHMENT_BYTES,
    AttachmentError,
    decode_attachment,
    decode_poster,
)
from app.pdf import docx_to_pdf

MAX_CV_PAGES = 30
MAX_IMAGE_PIXELS = 40_000_000  # karar: büyük görsel = sıkıştırma bombası şüphesi
MAX_DOCX_UNCOMPRESSED = 30 * 1024 * 1024
A4_150DPI = (1240, 1754)

# Kendi XML ayrıştırıcımız: DTD/entity/ağ erişimi kapalı (XXE'ye karşı)
_SAFE_XML = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


# --------------------------------------------------------------------------- Word


def merge_docx(first: bytes, second: bytes) -> bytes:
    """Append ``second`` after ``first`` on a new page, keeping each part's page setup."""
    doc1, doc2 = du.load(first), du.load(second)
    body1, body2 = doc1.element.body, doc2.element.body

    if list(body2.iter(qn("w:drawing"))) or body2.xpath(".//*[@r:id or @r:embed]"):
        raise ValueError("İkinci belgede ilişkili nesne var; birleştirme desteklenmiyor.")

    sect1 = body1.find(qn("w:sectPr"))
    sect2 = copy.deepcopy(body2.find(qn("w:sectPr")))
    for t in sect2.findall(qn("w:type")):
        sect2.remove(t)  # ikinci bölüm yeni sayfada başlasın

    # Birinci belgenin sayfa düzeni, son paragrafına bölüm sonu olarak taşınır.
    last = sect1.getprevious()
    if last is None or last.tag != qn("w:p"):
        last = du.make_paragraph([("", False)])
        sect1.addprevious(last)
    ppr = last.find(qn("w:pPr"))
    if ppr is None:
        ppr = etree.SubElement(last, qn("w:pPr"))
        last.remove(ppr)
        last.insert(0, ppr)
    section_break = copy.deepcopy(sect1)
    for t in section_break.findall(qn("w:type")):
        section_break.remove(t)
    ppr.append(section_break)

    for el in list(body2):
        if el.tag != qn("w:sectPr"):
            sect1.addprevious(copy.deepcopy(el))
    body1.replace(sect1, sect2)

    _copy_missing_styles(doc1, doc2)
    return du.save(doc1)


def _copy_missing_styles(target, source) -> None:
    have = {s.style_id for s in target.styles}
    used = {
        v for v in source.element.body.xpath(".//w:pStyle/@w:val | .//w:rStyle/@w:val"
                                             " | .//w:tblStyle/@w:val")
    }
    for style in source.styles:
        if style.style_id in used and style.style_id not in have:
            target.styles.element.append(copy.deepcopy(style.element))


# --------------------------------------------------------------------------- CVs


def image_to_pdf(data: bytes) -> bytes:
    """Place an image on a white A4 page (Pillow; decompression bombs rejected)."""
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            img = img.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as exc:
        raise AttachmentError("Özgeçmiş görseli okunamadı.") from exc
    page = Image.new("RGB", A4_150DPI, "white")
    margin = 60
    img.thumbnail((A4_150DPI[0] - 2 * margin, A4_150DPI[1] - 2 * margin))
    page.paste(img, ((A4_150DPI[0] - img.width) // 2, margin))
    buf = io.BytesIO()
    page.save(buf, "PDF", resolution=150)
    return buf.getvalue()


def sanitize_docx(data: bytes) -> bytes:
    """Rewrite a .docx without external links, macros or embedded objects.

    LibreOffice could otherwise fetch remote resources referenced by the file.
    """
    out = io.BytesIO()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zin:
            infos = zin.infolist()
            if len(infos) > MAX_DOCX_ENTRIES:
                raise AttachmentError("Word özgeçmiş dosyası çok karmaşık.")
            if sum(i.file_size for i in infos) > MAX_DOCX_UNCOMPRESSED:
                raise AttachmentError("Word özgeçmiş dosyası açıldığında çok büyük.")
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
                for info in infos:
                    name = info.filename
                    low = name.lower()
                    if ".." in name or name.startswith("/") or any(
                        k in low for k in ("vbaproject", "activex", "embeddings/")
                    ):
                        continue
                    content = zin.read(info)
                    if low.endswith(".rels"):
                        content = _strip_external_rels(content)
                    zout.writestr(name, content)
    except (zipfile.BadZipFile, etree.XMLSyntaxError, KeyError, OSError) as exc:
        raise AttachmentError("Word özgeçmiş dosyası okunamadı.") from exc
    return out.getvalue()


def _strip_external_rels(xml: bytes) -> bytes:
    root = etree.fromstring(xml, _SAFE_XML)
    for rel in root.findall(f"{{{_REL_NS}}}Relationship"):
        if rel.get("TargetMode") == "External":
            root.remove(rel)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _append_pdf(writer: PdfWriter, data: bytes) -> None:
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise AttachmentError("Şifreli PDF özgeçmiş eklenemiyor.")
        if len(reader.pages) > MAX_CV_PAGES:
            raise AttachmentError(f"Özgeçmiş en fazla {MAX_CV_PAGES} sayfa olabilir.")
        writer.append(reader)
    except (PyPdfError, ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
        raise AttachmentError("Özgeçmiş PDF dosyası okunamadı.") from exc


def dilekce_pdf(merged_docx: bytes, speakers, poster=None) -> bytes:
    """Merged forms as PDF, then speaker CVs in order, then the event poster (last)."""
    poster_file = decode_poster(poster) if poster is not None else None
    cvs: list[tuple[bytes, str]] = []
    total = 0
    for s in speakers:
        if s.cv is None:
            continue
        data, ext = decode_attachment(s.cv)
        total += len(data)
        if total > MAX_TOTAL_ATTACHMENT_BYTES:
            raise AttachmentError("Özgeçmişlerin toplam boyutu çok büyük (en fazla 15 MB).")
        cvs.append((data, ext))

    to_convert = {"dilekce": merged_docx}
    for i, (data, ext) in enumerate(cvs):
        if ext == "docx":
            to_convert[f"cv{i}"] = sanitize_docx(data)
    pdfs = docx_to_pdf(to_convert)

    writer = PdfWriter()
    _append_pdf(writer, pdfs["dilekce"])
    for i, (data, ext) in enumerate(cvs):
        if ext == "pdf":
            _append_pdf(writer, data)
        elif ext == "docx":
            _append_pdf(writer, pdfs[f"cv{i}"])
        else:
            _append_pdf(writer, image_to_pdf(data))
    if poster_file is not None:  # afiş son ek
        data, ext = poster_file
        _append_pdf(writer, data if ext == "pdf" else image_to_pdf(data))
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()
