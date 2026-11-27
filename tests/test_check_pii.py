import importlib.util
import random
from pathlib import Path

from fakes import fake_tc

_spec = importlib.util.spec_from_file_location(
    "check_pii", Path(__file__).resolve().parent.parent / "scripts" / "check_pii.py"
)
check_pii = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_pii)


def _real_looking_tc() -> str:
    """A checksum-valid TC outside the fake prefix (built at runtime, never stored)."""
    body = "234567891"
    d = [int(c) for c in body]
    d10 = ((sum(d[0:9:2]) * 7) - sum(d[1:8:2])) % 10
    d11 = (sum(d) + d10) % 10
    return f"{body}{d10}{d11}"


def test_detects_real_looking_tc():
    assert check_pii.scan("x.txt", f"no: {_real_looking_tc()}", [], set())


def test_allows_fake_tc_and_invalid_numbers():
    tc = fake_tc(random.Random(3))
    assert check_pii.scan("x.txt", f"{tc} 12345678901", [], set()) == []


def test_detects_mobile_numbers_but_allows_fake_range():
    assert check_pii.scan("x.txt", "tel: 0 5" + "41 234 56 78", [], set())
    assert check_pii.scan("x.txt", "+90 500 000 00 12 ve 0532.5323200", [], set()) == []


def test_detects_names_and_phones_from_private_config():
    names = [check_pii._tr_fold("AYŞE DENEME")]
    assert check_pii.scan("README.md", "Hazırlayan: Ayşe Deneme", names, set())
    assert check_pii.scan("LICENSE", "Ayşe Deneme", names, set()) == []
    private = "500" + "9998877"  # runtime-built, not a literal number
    assert check_pii.scan("a.md", private, [], {private})


def test_forbidden_files_blocked():
    assert check_pii.main(["config/yk.yaml"]) == 1
    assert check_pii.main([".env"]) == 1
    assert check_pii.main(["data/katilimcilar.csv"]) == 1
