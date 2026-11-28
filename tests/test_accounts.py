"""Club accounts: registration + approval, per-club login, admin panel, developer panel."""

import random

import pytest
from fakes import fake_participants, fake_phone, fake_tc, participants_csv
from fastapi.testclient import TestClient
from test_api import PASSWORD, _generate, csrf, csv_upload, login, make_settings

from app.db import Store
from app.main import create_app
from app.passwords import check_strength, hash_password, verify_password

ADMIN_PW = "yonetim-sifre-123"
DEV_PW = "gelistirici-sifre-123"


def club_body(name="ROBOTİK ÖĞRENCİ TOPLULUĞU", **kw) -> dict:
    body = {
        "topluluk_adi": name,
        "danisman": {"unvan_ad": "DR. ÖĞR. ÜYESİ DENEME KİŞİ", "telefon": fake_phone(60)},
        "yonetim_kurulu": [
            {"ad": "ALİ DENEME", "gorev": "YÖNETİM KURULU BAŞKANI", "telefon": fake_phone(61)},
        ],
    }
    body.update(kw)
    return body


def register_body(**kw) -> dict:
    body = {
        **club_body(),
        "slug": "robotik",
        "member_password": "uye-sifresi-123",
        "admin_password": "yonetici-sifre-456",
        "iletisim": {
            "ad": "ZEYNEP DENEME",
            "gorev": "YK BAŞKANI",
            "eposta": "robotik@example.com",
            "telefon": "0500 000 00 65",
        },
        "kvkk_onay": True,
    }
    body.update(kw)
    return body


@pytest.fixture
def app(club):
    return create_app(make_settings(admin_password=ADMIN_PW, dev_password=DEV_PW), club=club)


@pytest.fixture
def c(app):
    with TestClient(app) as client:
        yield client


def headers(c) -> dict:
    return {"X-CSRF-Token": csrf(c)}


def dev_login(c) -> dict:
    h = headers(c)
    assert c.post("/api/dev/login", json={"password": DEV_PW}, headers=h).status_code == 200
    return h


def admin_login(c, password=ADMIN_PW) -> dict:
    h = login(c)
    r = c.post("/api/admin/login", json={"password": password}, headers=h)
    assert r.status_code == 200, r.text
    return h


# --------------------------------------------------------------------------- şifreler


def test_password_hashing():
    h = hash_password("guclu-sifre-1")
    assert h.startswith("scrypt$") and "guclu-sifre-1" not in h
    assert verify_password("guclu-sifre-1", h)
    assert not verify_password("yanlis", h) and not verify_password("x", None)
    assert hash_password("a") != hash_password("a")  # tuzlu


@pytest.mark.parametrize("pw", ["kisa1", "sadeceharfler", "12345678901"])
def test_weak_passwords(pw):
    assert check_strength(pw)


# --------------------------------------------------------------------------- kayıt


def test_register_requires_approval_then_login(c):
    r = c.post("/api/register", json=register_body(), headers=headers(c))
    assert r.status_code == 200, r.text
    h0 = headers(c)
    r = c.post("/api/login", json={"slug": "robotik", "password": "uye-sifresi-123"}, headers=h0)
    assert r.status_code == 401  # onay bekliyor

    h = dev_login(c)
    rows = c.get("/api/dev/communities").json()["communities"]
    rob = next(x for x in rows if x["slug"] == "robotik")
    assert rob["status"] == "pending" and rob["kvkk_version"]
    c.post(f"/api/dev/communities/{rob['id']}/status", json={"status": "active"}, headers=h)

    h = headers(c)
    r = c.post("/api/login", json={"slug": "robotik", "password": "uye-sifresi-123"}, headers=h)
    assert r.status_code == 200
    data = c.get("/api/config").json()
    assert data["topluluk_adi"] == "ROBOTİK ÖĞRENCİ TOPLULUĞU"
    assert [m["ad"] for m in data["yonetim_kurulu"]] == ["ALİ DENEME"]


@pytest.mark.parametrize(
    ("override", "fragment"),
    [
        ({"kvkk_onay": False}, "KVKK"),
        ({"admin_password": "uye-sifresi-123"}, "farklı"),
        ({"member_password": "kisa"}, "10"),
        ({"slug": "bosluklu ad!"}, "Kullanıcı adı"),
    ],
)
def test_register_validation(c, override, fragment):
    r = c.post("/api/register", json=register_body(**override), headers=headers(c))
    assert r.status_code == 422 and fragment in r.text


