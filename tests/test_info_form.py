import random

import pytest
from docx.oxml.ns import qn
from fakes import fake_tc
from helpers import INFO_TEMPLATE, cell_obj, cell_text, event_dict, open_docx

from app.fill_info_form import BLANK, default_purpose, fill_info_form
from app.models import EventForm
from app.text_tr import tr_title


def build(club, **kw):
    ev = EventForm(**event_dict(**kw))
    return ev, open_docx(fill_info_form(INFO_TEMPLATE, ev, club))


def all_text(doc) -> str:
    parts = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        for r in range(len(t.rows)):
            for c in range(len(t.rows[r]._tr.tc_lst)):
                parts.append(cell_text(t, r, c))
    return "\n".join(parts)


def test_title_and_typo_fixed(club):
    _, doc = build(club)
    title = cell_text(doc.tables[0], 0, 0)
    assert "KÜLTÜR" in title and "KÜLÜTR" not in title
    assert "IEEE EGE ÖĞRENCİ TOPLULUĞU ETKİNLİK BİLGİLENDİRME FORMU" in title
    assert "ARKEOLOJİ" not in all_text(doc)
    assert "TOPLULUĞU TOPLULUĞU" not in title


def test_details_written_to_correct_cells(club):
    _, doc = build(club, kampus="disi", afis=False)
    t = doc.tables[1]
    assert cell_text(t, 0, 2) == "İZMİR"
    assert cell_text(t, 0, 3) == "İLÇE: BORNOVA"
    assert cell_text(t, 0, 4) == "KAMPÜS DIŞI ETKİNLİK"
    assert cell_text(t, 1, 1) == "''Yapay Zekâ Zirvesi'' (Konferans)"
    assert cell_text(t, 2, 1) == "Mühendislik Fakültesi Konferans Salonu"
    assert cell_text(t, 3, 1) == "Yok"
    assert cell_text(t, 5, 1) == "Ulaşım ve konaklama yoktur."


def test_dates_with_times(club):
    _, doc = build(club)
    t = doc.tables[1]
    assert cell_text(t, 4, 2) == "15.12.2026 – 09:00"
    assert cell_text(t, 4, 4) == "16.12.2026 – 17:00"


def test_dates_without_times(club):
    _, doc = build(club, baslama_saati=None, bitis_saati=None)
    t = doc.tables[1]
    assert cell_text(t, 4, 2) == "15.12.2026"
    assert cell_text(t, 4, 4) == "16.12.2026"


def test_single_day_event_end_defaults_to_start(club):
    _, doc = build(club, bitis_tarihi=None)
    assert cell_text(doc.tables[1], 4, 4) == "15.12.2026 – 17:00"


def test_filled_values_share_one_style(club):
    """All filled-in values look the same: one font, one size, not bold."""
    _, doc = build(club, konusmacilar=[{"unvan_ad": "Dr. A B", "gorev_kurum": "Kurum"}])
    cells = [
        (1, 0, 2),
        (1, 1, 1),
        (1, 2, 1),
        (1, 3, 1),
        (1, 4, 2),
        (1, 4, 4),
        (1, 5, 1),
        (3, 0, 1),
        (3, 1, 1),
    ]
    styles = set()
    for ti, r, c in cells:
        for p in cell_obj(doc.tables[ti], r, c).paragraphs:
            styles |= {(run.font.name, run.font.size.pt, bool(run.font.bold)) for run in p.runs}
    amac = cell_obj(doc.tables[2], 1, 0).paragraphs[0].runs[0]
    styles.add((amac.font.name, amac.font.size.pt, bool(amac.font.bold)))
    assert styles == {("Tahoma", 9.0, False)}


def test_formatting_preserved(club):
    """Template labels and the signature block keep their original formatting."""
    template = open_docx(INFO_TEMPLATE)
    _, doc = build(club)
    for ti, r, c in [(1, 4, 1), (1, 2, 0), (1, 0, 0), (4, 0, 1)]:
        before = cell_obj(template.tables[ti], r, c)
        after = cell_obj(doc.tables[ti], r, c)
        for pb, pa in zip(before.paragraphs, after.paragraphs, strict=True):
            if not pb.runs:
                continue
            rb, ra = pb.runs[0], pa.runs[0]
            assert (ra.font.size, ra.font.bold, ra.font.name) == (
                rb.font.size,
                rb.font.bold,
                rb.font.name,
            )
            assert pa.paragraph_format.alignment == pb.paragraph_format.alignment


