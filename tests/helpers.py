from __future__ import annotations

import io
from datetime import date
from pathlib import Path

from docx import Document
from docx.table import _Cell

ROOT = Path(__file__).resolve().parent.parent
INFO_TEMPLATE = (ROOT / "templates" / "Etkinlik-Bilgilendirme-Formu dolu hali.docx").read_bytes()
SIGN_TEMPLATE = (ROOT / "templates" / "Etkinlik imza formu.docx").read_bytes()


def open_docx(data: bytes):
    return Document(io.BytesIO(data))


def cell_text(table, r: int, c: int) -> str:
    tc = table.rows[r]._tr.tc_lst[c]
    return "\n".join(p.text for p in _Cell(tc, table).paragraphs)


def cell_obj(table, r: int, c: int) -> _Cell:
    return _Cell(table.rows[r]._tr.tc_lst[c], table)


def event_dict(**overrides) -> dict:
    data = {
        "etkinlik_adi": "Yapay Zekâ Zirvesi",
        "etkinlik_turu": "Konferans",
        "il": "İzmir",
        "ilce": "Bornova",
        "kampus": "ici",
        "yer": "Mühendislik Fakültesi Konferans Salonu",
        "afis": True,
        "baslama_tarihi": date(2026, 12, 15).isoformat(),
        "baslama_saati": "09:00",
        "bitis_tarihi": date(2026, 12, 16).isoformat(),
        "bitis_saati": "17:00",
        "ulasim_konaklama": "Ulaşım ve konaklama yoktur.",
        "amac": "",
        "konusmacilar": [],
        "dilekce_tarihi": date(2026, 11, 28).isoformat(),
        "yk_index": 0,
        "gozetmen_var": False,
        "gozetmen": {},
    }
    data.update(overrides)
    return data
