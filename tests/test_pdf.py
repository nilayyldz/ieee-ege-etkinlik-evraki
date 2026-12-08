"""Render with LibreOffice and check page counts (skipped when LibreOffice is absent)."""

import re

import pytest
from fakes import fake_participants, participants_csv
from helpers import INFO_TEMPLATE, SIGN_TEMPLATE, event_dict

from app.csv_import import parse_csv
from app.fill_info_form import fill_info_form
from app.fill_signature_form import fill_signature_form
from app.models import EventForm
from app.pdf import docx_to_pdf, soffice_path

pytestmark = pytest.mark.skipif(soffice_path() is None, reason="LibreOffice kurulu değil")


def page_count(pdf: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page(?![s\w])", pdf))


LONG_PURPOSE = " ".join(["Etkinlik kapsamında atölyeler ve paneller düzenlenecektir."] * 8)


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"gozetmen_var": True},
        {
            "gozetmen_var": True,
            "gozetmen": {"ad_soyad": "Deneme Gözetmen", "telefon": "+90 500 000 00 77"},
            "amac": LONG_PURPOSE,
            "konusmacilar": [
                {
                    "unvan_ad": f"Prof. Dr. Konuşmacı {i}",
                    "gorev_kurum": "Örnek Üniversitesi",
                    "iletisim": f"k{i}@example.com",
                }
                for i in range(3)
            ],
            "yk_index": 1,
        },
    ],
)
def test_info_form_is_single_page(club, overrides):
    ev = EventForm(**event_dict(**overrides))
    pdf = docx_to_pdf({"info": fill_info_form(INFO_TEMPLATE, ev, club)})["info"]
    assert page_count(pdf) == 1


# Tek, kesintisiz tablo: 1. sayfada başlık + ~15 satır, sonraki sayfalarda ~19 satır.
# Word ve LibreOffice satır yüksekliğini biraz farklı hesaplayabildiği için büyük
# listelerde ±1 sayfa tolerans bırakılır.
@pytest.mark.parametrize(("n", "low", "high"), [(0, 2, 2), (30, 2, 2), (35, 3, 3), (120, 6, 8)])
def test_signature_form_pages(club, n, low, high):
    people = parse_csv(participants_csv(fake_participants(n))).participants if n else []
    doc = fill_signature_form(SIGN_TEMPLATE, EventForm(**event_dict()), club, people)
    pdf = docx_to_pdf({"sign": doc})["sign"]
    assert low <= page_count(pdf) <= high


def test_temp_files_removed(club, monkeypatch, tmp_path):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    ev = EventForm(**event_dict())
    docx_to_pdf({"info": fill_info_form(INFO_TEMPLATE, ev, club)})
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(("n", "pages"), [(0, 3), (35, 4)])
def test_dilekce_pages(club, n, pages):
    from app.dilekce import merge_docx

    people = parse_csv(participants_csv(fake_participants(n))).participants if n else []
    ev = EventForm(**event_dict(gozetmen_var=True))
    merged = merge_docx(
        fill_info_form(INFO_TEMPLATE, ev, club),
        fill_signature_form(SIGN_TEMPLATE, ev, club, people),
    )
    pdf = docx_to_pdf({"d": merged})["d"]
    # 1 sayfa bilgilendirme + kesintisiz katılım tablosu
    assert page_count(pdf) == pages


def test_example_csv_sorted_fits_expected_pages(club):
    """35 participants (some wrapped cells): continuous table on 3 pages, no extra page."""
    from pathlib import Path as _P

    from app.dilekce import merge_docx

    root = _P(__file__).resolve().parent.parent
    csv = (root / "examples" / "katilimcilar.example.csv").read_bytes()
    people = parse_csv(csv, sort_by_name=True).participants
    ev = EventForm(**event_dict(gozetmen_var=True))
    sign = fill_signature_form(SIGN_TEMPLATE, ev, club, people)
    merged = merge_docx(fill_info_form(INFO_TEMPLATE, ev, club), sign)
    pdfs = docx_to_pdf({"sign": sign, "dilekce": merged})
    assert page_count(pdfs["sign"]) == 3
    assert page_count(pdfs["dilekce"]) == 4
