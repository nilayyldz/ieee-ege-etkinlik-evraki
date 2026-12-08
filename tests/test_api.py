import base64
import io
import logging
import random

import pytest
from fakes import fake_participants, fake_tc, participants_csv
from fastapi.testclient import TestClient
from helpers import event_dict, open_docx

from app import log_filter
from app.main import create_app
from app.settings import Settings, SettingsError, load_settings

PASSWORD = "test-password-123"  # yalnızca test


def make_settings(**kw) -> Settings:
    base = dict(
        env="development",
        secret_key="t" * 48,
        password=PASSWORD,
        trust_proxy=False,
        force_https=False,
        enable_pdf=False,
        config_path=None,
    )
    base.update(kw)
    return Settings(**base)


@pytest.fixture
def client(club):
    app = create_app(make_settings(), club=club)
    with TestClient(app) as c:
        yield c


def csrf(c: TestClient) -> str:
    return c.get("/api/session").json()["csrf"]


def login(c: TestClient) -> dict:
    token = csrf(c)
    r = c.post("/api/login", json={"password": PASSWORD}, headers={"X-CSRF-Token": token})
    assert r.status_code == 200
    return {"X-CSRF-Token": token}


def csv_upload(data: bytes, name: str = "yanitlar.csv") -> dict:
    return {"filename": name, "content_b64": base64.b64encode(data).decode()}


# ------------------------------------------------------------------ başlıklar


def test_security_headers_on_every_response(client):
    for path in ("/", "/healthz", "/api/session", "/static/app.js", "/api/config"):
        r = client.get(path)
        h = r.headers
        assert h["cache-control"].startswith("no-store"), path
        assert "default-src 'self'" in h["content-security-policy"]
        assert "frame-ancestors 'none'" in h["content-security-policy"]
        assert h["x-content-type-options"] == "nosniff"
        assert h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "no-referrer"
        assert "server" not in h


def test_static_whitelist_blocks_traversal(client):
    assert client.get("/static/app.js").status_code == 200
    for bad in ("/static/..%2fmain.py", "/static/../main.py", "/static/secret.txt"):
        assert client.get(bad).status_code == 404


# ------------------------------------------------------------------ oturum / CSRF


def test_auth_required(client):
    assert client.get("/api/config").status_code == 401
    token = csrf(client)
    r = client.post("/api/preview", json={}, headers={"X-CSRF-Token": token})
    assert r.status_code == 401


def test_csrf_required(client):
    login(client)
    r = client.post("/api/preview", json={})
    assert r.status_code == 403
    r = client.post("/api/preview", json={}, headers={"X-CSRF-Token": "yanlis"})
    assert r.status_code == 403


def test_cross_origin_rejected(client):
    headers = login(client)
    r = client.post("/api/preview", json={}, headers={**headers, "Origin": "https://evil.example"})
    assert r.status_code == 403


def test_wrong_password(client):
    token = csrf(client)
    r = client.post("/api/login", json={"password": "yanlis"}, headers={"X-CSRF-Token": token})
    assert r.status_code == 401
    assert client.get("/api/config").status_code == 401


def test_login_rate_limited(client):
    token = csrf(client)
    codes = [
        client.post(
            "/api/login", json={"password": "x"}, headers={"X-CSRF-Token": token}
        ).status_code
        for _ in range(7)
    ]
    assert codes[:5] == [401] * 5
    assert codes[-1] == 429


def test_logout(client):
    headers = login(client)
    assert client.get("/api/config").status_code == 200
    client.post("/api/logout", json={}, headers=headers)
    assert client.get("/api/config").status_code == 401


def test_no_password_mode(club):
    app = create_app(make_settings(password=None), club=club)
    with TestClient(app) as c:
        s = c.get("/api/session").json()
        assert s["auth_required"] is False and s["authenticated"] is True
        assert s["community"]["name"] == "IEEE EGE ÖĞRENCİ TOPLULUĞU"
        assert c.get("/api/config").status_code == 200


# ------------------------------------------------------------------ yapılandırma


def test_config_endpoint(client, club):
    login(client)
    data = client.get("/api/config").json()
    assert data["topluluk_adi"] == "IEEE EGE ÖĞRENCİ TOPLULUĞU"
    assert len(data["yonetim_kurulu"]) == len(club.yonetim_kurulu)
    # Danışman ve YK telefonları önizleme için gönderilir (belgede zaten yer alırlar)
    assert data["danisman_tel"] == club.danisman.telefon
    assert data["yonetim_kurulu"][0]["telefon"] == club.yonetim_kurulu[0].telefon
    assert data["using_example"] is False
    assert len(data["today"]) == 10


