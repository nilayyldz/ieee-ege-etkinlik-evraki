#!/usr/bin/env python3
"""Pre-commit guard: block commits that contain personal data.

Detects
  * 11-digit numbers that pass the Turkish ID (TC Kimlik No) checksum,
  * Turkish mobile phone numbers,
  * names / phone numbers listed in the local (git-ignored) ``config/yk.yaml``,
  * forbidden files (``config/yk.yaml``, ``.env``, CSV outside ``examples/``).

Allowed on purpose (documented fake ranges):
  * fake TC numbers starting with ``100000``,
  * fake phones ``+90 500 000 00 XX``,
  * the template placeholder ``0532.5323200``.

Usage: ``python scripts/check_pii.py FILE...`` or ``python scripts/check_pii.py --all``.
Only the standard library is used so the hook runs with any Python.
"""

from __future__ import annotations

import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

TC_RE = re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)")
PHONE_RE = re.compile(
    r"(?<![\d])(?:\+?90[\s.\-]*)?\(?0?\s*(5\d{2})\)?[\s.\-]*(\d{3})[\s.\-]*(\d{2})[\s.\-]*(\d{2})(?!\d)"
)
FAKE_TC_PREFIX = "100000"
ALLOWED_PHONE_LITERALS = {"0532.5323200"}
FORBIDDEN_FILES = {"config/yk.yaml", ".env"}
NAME_CHECK_EXEMPT = {"LICENSE"}  # telif sahibinin adı burada bilinçli olarak yer alır
BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".pdf", ".zip", ".woff", ".woff2",
}


def tc_checksum_ok(s: str) -> bool:
    if len(s) != 11 or not s.isdigit() or s[0] == "0":
        return False
    d = [int(c) for c in s]
    d10 = ((sum(d[0:9:2]) * 7) - sum(d[1:8:2])) % 10
    d11 = sum(d[:10]) % 10
    return d[9] == d10 and d[10] == d11


def _tr_fold(s: str) -> str:
    s = s.replace("I", "ı").replace("İ", "i").lower()
    return " ".join(s.split())


def load_private_values() -> tuple[list[str], set[str]]:
    """Names and phone digits from the local config/yk.yaml (if it exists)."""
    path = ROOT / "config" / "yk.yaml"
    names: list[str] = []
    phones: set[str] = set()
    if not path.exists():
        return names, phones
    text = path.read_text(encoding="utf-8")
    for key, value in re.findall(r"\b(ad|unvan_ad|telefon)\s*:\s*\"([^\"]+)\"", text):
        if key == "telefon":
            digits = re.sub(r"\D", "", value)[-10:]
            if digits:
                phones.add(digits)
        else:
            # Unvanları (DOÇ. DR. ...) at, yalnızca ad soyad kalsın
            words = [w for w in value.split() if not w.endswith(".")]
            if len(words) >= 2:
                names.append(_tr_fold(" ".join(words)))
    return names, phones


def read_text(path: Path) -> str | None:
    if path.suffix.lower() in BINARY_SUFFIXES:
        return None
    if path.suffix.lower() == ".docx":
        try:
            with zipfile.ZipFile(path) as z:
                xml = z.read("word/document.xml").decode("utf-8", "replace")
        except (zipfile.BadZipFile, KeyError, OSError):
            return None
        return re.sub(r"<[^>]+>", "", xml)
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data[:4096]:
        return None
    return data.decode("utf-8", "replace")


def scan(rel: str, text: str, names: list[str], phones: set[str]) -> list[str]:
    problems: list[str] = []
    for m in TC_RE.finditer(text):
        num = m.group(0)
        if tc_checksum_ok(num) and not num.startswith(FAKE_TC_PREFIX):
            problems.append(f"{rel}: TC kimlik no deseni (…{num[-2:]})")
    for m in PHONE_RE.finditer(text):
        literal = m.group(0).strip()
        digits = "".join(m.groups())
        if literal in ALLOWED_PHONE_LITERALS or digits.startswith("5000000"):
            continue
        problems.append(f"{rel}: telefon numarası deseni (…{digits[-2:]})")
    if phones:
        all_digits = re.sub(r"\D", "", text)
        for p in phones:
            if p in all_digits:
                problems.append(f"{rel}: yk.yaml'daki bir telefon numarası")
    if names and rel not in NAME_CHECK_EXEMPT:
        folded = _tr_fold(text)
        for n in names:
            if n in folded:
                problems.append(f"{rel}: yk.yaml'daki bir isim")
    return problems


def staged_or_all(argv: list[str]) -> list[str]:
    if argv and argv[0] == "--all":
        out = subprocess.run(
            ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout
        return [line for line in out.splitlines() if line]
    return argv


def main(argv: list[str]) -> int:
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    files = staged_or_all(argv)
    names, phones = load_private_values()
    problems: list[str] = []
    for rel in files:
        rel = rel.replace("\\", "/")
        if rel in FORBIDDEN_FILES or (rel.endswith(".csv") and not rel.startswith("examples/")):
            problems.append(f"{rel}: bu dosya commit'lenemez (kişisel veri)")
            continue
        if rel == "scripts/check_pii.py":
            continue
        text = read_text(ROOT / rel)
        if text is not None:
            problems.extend(scan(rel, text, names, phones))
    if problems:
        print("Kişisel veri şüphesi — commit engellendi:", file=sys.stderr)
        for p in sorted(set(problems)):
            print(f"  - {p}", file=sys.stderr)
        print("Sahte veri aralıkları için CLAUDE.md'ye bakın.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
