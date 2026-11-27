"""Logging redaction: TC numbers and phone numbers never reach the logs.

Two layers:
* ``PiiRedactingFilter`` rewrites the record message (with args merged in),
* ``RedactingFormatter`` redacts the final formatted line, including tracebacks.
"""

from __future__ import annotations

import logging
import re

# Herhangi bir 11 haneli sayı (TC algoritmasına uysun uymasın) maskelenir.
TC_RE = re.compile(r"(?<!\d)\d{11}(?!\d)")
# Türkiye telefonları: +90 / 0 önekli veya öneksiz, boşluk/nokta/tire/parantezli.
PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?\s*90[\s.\-]*)?\(?0?\s*[2-5]\d{2}\)?[\s.\-]*\d{3}[\s.\-]*\d{2}[\s.\-]*\d{2}(?!\d)"
)

TC_MASK = "[TC-MASKELİ]"
PHONE_MASK = "[TEL-MASKELİ]"


def redact(text: str) -> str:
    text = TC_RE.sub(TC_MASK, text)
    return PHONE_RE.sub(PHONE_MASK, text)


class PiiRedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        record.msg = redact(message)
        record.args = None
        return True


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))

    def formatException(self, ei) -> str:
        return redact(super().formatException(ei))


LOGGER_NAMES = ("", "app", "uvicorn", "uvicorn.error", "uvicorn.access", "fastapi")


def install(level: int = logging.INFO) -> None:
    """Attach redaction to the root/uvicorn handlers (idempotent)."""
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler()
        root.addHandler(handler)
    root.setLevel(level)
    fmt = "%(asctime)s %(levelname)s %(name)s: %(message)s"
    for name in LOGGER_NAMES:
        logger = logging.getLogger(name)
        if not any(isinstance(f, PiiRedactingFilter) for f in logger.filters):
            logger.addFilter(PiiRedactingFilter())
        for h in logger.handlers:
            if not isinstance(h.formatter, RedactingFormatter):
                h.setFormatter(RedactingFormatter(fmt))
            if not any(isinstance(f, PiiRedactingFilter) for f in h.filters):
                h.addFilter(PiiRedactingFilter())