def test_default_purpose(club):
    ev, doc = build(club)
    text = cell_text(doc.tables[2], 1, 0)
    assert text.startswith(default_purpose(ev, club))
    assert "IEEE Ege Öğrenci Topluluğu, ''Yapay Zekâ Zirvesi'' etkinliğini" in text
    assert "Konferans Salonu'nda gerçekleştirmeyi planlamaktadır." in text
    assert "arz ederim" in text  # sabit cümle korunur


def test_custom_purpose(club):
    _, doc = build(club, amac="Özel amaç metni.\nİkinci satır.")
    text = cell_text(doc.tables[2], 1, 0)
    assert text.startswith("Özel amaç metni.\nİkinci satır.")


@pytest.mark.parametrize("count", [0, 1, 3])
def test_speakers(club, count):
    speakers = [
        {
            "unvan_ad": f"Prof. Dr. Konuşmacı {i}",
            "gorev_kurum": f"Kurum {i}",
            "iletisim": f"k{i}@example.com",
        }
        for i in range(count)
    ]
    _, doc = build(club, konusmacilar=speakers)
    t = doc.tables[3]
    note = cell_text(t, 2, 0)
    assert "XXXXX" not in all_text(doc)
    if count == 0:
        assert cell_text(t, 1, 1) == ""
        assert "1’den" not in note
    elif count == 1:  # tek konuşmacı: numarasız
        assert cell_text(t, 0, 1) == "Unvanı Adı Soyadı:\nProf. Dr. Konuşmacı 0"
        assert "k0@example.com" in cell_text(t, 0, 2)
        assert cell_text(t, 1, 1) == "Kurum 0"
    if count == 3:  # hepsi ilgili hücrelerde numaralı ve yan yana
        names = cell_text(t, 0, 1)
        assert (
            "1) Prof. Dr. Konuşmacı 0; 2) Prof. Dr. Konuşmacı 1; 3) Prof. Dr. Konuşmacı 2" in names
        )
        assert "2) k1@example.com" in cell_text(t, 0, 2)
        assert cell_text(t, 1, 1) == "1) Kurum 0; 2) Kurum 1; 3) Kurum 2"
        assert "Diğer katılımcılar" not in note


def test_signature_block_every_member(club):
    for i, member in enumerate(club.yonetim_kurulu):
        _, doc = build(club, yk_index=i)
        left = cell_text(doc.tables[4], 0, 0)
        right = cell_text(doc.tables[4], 0, 1)
        assert "UYGUNDUR" in left
        assert left.count("28.11.2026") == 1 and right.count("28.11.2026") == 1
        assert club.danisman.unvan_ad in left
        assert club.danisman.telefon in left
        assert "Topluluk Danışmanı" in left
        assert member.ad in right
        assert tr_title(member.gorev) in right
        assert member.telefon in right
        assert "0532.5323200" not in left + right
        assert "……" not in left + right
        assert "Topluluk Yöneticisi" not in right


def test_signature_lines_fit_cell(club):
    from app import docx_utils as du

    _, doc = build(club, yk_index=1)  # en uzun görev adı
    for c in du.row_cells(doc.tables[4].rows[0]):
        width = du.cell_width_pt(c)
        for p in c.paragraphs:
            for r in p.runs:
                size = r.font.size.pt if r.font.size else 10
                used = du.text_width_em(r.text.rstrip()) * size + du.paragraph_indent_pt(p)
                assert used <= width, r.text


def test_invalid_member_index(club):
    ev = EventForm(**event_dict(yk_index=99))
    with pytest.raises(ValueError):
        fill_info_form(INFO_TEMPLATE, ev, club)


def test_single_portrait_section_no_blank_page(club):
    _, doc = build(club)
    assert len(doc.sections) == 1
    s = doc.sections[0]
    assert s.page_height > s.page_width  # dikey A4
    body = doc.element.body
    after = list(doc.tables[4]._tbl.itersiblings())
    assert len([e for e in after if e.tag == qn("w:p")]) == 1
    assert body[-1].tag == qn("w:sectPr")


def test_supervisor_off(club):
    _, doc = build(club, gozetmen_var=False, gozetmen={"ad_soyad": "Gizli Kişi"})
    text = all_text(doc)
    assert "Gözetmen" not in text and "Gizli Kişi" not in text


