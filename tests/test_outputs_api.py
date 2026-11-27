"""Single-file downloads (Word/PDF), speaker CVs in the zip and mascot images."""

import base64
import io
import zipfile

import pytest
from helpers import INFO_TEMPLATE, open_docx
from test_api import _generate, client, login  # noqa: F401  (client fixture)

PDF_BYTES = b"%PDF-1.4\n% sahte cv\n"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def speaker(cv: bytes | None = None, name: str = "Dr. Dış Konuşmacı", filename="cv.pdf", **kw):
    d = {"unvan_ad": name, "gorev_kurum": "Örnek Şirketi", "iletisim": "dis@example.com"}
    if cv is not None:
        d["cv"] = {"filename": filename, "content_b64": b64(cv)}
    d.update(kw)
    return d


@pytest.mark.parametrize(
    ("output", "filename"),
    [
        ("bilgilendirme_docx", "Etkinlik-Bilgilendirme-Formu.docx"),
        ("imza_docx", "Etkinlik-Imza-Formu.docx"),
    ],
)
def test_single_docx_outputs(client, output, filename):  # noqa: F811
    headers = login(client)
    r = _generate(client, headers, output=output)
    assert r.status_code == 200
    assert "wordprocessingml" in r.headers["content-type"]
    assert f'filename="{filename}"' in r.headers["content-disposition"]
    assert r.headers["cache-control"].startswith("no-store")
    open_docx(r.content)  # geçerli bir Word belgesi


def test_pdf_output_without_libreoffice(client, monkeypatch):  # noqa: F811
    from app import service

    monkeypatch.setattr(service, "soffice_path", lambda: None)
    headers = login(client)
    r = _generate(client, headers, output="bilgilendirme_pdf")
    assert r.status_code == 409
    assert "PDF" in r.json()["detail"]


def test_unknown_output_rejected(client):  # noqa: F811
    headers = login(client)
    assert _generate(client, headers, output="../../etc/passwd").status_code == 422


def test_cvs_added_to_zip_with_server_side_names(client):  # noqa: F811
    headers = login(client)
    speakers = [
        speaker(PDF_BYTES, filename="../../evil.exe"),
        speaker(PNG_BYTES, name="Prof. Dr. İkinci Kişi", filename="ss.png"),
        speaker(INFO_TEMPLATE, name="Üçüncü", filename="cv.docx"),
        speaker(None, name="Doç. Dr. Ege Mensubu", ege_mensubu=True),
    ]
    r = _generate(client, headers, event={"konusmacilar": speakers})
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert "Ozgecmisler/01-dr-dis-konusmaci.pdf" in names
    assert "Ozgecmisler/02-prof-dr-ikinci-kisi.png" in names
    assert "Ozgecmisler/03-ucuncu.docx" in names
    assert not any("evil" in n or ".." in n for n in names)
    assert z.read("Ozgecmisler/01-dr-dis-konusmaci.pdf") == PDF_BYTES


@pytest.mark.parametrize(
    "data",
    [b"MZ\x90\x00 exe", b"<html><script>alert(1)</script>", b"PK\x03\x04 not a docx", b""],
)
def test_invalid_cv_rejected(client, data):  # noqa: F811
    headers = login(client)
    r = _generate(client, headers, event={"konusmacilar": [speaker(data)]})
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