def test_register_duplicate_slug_and_bad_phone(c):
    h = headers(c)
    assert c.post("/api/register", json=register_body(), headers=h).status_code == 200
    r = c.post("/api/register", json=register_body(), headers=h)
    assert r.status_code == 422 and "kullanılıyor" in r.text
    bad = register_body(slug="baska", danisman={"unvan_ad": "DR. X Y", "telefon": "123"})
    r = c.post("/api/register", json=bad, headers=h)
    assert r.status_code == 422 and "telefon" in r.text and "123" not in r.text


def test_register_rate_limited(c):
    h = headers(c)
    codes = [
        c.post("/api/register", json=register_body(slug=f"kulup-{i}"), headers=h).status_code
        for i in range(4)
    ]
    assert codes[-1] == 429


def test_login_needs_community_when_several(c):
    store: Store = c.app.state.store
    store.create_community(
        slug="ikinci",
        data=club_body(),
        member_pw=hash_password("x-1234567890"),
        admin_pw=None,
        status="active",
    )
    h = headers(c)
    assert c.post("/api/login", json={"password": PASSWORD}, headers=h).status_code == 400
    r = c.post("/api/login", json={"slug": "ikinci", "password": PASSWORD}, headers=h)
    assert r.status_code == 401 and r.json()["detail"] == "Kullanıcı adı veya şifre hatalı."


def test_disabled_community_cannot_log_in(c):
    h = dev_login(c)
    cid = c.get("/api/dev/communities").json()["communities"][0]["id"]
    c.post(f"/api/dev/communities/{cid}/status", json={"status": "disabled"}, headers=h)
    h = headers(c)
    assert c.post("/api/login", json={"password": PASSWORD}, headers=h).status_code in (400, 401)


# --------------------------------------------------------------------------- yönetim paneli


def test_admin_requires_its_own_password(c):
    h = login(c)
    assert c.get("/api/admin/config").status_code == 403
    r = c.put("/api/admin/config", json=club_body(), headers=h)
    assert r.status_code == 403
    r = c.post("/api/admin/login", json={"password": PASSWORD}, headers=h)
    assert r.status_code == 401  # topluluk şifresi yönetim şifresi değildir


def test_admin_updates_board_and_advisor(c):
    h = admin_login(c)
    current = c.get("/api/admin/config").json()
    assert current["danisman"]["telefon"].startswith("+90 500 000 00")
    new = club_body(
        name="IEEE EGE ÖĞRENCİ TOPLULUĞU",
        danisman={"unvan_ad": "PROF. DR. YENİ DANIŞMAN", "telefon": "0500 000 00 70"},
        yonetim_kurulu=[
            {"ad": "YENİ BAŞKAN", "gorev": "YÖNETİM KURULU BAŞKANI", "telefon": fake_phone(71)},
            {"ad": "YENİ ÜYE", "gorev": "YÖNETİM KURULU ÜYESİ", "telefon": fake_phone(72)},
        ],
    )
    assert c.put("/api/admin/config", json=new, headers=h).status_code == 200
    saved = c.get("/api/admin/config").json()
    assert saved["danisman"] == {
        "unvan_ad": "PROF. DR. YENİ DANIŞMAN",
        "telefon": "+90 500 000 00 70",
    }
    assert [m["ad"] for m in c.get("/api/config").json()["yonetim_kurulu"]] == [
        "YENİ BAŞKAN",
        "YENİ ÜYE",
    ]
    # Dilekçe yeni danışmanla üretilir
    r = _generate(c, h, output="bilgilendirme_docx")
    from helpers import open_docx

    left = open_docx(r.content).tables[4].rows[0].cells[0].text
    assert "PROF. DR. YENİ DANIŞMAN" in left and "+90 500 000 00 70" in left


def test_admin_rejects_invalid_and_empty_board(c):
    h = admin_login(c)
    r = c.put("/api/admin/config", json=club_body(yonetim_kurulu=[]), headers=h)
    assert r.status_code == 422
    bad = club_body(yonetim_kurulu=[{"ad": "A B", "gorev": "ÜYE", "telefon": "12"}])
    assert c.put("/api/admin/config", json=bad, headers=h).status_code == 422


def test_admin_changes_passwords(c):
    h = admin_login(c)
    r = c.post("/api/admin/passwords", json={"member_password": "yeni-uye-sifre-9"}, headers=h)
    assert r.status_code == 200
    c.post("/api/logout", json={}, headers=h)
    h = headers(c)
    assert c.post("/api/login", json={"password": PASSWORD}, headers=h).status_code == 401
    r = c.post("/api/login", json={"password": "yeni-uye-sifre-9"}, headers=h)
    assert r.status_code == 200


