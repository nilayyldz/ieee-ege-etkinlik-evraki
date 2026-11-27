"""PDF temp-dir cleanup runs even when LibreOffice fails (no LibreOffice needed)."""

import subprocess

import pytest

from app import pdf


def test_tempdir_removed_on_failure(monkeypatch, tmp_path):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(pdf, "soffice_path", lambda: "soffice-yok")

    def fail(*_a, **_k):
        raise subprocess.TimeoutExpired("soffice", 1)

    monkeypatch.setattr(pdf.subprocess, "run", fail)
    with pytest.raises(pdf.PdfError):
        pdf.docx_to_pdf({"a": b"PK\x03\x04 gizli"})
    assert list(tmp_path.iterdir()) == []


def test_missing_libreoffice(monkeypatch):
    monkeypatch.setattr(pdf, "soffice_path", lambda: None)
    with pytest.raises(pdf.PdfError):
        pdf.docx_to_pdf({"a": b""})
