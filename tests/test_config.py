from pathlib import Path

import pytest
from fakes import fake_phone

from app.config_loader import EXAMPLE_CONFIG, ConfigError, load_config, parse_config


def test_fake_config_loads(club):
    assert club.topluluk_adi == "IEEE EGE ÖĞRENCİ TOPLULUĞU"
    assert club.topluluk_adi_metin == "IEEE Ege Öğrenci Topluluğu"
    assert club.title_name == "IEEE EGE ÖĞRENCİ TOPLULUĞU"
    assert len(club.yonetim_kurulu) == 5
    assert club.danisman.telefon == fake_phone(90)
    assert not club.using_example
    assert club.warnings == ()


def test_title_name_appends_topluluk():
    cfg = parse_config(
        'topluluk_adi: "Robotik"\ndanisman: {unvan_ad: "DR. X Y", telefon: "05000000001"}\n'
        'yonetim_kurulu: [{ad: "A B", gorev: "BAŞKAN", telefon: "05000000002"}]\n'
    )
    assert cfg.title_name == "ROBOTİK TOPLULUĞU"


def test_phone_normalised():
    cfg = parse_config(
        'topluluk_adi: "X"\ndanisman: {unvan_ad: "DR. X Y", telefon: "0500 000 00 01"}\n'
        'yonetim_kurulu: [{ad: "A B", gorev: "BAŞKAN", telefon: "5000000002"}]\n'
    )
    assert cfg.danisman.telefon == "+90 500 000 00 01"
    assert cfg.yonetim_kurulu[0].telefon == "+90 500 000 00 02"


def test_invalid_phone_rejected_without_echoing_number():
    with pytest.raises(ConfigError) as exc:
        parse_config(
            'topluluk_adi: "X"\ndanisman: {unvan_ad: "DR. X Y", telefon: "12345"}\n'
            'yonetim_kurulu: [{ad: "A B", gorev: "BAŞKAN", telefon: "05000000002"}]\n'
        )
    assert "telefon" in str(exc.value)
    assert "12345" not in str(exc.value)


def test_missing_fields():
    with pytest.raises(ConfigError) as exc:
        parse_config('topluluk_adi: ""\nyonetim_kurulu: [{ad: "A"}]\n')
    msg = str(exc.value)
    assert "topluluk_adi" in msg and "danisman" in msg and "gorev" in msg


def test_bad_yaml():
    with pytest.raises(ConfigError):
        parse_config("a: [unclosed")
    with pytest.raises(ConfigError):
        parse_config("- just a list")


def test_duplicate_phone_warns():
    cfg = parse_config(
        'topluluk_adi: "X"\ndanisman: {unvan_ad: "DR. X Y", telefon: "05000000001"}\n'
        "yonetim_kurulu:\n"
        '  - {ad: "A B", gorev: "BAŞKAN", telefon: "05000000002"}\n'
        '  - {ad: "C D", gorev: "ÜYE", telefon: "+90 500 000 00 02"}\n'
    )
    assert any("A B" in w and "C D" in w for w in cfg.warnings)


def test_missing_file_falls_back_to_example(tmp_path: Path):
    cfg = load_config(tmp_path / "yok.yaml")
    assert cfg.using_example
    assert "ÖRNEK" in cfg.warnings[0]


def test_example_config_is_valid_and_fake():
    cfg = load_config(EXAMPLE_CONFIG, example=EXAMPLE_CONFIG)
    assert not cfg.using_example
    for p in cfg.yonetim_kurulu:
        assert p.telefon.startswith("+90 500 000 00")


def test_real_config_file_is_loaded(fake_config_file: Path):
    cfg = load_config(fake_config_file)
    assert not cfg.using_example