def test_admin_session_does_not_carry_to_other_community(c):
    store: Store = c.app.state.store
    store.create_community(
        slug="ikinci",
        data=club_body(),
        member_pw=hash_password("ikinci-123456"),
        admin_pw=hash_password("ikinci-admin-1"),
        status="active",
    )
    h = headers(c)
    cid1 = store.community(slug="ieee-ege-ogrenci-toplulugu")["id"]
    assert cid1
    c.post(
        "/api/login", json={"slug": "ieee-ege-ogrenci-toplulugu", "password": PASSWORD}, headers=h
    )
    c.post("/api/admin/login", json={"password": ADMIN_PW}, headers=h)
    c.post("/api/login", json={"slug": "ikinci", "password": "ikinci-123456"}, headers=h)
    assert c.get("/api/admin/config").status_code == 403


def test_admin_deletes_community(c):
    h = admin_login(c)
    assert c.delete("/api/admin/community", headers=h).status_code == 200
    assert c.get("/api/config").status_code == 401
    h = headers(c)
    assert c.post("/api/login", json={"password": PASSWORD}, headers=h).status_code in (400, 401)


# --------------------------------------------------------------------------- geliştirici paneli


def test_dev_panel_disabled_without_password(club):
    app = create_app(make_settings(), club=club)
    with TestClient(app) as c:
        assert c.get("/dev").status_code == 404
        h = headers(c)
        assert c.post("/api/dev/login", json={"password": "x"}, headers=h).status_code == 404
        assert c.get("/api/dev/communities").status_code == 404


def test_dev_stats_count_usage_without_contents(c):
    h = login(c)
    rows = fake_participants(3)
    tc = fake_tc(random.Random(77))
    for out in ("dilekce_docx", "imza_docx"):
        r = _generate(
            c,
            h,
            output=out,
            csv=csv_upload(participants_csv(rows)),
            event={"gozetmen_var": True, "gozetmen": {"tc": tc}},
        )
        assert r.status_code == 200
    assert c.get("/api/dev/communities").status_code == 401
    dev_login(c)
    r = c.get("/api/dev/communities")
    stat = r.json()["communities"][0]
    assert stat["total"] == 2 and stat["last30"] == 2 and stat["last_used"]
    body = r.text
    assert tc not in body and all(p["tc"] not in body and p["ad_soyad"] not in body for p in rows)


def test_usage_table_has_no_content_columns():
    from app.db import usage_events

    assert {c.name for c in usage_events.columns} == {"id", "community_id", "created_at", "kind"}


def test_dev_login_wrong_password_and_rate_limit(c):
    h = headers(c)
    codes = [
        c.post("/api/dev/login", json={"password": "yanlis"}, headers=h).status_code
        for _ in range(7)
    ]
    assert codes[0] == 401 and codes[-1] == 429


# --------------------------------------------------------------------------- diğer


def test_generate_with_board_member_left_blank(c):
    h = login(c)
    r = _generate(c, h, output="bilgilendirme_docx", event={"yk_index": None})
    assert r.status_code == 200


def test_store_persists_across_restarts(tmp_path, club):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    settings = make_settings(admin_password=ADMIN_PW, database_url=url)
    app1 = create_app(settings, club=club)
    with TestClient(app1) as c1:
        h = admin_login(c1)
        c1.put("/api/admin/config", json=club_body(name="KALICI ÖĞRENCİ TOPLULUĞU"), headers=h)
    app2 = create_app(settings, club=club)  # ikinci açılış: yk.yaml tekrar aktarılmaz
    with TestClient(app2) as c2:
        login(c2)
        assert c2.get("/api/config").json()["topluluk_adi"] == "KALICI ÖĞRENCİ TOPLULUĞU"


def test_kvkk_page_served(c):
    r = c.get("/kvkk")
    assert r.status_code == 200 and "Aydınlatma" in r.text


def test_info_does_not_list_communities(c):
    data = c.get("/api/info").json()
    assert data == {"registration_open": True}
    assert c.get("/api/communities").status_code in (404, 405)


def test_username_is_case_insensitive(c):
    h = headers(c)
    r = c.post(
        "/api/login",
        json={"slug": "  IEEE-Ege-Ogrenci-Toplulugu ", "password": PASSWORD},
        headers=h,
    )
    assert r.status_code == 200


