import base64
import io
import zipfile

import pytest
from docx.enum.section import WD_ORIENT
from helpers import INFO_TEMPLATE, SIGN_TEMPLATE, event_dict, open_docx
from PIL import Image
from pypdf import PdfReader, PdfWriter

from app import dilekce
from app.attachments import AttachmentError
from app.dilekce import (
    collect_attachments,
    dilekce_docx,
    dilekce_pdf,
    image_to_pdf,
    merge_docx,
    sanitize_docx,
)
from app.fill_info_form import fill_info_form
from app.fill_signature_form import fill_signature_form
from app.models import Attachment, EventForm, Speaker


def blank_pdf(pages: int) -> bytes:
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=595, height=842)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def png_bytes(size=(300, 400)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, "skyblue").save(buf, "PNG")
    return buf.getvalue()


def att(data: bytes, name: str = "cv") -> Attachment:
    return Attachment(filename=name, content_b64=base64.b64encode(data).decode())


# --------------------------------------------------------------------------- Word


def test_merge_keeps_both_forms_and_orientations(club):
    ev = EventForm(**event_dict(gozetmen_var=True))
    merged = open_docx(
        merge_docx(
            fill_info_form(INFO_TEMPLATE, ev, club),
            fill_signature_form(SIGN_TEMPLATE, ev, club, []),
        )
    )
    assert [s.orientation for s in merged.sections] == [WD_ORIENT.PORTRAIT, WD_ORIENT.LANDSCAPE]
    assert len(merged.tables) == 5 + 2  # katılım formu artık tek, kesintisiz tablo
    texts = [p.text for p in merged.paragraphs]
    sup = [p.text for p in merged.tables[3].rows[2].cells[0].paragraphs]
    assert "Gözetmenlik görevini üstleneceğim, uygundur." in sup
    assert any(t.endswith("ETKİNLİK KATILIM FORMU") for t in texts)
    style_ids = {s.style_id for s in merged.styles}
    assert {"TableParagraph", "TabloKlavuzu"} <= style_ids


