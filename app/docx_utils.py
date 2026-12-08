"""Low-level python-docx helpers that preserve the template's formatting."""

from __future__ import annotations

import copy
import io
import re

from docx import Document
from docx.document import Document as DocxDocument
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from docx.table import Table, _Cell, _Row
from docx.text.paragraph import Paragraph

# Approximate glyph widths in em for Times New Roman (bold). Used only to keep
# space-aligned lines centred and inside their cell.
_WIDTHS = {" ": 0.25, ".": 0.25, ",": 0.25, "/": 0.28, ":": 0.33, "-": 0.33, "…": 1.0,
           "+": 0.57, "(": 0.33, ")": 0.33, "'": 0.28}
SPACE_EM = _WIDTHS[" "]
# Doldurulan tüm metinler siyah yazılır (şablondaki örnek değerler griydi).
BLACK = RGBColor(0, 0, 0)


def load(data: bytes) -> DocxDocument:
    return Document(io.BytesIO(data))


def save(doc: DocxDocument) -> bytes:
    # Dilekçe tek renk (siyah) olmalı: şablondaki gri yazılar dahil tüm metin siyaha çekilir.
    for r in doc.element.body.iter(qn("w:r")):
        rpr = r.find(qn("w:rPr"))
        color = rpr.find(qn("w:color")) if rpr is not None else None
        if color is not None:
            color.set(qn("w:val"), "000000")
            for attr in ("w:themeColor", "w:themeShade", "w:themeTint"):
                color.attrib.pop(qn(attr), None)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def row_cells(row: _Row) -> list[_Cell]:
    """Real cells of a row (one per ``w:tc``; merged cells are not repeated)."""
    return [_Cell(tc, row.table) for tc in row._tr.tc_lst]


def cell(table: Table, r: int, c: int) -> _Cell:
    return row_cells(table.rows[r])[c]


def _paragraph_mark_rpr(p: Paragraph):
    ppr = p._p.pPr
    return None if ppr is None else ppr.find(qn("w:rPr"))


def set_paragraph_text(p: Paragraph, text: str) -> None:
    """Write ``text`` into the first run and clear the others (formatting kept).

    If the paragraph has no runs, a run is created with the paragraph-mark formatting.
    Newlines become line breaks.
    """
    runs = p.runs
    if runs:
        runs[0].text = text
        runs[0].font.color.rgb = BLACK
        for r in runs[1:]:
            r._r.getparent().remove(r._r)
        return
    run = p.add_run(text)
    run.font.color.rgb = BLACK
    mark = _paragraph_mark_rpr(p)
    if mark is not None:
        new_rpr = copy.deepcopy(mark)
        new_rpr.tag = qn("w:rPr")
        existing = run._r.find(qn("w:rPr"))
        if existing is not None:
            run._r.remove(existing)
        run._r.insert(0, new_rpr)


def style_runs(paragraphs, *, font: str, size_pt: float, bold: bool) -> None:
    """Give every run in ``paragraphs`` the same font, size and weight."""
    for p in paragraphs:
        for r in p.runs:
            r.font.name = font
            rpr = r._r.get_or_add_rPr()
            fonts = rpr.find(qn("w:rFonts"))
            for attr in ("w:eastAsia", "w:cs"):
                fonts.set(qn(attr), font)
            for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
                fonts.attrib.pop(qn(attr), None)
            r.font.size = Pt(size_pt)
            r.font.bold = bold


def center_vertically(c: _Cell) -> None:
    tcpr = c._tc.get_or_add_tcPr()
    v = tcpr.find(qn("w:vAlign"))
    if v is None:
        v = OxmlElement("w:vAlign")
        tcpr.append(v)
    v.set(qn("w:val"), "center")


def set_cell_text(c: _Cell, text: str, paragraph: int = 0) -> None:
    set_paragraph_text(c.paragraphs[paragraph], text)


def replace_in_runs(p: Paragraph, old: str, new: str) -> bool:
    """Replace ``old`` inside a single run (keeps that run's formatting)."""
    for r in p.runs:
        if old in r.text:
            r.text = r.text.replace(old, new)
            r.font.color.rgb = BLACK
            return True
    return False


def text_width_em(s: str) -> float:
    total = 0.0
    for ch in s:
        if ch in _WIDTHS:
            total += _WIDTHS[ch]
        elif ch.isdigit():
            total += 0.5
        elif ch.isupper():
            total += 0.74
        elif ch.isalpha():
            total += 0.52
        else:
            total += 0.5
    return total


