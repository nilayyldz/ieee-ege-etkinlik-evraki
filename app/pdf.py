"""Optional DOCX → PDF conversion with LibreOffice.

The documents contain personal data, so they are written to a private temporary
directory (mode 0700) that is always removed in ``finally``. Each conversion uses its
own LibreOffice profile so concurrent conversions do not interfere.
"""

from __future__ import annotations

import logging
import shutil

# subprocess yalnızca LibreOffice'i sabit bir argüman listesiyle, shell olmadan çağırır.
import subprocess  # nosec B404
import tempfile
import threading
from pathlib import Path

logger = logging.getLogger("app.pdf")

_SLOTS = threading.BoundedSemaphore(2)
TIMEOUT_SECONDS = 90


class PdfError(RuntimeError):
    pass


def soffice_path() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def docx_to_pdf(documents: dict[str, bytes], timeout: int = TIMEOUT_SECONDS) -> dict[str, bytes]:
    """Convert ``{"name": docx_bytes}`` to ``{"name": pdf_bytes}``.

    Names are internal constants (never user input).
    """
    exe = soffice_path()
    if exe is None:
        raise PdfError("LibreOffice bulunamadı.")
    with _SLOTS:
        tmp = Path(tempfile.mkdtemp(prefix="evrak-"))
        try:
            inputs = []
            for i, data in enumerate(documents.values()):
                path = tmp / f"doc{i}.docx"
                path.write_bytes(data)
                inputs.append(path)
            cmd = [
                exe,
                f"-env:UserInstallation={(tmp / 'profile').as_uri()}",
                "--headless", "--norestore", "--nologo", "--nolockcheck", "--nodefault",
                "--convert-to", "pdf", "--outdir", str(tmp),
                *[str(p) for p in inputs],
            ]
            try:
                # Argüman listesi + shell=False; dosya adları sabit (kullanıcı girdisi yok).
                subprocess.run(  # noqa: S603  # nosec B603
                    cmd, check=True, timeout=timeout,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            except (subprocess.SubprocessError, OSError) as exc:
                logger.warning("PDF dönüşümü başarısız: %s", type(exc).__name__)
                raise PdfError("PDF dönüşümü başarısız oldu.") from exc
            out: dict[str, bytes] = {}
            for name, src in zip(documents, inputs, strict=True):
                pdf = src.with_suffix(".pdf")
                if not pdf.exists():
                    raise PdfError("PDF dönüşümü başarısız oldu.")
                out[name] = pdf.read_bytes()
            return out
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
