"""Validation helpers for Turkish ID numbers and phone numbers."""

from __future__ import annotations

import re


def is_valid_tc(value: str) -> bool:
    """TC Kimlik No: 11 digits, first digit non-zero, two checksum digits."""
    if len(value) != 11 or not value.isdigit() or value[0] == "0":
        return False
    d = [int(c) for c in value]
    d10 = ((sum(d[0:9:2]) * 7) - sum(d[1:8:2])) % 10
    d11 = sum(d[:10]) % 10
    return d[9] == d10 and d[10] == d11


def normalize_phone(value: str) -> str | None:
    """Normalise a Turkish phone number to ``+90 XXX XXX XX XX``.

    Accepts ``05000000012``, ``500 000 00 12``, ``+90 (500) 000-00-12`` ...
    Returns ``None`` if the value is not a 10-digit national number.
    """
    digits = re.sub(r"\D", "", value)
    if digits.startswith("90") and len(digits) == 12:
        digits = digits[2:]
    elif digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "2345":
        return None
    return f"+90 {digits[0:3]} {digits[3:6]} {digits[6:8]} {digits[8:10]}"


def mask_tc(value: str) -> str:
    v = value.strip()
    if len(v) <= 4:
        return "*" * len(v)
    return v[:2] + "*" * (len(v) - 4) + v[-2:]


def mask_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value)
    if len(digits) < 4:
        return "*" * len(digits)
    return "*" * (len(digits) - 2) + digits[-2:]