def run_font_pt(p: Paragraph, default: float = 10.0) -> float:
    for r in p.runs:
        if r.font.size is not None:
            return r.font.size.pt
    return default


def cell_width_pt(c: _Cell) -> float | None:
    tcpr = c._tc.tcPr
    if tcpr is None or tcpr.tcW is None or tcpr.tcW.w is None:
        return None
    return tcpr.tcW.w / 20 if isinstance(tcpr.tcW.w, int) else tcpr.tcW.w.pt


def paragraph_indent_pt(p: Paragraph) -> float:
    ind = p.paragraph_format.left_indent
    return ind.pt if ind is not None else 0.0


def recentre_replace(
    p: Paragraph, pattern: str | re.Pattern, new: str, available_pt: float | None
) -> bool:
    """Replace a space-aligned placeholder, keeping the line centred where it was.

    The template aligns text with leading spaces. The new text is padded so that its
    centre stays on the placeholder's centre, but never so far right that the line
    would overflow ``available_pt``. Trailing padding is dropped.
    """
    rx = re.compile(pattern) if isinstance(pattern, str) else pattern
    for r in p.runs:
        m = rx.search(r.text)
        if not m:
            continue
        size = r.font.size.pt if r.font.size is not None else run_font_pt(p)
        before = r.text[: m.start()]
        lead = len(before) - len(before.lstrip(" "))
        prefix = before.lstrip(" ")
        centre = lead * SPACE_EM + text_width_em(prefix + m.group(0)) / 2
        new_line = prefix + new
        new_w = text_width_em(new_line)
        lead_em = centre - new_w / 2
        if available_pt:
            max_lead_em = (available_pt / size) - new_w - 0.5
            lead_em = min(lead_em, max_lead_em)
        n = max(0, round(lead_em / SPACE_EM))
        r.text = " " * n + new_line
        r.font.color.rgb = BLACK
        return True
    return False


def body_paragraph_after(element) -> Paragraph | None:
    nxt = element.getnext()
    return Paragraph(nxt, None) if nxt is not None and nxt.tag == qn("w:p") else None


def is_empty_paragraph(el) -> bool:
    if el.tag != qn("w:p"):
        return False
    return not "".join(t.text or "" for t in el.iter(qn("w:t"))).strip() and not list(
        el.iter(qn("w:drawing"))
    )


def make_paragraph(
    parts: list[tuple[str, bool]],
    *,
    font: str = "Times New Roman",
    size_half_pt: int = 20,
    space_after_twips: int = 0,
) -> OxmlElement:
    """Build a ``w:p`` with runs ``[(text, bold), ...]``."""
    p = OxmlElement("w:p")
    ppr = OxmlElement("w:pPr")
    spacing = OxmlElement("w:spacing")
    spacing.set(qn("w:before"), "0")
    spacing.set(qn("w:after"), str(space_after_twips))
    ppr.append(spacing)
    p.append(ppr)
    for text, bold in parts:
        r = OxmlElement("w:r")
        rpr = OxmlElement("w:rPr")
        fonts = OxmlElement("w:rFonts")
        fonts.set(qn("w:ascii"), font)
        fonts.set(qn("w:hAnsi"), font)
        fonts.set(qn("w:cs"), font)
        rpr.append(fonts)
        if bold:
            rpr.append(OxmlElement("w:b"))
        sz = OxmlElement("w:sz")
        sz.set(qn("w:val"), str(size_half_pt))
        rpr.append(sz)
        r.append(rpr)
        t = OxmlElement("w:t")
        t.set(qn("xml:space"), "preserve")
        t.text = text
        r.append(t)
        p.append(r)
    return p


def add_page_break_before(p_el) -> None:
    ppr = p_el.find(qn("w:pPr"))
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        p_el.insert(0, ppr)
    if ppr.find(qn("w:pageBreakBefore")) is not None:
        return
    pb = OxmlElement("w:pageBreakBefore")
    # Schema order inside pPr: pStyle, keepNext, keepLines, pageBreakBefore, ...
    anchor = None
    for tag in ("w:pStyle", "w:keepNext", "w:keepLines"):
        el = ppr.find(qn(tag))
        if el is not None:
            anchor = el
    if anchor is not None:
        anchor.addnext(pb)
    else:
        ppr.insert(0, pb)
