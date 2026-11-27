import pytest
from fakes import GOOGLE_FORMS_HEADERS, fake_participants, participants_csv

from app.csv_import import MAX_ROWS, CsvError, auto_map, parse_csv, sanitize_cell
from app.text_tr import tr_sort_key


def test_google_forms_export_parsed():
    rows = fake_participants(10)
    res = parse_csv(participants_csv(rows))
    assert len(res.participants) == 10
    assert res.mapping == {
        "ogrenci_no": "Öğrenci Numaranız",
        "tc": "TC Kimlik Numaranız",
        "ad_soyad": "Adınız Soyadınız",
        "bolum": "Fakülte / Bölüm",
        "telefon": "Telefon Numaranız",
    }
    p = res.participants[0]
    assert (p.ogrenci_no, p.tc, p.ad_soyad, p.telefon) == (
        rows[0]["ogrenci_no"], rows[0]["tc"], rows[0]["ad_soyad"], rows[0]["telefon"]
    )
    assert res.warnings == []


@pytest.mark.parametrize(
    ("header", "field"),
    [
        ("Öğrenci Numarası", "ogrenci_no"),
        ("ogrenci no", "ogrenci_no"),
        ("ÖĞRENCİ NO", "ogrenci_no"),
        ("T.C. Kimlik No", "tc"),
        ("TCKN", "tc"),
        ("Ad Soyad", "ad_soyad"),
        ("ADI SOYADI", "ad_soyad"),
        ("İsim Soyisim", "ad_soyad"),
        ("Bölümü / Programı", "bolum"),
        ("Cep Telefonu", "telefon"),
        ("GSM", "telefon"),
    ],
)
def test_header_variants(header, field):
    assert auto_map([header])[field] == header


def test_separate_first_and_last_name_columns():
    data = "Adınız,Soyadınız,Öğrenci No\nAyşe,Deneme,1\n".encode()
    res = parse_csv(data)
    assert res.mapping["ad"] == "Adınız" and res.mapping["soyad"] == "Soyadınız"
    assert res.participants[0].ad_soyad == "Ayşe Deneme"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1254", "utf-16"])
def test_encodings(encoding):
    rows = fake_participants(3)
    res = parse_csv(participants_csv(rows, encoding=encoding))
    assert [p.ad_soyad for p in res.participants] == [r["ad_soyad"] for r in rows]
    assert res.mapping["ogrenci_no"] == "Öğrenci Numaranız"


@pytest.mark.parametrize("delimiter", [";", "\t"])
def test_delimiters(delimiter):
    res = parse_csv(participants_csv(fake_participants(2), delimiter=delimiter))
    assert len(res.participants) == 2


def test_missing_columns_reported_and_manual_mapping():
    headers = {"ogrenci_no": "Numara", "ad_soyad": "Katılımcı", "bolum": "Okul Bilgisi",
               "tc": "Kimlik", "telefon": "İletişim"}
    data = participants_csv(fake_participants(2), headers=headers, extra_columns=False)
    res = parse_csv(data)
    assert "bolum" in res.unmapped_required and "telefon" in res.unmapped_required
    assert any("Eşleşmeyen" in w for w in res.warnings)
    res2 = parse_csv(data, mapping_override={"bolum": "Okul Bilgisi", "telefon": "İletişim"})
    assert res2.unmapped_required == []
    assert res2.participants[0].bolum


def test_manual_mapping_unknown_column_rejected():
    with pytest.raises(CsvError):
        parse_csv(participants_csv(fake_participants(1)), mapping_override={"tc": "Yok"})


def test_extra_columns_ignored():
    res = parse_csv(participants_csv(fake_participants(2), extra_columns=True))
    assert "E-posta Adresi" not in res.mapping.values()


def test_duplicates_removed_by_student_number():
    rows = fake_participants(5)
    rows.append(dict(rows[0], ad_soyad="Başka İsim"))
    rows.append(dict(rows[2]))
    res = parse_csv(participants_csv(rows))
    assert len(res.participants) == 5
    assert res.duplicates_removed == 2
    assert res.participants[0].ad_soyad == rows[0]["ad_soyad"]  # ilk kayıt korunur


def test_sort_by_name_turkish():
    res = parse_csv(participants_csv(fake_participants(20)), sort_by_name=True)
    names = [p.ad_soyad for p in res.participants]
    assert names == sorted(names, key=tr_sort_key)


@pytest.mark.parametrize("payload", ["=HYPERLINK(\"x\")", "+cmd", "-2+3", "@SUM(A1)", "\t=1"])
def test_formula_injection_stripped(payload):
    assert not sanitize_cell(payload).startswith(("=", "+", "-", "@", "\t"))


def test_formula_injection_in_file():
    data = "Ad Soyad,Öğrenci No\n=CMD|' /C calc'!A0,1\n@SUM(1),2\n".encode()
    res = parse_csv(data)
    for p in res.participants:
        assert not p.ad_soyad.startswith(("=", "+", "-", "@"))


def test_phone_with_plus_normalised():
    res = parse_csv(b"Ad Soyad,Telefon\nA B,+90 500 000 00 12\nC D,05000000013\n")
    assert [p.telefon for p in res.participants] == ["+90 500 000 00 12", "+90 500 000 00 13"]


def test_invalid_tc_counted_without_values_in_warning():
    data = b"Ad Soyad,TC Kimlik No\nA B,12345678901\n"
    res = parse_csv(data)
    assert res.invalid_tc_count == 1
    assert all("12345678901" not in w for w in res.warnings)


@pytest.mark.parametrize(
    "data",
    [b"", b"   \n", b"\x00\x01\x02binary", b"\x89PNG\r\n\x1a\n\x00\x00", b'a,"b\nc'],
)
def test_broken_files_rejected(data):
    with pytest.raises(CsvError):
        parse_csv(data)


def test_too_large_rejected():
    with pytest.raises(CsvError):
        parse_csv(b"a,b\n" + b"x,y\n" * 600_000)


def test_too_many_rows_rejected():
    with pytest.raises(CsvError):
        parse_csv(b"Ad Soyad\n" + b"x\n" * (MAX_ROWS + 5))


def test_error_messages_do_not_echo_content():
    secret = "SIR-" + "9" * 6
    with pytest.raises(CsvError) as exc:
        parse_csv(f'Ad Soyad\n"{secret}'.encode() + b"\n\"broken")
    assert secret not in str(exc.value)


def test_empty_rows_skipped():
    res = parse_csv("Ad Soyad,Öğrenci No\n,\nA B,1\n\n".encode())
    assert len(res.participants) == 1


def test_header_only():
    res = parse_csv(",".join(GOOGLE_FORMS_HEADERS.values()).encode())
    assert res.participants == []
