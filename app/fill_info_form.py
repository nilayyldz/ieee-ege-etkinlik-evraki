"""Fill the "Etkinlik Bilgilendirme Formu" template.

Template layout (python-docx indices):
  T0  title: P0 "EGE ÜNİVERSİTESİ / SAĞLIK KÜLÜTR..." (typo fixed), P1 club title
  T1  R0 il/ilçe/kampüs, R1 name, R2 place, R3 poster, R4 start/end, R5 transport
  T2  R1 purpose paragraph + fixed "arz ederim" sentence
  T3  speaker block
  T4  signature table (left: advisor, right: club manager)
After T4 the template has empty paragraphs and a second, landscape section that
produces a blank page; both are removed.
"""

from __future__ import annotations

import re

from docx.document import Document as DocxDocument
from docx.oxml.ns import qn

from app import docx_utils as du
from app.config_loader import ClubConfig, Person
from app.models import EventForm, Speaker, Supervisor
from app.text_tr import format_date, format_time, locative, tr_title, tr_upper

DATE_RE = re.compile(r"[…\.]+/[…\.]+/[…\.]+")
NAME_RE = re.compile(r"…{5,}")
PHONE_PLACEHOLDER = "0532.5323200"
MANAGER_PLACEHOLDER = "Topluluk Yöneticisi"
BLANK = "……………………………"
# Doldurulan tüm değerler aynı görünür: tek font, tek boyut, normal kalınlık.
VALUE_FONT = "Tahoma"
VALUE_SIZE = 9
T1_VALUE_CELLS = [(0, 2), (0, 3), (0, 4), (1, 1), (2, 1), (3, 1), (4, 2), (4, 4), (5, 1)]


def default_purpose(event: EventForm, club: ClubConfig) -> str:
    return (
        f"Başkanlığımıza bağlı olarak çalışmalarını sürdüren {club.topluluk_adi_metin}, "
        f"''{event.etkinlik_adi}'' etkinliğini {locative(event.yer)} "
        "gerçekleştirmeyi planlamaktadır."
    )


def _event_title(event: EventForm) -> str:
    title = f"''{event.etkinlik_adi}''"
    return f"{title} ({event.etkinlik_turu})" if event.etkinlik_turu else title


def _fill_title(doc: DocxDocument, club: ClubConfig) -> None:
    c = du.cell(doc.tables[0], 0, 0)
    p0, p1 = c.paragraphs[0], c.paragraphs[1]
    du.replace_in_runs(p0, "KÜLÜTR", "KÜLTÜR")
    for r in p0.runs:  # başlığın tamamı tek renk (siyah)
        r.font.color.rgb = du.BLACK
    du.set_paragraph_text(p1, f"{club.title_name} ETKİNLİK BİLGİLENDİRME FORMU")


def _fill_details(doc: DocxDocument, event: EventForm) -> None:
    t = doc.tables[1]
    du.set_cell_text(du.cell(t, 0, 2), tr_upper(event.il or "İzmir"))
    du.set_cell_text(du.cell(t, 0, 3), f"İLÇE: {tr_upper(event.ilce)}" if event.ilce else "İLÇE:")
    du.set_cell_text(
        du.cell(t, 0, 4),
        "KAMPÜS İÇİ ETKİNLİK" if event.kampus == "ici" else "KAMPÜS DIŞI ETKİNLİK",
    )
    du.set_cell_text(du.cell(t, 1, 1), _event_title(event))
    du.set_cell_text(du.cell(t, 2, 1), event.yer)
    du.set_cell_text(
        du.cell(t, 3, 1), "Var (Afiş resmi yazı ekindedir.)" if event.afis else "Yok"
    )
    # Saat girildiyse tarihin yanına yazılır: 15.12.2026 – 09:00
    def when(d, t):
        return f"{format_date(d)} – {format_time(t)}" if t else format_date(d)

    du.set_cell_text(du.cell(t, 4, 2), when(event.baslama_tarihi, event.baslama_saati))
    du.set_cell_text(du.cell(t, 4, 4), when(event.end_date, event.bitis_saati))
    if event.ulasim_konaklama:
        du.set_cell_text(du.cell(t, 5, 1), event.ulasim_konaklama)
    for r, c in T1_VALUE_CELLS:
        cell = du.cell(t, r, c)
        _value_style(cell.paragraphs)
        du.center_vertically(cell)


def _value_style(paragraphs) -> None:
    du.style_runs(paragraphs, font=VALUE_FONT, size_pt=VALUE_SIZE, bold=False)


def _fill_purpose(doc: DocxDocument, event: EventForm, club: ClubConfig) -> None:
    c = du.cell(doc.tables[2], 1, 0)
    du.set_paragraph_text(c.paragraphs[0], event.amac or default_purpose(event, club))
    _value_style(c.paragraphs[:1])


def _joined(values: list[str]) -> str:
    """Tek konuşmacıda değerin kendisi; birden fazlasında numaralı ve yan yana."""
    if len(values) == 1:
        return values[0]
    return "; ".join(f"{i}) {v or '—'}" for i, v in enumerate(values, 1))


