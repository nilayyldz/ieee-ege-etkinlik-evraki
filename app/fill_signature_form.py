"""Fill the "Etkinlik İmza (Katılım) Formu" template.

Template body: P0 date, P1 "EGE ÜNİVERSİTESİ", P2 club title, T0 event name/place,
P3 "KATILIMCILAR", T1 (rows 1–15), P4, T2 (rows "15"–30), P5 notes.

The two participant tables are merged into ONE continuous table: the page header (T.C.,
university, club title, event table) appears once, numbering runs without gaps, the
column-title row repeats on every new page and the footer note comes once at the end.
At least 30 rows are printed; more rows are added for larger lists.
"""

from __future__ import annotations

import copy

from docx.document import Document as DocxDocument
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.table import Table, _Row

from app import docx_utils as du
from app.config_loader import ClubConfig
from app.csv_import import Participant
from app.models import EventForm
from app.text_tr import format_date, format_time

DATE_PLACEHOLDER = "..../…./202.."
MIN_ROWS = 30
NAME_COL = 3  # ADI SOYADI
COLS = ("ogrenci_no", "tc", "ad_soyad", "bolum", "telefon")
DATA_FONT_NAME = "Times New Roman"
DATA_FONT_SIZE = 9

# w:trPr alt öğelerinin şemadaki sırası (Word sırayı önemser)
_TRPR_ORDER = [
    "cnfStyle", "divId", "gridBefore", "gridAfter", "wBefore", "wAfter", "cantSplit",
    "trHeight", "tblHeader", "tblCellSpacing", "jc", "hidden",
]


def _place_and_time(event: EventForm) -> str:
    start, end = event.baslama_tarihi, event.end_date
    when = format_date(start) if start == end else f"{format_date(start)} – {format_date(end)}"
    if event.baslama_saati and event.bitis_saati:
        when += f", {format_time(event.baslama_saati)}–{format_time(event.bitis_saati)}"
    elif event.baslama_saati:
        when += f", {format_time(event.baslama_saati)}"
    return f"{event.yer} / {when}"


def _event_title(event: EventForm) -> str:
    title = f"''{event.etkinlik_adi}''"
    return f"{title} ({event.etkinlik_turu})" if event.etkinlik_turu else title


def _set_row_flag(tr, name: str) -> None:
    """Add an empty flag element (cantSplit / tblHeader) to w:trPr in schema order."""
    trpr = tr.find(qn("w:trPr"))
    if trpr is None:
        trpr = OxmlElement("w:trPr")
        tr.insert(0, trpr)
    if trpr.find(qn(f"w:{name}")) is not None:
        return
    flag = OxmlElement(f"w:{name}")
    later = _TRPR_ORDER[_TRPR_ORDER.index(name) + 1:]
    for child in trpr:
        if child.tag.split("}")[-1] in later:
            child.addprevious(flag)
            return
    trpr.append(flag)


def _merge_participant_tables(doc: DocxDocument) -> Table:
    """Remove the second participant table and the spacer before it; keep one table."""
    t1, t2 = doc.tables[1], doc.tables[2]
    spacer = t1._tbl.getnext()
    if spacer is not None and spacer.tag == qn("w:p") and du.is_empty_paragraph(spacer):
        spacer.getparent().remove(spacer)
    t2._tbl.getparent().remove(t2._tbl)
    return t1


def _drop_signature_column(t: Table) -> None:
    """Remove the last (İMZA) column; its width goes to ADI SOYADI so the table stays full width."""
    grid = t._tbl.tblGrid
    cols = grid.findall(qn("w:gridCol"))
    extra = int(cols[-1].get(qn("w:w")))
    grid.remove(cols[-1])
    cols[NAME_COL].set(qn("w:w"), str(int(cols[NAME_COL].get(qn("w:w"))) + extra))
    for row in t.rows:
        tcs = row._tr.tc_lst
        row._tr.remove(tcs[-1])
        tcw = tcs[NAME_COL].tcPr.find(qn("w:tcW"))
        if tcw is not None:
            tcw.set(qn("w:w"), str(int(tcw.get(qn("w:w"))) + extra))


def _fill_table(t: Table, participants: list[Participant]) -> None:
    _drop_signature_column(t)
    header, template_row = t.rows[0], t.rows[1]
    _set_row_flag(header._tr, "tblHeader")  # sütun başlıkları her sayfada tekrarlanır
    pristine = copy.deepcopy(template_row._tr)
    for row in list(t.rows[1:]):
        t._tbl.remove(row._tr)

    for i in range(max(MIN_ROWS, len(participants))):
        tr = copy.deepcopy(pristine)
        _set_row_flag(tr, "cantSplit")  # bir satır iki sayfaya bölünmez
        t._tbl.append(tr)
        cells = du.row_cells(_Row(tr, t))
        du.set_cell_text(cells[0], str(i + 1))
        person = participants[i] if i < len(participants) else None
        for c, attr in zip(cells[1:6], COLS, strict=True):
            du.set_cell_text(c, getattr(person, attr) if person else "")
        for c in cells:
            du.center_vertically(c)
            # 9 pt: iki satıra kayan değerler şablonun asgari satır yüksekliğini aşmaz
            du.style_runs(c.paragraphs, font=DATA_FONT_NAME, size_pt=DATA_FONT_SIZE, bold=False)


def fill_signature_form(
    template: bytes,
    event: EventForm,
    club: ClubConfig,
    participants: list[Participant],
) -> bytes:
    doc: DocxDocument = du.load(template)
    paragraphs = doc.paragraphs

    du.replace_in_runs(paragraphs[0], DATE_PLACEHOLDER, format_date(event.dilekce_tarihi))
    du.set_paragraph_text(paragraphs[2], f"{club.title_name} ETKİNLİK KATILIM FORMU")
    t0 = doc.tables[0]
    du.set_cell_text(du.cell(t0, 0, 1), _event_title(event))
    du.set_cell_text(du.cell(t0, 1, 1), _place_and_time(event))

    _fill_table(_merge_participant_tables(doc), participants)
    return du.save(doc)