def test_admin_changes_username(c):
    store: Store = c.app.state.store
    store.create_community(
        slug="robotik",
        data=club_body(),
        member_pw=hash_password("rob-12345678"),
        admin_pw=None,
        status="active",
    )
    h = headers(c)
    c.post(
        "/api/login", json={"slug": "ieee-ege-ogrenci-toplulugu", "password": PASSWORD}, headers=h
    )
    assert c.post("/api/admin/login", json={"password": ADMIN_PW}, headers=h).status_code == 200
    body = {**club_body(name="IEEE EGE ÖĞRENCİ TOPLULUĞU"), "kullanici_adi": "robotik"}
    r = c.put("/api/admin/config", json=body, headers=h)
    assert r.status_code == 422 and "kullanılıyor" in r.text
    body["kullanici_adi"] = "IEEE-Ege"
    assert c.put("/api/admin/config", json=body, headers=h).status_code == 200
    assert c.get("/api/admin/config").json()["kullanici_adi"] == "ieee-ege"
    c.post("/api/logout", json={}, headers=h)
    h = headers(c)
    r = c.post("/api/login", json={"slug": "ieee-ege", "password": PASSWORD}, headers=h)
    assert r.status_code == 200


# --------------------------------------------------------------------------- iletişim kişisi


def test_contact_person_visible_only_to_developer(c):
    h = headers(c)
    assert c.post("/api/register", json=register_body(), headers=h).status_code == 200
    dev_login(c)
    r = c.get("/api/dev/communities")
    rob = next(x for x in r.json()["communities"] if x["slug"] == "robotik")
    assert rob["contact_name"] == "ZEYNEP DENEME" and rob["contact_role"] == "YK BAŞKANI"
    assert rob["contact"] == "robotik@example.com"
    assert rob["contact_phone"] == "+90 500 000 00 65"  # biçim düzeltilir
    # Danışman ve YK telefonları geliştirici paneline gitmez
    assert fake_phone(60) not in r.text and fake_phone(61) not in r.text


@pytest.mark.parametrize(
    ("field", "value", "fragment"),
    [("eposta", "gecersiz-adres", "e-posta"), ("telefon", "12", "telefon")],
)
def test_contact_person_validation(c, field, value, fragment):
    body = register_body()
    body["iletisim"][field] = value
    r = c.post("/api/register", json=body, headers=headers(c))
    assert r.status_code == 422 and fragment in r.text.lower() and value not in r.text


def test_admin_updates_contact_person(c):
    h = admin_login(c)
    assert c.get("/api/admin/config").json()["iletisim"]["ad"] == ""
    body = {
        **club_body(name="IEEE EGE ÖĞRENCİ TOPLULUĞU"),
        "iletisim": {
            "ad": "YENİ KİŞİ",
            "gorev": "",
            "eposta": "yeni@example.com",
            "telefon": "05000000066",
        },
    }
    assert c.put("/api/admin/config", json=body, headers=h).status_code == 200
    assert c.get("/api/admin/config").json()["iletisim"]["telefon"] == "+90 500 000 00 66"


def test_migration_adds_contact_columns_to_old_database(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    url = f"sqlite:///{tmp_path / 'eski.db'}"
    old = create_engine(url)
    with old.begin() as conn:  # ilk sürümün şeması: iletişim sütunları yok
        conn.execute(
            text(
                "CREATE TABLE communities (id INTEGER PRIMARY KEY,"
                " slug VARCHAR(40) UNIQUE NOT NULL,"
                " name VARCHAR(120) NOT NULL, name_text VARCHAR(120) NOT NULL DEFAULT '',"
                " advisor_name VARCHAR(120) NOT NULL DEFAULT '',"
                " advisor_phone VARCHAR(25) NOT NULL DEFAULT '', member_pw VARCHAR(200),"
                " admin_pw VARCHAR(200), status VARCHAR(10) NOT NULL DEFAULT 'pending',"
                " contact VARCHAR(200) NOT NULL DEFAULT '', created_at DATETIME NOT NULL,"
                " kvkk_version VARCHAR(20) NOT NULL DEFAULT '', kvkk_at DATETIME)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO communities (slug, name, status, contact, created_at)"
                " VALUES ('eski', 'ESKİ TOPLULUK', 'active', 'eski@example.com', '2026-11-28')"
            )
        )
    old.dispose()
    store = Store(url)
    cols = {col["name"] for col in inspect(store.engine).get_columns("communities")}
    assert {"contact_name", "contact_role", "contact_phone"} <= cols
    row = store.community(slug="eski")
    assert row["name"] == "ESKİ TOPLULUK" and row["contact"] == "eski@example.com"
    assert row["contact_name"] == ""
