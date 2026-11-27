"""Public demo mode: no password, always the fake example config."""

from fastapi.testclient import TestClient
from test_api import make_settings

from app.main import create_app
from app.settings import load_settings

STRONG_SECRET = "s" * 40


def demo_app(**kw):
    return create_app(make_settings(password=None, demo=True, **kw))


def test_demo_needs_no_password_in_production():
    s = load_settings(
        {
            "APP_ENV": "production",
            "SECRET_KEY": STRONG_SECRET,
            "DEMO_MODE": "1",
            "APP_PASSWORD": "ignored-password",
        }
    )
    assert s.demo and not s.auth_required


def test_demo_ignores_real_config_sources(fake_config_file, fake_yaml):
    s = load_settings(
        {
            "APP_ENV": "production",
            "SECRET_KEY": STRONG_SECRET,
            "DEMO_MODE": "1",
            "YK_CONFIG_PATH": str(fake_config_file),
            "YK_CONFIG_YAML": fake_yaml,
        }
    )
    assert s.config_path is None and s.config_yaml is None


def test_demo_uses_example_config_even_if_real_one_given(fake_yaml):
    app = demo_app(config_yaml=fake_yaml)
    with TestClient(app) as c:
        data = c.get("/api/config").json()
    assert data["demo"] is True
    assert data["topluluk_adi"] == "ÖRNEK ÖĞRENCİ TOPLULUĞU"
    assert all(
        m["ad"] in {"ALİ ÖRNEK", "ZEYNEP DENEME", "CAN SAHTE"} for m in data["yonetim_kurulu"]
    )


def test_demo_example_csv_only_in_demo(club):
    with TestClient(demo_app()) as c:
        r = c.get("/api/demo/example-csv")
        assert r.status_code == 200 and "Öğrenci" in r.text
    with TestClient(create_app(make_settings(), club=club)) as c:
        assert c.get("/api/demo/example-csv").status_code == 404


def test_production_without_demo_still_requires_password():
    import pytest

    from app.settings import SettingsError

    with pytest.raises(SettingsError):
        load_settings({"APP_ENV": "production", "SECRET_KEY": STRONG_SECRET})
