"""Fill the "Etkinlik İmza (Katılım) Formu" template.

Template body: P0 date, P1 "EGE ÜNİVERSİTESİ", P2 club title, T0 event name/place,
P3 "KATILIMCILAR", T1 rows 1–15, P4, T2 rows "15"–30 (the duplicated 15 is removed so
T2 holds 16–30), P5 notes. One copy of this block holds 30 participants; for more, the
block is repeated (starting on a new page) with continuous numbering.
"""

from __future__ import annotations

import copy

from docx.document import Document as DocxDocument
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.table import Table

from app import docx_utils as du
from app.config_loader import ClubConfig
from app.csv_import import Participant
from app.models import EventForm
from app.text_tr import format_date, format_time

DATE_PLACEHOLDER = "..../…./202.."
PER_BLOCK = 30
PER_TABLE = 15
COLS = ("ogrenci_no", "tc", "ad_soyad", "bolum", "telefon")
DATA_FONT = Pt(9)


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


def _fix_second_table(t: Table) -> None:
    """Remove the duplicated "15" row so the table holds 16–30."""
    rows = t.rows
    if len(rows) == PER_TABLE + 2:
        t._tbl.remove(rows[1]._tr)


def _shrink_spacer(first_table) -> None:
    """Make the empty paragraph between the two participant tables ~1 pt tall.

    The second table plus the footer note fill the page almost exactly; one wrapped
    cell made LibreOffice push the note onto a page of its own. The spacer is invisible,
    so shrinking it frees ~12 pt without changing the layout.
    """
    p = first_table.getnext()
    if p is None or p.tag != qn("w:p") or not du.is_empty_paragraph(p):
        return
    ppr = p.find(qn("w:pPr"))
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        p.insert(0, ppr)
    spacing = OxmlElement("w:spacing")
    for k, v in (("w:before", "0"), ("w:after", "0"), ("w:line", "20"), ("w:lineRule", "exact")):
        spacing.set(qn(k), v)
    rpr = OxmlElement("w:rPr")
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), "2")
    rpr.append(sz)
    ppr.append(spacing)
    ppr.append(rpr)


def _fill_rows(t: Table, start_no: int, people: list[Participant | None]) -> None:
    for i, row in enumerate(t.rows[1:]):
        cells = du.row_cells(row)
        du.set_cell_text(cells[0], str(start_no + i))
        person = people[i] if i < len(people) else None
        if person is None:
            continue
        for c, attr in zip(cells[1:6], COLS, strict=True):
            du.set_cell_text(c, getattr(person, attr))
            # 9 pt: two-line values stay within the template's minimum row height, so
            # 15 rows keep fitting on one page.
            for r in c.paragraphs[0].runs:
                r.font.size = DATA_FONT


def fill_signature_form(
    template: bytes,
    event: EventForm,
    club: ClubConfig,
    participants: list[Participant],
) -> bytes:
    doc: DocxDocument = du.load(template)
    body = doc.element.body
    paragraphs = doc.paragraphs

    du.replace_in_runs(paragraphs[0], DATE_PLACEHOLDER, format_date(event.dilekce_tarihi))
    du.set_paragraph_text(paragraphs[2], f"{club.title_name} ETKİNLİK KATILIM FORMU")
    t0 = doc.tables[0]
    du.set_cell_text(du.cell(t0, 0, 1), _event_title(event))
    du.set_cell_text(du.cell(t0, 1, 1), _place_and_time(event))
    _fix_second_table(doc.tables[2])
    _shrink_spacer(doc.tables[1]._tbl)

    sectpr = body.find(qn("w:sectPr"))
    block = [el for el in body if el is not sectpr]
    pristine = [copy.deepcopy(el) for el in block]

    n_blocks = max(1, -(-len(participants) // PER_BLOCK))
    blocks = [block]
    for _ in range(1, n_blocks):
        clone = [copy.deepcopy(el) for el in pristine]
        du.add_page_break_before(clone[0])
        for el in clone:
            sectpr.addprevious(el)
        blocks.append(clone)

    for b, elements in enumerate(blocks):
        tables = [Table(el, doc._body) for el in elements if el.tag == qn("w:tbl")]
        _, t1, t2 = tables
        chunk = participants[b * PER_BLOCK : (b + 1) * PER_BLOCK]
        base = b * PER_BLOCK + 1
        _fill_rows(t1, base, list(chunk[:PER_TABLE]))
        _fill_rows(t2, base + PER_TABLE, list(chunk[PER_TABLE:]))

    return du.save(doc)