def test_purpose_endpoint(client):
    headers = login(client)
    r = client.post(
        "/api/purpose", json={"etkinlik_adi": "Kod Kampı", "yer": "Bornova"}, headers=headers
    )
    assert r.json()["amac"].endswith(
        "''Kod Kampı'' etkinliğini Bornova'da gerçekleştirmeyi planlamaktadır."
    )


# ------------------------------------------------------------------ önizleme


def test_preview_masks_tc_and_phone(client):
    headers = login(client)
    rows = fake_participants(12)
    r = client.post(
        "/api/preview", json={"csv": csv_upload(participants_csv(rows))}, headers=headers
    )
    assert r.status_code == 200
    body = r.text
    data = r.json()
    assert data["count"] == 12
    for p in rows:
        assert p["tc"] not in body
        assert p["telefon"] not in body
    assert data["rows"][0]["tc"].count("*") == 7


def test_preview_without_csv(client):
    headers = login(client)
    data = client.post("/api/preview", json={}, headers=headers).json()
    assert data["count"] == 0 and data["rows"] == []


def test_preview_supervisor_tc_warning(client):
    headers = login(client)
    r = client.post("/api/preview", json={"gozetmen": {"tc": "12345678901"}}, headers=headers)
    warnings = r.json()["warnings"]
    assert any("Gözetmen TC" in w for w in warnings)
    assert "12345678901" not in r.text
    ok_tc = fake_tc(random.Random(9))
    r = client.post("/api/preview", json={"gozetmen": {"tc": ok_tc}}, headers=headers)
    assert not any("Gözetmen TC" in w for w in r.json()["warnings"])


def test_preview_manual_mapping(client):
    headers = login(client)
    data = participants_csv(
        fake_participants(2),
        headers={
            "ogrenci_no": "Numara",
            "tc": "Kimlik",
            "ad_soyad": "Katılımcı",
            "bolum": "Okul Bilgisi",
            "telefon": "İletişim",
        },
        extra_columns=False,
    )
    r = client.post("/api/preview", json={"csv": csv_upload(data)}, headers=headers).json()
    assert "bolum" in r["unmapped"]
    r = client.post(
        "/api/preview",
        json={"csv": csv_upload(data), "mapping": {"bolum": "Okul Bilgisi", "telefon": "İletişim"}},
        headers=headers,
    ).json()
    assert r["unmapped"] == []


# ------------------------------------------------------------------ üretim


def _generate(client, headers, **kw):
    payload = {"event": event_dict(**kw.pop("event", {})), **kw}
    return client.post("/api/generate", json=payload, headers=headers)


def test_generate_dilekce_word(client):
    headers = login(client)
    rows = fake_participants(31)
    r = _generate(client, headers, csv=csv_upload(participants_csv(rows)), sort_by_name=True)
    assert r.status_code == 200
    assert "wordprocessingml" in r.headers["content-type"]
    assert r.headers["cache-control"].startswith("no-store")
    cd = r.headers["content-disposition"]
    assert 'filename="Dilekce.docx"' in cd and "filename*=UTF-8''Dilek%C3%A7e.docx" in cd
    doc = open_docx(r.content)
    assert len(doc.sections) == 2  # dikey bilgilendirme + yatay katılım formu
    text = " ".join(c.text for t in doc.tables for row in t.rows for c in row.cells)
    assert "BİLGİLENDİRME FORMU" in text
    for p in rows:
        assert p["tc"] in text


def info_from(r):
    """Bilgilendirme formu = birleşik belgenin ilk tabloları."""
    return open_docx(r.content)


@pytest.mark.parametrize("index", range(5))
def test_generate_each_member(client, club, index):
    headers = login(client)
    r = _generate(client, headers, event={"yk_index": index})
    assert r.status_code == 200
    right = info_from(r).tables[4].rows[0].cells[1].text
    assert club.yonetim_kurulu[index].ad in right


def test_generate_invalid_member(client):
    headers = login(client)
    assert _generate(client, headers, event={"yk_index": 9}).status_code == 422


