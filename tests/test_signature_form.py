import pytest
from docx.oxml.ns import qn
from fakes import fake_participants, participants_csv
from helpers import SIGN_TEMPLATE, cell_obj, cell_text, event_dict, open_docx

from app.csv_import import parse_csv
from app.fill_signature_form import PER_BLOCK, fill_signature_form
from app.models import EventForm


def build(club, n: int, **kw):
    people = parse_csv(participants_csv(fake_participants(n))).participants if n else []
    out = fill_signature_form(SIGN_TEMPLATE, EventForm(**event_dict(**kw)), club, people)
    return people, open_docx(out)


def data_rows(doc):
    """(sıra, öğrenci no, tc, ad, bölüm, tel) for every participant table."""
    rows = []
    for t in doc.tables:
        if cell_text(t, 0, 0) != "SIRA":
            continue
        for r in range(1, len(t.rows)):
            rows.append(tuple(cell_text(t, r, c) for c in range(6)))
    return rows


def test_header_fields(club):
    _, doc = build(club, 0)
    assert doc.paragraphs[0].text.rstrip().endswith("28.11.2026")
    assert "202.." not in doc.paragraphs[0].text
    assert doc.paragraphs[2].text == "IEEE EGE ÖĞRENCİ TOPLULUĞU ETKİNLİK KATILIM FORMU"
    t0 = doc.tables[0]
    assert cell_text(t0, 0, 1) == "''Yapay Zekâ Zirvesi'' (Konferans)"
    assert cell_text(t0, 1, 1) == (
        "Mühendislik Fakültesi Konferans Salonu / 15.12.2026 – 16.12.2026, 09:00–17:00"
    )


def test_place_time_single_day_without_time(club):
    _, doc = build(club, 0, bitis_tarihi=None, baslama_saati=None, bitis_saati=None)
    assert cell_text(doc.tables[0], 1, 1) == "Mühendislik Fakültesi Konferans Salonu / 15.12.2026"


@pytest.mark.parametrize("n", [0, 1, 15, 30, 31, 120])
def test_participant_counts_and_numbering(club, n):
    people, doc = build(club, n)
    rows = data_rows(doc)
    blocks = max(1, -(-n // PER_BLOCK))
    assert len(rows) == blocks * PER_BLOCK
    assert [int(r[0]) for r in rows] == list(range(1, blocks * PER_BLOCK + 1))
    for i, p in enumerate(people):
        assert rows[i][1:] == (p.ogrenci_no, p.tc, p.ad_soyad, p.bolum, p.telefon)
    for r in rows[n:]:
        assert r[1:] == ("",) * 5
    # Her blok kendi başlığıyla gelir, ek bloklar yeni sayfada başlar
    titles = [p for p in doc.paragraphs if p.text.endswith("ETKİNLİK KATILIM FORMU")]
    assert len(titles) == blocks
    breaks = doc.element.body.findall(f".//{qn('w:pageBreakBefore')}")
    assert len(breaks) == blocks - 1


def test_duplicate_15_fixed(club):
    _, doc = build(club, 0)
    numbers = [r[0] for r in data_rows(doc)]
    assert numbers.count("15") == 1
    assert len(doc.tables[2].rows) == 16  # başlık + 16..30


def test_no_csv_headers_kept(club):
    _, doc = build(club, 0)
    for t in doc.tables[1:]:
        assert cell_text(t, 0, 0) == "SIRA"
        assert cell_text(t, 0, 3) == "ADI SOYADI"
        assert cell_text(t, 0, 6) == "İMZA"


def test_formatting_of_headers_preserved(club):
    template = open_docx(SIGN_TEMPLATE)
    _, doc = build(club, 5)
    for c in range(7):
        rb = cell_obj(template.tables[1], 0, c).paragraphs[0].runs[0]
        ra = cell_obj(doc.tables[1], 0, c).paragraphs[0].runs[0]
        assert (ra.font.bold, ra.font.size, ra.font.name) == (
            rb.font.bold, rb.font.size, rb.font.name
        )
    title_b = template.paragraphs[2].runs[0]
    title_a = doc.paragraphs[2].runs[0]
    assert (title_a.font.bold, title_a.font.size) == (title_b.font.bold, title_b.font.size)


def test_signature_column_left_blank(club):
    _, doc = build(club, 3)
    t = doc.tables[1]
    for r in range(1, 4):
        assert cell_text(t, r, 6) == ""


def test_spacer_between_tables_is_tiny(club):
    """Footer note must not be pushed to its own page by the empty spacer paragraph."""
    _, doc = build(club, 31)
    for t in [t for t in doc.tables if cell_text(t, 0, 0) == "SIRA"][::2]:
        spacer = t._tbl.getnext()
        assert spacer.tag == qn("w:p")
        spacing = spacer.find(qn("w:pPr")).find(qn("w:spacing"))
        assert spacing.get(qn("w:line")) == "20" and spacing.get(qn("w:lineRule")) == "exact"