def _fill_speakers(doc: DocxDocument, speakers: list[Speaker]) -> None:
    t = doc.tables[3]
    bottom = du.cell(t, 2, 0).paragraphs
    cv_rule, note = bottom[0], bottom[2]  # "Tüm Katılımcıların Cvsinin..." ve not satırı
    # Özgeçmiş yalnızca Ege Üniversitesi dışından gelen konuşmacılar için gerekir;
    # gerekmiyorsa şablondaki "CV zorunludur" notu da yazılmaz.
    external = sum(1 for s in speakers if s.needs_cv)
    if not external:
        du.set_paragraph_text(cv_rule, "")
    if not speakers:
        du.set_cell_text(du.cell(t, 1, 1), "")
        du.set_paragraph_text(note, "")
        return
    names = _joined([s.unvan_ad for s in speakers])
    contacts = _joined([s.iletisim for s in speakers])
    du.set_cell_text(du.cell(t, 0, 1), f"Unvanı Adı Soyadı:\n{names}")
    du.set_cell_text(du.cell(t, 0, 2), f"GSM No, E-posta Adresi:\n{contacts}")
    du.set_cell_text(du.cell(t, 1, 1), _joined([s.gorev_kurum for s in speakers]))
    for r, c in ((0, 1), (0, 2), (1, 1)):
        _value_style(du.cell(t, r, c).paragraphs)
    text = {0: "", 1: "Özgeçmişi ektedir."}.get(external, "Özgeçmişleri ektedir.")
    du.set_paragraph_text(note, text)
    _value_style([note])


def _fill_signatures(
    doc: DocxDocument, club: ClubConfig, manager: Person | None, petition_date: str
) -> None:
    """manager=None: YK kutusu elle doldurulmak üzere boş bırakılır (yalnızca tarih yazılır)."""
    left, right = du.row_cells(doc.tables[4].rows[0])
    right_values = (
        (manager.ad, tr_title(manager.gorev), manager.telefon) if manager else (None, BLANK, BLANK)
    )
    for c, name, title, phone in (
        (left, club.danisman.unvan_ad, None, club.danisman.telefon),
        (right, *right_values),
    ):
        width = du.cell_width_pt(c)
        for p in c.paragraphs:
            avail = (width - du.paragraph_indent_pt(p)) if width else None
            if DATE_RE.search(p.text):
                du.recentre_replace(p, DATE_RE, petition_date, avail)
            elif name and NAME_RE.search(p.text):
                du.recentre_replace(p, NAME_RE, name, avail)
            elif PHONE_PLACEHOLDER in p.text:
                du.recentre_replace(p, re.escape(PHONE_PLACEHOLDER), phone, avail)
            elif title and MANAGER_PLACEHOLDER in p.text:
                du.recentre_replace(p, re.escape(MANAGER_PLACEHOLDER), title, avail)


def supervisor_paragraphs(sup: Supervisor) -> list:
    def val(v: str) -> str:
        return v if v else BLANK

    def para(parts, after=60):
        return du.make_paragraph(
            parts, font=VALUE_FONT, size_half_pt=VALUE_SIZE * 2, space_after_twips=after
        )

    return [
        para([("Gözetmenlik görevini üstleneceğim, uygundur.", True)]),
        para([("Gözetmen Ad Soyad: ", True), (val(sup.ad_soyad), False)]),
        para([("Telefon No.: ", True), (val(sup.telefon), False)]),
        para([("TC Kimlik No.: ", True), (val(sup.tc), False)]),
        para([("İmza:", True)], after=480),  # imza için boşluk
    ]


def _add_supervisor(doc: DocxDocument, supervisor: Supervisor) -> None:
    """Gözetmen bloğu, konuşmacı tablosunun alttaki boş alanına (CV notunun altına) yazılır."""
    tc = du.cell(doc.tables[3], 2, 0)._tc
    tc.append(du.make_paragraph([("", False)], space_after_twips=0))
    for p in supervisor_paragraphs(supervisor):
        tc.append(p)


def _fix_trailing_layout(doc: DocxDocument) -> None:
    """Remove the blank second page."""
    body = doc.element.body
    sig_tbl = doc.tables[4]._tbl
    final_sectpr = body.find(qn("w:sectPr"))

    # Portrait section definition is stored inside a paragraph after T4.
    portrait = None
    for el in list(sig_tbl.itersiblings()):
        ppr = el.find(qn("w:pPr")) if el.tag == qn("w:p") else None
        inner = ppr.find(qn("w:sectPr")) if ppr is not None else None
        if inner is not None:
            portrait = inner
            ppr.remove(inner)
    if portrait is not None and final_sectpr is not None:
        type_el = portrait.find(qn("w:type"))
        if type_el is not None:
            portrait.remove(type_el)
        body.replace(final_sectpr, portrait)
        final_sectpr = portrait

    # Drop the empty paragraphs after the signature table; keep one (Word requires a
    # paragraph after a final table).
    trailing = [el for el in sig_tbl.itersiblings() if el.tag == qn("w:p")]
    for el in trailing[1:]:
        if du.is_empty_paragraph(el):
            body.remove(el)


def fill_info_form(
    template: bytes, event: EventForm, club: ClubConfig
) -> bytes:
    if event.yk_index is not None and event.yk_index >= len(club.yonetim_kurulu):
        raise ValueError("Seçilen yönetim kurulu üyesi bulunamadı.")
    manager = None if event.yk_index is None else club.yonetim_kurulu[event.yk_index]
    doc = du.load(template)
    _fill_title(doc, club)
    _fill_details(doc, event)
    _fill_purpose(doc, event, club)
    _fill_speakers(doc, event.konusmacilar)
    _fill_signatures(doc, club, manager, format_date(event.dilekce_tarihi))
    if event.gozetmen_var:
        _add_supervisor(doc, event.gozetmen)
    _fix_trailing_layout(doc)
    return du.save(doc)