def supervisor_cell(doc):
    """Gözetmen bloğu konuşmacı tablosunun alttaki hücresinde yer alır."""
    return cell_obj(doc.tables[3], 2, 0)


def test_supervisor_on_empty(club):
    _, doc = build(club, gozetmen_var=True)
    paras = [p.text for p in supervisor_cell(doc).paragraphs]
    assert "Gözetmenlik görevini üstleneceğim, uygundur." in paras
    assert f"Gözetmen Ad Soyad: {BLANK}" in paras
    assert f"Telefon No.: {BLANK}" in paras
    assert f"TC Kimlik No.: {BLANK}" in paras
    assert "İmza:" in paras


def test_supervisor_on_filled_and_bold_labels(club):
    tc = fake_tc(random.Random(5))
    _, doc = build(
        club,
        gozetmen_var=True,
        gozetmen={"ad_soyad": "Deneme Gözetmen", "telefon": "+90 500 000 00 33", "tc": tc},
    )
    paras = {p.text: p for p in supervisor_cell(doc).paragraphs}
    p = paras["Gözetmen Ad Soyad: Deneme Gözetmen"]
    assert p.runs[0].bold and not p.runs[1].bold
    assert f"TC Kimlik No.: {tc}" in paras
    assert paras["Gözetmenlik görevini üstleneceğim, uygundur."].runs[0].bold
    # İmza tablosunun altında ayrı bir blok kalmaz
    after = [e for e in doc.tables[4]._tbl.itersiblings()]
    texts = ["".join(t.text or "" for t in e.iter(qn("w:t"))) for e in after]
    assert not any("Gözetmen" in t for t in texts)


def test_cv_note_only_for_external_speakers(club):
    internal = {
        "unvan_ad": "Doç. Dr. İç Konuşmacı",
        "gorev_kurum": "Ege Üniversitesi",
        "ege_mensubu": True,
    }
    external = {"unvan_ad": "Dr. Dış Konuşmacı", "gorev_kurum": "Örnek Şirketi"}
    _, doc = build(club, konusmacilar=[internal])
    assert cell_obj(doc.tables[3], 2, 0).paragraphs[2].text == ""
    _, doc = build(club, konusmacilar=[internal, external])
    note = cell_text(doc.tables[3], 2, 0)
    assert "Özgeçmişi ektedir." in note and "zorunludur" in note
    assert "2) Dr. Dış Konuşmacı" in cell_text(doc.tables[3], 0, 1)
    _, doc = build(club, konusmacilar=[external, external])
    assert "Özgeçmişleri ektedir." in cell_text(doc.tables[3], 2, 0)


def test_all_filled_text_is_black(club):
    from docx.shared import RGBColor

    _, doc = build(club, gozetmen_var=True)
    for ti, cells in (
        (0, [(0, 0)]),
        (1, [(0, 2), (1, 1), (2, 1), (3, 1), (4, 2), (4, 4)]),
        (2, [(1, 0)]),
        (4, [(0, 0), (0, 1)]),
    ):
        for r, c in cells:
            for p in cell_obj(doc.tables[ti], r, c).paragraphs:
                for run in p.runs:
                    if run.text.strip():
                        assert run.font.color.rgb in (None, RGBColor(0, 0, 0)), run.text


def test_board_member_left_blank(club):
    _, doc = build(club, yk_index=None)
    right = cell_text(doc.tables[4], 0, 1)
    assert "28.11.2026" in right
    assert "………………………" in right and "Topluluk Yöneticisi" not in right  # görev de elle yazılır
    assert "0532.5323200" not in right
    assert not any(m.ad in right for m in club.yonetim_kurulu)


@pytest.mark.parametrize(
    ("speakers", "shown"),
    [
        ([], False),
        ([{"unvan_ad": "Doç. Dr. İç", "ege_mensubu": True}], False),
        ([{"unvan_ad": "Dr. Dış"}], True),
    ],
)
def test_cv_rule_only_when_a_cv_is_needed(club, speakers, shown):
    _, doc = build(club, konusmacilar=speakers)
    text = cell_text(doc.tables[3], 2, 0)
    assert ("Tüm Katılımcıların Cvsinin eklenmesi zorunludur." in text) is shown
