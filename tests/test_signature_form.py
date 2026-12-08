import pytest
from docx.oxml.ns import qn
from fakes import fake_participants, participants_csv
from helpers import SIGN_TEMPLATE, cell_obj, cell_text, event_dict, open_docx

from app.csv_import import parse_csv
from app.fill_signature_form import MIN_ROWS, fill_signature_form
from app.models import EventForm


def build(club, n: int, **kw):
    people = parse_csv(participants_csv(fake_participants(n))).participants if n else []
    out = fill_signature_form(SIGN_TEMPLATE, EventForm(**event_dict(**kw)), club, people)
    return people, open_docx(out)


def participant_tables(doc):
    return [t for t in doc.tables if cell_text(t, 0, 0) == "SIRA"]


def data_rows(doc):
    """(sıra, öğrenci no, tc, ad, bölüm, tel) for every participant row."""
    rows = []
    for t in participant_tables(doc):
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
def test_one_continuous_table_with_running_numbers(club, n):
    people, doc = build(club, n)
    assert len(participant_tables(doc)) == 1  # tek tablo: üst üste binme yok
    rows = data_rows(doc)
    expected = max(MIN_ROWS, n)
    assert [int(r[0]) for r in rows] == list(range(1, expected + 1))
    for i, p in enumerate(people):
        assert rows[i][1:] == (p.ogrenci_no, p.tc, p.ad_soyad, p.bolum, p.telefon)
    for r in rows[n:]:
        assert r[1:] == ("",) * 5
    # Sayfa başlığı (T.C., üniversite, form adı) yalnızca bir kez
    titles = [p for p in doc.paragraphs if p.text.endswith("ETKİNLİK KATILIM FORMU")]
    assert len(titles) == 1
    assert not doc.element.body.findall(f".//{qn('w:pageBreakBefore')}")
    notes = [p for p in doc.paragraphs if p.text.startswith("Katılımcı listesi")]
    assert len(notes) == 1


def test_header_row_repeats_and_rows_do_not_split(club):
    _, doc = build(club, 40)
    t = participant_tables(doc)[0]
    header_pr = t.rows[0]._tr.find(qn("w:trPr"))
    assert header_pr.find(qn("w:tblHeader")) is not None
    for row in t.rows[1:]:
        trpr = row._tr.find(qn("w:trPr"))
        assert trpr.find(qn("w:cantSplit")) is not None
        names = [c.tag.split("}")[-1] for c in trpr]
        assert names.index("cantSplit") < names.index("trHeight")  # şema sırası


def test_no_csv_headers_kept(club):
    _, doc = build(club, 0)
    t = participant_tables(doc)[0]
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
            rb.font.bold,
            rb.font.size,
            rb.font.name,
        )
    title_b = template.paragraphs[2].runs[0]
    title_a = doc.paragraphs[2].runs[0]
    assert (title_a.font.bold, title_a.font.size) == (title_b.font.bold, title_b.font.size)


def test_all_data_cells_same_style(club):
    _, doc = build(club, 3)
    t = participant_tables(doc)[0]
    styles = set()
    for r in range(1, 4):
        for c in range(6):
            cell = cell_obj(t, r, c)
            assert cell._tc.tcPr.find(qn("w:vAlign")).get(qn("w:val")) == "center"
            for run in cell.paragraphs[0].runs:
                styles.add((run.font.name, run.font.size.pt, bool(run.font.bold)))
    assert styles == {("Times New Roman", 9.0, False)}


def test_signature_column_left_blank(club):
    _, doc = build(club, 3)
    t = participant_tables(doc)[0]
    for r in range(1, 4):
        assert cell_text(t, r, 6) == ""
