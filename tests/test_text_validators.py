import random
from datetime import date, time

import pytest
from fakes import fake_tc

from app.text_tr import (
    clean_text,
    fold,
    format_date,
    format_time,
    locative,
    tr_lower,
    tr_sort_key,
    tr_title,
    tr_upper,
)
from app.validators import is_valid_tc, mask_phone, mask_tc, normalize_phone


@pytest.mark.parametrize(
    ("src", "up"),
    [("istanbul", "İSTANBUL"), ("ılık", "ILIK"), ("şirin çiçek", "ŞİRİN ÇİÇEK")],
)
def test_tr_upper(src, up):
    assert tr_upper(src) == up


def test_tr_lower():
    assert tr_lower("IŞIK İNCİ") == "ışık inci"


def test_tr_title():
    assert tr_title("YÖNETİM KURULU BAŞKAN YARDIMCISI") == "Yönetim Kurulu Başkan Yardımcısı"
    assert tr_title("IEEE EGE ÖĞRENCİ TOPLULUĞU", keep={"IEEE"}) == "IEEE Ege Öğrenci Topluluğu"
    assert tr_title("SPOR VE SAĞLIK") == "Spor ve Sağlık"
    assert tr_title("ISPARTA İZMİR") == "Isparta İzmir"


def test_fold():
    assert fold("Öğrenci Numarası") == "ogrencinumarasi"
    assert fold("  ÖĞRENCİ  NO ") == "ogrencino"
    assert fold("T.C. Kimlik No") == "tckimlikno"


def test_dates():
    assert format_date(date(2026, 1, 5)) == "05.01.2026"
    assert format_time(time(9, 0)) == "09:00"


@pytest.mark.parametrize(
    ("place", "expected"),
    [
        ("İzmir", "İzmir'de"),
        ("Bornova", "Bornova'da"),
        ("Kampüs", "Kampüs'te"),
        ("Konferans Salonu", "Konferans Salonu'nda"),
        ("Mühendislik Fakültesi", "Mühendislik Fakültesi'nde"),
        ("Amfi", "Amfi'de"),
        ("D-101", "D-101'de"),
        ("Salon 40", "Salon 40'ta"),
        ("Derslik 3", "Derslik 3'te"),
        ("Oda 6", "Oda 6'da"),
        ("", ""),
    ],
)
def test_locative(place, expected):
    assert locative(place) == expected


def test_sort_key_turkish_order():
    names = ["Zeynep", "Çağla", "Can", "İpek", "Ilgaz", "Şule", "Selin", "Ömer", "Oya"]
    assert sorted(names, key=tr_sort_key) == [
        "Can", "Çağla", "Ilgaz", "İpek", "Oya", "Ömer", "Selin", "Şule", "Zeynep",
    ]


def test_clean_text_removes_control_chars():
    assert clean_text("a\x00b\x07c\r\nd") == "abc\nd"


def test_tc_validation():
    rng = random.Random(1)
    for _ in range(50):
        assert is_valid_tc(fake_tc(rng))
    assert not is_valid_tc("12345678901")
    assert not is_valid_tc("01234567890")
    assert not is_valid_tc("1234567890")
    assert not is_valid_tc("abcdefghijk")


@pytest.mark.parametrize(
    "raw",
    ["05000000012", "500 000 00 12", "+90 (500) 000-00-12", "905000000012", "+905000000012"],
)
def test_normalize_phone(raw):
    assert normalize_phone(raw) == "+90 500 000 00 12"


@pytest.mark.parametrize("raw", ["123", "0500000001", "+1 202 555 0100", "abc"])
def test_normalize_phone_invalid(raw):
    assert normalize_phone(raw) is None


def test_masks():
    assert mask_tc("10000012345") == "10*******45"
    assert mask_phone("+90 500 000 00 12") == "**********12"
