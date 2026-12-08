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
from dataclasses import dataclass

from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.oxml.ns import qn
from docx.shared import Mm
from lxml import etree
from PIL import Image, UnidentifiedImageError
from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.errors import PyPdfError
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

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


@dataclass(frozen=True)
class Ek:
    """One attachment of the Dilekçe: speaker CVs in order, then the poster."""

    number: int
    title: str
    filename: str
    data: bytes
    ext: str

    @property
    def label(self) -> str:
        return f"EK-{self.number}"


def collect_attachments(speakers, poster=None) -> list[Ek]:
    """Decode CVs and the poster (validated, size-limited) and number them EK-1, EK-2…"""
    items: list[tuple[str, str, bytes, str]] = []
    total = 0
    for s in speakers:
        if s.cv is None:
            continue
        data, ext = decode_attachment(s.cv)
        total += len(data)
        if total > MAX_TOTAL_ATTACHMENT_BYTES:
            raise AttachmentError("Özgeçmişlerin toplam boyutu çok büyük (en fazla 15 MB).")
        name = s.unvan_ad.strip()
        title = f"Konuşmacı özgeçmişi – {name}" if name else "Konuşmacı özgeçmişi"
        items.append((title, s.cv.filename, data, ext))
    if poster is not None:  # afiş son ek
        data, ext = decode_poster(poster)
        items.append(("Etkinlik afişi", poster.filename, data, ext))
    return [Ek(i, title, fn, data, ext) for i, (title, fn, data, ext) in enumerate(items, 1)]


# --------------------------------------------------------------------------- PDF


def _stamp(page, text: str) -> None:
    """Write ``text`` (ASCII, e.g. "EK-1") in a white box at the page's top-right corner."""
    page.transfer_rotation_to_content()
    box = page.mediabox
    size = 13
    width = len(text) * size * 0.62 + 12
    x = float(box.right) - 36 - width
    y = float(box.top) - 36 - size - 8
    stream = (
        f"q 1 1 1 rg 0 0 0 RG 0.8 w {x:.1f} {y:.1f} {width:.1f} {size + 10:.1f} re B "
        f"BT 0 0 0 rg /EkFont {size} Tf {x + 6:.1f} {y + 6:.1f} Td ({text}) Tj ET Q"
    ).encode("ascii")
    overlay = PageObject.create_blank_page(width=float(box.width), height=float(box.height))
    overlay.mediabox = box
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica-Bold"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
    })
    overlay[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/EkFont"): font}),
    })
    content = DecodedStreamObject()
    content.set_data(stream)
    overlay[NameObject("/Contents")] = content
    page.merge_page(overlay)


def dilekce_pdf(merged_docx: bytes, speakers, poster=None) -> bytes:
    """Merged forms as PDF, then the attachments (CVs, poster last), each marked EK-n."""
    eks = collect_attachments(speakers, poster)

    to_convert = {"dilekce": merged_docx}
    for ek in eks:
        if ek.ext == "docx":
            to_convert[f"ek{ek.number}"] = sanitize_docx(ek.data)
    pdfs = docx_to_pdf(to_convert)

    writer = PdfWriter()
    _append_pdf(writer, pdfs["dilekce"])
    for ek in eks:
        first = len(writer.pages)
        if ek.ext == "pdf":
            _append_pdf(writer, ek.data)
        elif ek.ext == "docx":
            _append_pdf(writer, pdfs[f"ek{ek.number}"])
        else:
            _append_pdf(writer, image_to_pdf(ek.data))
        if len(writer.pages) > first:
            _stamp(writer.pages[first], ek.label)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


# --------------------------------------------------------------------------- Word

EK_TEXT_WIDTH = Mm(170)
EK_TEXT_HEIGHT = Mm(225)


def _picture(data: bytes) -> tuple[io.BytesIO, int, int]:
    """Re-encode an image (drops metadata; WebP → PNG, which Word can show)."""
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            fmt = "JPEG" if img.format == "JPEG" else "PNG"
            img = img.convert("RGB") if fmt == "JPEG" else img.convert("RGBA")
            buf = io.BytesIO()
            img.save(buf, fmt)
            size = img.size
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as exc:
        raise AttachmentError("Ek görseli okunamadı.") from exc
    buf.seek(0)
    return buf, *size


def dilekce_docx(merged_docx: bytes, speakers, poster=None) -> bytes:
    """Append the attachments to the Word Dilekçe, one portrait A4 page each, titled EK-n.

    Images are embedded. PDF and Word files cannot be placed inside a Word document, so
    their page names the file and points to the PDF Dilekçe.
    """
    eks = collect_attachments(speakers, poster)
    if not eks:
        return merged_docx
    doc = du.load(merged_docx)
    for ek in eks:
        section = doc.add_section(WD_SECTION.NEW_PAGE)
        section.orientation = WD_ORIENT.PORTRAIT
        section.page_width, section.page_height = Mm(210), Mm(297)
        section.left_margin = section.right_margin = Mm(20)
        section.top_margin = section.bottom_margin = Mm(20)
        section.header.is_linked_to_previous = False
        section.footer.is_linked_to_previous = False

        body = doc.element.body
        sect = body.find(qn("w:sectPr"))
        sect.addprevious(du.make_paragraph(
            [(f"{ek.label}: ", True), (ek.title, False)], size_half_pt=24, space_after_twips=240,
        ))
        if ek.ext in ("png", "jpg", "webp"):
            buf, w, h = _picture(ek.data)
            scale = min(EK_TEXT_WIDTH / w, EK_TEXT_HEIGHT / h)
            doc.add_picture(buf, width=int(w * scale), height=int(h * scale))
        else:
            kind = "PDF" if ek.ext == "pdf" else "Word"
            sect.addprevious(du.make_paragraph([(
                f"Ek dosya: {ek.filename} ({kind}). Bu dosya Word belgesinin içine "
                "yerleştirilemez; çıktısını bu sayfanın arkasına ekleyin ya da Dilekçe'yi "
                "PDF olarak indirin (PDF'te ek otomatik olarak yer alır).", False,
            )], size_half_pt=22))
    return du.save(doc)
