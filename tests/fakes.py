"""Fake-data generators for tests and examples. NEVER use real personal data.

* Fake TC numbers start with ``100000`` and pass the checksum.
* Fake phones are in the ``+90 500 000 00 XX`` range.
* Names come from Faker (``tr_TR``).
"""

from __future__ import annotations

import csv
import io
import random

from faker import Faker

FAKE_TC_PREFIX = "100000"


def fake_tc(rng: random.Random) -> str:
    body = FAKE_TC_PREFIX + "".join(str(rng.randint(0, 9)) for _ in range(3))
    d = [int(c) for c in body]
    d10 = ((sum(d[0:9:2]) * 7) - sum(d[1:8:2])) % 10
    d11 = (sum(d) + d10) % 10
    return f"{body}{d10}{d11}"


def fake_phone(i: int) -> str:
    return f"+90 500 000 00 {i % 100:02d}"


def make_faker(seed: int = 1234) -> Faker:
    fk = Faker("tr_TR")
    fk.seed_instance(seed)
    return fk


BOLUMLER = [
    "Mühendislik Fakültesi / Bilgisayar Mühendisliği",
    "Mühendislik Fakültesi / Elektrik-Elektronik Mühendisliği",
    "Fen Fakültesi / Fizik",
    "İletişim Fakültesi / Gazetecilik",
    "Tıp Fakültesi",
]


def fake_participants(n: int, seed: int = 1234) -> list[dict[str, str]]:
    fk = make_faker(seed)
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        rows.append(
            {
                # 0 ile başlar (geçerli TC olamaz); 01 öneki telefon desenine de benzemez
                "ogrenci_no": f"0117{7000000 + i:07d}",
                "tc": fake_tc(rng),
                "ad_soyad": f"{fk.first_name()} {fk.last_name()}",
                "bolum": rng.choice(BOLUMLER),
                "telefon": fake_phone(i),
            }
        )
    return rows


GOOGLE_FORMS_HEADERS = {
    "ogrenci_no": "Öğrenci Numaranız",
    "tc": "TC Kimlik Numaranız",
    "ad_soyad": "Adınız Soyadınız",
    "bolum": "Fakülte / Bölüm",
    "telefon": "Telefon Numaranız",
}


def participants_csv(
    rows: list[dict[str, str]],
    headers: dict[str, str] | None = None,
    extra_columns: bool = True,
    encoding: str = "utf-8",
    delimiter: str = ",",
) -> bytes:
    headers = headers or GOOGLE_FORMS_HEADERS
    buf = io.StringIO()
    cols = (["Zaman damgası"] if extra_columns else []) + list(headers.values())
    if extra_columns:
        cols.append("E-posta Adresi")
    w = csv.writer(buf, delimiter=delimiter)
    w.writerow(cols)
    for i, r in enumerate(rows):
        line = (["2026/11/20 10:00:00"] if extra_columns else []) + [r[k] for k in headers]
        if extra_columns:
            line.append(f"ornek{i}@example.com")
        w.writerow(line)
    return buf.getvalue().encode(encoding)


def fake_config_yaml(n_members: int = 5, seed: int = 99) -> str:
    fk = make_faker(seed)
    gorevler = [
        "YÖNETİM KURULU BAŞKANI",
        "YÖNETİM KURULU BAŞKAN YARDIMCISI",
        "YÖNETİM KURULU BAŞKAN YARDIMCISI",
        "YÖNETİM KURULU SAYMANI",
        "YÖNETİM KURULU ÜYESİ",
    ]
    lines = [
        'topluluk_adi: "IEEE EGE ÖĞRENCİ TOPLULUĞU"',
        "danisman:",
        f'  unvan_ad: "DOÇ. DR. {fk.first_name().upper()} {fk.last_name().upper()}"',
        f'  telefon: "{fake_phone(90)}"',
        "yonetim_kurulu:",
    ]
    for i in range(n_members):
        name = f"{fk.first_name()} {fk.last_name()}"
        lines.append(
            f'  - {{ ad: "{name}", gorev: "{gorevler[i % len(gorevler)]}", '
            f'telefon: "{fake_phone(91 + i)}" }}'
        )
    return "\n".join(lines) + "\n"