def test_merge_rejects_documents_with_relationships():
    with pytest.raises(ValueError):
        # ikinci belge olarak resim/ilişki içeren bir belge
        doc = open_docx(INFO_TEMPLATE)
        p = doc.paragraphs[0]._p
        p.set("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "rId1")
        buf = io.BytesIO()
        doc.save(buf)
        merge_docx(INFO_TEMPLATE, buf.getvalue())


# --------------------------------------------------------------------------- CV dönüşümleri


def test_image_to_pdf_single_a4_page():
    pdf = image_to_pdf(png_bytes())
    reader = PdfReader(io.BytesIO(pdf))
    assert len(reader.pages) == 1


def test_image_bomb_rejected(monkeypatch):
    monkeypatch.setattr(dilekce, "MAX_IMAGE_PIXELS", 10_000)
    with pytest.raises(AttachmentError):
        image_to_pdf(png_bytes((400, 400)))


def test_corrupt_image_rejected():
    with pytest.raises(AttachmentError):
        image_to_pdf(b"\x89PNG\r\n\x1a\n" + b"\x00" * 40)


def _docx_with(parts: dict[str, str | bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, content in parts.items():
            z.writestr(name, content)
    return buf.getvalue()


def test_sanitize_docx_removes_external_links_and_macros():
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="x/image" Target="media/a.png"/>'
        '<Relationship Id="rId2" Type="x/image" Target="http://evil.example/t.png"'
        ' TargetMode="External"/>'
        "</Relationships>"
    )
    data = _docx_with(
        {
            "word/document.xml": "<x/>",
            "word/_rels/document.xml.rels": rels,
            "word/vbaProject.bin": b"macro",
            "word/embeddings/ole.bin": b"ole",
        }
    )
    with zipfile.ZipFile(io.BytesIO(sanitize_docx(data))) as z:
        names = z.namelist()
        cleaned = z.read("word/_rels/document.xml.rels").decode()
    assert "word/vbaProject.bin" not in names and "word/embeddings/ole.bin" not in names
    assert "evil.example" not in cleaned and "media/a.png" in cleaned


def test_sanitize_docx_blocks_xxe():
    rels = (
        '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="t" Target="&x;"/></Relationships>'
    )
    data = _docx_with({"word/document.xml": "<x/>", "_rels/.rels": rels})
    try:
        out = sanitize_docx(data)
    except AttachmentError:
        return
    with zipfile.ZipFile(io.BytesIO(out)) as z:
        assert "root:" not in z.read("_rels/.rels").decode()


def test_sanitize_docx_rejects_zip_bomb(monkeypatch):
    monkeypatch.setattr(dilekce, "MAX_DOCX_UNCOMPRESSED", 1000)
    data = _docx_with({"word/document.xml": "a" * 5000})
    with pytest.raises(AttachmentError):
        sanitize_docx(data)


# --------------------------------------------------------------------------- PDF dilekçe


def test_dilekce_pdf_appends_cvs_in_order(monkeypatch):
    converted = {}

    def fake_convert(docs):
        converted.update(docs)
        return {k: blank_pdf(2 if k == "dilekce" else 1) for k in docs}

    monkeypatch.setattr(dilekce, "docx_to_pdf", fake_convert)
    speakers = [
        Speaker(unvan_ad="A", cv=att(blank_pdf(3))),
        Speaker(unvan_ad="B", cv=att(png_bytes())),
        Speaker(unvan_ad="C", cv=att(INFO_TEMPLATE)),
        Speaker(unvan_ad="D", ege_mensubu=True),
    ]
    out = dilekce_pdf(INFO_TEMPLATE, speakers)
    assert len(PdfReader(io.BytesIO(out)).pages) == 2 + 3 + 1 + 1
    assert set(converted) == {"dilekce", "ek3"}  # yalnızca Word CV LibreOffice'e gider


def test_dilekce_pdf_rejects_bad_pdf(monkeypatch):
    monkeypatch.setattr(dilekce, "docx_to_pdf", lambda docs: {k: blank_pdf(1) for k in docs})
    with pytest.raises(AttachmentError):
        dilekce_pdf(INFO_TEMPLATE, [Speaker(unvan_ad="A", cv=att(b"%PDF-1.4 bozuk"))])


def test_dilekce_pdf_rejects_too_many_pages(monkeypatch):
    monkeypatch.setattr(dilekce, "docx_to_pdf", lambda docs: {k: blank_pdf(1) for k in docs})
    monkeypatch.setattr(dilekce, "MAX_CV_PAGES", 2)
    with pytest.raises(AttachmentError):
        dilekce_pdf(INFO_TEMPLATE, [Speaker(unvan_ad="A", cv=att(blank_pdf(3)))])


# --------------------------------------------------------------------------- afiş


def poster(data: bytes):
    from app.models import PosterFile

    # model_construct: istek doğrulamasını atlayıp ikinci savunma katmanını (dosya içeriği
    # kontrolü) doğrudan sınar; büyük dosyalar ayrıca istek doğrulamasında da reddedilir.
    return PosterFile.model_construct(filename="afis", content_b64=base64.b64encode(data).decode())


def test_poster_is_the_last_attachment(monkeypatch):
    monkeypatch.setattr(dilekce, "docx_to_pdf", lambda docs: {k: blank_pdf(2) for k in docs})
    speakers = [Speaker(unvan_ad="A", cv=att(blank_pdf(3)))]
    out = PdfReader(io.BytesIO(dilekce_pdf(INFO_TEMPLATE, speakers, poster(png_bytes((600, 900))))))
    assert len(out.pages) == 2 + 3 + 1  # formlar + özgeçmiş + afiş
    # Son sayfa afiş: A4'e yerleştirilmiş görsel (boş PDF sayfalarından farklı olarak resim içerir)
    assert "/XObject" in out.pages[-1]["/Resources"]
    assert "/XObject" not in out.pages[2].get("/Resources", {})


def test_poster_pdf_is_appended(monkeypatch):
    monkeypatch.setattr(dilekce, "docx_to_pdf", lambda docs: {k: blank_pdf(1) for k in docs})
    out = dilekce_pdf(INFO_TEMPLATE, [], poster(blank_pdf(2)))
    assert len(PdfReader(io.BytesIO(out)).pages) == 3


@pytest.mark.parametrize(
    ("data", "fragment"),
    [(INFO_TEMPLATE, "desteklenmiyor"), (b"%PDF-" + b"0" * (10 * 1024 * 1024 + 1), "10 MB")],
)
def test_poster_rejected(monkeypatch, data, fragment):
    monkeypatch.setattr(dilekce, "docx_to_pdf", lambda docs: {k: blank_pdf(1) for k in docs})
    with pytest.raises(AttachmentError) as exc:
        dilekce_pdf(INFO_TEMPLATE, [], poster(data))
    assert "Afiş" in str(exc.value) and fragment in str(exc.value)


def test_oversized_poster_rejected_by_request_validation():
    from pydantic import ValidationError

    from app.models import PosterFile

    big = base64.b64encode(b"0" * (10 * 1024 * 1024 + 100)).decode()
    with pytest.raises(ValidationError):
        PosterFile(filename="afis.png", content_b64=big)


# --------------------------------------------------------------------------- EK-n


def _text(page) -> str:
    return page.extract_text() or ""


def test_attachments_numbered_cvs_then_poster():
    speakers = [
        Speaker(unvan_ad="Dr. A", cv=att(blank_pdf(1))),
        Speaker(unvan_ad="B", ege_mensubu=True),
        Speaker(unvan_ad="C", cv=att(png_bytes())),
    ]
    eks = collect_attachments(speakers, poster(png_bytes()))
    assert [(e.label, e.title) for e in eks] == [
        ("EK-1", "Konuşmacı özgeçmişi – Dr. A"),
        ("EK-2", "Konuşmacı özgeçmişi – C"),
        ("EK-3", "Etkinlik afişi"),
    ]


def test_pdf_attachments_are_labelled_on_their_first_page(monkeypatch):
    monkeypatch.setattr(dilekce, "docx_to_pdf", lambda docs: {k: blank_pdf(2) for k in docs})
    speakers = [
        Speaker(unvan_ad="A", cv=att(blank_pdf(2))),
        Speaker(unvan_ad="B", cv=att(png_bytes())),
    ]
    out = PdfReader(io.BytesIO(dilekce_pdf(INFO_TEMPLATE, speakers, poster(blank_pdf(1)))))
    texts = [_text(p) for p in out.pages]
    assert texts[0] == texts[1] == ""  # formlara dokunulmaz
    assert "EK-1" in texts[2] and texts[3] == ""  # yalnızca ekin ilk sayfası
    assert "EK-2" in texts[4]
    assert "EK-3" in texts[5]


def test_label_respects_rotated_pages(monkeypatch):
    w = PdfWriter()
    w.add_blank_page(width=842, height=595).rotate(90)
    buf = io.BytesIO()
    w.write(buf)
    monkeypatch.setattr(dilekce, "docx_to_pdf", lambda docs: {k: blank_pdf(1) for k in docs})
    out = PdfReader(io.BytesIO(dilekce_pdf(INFO_TEMPLATE, [Speaker(cv=att(buf.getvalue()))])))
    assert "EK-1" in _text(out.pages[1])


def _merged(club) -> bytes:
    ev = EventForm(**event_dict())
    return merge_docx(fill_info_form(INFO_TEMPLATE, ev, club),
                      fill_signature_form(SIGN_TEMPLATE, ev, club, []))


def test_word_dilekce_without_attachments_is_unchanged(club):
    merged = _merged(club)
    assert dilekce_docx(merged, [Speaker(unvan_ad="A", ege_mensubu=True)]) == merged


def test_word_dilekce_gets_an_ek_page_per_attachment(club):
    speakers = [
        Speaker(unvan_ad="Dr. A", cv=att(png_bytes())),
        Speaker(unvan_ad="B", cv=att(blank_pdf(1), "b-ozgecmis.pdf")),
    ]
    webp = io.BytesIO()
    Image.new("RGB", (400, 600), "orange").save(webp, "WEBP")
    doc = open_docx(dilekce_docx(_merged(club), speakers, poster(webp.getvalue())))

    sections = doc.sections
    assert len(sections) == 2 + 3  # bilgilendirme, imza, 3 ek
    assert sections[1].orientation == WD_ORIENT.LANDSCAPE
    assert all(s.orientation == WD_ORIENT.PORTRAIT for s in sections[2:])

    texts = [p.text for p in doc.paragraphs]
    assert "EK-1: Konuşmacı özgeçmişi – Dr. A" in texts
    assert "EK-2: Konuşmacı özgeçmişi – B" in texts
    assert "EK-3: Etkinlik afişi" in texts
    assert any("b-ozgecmis.pdf" in t and "PDF" in t for t in texts)
    # Görseller gömülür (PNG CV + WebP afiş → PNG); PDF CV gömülmez
    assert len(doc.inline_shapes) == 2
    media = [p.partname for p in doc.part.package.parts if "/media/" in str(p.partname)]
    assert all(str(m).endswith((".png", ".jpg", ".jpeg")) for m in media)