def test_generate_supervisor_invalid_tc_still_generates(client):
    headers = login(client)
    r = _generate(
        client,
        headers,
        event={"gozetmen_var": True, "gozetmen": {"tc": "12345678901", "telefon": "05000000044"}},
    )
    assert r.status_code == 200
    doc = info_from(r)
    paras = [p.text for p in doc.tables[3].rows[2].cells[0].paragraphs]
    assert "TC Kimlik No.: 12345678901" in paras
    assert "Telefon No.: +90 500 000 00 44" in paras


def test_validation_error_does_not_echo_input(client):
    headers = login(client)
    marker = "GIZLI" + "7" * 30
    r = _generate(client, headers, event={"gozetmen": {"tc": marker}, "gozetmen_var": True})
    assert r.status_code == 422
    assert marker not in r.text
    r = _generate(client, headers, event={"baslama_tarihi": marker})
    assert r.status_code == 422 and marker not in r.text


def test_formula_injection_not_in_output(client):
    headers = login(client)
    data = 'Ad Soyad,Öğrenci No,Telefon\n=HYPERLINK("http://x"),1,+90 500 000 00 01\n@SUM(A1),2,\n'
    r = _generate(client, headers, csv=csv_upload(data.encode()), output="imza_docx")
    sign = open_docx(r.content)
    cells = [c.text for t in sign.tables[1:] for row in t.rows for c in row.cells]
    assert not any(c.startswith(("=", "@", "-")) for c in cells)
    assert "+90 500 000 00 01" in cells  # telefon normalize edilir


# ------------------------------------------------------------------ dosya güvenliği


def test_wrong_file_type_rejected(client):
    headers = login(client)
    r = client.post(
        "/api/preview",
        json={"csv": csv_upload(b"MZ\x90\x00binary", name="virus.exe")},
        headers=headers,
    )
    assert r.status_code == 400
    r = client.post(
        "/api/preview",
        json={"csv": csv_upload(b"\x89PNG\r\n\x1a\n\x00\x00\x00", name="x.csv")},
        headers=headers,
    )
    assert r.status_code == 400


def test_invalid_base64_rejected(client):
    headers = login(client)
    r = client.post(
        "/api/preview", json={"csv": {"filename": "a.csv", "content_b64": "%%%"}}, headers=headers
    )
    assert r.status_code == 400


def test_large_body_rejected(client):
    headers = login(client)
    big = b"a" * (25 * 1024 * 1024)
    r = client.post(
        "/api/preview", content=big, headers={**headers, "Content-Type": "application/json"}
    )
    assert r.status_code == 413


def test_large_csv_rejected(client):
    headers = login(client)
    big = b"Ad Soyad\n" + b"x" * (2 * 1024 * 1024 + 10)
    r = client.post("/api/preview", json={"csv": csv_upload(big)}, headers=headers)
    assert r.status_code in (400, 413, 422)


def test_unknown_fields_rejected(client):
    headers = login(client)
    r = client.post("/api/preview", json={"evil": 1}, headers=headers)
    assert r.status_code == 422


# ------------------------------------------------------------------ HTTPS / production


def test_https_redirect_and_hsts(club):
    app = create_app(make_settings(force_https=True, trust_proxy=True), club=club)
    with TestClient(app, base_url="http://testserver") as c:
        r = c.get("/", follow_redirects=False)
        assert r.status_code == 308
        assert r.headers["location"].startswith("https://")
        assert c.get("/healthz").status_code == 200
        r = c.get("/", headers={"X-Forwarded-Proto": "https"})
        assert r.status_code == 200
        assert "max-age" in r.headers["strict-transport-security"]


def test_production_requires_secrets():
    with pytest.raises(SettingsError):
        load_settings({"APP_ENV": "production"})
    with pytest.raises(SettingsError):
        load_settings(
            {"APP_ENV": "production", "SECRET_KEY": "x" * 40, "APP_PASSWORD": "change-me"}
        )
    s = load_settings({"APP_ENV": "production", "SECRET_KEY": "x" * 40, "APP_PASSWORD": "y" * 12})
    assert s.production and s.force_https and s.auth_required


def test_docs_disabled_in_production(club):
    app = create_app(make_settings(env="production"), club=club)
    with TestClient(app) as c:
        assert c.get("/docs").status_code == 404
        assert c.get("/openapi.json").status_code == 404


# ------------------------------------------------------------------ loglar


@pytest.fixture
def log_stream():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    root = logging.getLogger()
    root.addHandler(handler)
    old_level = root.level
    root.setLevel(logging.DEBUG)
    log_filter.install(logging.DEBUG)
    yield stream
    root.removeHandler(handler)
    root.setLevel(old_level)


