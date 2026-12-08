"""Download options (Dilekçe / single forms, Word / PDF) and mascot images."""

import base64

import pytest
from helpers import open_docx
from test_api import _generate, client, login  # noqa: F401  (client fixture)

PDF_BYTES = b"%PDF-1.4\n% sahte cv\n"


def speaker(cv: bytes | None = None, name: str = "Dr. Dış Konuşmacı", **kw):
    d = {"unvan_ad": name, "gorev_kurum": "Örnek Şirketi", "iletisim": "dis@example.com"}
    if cv is not None:
        d["cv"] = {"filename": "cv.pdf", "content_b64": base64.b64encode(cv).decode()}
    d.update(kw)
    return d


@pytest.mark.parametrize(
    ("output", "ascii_name", "sections"),
    [
        ("dilekce_docx", "Dilekce.docx", 2),
        ("bilgilendirme_docx", "Etkinlik-Bilgilendirme-Formu.docx", 1),
        ("imza_docx", "Etkinlik-Imza-Formu.docx", 1),
    ],
)
def test_word_outputs(client, output, ascii_name, sections):  # noqa: F811
    headers = login(client)
    r = _generate(client, headers, output=output)
    assert r.status_code == 200
    assert "wordprocessingml" in r.headers["content-type"]
    assert f'filename="{ascii_name}"' in r.headers["content-disposition"]
    assert r.headers["cache-control"].startswith("no-store")
    assert len(open_docx(r.content).sections) == sections


@pytest.mark.parametrize("output", ["dilekce_pdf", "bilgilendirme_pdf", "imza_pdf"])
def test_pdf_output_without_libreoffice(client, monkeypatch, output):  # noqa: F811
    from app import service

    monkeypatch.setattr(service, "soffice_path", lambda: None)
    headers = login(client)
    r = _generate(client, headers, output=output)
    assert r.status_code == 409
    assert "PDF" in r.json()["detail"]


@pytest.mark.parametrize("output", ["zip", "../../etc/passwd", "dilekce_exe"])
def test_unknown_output_rejected(client, output):  # noqa: F811
    headers = login(client)
    assert _generate(client, headers, output=output).status_code == 422


def test_dilekce_pdf_contains_cv(client, monkeypatch):  # noqa: F811
    """LibreOffice yerine sahte dönüştürücü: CV sayfaları dilekçenin sonuna eklenir."""
    from pypdf import PdfReader
    from test_dilekce import blank_pdf

    from app import dilekce, service

    monkeypatch.setattr(service, "pdf_available", lambda _enabled: True)
    monkeypatch.setattr(dilekce, "docx_to_pdf", lambda docs: {k: blank_pdf(2) for k in docs})
    headers = login(client)
    cv = blank_pdf(3)
    r = _generate(client, headers, output="dilekce_pdf", event={"konusmacilar": [speaker(cv)]})
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert "Dilek%C3%A7e.pdf" in r.headers["content-disposition"]
    assert len(PdfReader(__import__("io").BytesIO(r.content)).pages) == 5


@pytest.mark.parametrize(
    "data",
    [b"MZ\x90\x00 exe", b"<html><script>alert(1)</script>", b"PK\x03\x04 not a docx", b""],
)
def test_invalid_cv_rejected(client, monkeypatch, data):  # noqa: F811
    from app import service

    monkeypatch.setattr(service, "pdf_available", lambda _enabled: True)
    headers = login(client)
    r = _generate(client, headers, output="dilekce_pdf", event={"konusmacilar": [speaker(data)]})
    assert r.status_code in (400, 422)


def test_cv_too_large_rejected(client):  # noqa: F811
    headers = login(client)
    big = PDF_BYTES + b"0" * (5 * 1024 * 1024)
    r = _generate(client, headers, event={"konusmacilar": [speaker(big)]})
    assert r.status_code in (400, 413, 422)


def test_mascot_images_whitelisted(client):  # noqa: F811
    names = client.get("/api/mascots").json()["images"]
    assert "icarus.webp" in names and "group.webp" not in names
    r = client.get(f"/static/img/{names[0]}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    assert r.headers["cache-control"].startswith("no-store")
    for bad in ("/static/img/..%2f..%2fmain.py", "/static/img/x.webp", "/static/img/.env"):
        assert client.get(bad).status_code == 404


def test_poster_only_added_when_afis_is_var(client, monkeypatch):  # noqa: F811
    from pypdf import PdfReader
    from test_dilekce import blank_pdf

    from app import dilekce, service

    monkeypatch.setattr(service, "pdf_available", lambda _enabled: True)
    monkeypatch.setattr(dilekce, "docx_to_pdf", lambda docs: {k: blank_pdf(2) for k in docs})
    headers = login(client)
    afis = {"filename": "afis.pdf", "content_b64": base64.b64encode(blank_pdf(1)).decode()}
    pages = {}
    for var in (True, False):
        r = _generate(
            client, headers, output="dilekce_pdf", event={"afis": var, "afis_dosya": afis}
        )
        assert r.status_code == 200
        pages[var] = len(PdfReader(__import__("io").BytesIO(r.content)).pages)
    assert pages == {True: 3, False: 2}


def test_word_dilekce_contains_attachments(client):  # noqa: F811
    """Word dilekçe: her ek kendi sayfasında EK-n başlığıyla; görsel CV ve afiş gömülür."""
    from test_dilekce import blank_pdf, png_bytes

    headers = login(client)
    img = speaker(png_bytes(), name="Dr. Görsel")
    img["cv"]["filename"] = "cv.png"
    poster = {"filename": "afis.pdf", "content_b64": base64.b64encode(blank_pdf(1)).decode()}
    r = _generate(client, headers, output="dilekce_docx", event={
        "konusmacilar": [img, speaker(blank_pdf(1), name="Prof. PDF")],
        "afis": True, "afis_dosya": poster,
    })
    assert r.status_code == 200
    doc = open_docx(r.content)
    assert len(doc.sections) == 2 + 3
    texts = [p.text for p in doc.paragraphs]
    assert "EK-1: Konuşmacı özgeçmişi – Dr. Görsel" in texts
    assert "EK-2: Konuşmacı özgeçmişi – Prof. PDF" in texts
    assert "EK-3: Etkinlik afişi" in texts
    assert len(doc.inline_shapes) == 1
