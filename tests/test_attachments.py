import base64
import io
import zipfile

import pytest
from helpers import INFO_TEMPLATE

from app.attachments import (
    AttachmentError,
    collect_cvs,
    decode_attachment,
    detect_type,
    safe_slug,
)
from app.models import Attachment, Speaker


@pytest.mark.parametrize(
    ("data", "ext"),
    [
        (b"%PDF-1.7 ...", "pdf"),
        (b"\x89PNG\r\n\x1a\n....", "png"),
        (b"\xff\xd8\xff\xe0....", "jpg"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "webp"),
        (b"\x00\x00\x00\x18ftypheic....", "heic"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1....", "doc"),
        (INFO_TEMPLATE, "docx"),
        (b"MZ\x90\x00", None),
        (b"<svg onload=alert(1)>", None),
        (b"PK\x03\x04garbage", None),
    ],
)
def test_detect_type(data, ext):
    assert detect_type(data) == ext


def test_zip_without_word_document_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("payload.txt", "x" * 1000)
    assert detect_type(buf.getvalue()) is None


def test_docx_with_too_many_entries_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "<x/>")
        for i in range(600):
            z.writestr(f"f{i}", "")
    assert detect_type(buf.getvalue()) is None


def test_extension_from_content_not_filename():
    att = Attachment(filename="cv.docx", content_b64=base64.b64encode(b"%PDF-1.4").decode())
    assert decode_attachment(att) == (b"%PDF-1.4", "pdf")


def test_bad_base64():
    with pytest.raises(AttachmentError):
        decode_attachment(Attachment(filename="a.pdf", content_b64="***"))


@pytest.mark.parametrize(
    ("text", "slug"),
    [
        ("Prof. Dr. Şükrü Çağlayan", "prof-dr-sukru-caglayan"),
        ("../../etc", "etc"),
        ("", "konusmaci"),
    ],
)
def test_safe_slug(text, slug):
    assert safe_slug(text) == slug


def test_collect_warns_for_missing_external_cv():
    speakers = [Speaker(unvan_ad="Dış"), Speaker(unvan_ad="İç", ege_mensubu=True)]
    files, warnings = collect_cvs(speakers)
    assert files == []
    assert warnings == ["1. konuşmacı için özgeçmiş eklenmedi."]


def test_total_size_limit():
    one = base64.b64encode(b"%PDF-" + b"0" * (4 * 1024 * 1024)).decode()
    speakers = [
        Speaker(unvan_ad=f"K{i}", cv=Attachment(filename="a.pdf", content_b64=one))
        for i in range(4)
    ]
    with pytest.raises(AttachmentError):
        collect_cvs(speakers)