def test_redact_function():
    tc = fake_tc(random.Random(2))
    text = f"tc={tc} tel=0500 000 00 12 tel2=+90 (500) 000-00-13 tarih=28.11.2026"
    out = log_filter.redact(text)
    assert tc not in out and "000 00 12" not in out and "000-00-13" not in out
    assert "28.11.2026" in out


def test_logs_redact_tc_and_phone(log_stream):
    tc = fake_tc(random.Random(4))
    logger = logging.getLogger("app.test")
    logger.warning("katılımcı %s telefon %s", tc, "+90 500 000 00 55")
    try:
        raise ValueError(f"bozuk kayıt {tc}")
    except ValueError:
        logger.exception("hata")
    out = log_stream.getvalue()
    assert tc not in out
    assert "000 00 55" not in out
    assert "[TC-MASKELİ]" in out and "[TEL-MASKELİ]" in out


def test_request_logs_contain_no_personal_data(club, log_stream):
    app = create_app(make_settings(), club=club)
    rows = fake_participants(5)
    with TestClient(app) as c:
        headers = login(c)
        c.post("/api/preview", json={"csv": csv_upload(participants_csv(rows))}, headers=headers)
        _generate(
            c,
            headers,
            csv=csv_upload(participants_csv(rows)),
            event={"gozetmen_var": True, "gozetmen": {"tc": rows[0]["tc"]}},
        )
        _generate(c, headers, event={"gozetmen": {"tc": "Z" * 50}, "gozetmen_var": True})
    out = log_stream.getvalue()
    for p in rows:
        assert p["tc"] not in out and p["telefon"] not in out and p["ad_soyad"] not in out


def test_unhandled_error_is_generic_and_logged_without_message(club, log_stream, monkeypatch):
    from app import main

    tc = fake_tc(random.Random(8))

    def boom(*_a, **_k):
        raise RuntimeError(f"secret {tc}")

    monkeypatch.setattr(main, "build_output", boom)
    app = create_app(make_settings(), club=club)
    with TestClient(app, raise_server_exceptions=False) as c:
        headers = login(c)
        r = _generate(c, headers)
    assert r.status_code == 500
    assert tc not in r.text and "secret" not in r.text
    assert tc not in log_stream.getvalue()
    assert "RuntimeError" in log_stream.getvalue()


def test_config_from_environment_variable(fake_yaml):
    app = create_app(make_settings(password=None, config_yaml=fake_yaml))
    with TestClient(app) as c:
        data = c.get("/api/config").json()
    assert data["using_example"] is False
    assert data["topluluk_adi"] == "IEEE EGE ÖĞRENCİ TOPLULUĞU"


def test_spoofed_forwarded_for_does_not_bypass_rate_limit(club):
    app = create_app(make_settings(trust_proxy=True), club=club)
    with TestClient(app) as c:
        token = csrf(c)
        codes = []
        for i in range(7):
            # İstemci soldaki değerleri değiştirebilir; vekilin eklediği sağdaki sabittir.
            xff = f"10.0.0.{i}, 203.0.113.7"
            r = c.post(
                "/api/login",
                json={"password": "x"},
                headers={"X-CSRF-Token": token, "X-Forwarded-For": xff},
            )
            codes.append(r.status_code)
        assert codes[-1] == 429


def test_https_redirect_ignores_forwarded_host(club):
    app = create_app(make_settings(force_https=True, trust_proxy=True), club=club)
    with TestClient(app, base_url="http://testserver") as c:
        r = c.get("/", headers={"X-Forwarded-Host": "evil.example"}, follow_redirects=False)
        assert r.status_code == 308
        assert r.headers["location"].startswith("https://testserver/")


def test_session_cookie_is_browser_session_only(client):
    token = csrf(client)
    r = client.post("/api/login", json={"password": PASSWORD}, headers={"X-CSRF-Token": token})
    cookie = r.headers["set-cookie"].lower()
    assert "max-age" not in cookie and "expires" not in cookie


def test_login_expires_server_side(club, monkeypatch):
    import time as _time

    app = create_app(make_settings(), club=club)
    with TestClient(app) as c:
        login(c)
        assert c.get("/api/config").status_code == 200
        real = _time.time
        monkeypatch.setattr(_time, "time", lambda: real() + 3 * 3600)
        assert c.get("/api/config").status_code == 401
