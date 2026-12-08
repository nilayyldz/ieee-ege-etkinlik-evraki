"""FastAPI application: JSON API + static single-page UI.

Personal data entered while preparing a petition (CSV, TC numbers, phones, CVs,
supervisor) only lives in memory for the duration of a request. The database holds club
accounts (name, advisor, board), password hashes and anonymous usage counts.
"""

from __future__ import annotations

import hmac
import html
import logging
import re
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from starlette.middleware.sessions import SessionMiddleware

from app import log_filter
from app.attachments import AttachmentError
from app.config_loader import EXAMPLE_CONFIG, ClubConfig, ConfigError, load_config, parse_config
from app.csv_import import CsvError
from app.db import SLUG_RE, Store, StoreError, slugify
from app.fill_info_form import default_purpose
from app.models import EventForm, GenerateRequest, PreviewRequest
from app.passwords import check_strength, hash_password, verify_password
from app.pdf import PdfError
from app.security import (
    RateLimiter,
    SecurityMiddleware,
    client_ip,
    ensure_csrf_token,
    read_limited_body,
    verify_csrf,
)
from app.service import PdfUnavailable, Templates, pdf_available, preview
from app.service import generate as build_output
from app.settings import Settings, load_settings
from app.validators import normalize_phone

STATIC_DIR = Path(__file__).resolve().parent / "static"
ROOT = STATIC_DIR.parent.parent
IMAGE_NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,60}\.(webp|png|svg)")
TZ = ZoneInfo("Europe/Istanbul")
KVKK_VERSION = "2026-11-28.2"
EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
logger = logging.getLogger("app")

# (istek sayısı, saniye) — IP başına
RATE_LIMITS = {
    "login": (5, 60), "admin": (5, 60), "dev": (5, 60), "register": (3, 3600),
    "preview": (30, 60), "generate": (30, 60), "purpose": (60, 60), "save": (20, 60),
}

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=25)]
Password = Annotated[str, StringConstraints(max_length=200)]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginBody(_Body):
    slug: Annotated[str, StringConstraints(max_length=40)] = ""
    password: Password = ""


class PasswordBody(_Body):
    password: Password = ""


class PurposeBody(_Body):
    etkinlik_adi: str = ""
    yer: str = ""


class AdvisorIn(_Body):
    unvan_ad: Short
    telefon: Phone


class MemberIn(_Body):
    ad: Short
    gorev: Short
    telefon: Phone


class ClubIn(_Body):
    topluluk_adi: Short
    topluluk_adi_metin: Short = ""
    danisman: AdvisorIn
    yonetim_kurulu: list[MemberIn] = Field(min_length=1, max_length=30)

    def as_data(self) -> dict:
        data = self.model_dump()
        if not data["topluluk_adi_metin"]:
            data.pop("topluluk_adi_metin")
        return data


class ContactIn(_Body):
    """Topluluğun tek iletişim kişisi (yalnızca geliştirici panelinde görünür)."""

    ad: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=120)]
    gorev: Short = ""
    eposta: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=200)]
    telefon: Phone

    def normalised(self) -> dict:
        if not EMAIL_RE.fullmatch(self.eposta):
            raise HTTPException(status_code=422, detail="İletişim e-postası geçersiz.")
        phone = normalize_phone(self.telefon)
        if phone is None:
            raise HTTPException(
                status_code=422, detail="İletişim telefonu geçersiz (beklenen: 05XX XXX XX XX)."
            )
        return {"ad": self.ad, "gorev": self.gorev, "eposta": self.eposta, "telefon": phone}


class RegisterBody(ClubIn):
    slug: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    member_password: Password
    admin_password: Password
    iletisim: ContactIn
    # Tek onay kutusu: aydınlatma metni + ilgili kişilerin izni + yurt dışında saklama
    kvkk_onay: bool


class AdminClubIn(ClubIn):
    kullanici_adi: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    iletisim: ContactIn | None = None

    def as_data(self) -> dict:
        data = super().as_data()
        data.pop("kullanici_adi", None)
        data.pop("iletisim", None)
        return data


class PasswordsBody(_Body):
    member_password: Password = ""
    admin_password: Password = ""


class StatusBody(_Body):
    status: Literal["pending", "active", "disabled"]


def content_disposition(filename: str) -> str:
    """ASCII fallback + RFC 5987 UTF-8 name (``Dilekçe.pdf``). Names are server-made."""
    ascii_name = filename.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU"))
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"


def _safe_errors(exc: ValidationError | RequestValidationError) -> list[dict]:
    """Validation errors without the offending input (it may be personal data)."""
    out = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e.get("loc", ()) if x not in ("body",))
        msg = e.get("msg", "Geçersiz değer")
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, "):]
        out.append({"alan": loc, "mesaj": msg})
    return out


def _legacy_club(settings: Settings) -> ClubConfig:
    if settings.demo:
        return parse_config(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    if settings.config_yaml:
        return parse_config(settings.config_yaml)
    return load_config(settings.config_path)


def _club_data(club: ClubConfig) -> dict:
    return {
        "topluluk_adi": club.topluluk_adi,
        "topluluk_adi_metin": club.topluluk_adi_metin,
        "danisman": {"unvan_ad": club.danisman.unvan_ad, "telefon": club.danisman.telefon},
        "yonetim_kurulu": [
            {"ad": m.ad, "gorev": m.gorev, "telefon": m.telefon} for m in club.yonetim_kurulu
        ],
    }


def _seed(store: Store, settings: Settings, club: ClubConfig | None) -> None:
    """First start: import the club from yk.yaml (or the test/demo config) into the DB."""
    if not store.is_empty():
        return
    if club is None:
        try:
            club = _legacy_club(settings)
        except ConfigError:
            logger.error("Yapılandırma geçersiz; config/yk.yaml dosyasını kontrol edin.")
            raise
    slug = "demo" if settings.demo else slugify(club.topluluk_adi)
    store.create_community(
        slug=slug,
        data=_club_data(club),
        member_pw=hash_password(settings.password) if settings.password else None,
        admin_pw=hash_password(settings.admin_password) if settings.admin_password else None,
        status="active",
    )
    logger.info("İlk topluluk veritabanına aktarıldı.")


def create_app(
    settings: Settings | None = None,
    club: ClubConfig | None = None,
    templates: Templates | None = None,
    store: Store | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    log_filter.install()
    store = store or Store(settings.database_url)
    _seed(store, settings, club)
    templates = templates or Templates.load()
    limiter = RateLimiter()
    max_age = settings.session_max_age

    app = FastAPI(
        title="Etkinlik Evrakı",
        debug=False,
        docs_url=None if settings.production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.production else "/openapi.json",
    )
    app.state.limiter = limiter
    app.state.settings = settings
    app.state.store = store

    https_only = settings.force_https
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key,
        session_cookie="__Host-sess" if https_only else "sess",
        max_age=None,  # tarayıcı oturumu çerezi: tarayıcı kapanınca silinir
        same_site="strict",
        https_only=https_only,
    )
    app.add_middleware(SecurityMiddleware, settings=settings)

    # --- error handlers: never echo input, never leak stack traces ---------------
    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        return JSONResponse({"detail": "Geçersiz istek.", "hatalar": _safe_errors(exc)}, 422)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        frames = traceback.extract_tb(exc.__traceback__)
        where = " <- ".join(f"{Path(f.filename).name}:{f.lineno}" for f in reversed(frames[-4:]))
        logger.error("Beklenmeyen hata: %s (%s)", type(exc).__name__, where)
        return JSONResponse({"detail": "Beklenmeyen bir hata oluştu."}, 500)

    # --- oturum yardımcıları -----------------------------------------------------
    def fresh(request: Request, key: str) -> bool:
        at = request.session.get(key)
        return isinstance(at, (int, float)) and 0 <= time.time() - at <= max_age

    def open_community() -> dict | None:
        """Tek aktif topluluk şifresizse (demo/test) oturumsuz kullanılabilir."""
        active = store.active_communities()
        if len(active) == 1 and (settings.demo or not active[0]["member_pw"]):
            return active[0]
        return None

    def current_cid(request: Request) -> int | None:
        cid = request.session.get("cid")
        if isinstance(cid, int) and fresh(request, "auth_at"):
            row = store.community(cid=cid)
            if row and row["status"] == "active":
                return cid
        oc = open_community()
        return oc["id"] if oc else None

    def is_admin(request: Request, cid: int) -> bool:
        if settings.demo:
            return True
        return request.session.get("admin_cid") == cid and fresh(request, "admin_at")

    def limit(request: Request, bucket: str) -> None:
        n, window = RATE_LIMITS[bucket]
        limiter.check(bucket, client_ip(request, settings.trust_proxy), n, window)

    def guard(request: Request, bucket: str) -> int:
        limit(request, bucket)
        verify_csrf(request, settings.trust_proxy)
        cid = current_cid(request)
        if cid is None:
            raise HTTPException(status_code=401, detail="Oturum açmanız gerekiyor.")
        return cid

    def admin_guard(request: Request, bucket: str = "save") -> int:
        cid = guard(request, bucket)
        if not is_admin(request, cid):
            raise HTTPException(status_code=403, detail="Yönetim paneli şifresi gerekiyor.")
        return cid

    def dev_guard(request: Request) -> None:
        if not settings.dev_password:
            raise HTTPException(status_code=404)
        limit(request, "save")
        verify_csrf(request, settings.trust_proxy)
        if not fresh(request, "dev_at"):
            raise HTTPException(status_code=401, detail="Geliştirici girişi gerekiyor.")

    def club_for(cid: int) -> ClubConfig:
        try:
            return store.club(cid)
        except StoreError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None

    async def parse_body(request: Request, model: type[BaseModel]):
        raw = await read_limited_body(request, settings.max_body_bytes)
        try:
            return model.model_validate_json(raw)
        except ValidationError as exc:
            raise HTTPException(
                status_code=422, detail={"detail": "Geçersiz istek.", "hatalar": _safe_errors(exc)}
            ) from None

    def new_session(request: Request, **values) -> None:
        csrf = request.session.get("csrf")
        request.session.clear()  # session fixation'a karşı
        request.session.update({"csrf": csrf, **values})

    # --- sayfalar ve statik dosyalar -------------------------------------------------
    @app.get("/healthz", include_in_schema=False)
    def healthz():
        return {"ok": True}

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    @app.get("/dev", include_in_schema=False)
    def dev_page():
        if not settings.dev_password:
            raise HTTPException(status_code=404)
        return FileResponse(STATIC_DIR / "dev.html", media_type="text/html")

    kvkk_html = (
        (STATIC_DIR / "kvkk.html").read_text(encoding="utf-8")
        .replace("{{KVKK_VERSION}}", KVKK_VERSION)
        .replace("{{OPERATOR_CONTACT}}", html.escape(settings.operator_contact))
    )

    @app.get("/kvkk", include_in_schema=False)
    def kvkk_page():
        return HTMLResponse(kvkk_html)

    @app.get("/static/{name}", include_in_schema=False)
    def static(name: str):
        allowed = {
            "app.js": "text/javascript",
            "dev.js": "text/javascript",
            "style.css": "text/css",
            "favicon.svg": "image/svg+xml",
        }
        if name not in allowed:  # sabit liste: path traversal mümkün değil
            raise HTTPException(status_code=404)
        return FileResponse(STATIC_DIR / name, media_type=allowed[name])

    # Maskot görselleri: başlangıçta klasördeki dosyalardan sabit bir liste çıkarılır.
    image_types = {".webp": "image/webp", ".png": "image/png", ".svg": "image/svg+xml"}
    images = {
        f.name: image_types[f.suffix]
        for f in (STATIC_DIR / "img").glob("*")
        if f.suffix in image_types and IMAGE_NAME_RE.fullmatch(f.name)
    }

    @app.get("/static/img/{name}", include_in_schema=False)
    def image(name: str):
        if name not in images:
            raise HTTPException(status_code=404)
        return FileResponse(STATIC_DIR / "img" / name, media_type=images[name])

    example_csv = ROOT / "examples" / "katilimcilar.example.csv"

    @app.get("/api/demo/example-csv", include_in_schema=False)
    def demo_csv():
        if not settings.demo or not example_csv.exists():
            raise HTTPException(status_code=404)
        return FileResponse(example_csv, media_type="text/csv")

    @app.get("/api/mascots", include_in_schema=False)
    def mascots():
        return {"images": sorted(n for n in images if n != "group.webp")}

    # --- topluluk girişi ---------------------------------------------------------------
    @app.get("/api/info")
    def public_info():
        # Topluluk listesi bilinçli olarak gösterilmez; giriş kullanıcı adıyla yapılır.
        return {"registration_open": not settings.demo}

    @app.get("/api/session")
    def session(request: Request):
        cid = current_cid(request)
        row = store.community(cid=cid) if cid else None
        return {
            "csrf": ensure_csrf_token(request),
            "auth_required": open_community() is None,
            "authenticated": cid is not None,
            "community": {"slug": row["slug"], "name": row["name"]} if row else None,
            "admin": bool(cid and is_admin(request, cid)),
            "demo": settings.demo,
        }

    @app.post("/api/login")
    async def login(request: Request):
        limit(request, "login")
        verify_csrf(request, settings.trust_proxy)
        body = await parse_body(request, LoginBody)
        active = store.active_communities()
        username = body.slug.strip().lower()
        if username:
            row = next((c for c in active if c["slug"] == username), None)
        elif len(active) == 1:
            row = active[0]
        else:
            raise HTTPException(status_code=400, detail="Kullanıcı adınızı girin.")
        ok = row is not None and (
            verify_password(body.password, row["member_pw"]) if row["member_pw"] else True
        )
        if not ok:
            logger.warning("Başarısız giriş denemesi.")
            raise HTTPException(status_code=401, detail="Kullanıcı adı veya şifre hatalı.")
        new_session(request, cid=row["id"], auth_at=int(time.time()))
        return {"ok": True}

    @app.post("/api/logout")
    async def logout(request: Request):
        verify_csrf(request, settings.trust_proxy)
        request.session.clear()
        return {"ok": True}

    @app.get("/api/config")
    def config(request: Request):
        cid = current_cid(request)
        if cid is None:
            raise HTTPException(status_code=401, detail="Oturum açmanız gerekiyor.")
        club = club_for(cid)
        row = store.community(cid=cid)
        return {
            "topluluk_adi": club.title_name,
            "topluluk_adi_metin": club.topluluk_adi_metin,
            # Önizleme için: bu bilgiler zaten üyenin indireceği belgede yer alır.
            "danisman_ad": club.danisman.unvan_ad,
            "danisman_tel": club.danisman.telefon,
            "yonetim_kurulu": [
                {"index": i, "ad": m.ad, "gorev": m.gorev, "telefon": m.telefon}
                for i, m in enumerate(club.yonetim_kurulu)
            ],
            "using_example": False,
            "demo": settings.demo,
            "admin_enabled": settings.demo or bool(row["admin_pw"]),
            "persistent": store.persistent,
            "warnings": list(club.warnings),
            "today": datetime.now(TZ).date().isoformat(),
            "pdf_available": pdf_available(settings.enable_pdf),
        }

    # --- dilekçe -------------------------------------------------------------------------
    @app.post("/api/purpose")
    async def purpose(request: Request):
        cid = guard(request, "purpose")
        body = await parse_body(request, PurposeBody)
        if not body.etkinlik_adi.strip() or not body.yer.strip():
            return {"amac": ""}
        try:
            ev = EventForm(
                etkinlik_adi=body.etkinlik_adi[:200], yer=body.yer[:200],
                baslama_tarihi="2000-01-01", dilekce_tarihi="2000-01-01",
            )
        except ValidationError:
            return {"amac": ""}
        return {"amac": default_purpose(ev, club_for(cid))}

    @app.post("/api/preview")
    async def preview_route(request: Request):
        cid = guard(request, "preview")
        req = await parse_body(request, PreviewRequest)
        try:
            return preview(req, club_for(cid))
        except CsvError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.post("/api/generate")
    async def generate(request: Request):
        cid = guard(request, "generate")
        req = await parse_body(request, GenerateRequest)
        club = club_for(cid)
        if req.event.yk_index is not None and req.event.yk_index >= len(club.yonetim_kurulu):
            raise HTTPException(status_code=422, detail="Seçilen YK üyesi bulunamadı.")
        try:
            result = build_output(req, club, templates, settings.enable_pdf)
        except (CsvError, AttachmentError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except PdfUnavailable as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None
        except PdfError:
            raise HTTPException(
                status_code=502, detail="PDF dönüşümü başarısız oldu; Word (.docx) deneyin."
            ) from None
        store.log_usage(cid, req.output)  # yalnızca sayım: içerik saklanmaz
        headers = {"Content-Disposition": content_disposition(result.filename)}
        return Response(result.data, media_type=result.media_type, headers=headers)

    # --- kayıt ---------------------------------------------------------------------------
    @app.post("/api/register")
    async def register(request: Request):
        if settings.demo:
            raise HTTPException(status_code=403, detail="Demo'da yeni topluluk açılamaz.")
        limit(request, "register")
        verify_csrf(request, settings.trust_proxy)
        body = await parse_body(request, RegisterBody)
        if not body.kvkk_onay:
            raise HTTPException(status_code=422, detail="KVKK onayı gereklidir.")
        for pw in (body.member_password, body.admin_password):
            problem = check_strength(pw)
            if problem:
                raise HTTPException(status_code=422, detail=problem)
        if body.member_password == body.admin_password:
            raise HTTPException(
                status_code=422, detail="Yönetim şifresi topluluk şifresinden farklı olmalı."
            )
        slug = (body.slug or slugify(body.topluluk_adi)).lower()
        if not SLUG_RE.fullmatch(slug):
            raise HTTPException(
                status_code=422,
                detail="Kullanıcı adı 4-40 karakter olmalı; küçük harf, rakam ve tire içerebilir.",
            )
        try:
            store.create_community(
                slug=slug, data=body.as_data(), status="pending",
                contact=body.iletisim.normalised(),
                member_pw=hash_password(body.member_password),
                admin_pw=hash_password(body.admin_password), kvkk_version=KVKK_VERSION,
            )
        except StoreError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        logger.info("Yeni topluluk başvurusu alındı.")
        return {"ok": True, "slug": slug}

    # --- yönetim paneli ------------------------------------------------------------------
    @app.post("/api/admin/login")
    async def admin_login(request: Request):
        cid = guard(request, "admin")
        body = await parse_body(request, PasswordBody)
        row = store.community(cid=cid)
        if not settings.demo and not verify_password(body.password, row["admin_pw"]):
            logger.warning("Başarısız yönetim girişi.")
            raise HTTPException(status_code=401, detail="Yönetim şifresi hatalı.")
        request.session.update({"admin_cid": cid, "admin_at": int(time.time())})
        return {"ok": True}

    @app.get("/api/admin/config")
    def admin_config(request: Request):
        cid = current_cid(request)
        if cid is None or not is_admin(request, cid):
            raise HTTPException(status_code=403, detail="Yönetim paneli şifresi gerekiyor.")
        return {
            **store.data(cid), "kullanici_adi": store.community(cid=cid)["slug"],
            "iletisim": store.contact(cid),
            "persistent": store.persistent, "demo": settings.demo,
        }

    @app.put("/api/admin/config")
    async def admin_save(request: Request):
        cid = admin_guard(request)
        body = await parse_body(request, AdminClubIn)
        if settings.demo:
            raise HTTPException(status_code=403, detail="Demo'da değişiklikler kaydedilmez.")
        try:
            contact = body.iletisim.normalised() if body.iletisim else None
            if body.kullanici_adi:
                store.set_slug(cid, body.kullanici_adi.lower())
            if contact:
                store.set_contact(cid, contact)
            club = store.update_club(cid, body.as_data())
        except StoreError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        return {"ok": True, "warnings": list(club.warnings)}

    @app.post("/api/admin/passwords")
    async def admin_passwords(request: Request):
        cid = admin_guard(request)
        body = await parse_body(request, PasswordsBody)
        if settings.demo:
            raise HTTPException(status_code=403, detail="Demo'da değişiklikler kaydedilmez.")
        for pw in (body.member_password, body.admin_password):
            problem = check_strength(pw) if pw else None
            if problem:
                raise HTTPException(status_code=422, detail=problem)
        store.set_passwords(
            cid,
            member_pw=hash_password(body.member_password) if body.member_password else None,
            admin_pw=hash_password(body.admin_password) if body.admin_password else None,
        )
        return {"ok": True}

    @app.delete("/api/admin/community")
    async def admin_delete(request: Request):
        cid = admin_guard(request)
        if settings.demo:
            raise HTTPException(status_code=403, detail="Demo'da değişiklikler kaydedilmez.")
        store.delete_community(cid)
        request.session.clear()
        logger.info("Bir topluluk hesabı kendi isteğiyle silindi.")
        return {"ok": True}

    # --- geliştirici paneli ----------------------------------------------------------------
    @app.post("/api/dev/login")
    async def dev_login(request: Request):
        if not settings.dev_password:
            raise HTTPException(status_code=404)
        limit(request, "dev")
        verify_csrf(request, settings.trust_proxy)
        body = await parse_body(request, PasswordBody)
        if not hmac.compare_digest(body.password.encode(), settings.dev_password.encode()):
            logger.warning("Başarısız geliştirici girişi.")
            raise HTTPException(status_code=401, detail="Şifre hatalı.")
        new_session(request, dev_at=int(time.time()))
        return {"ok": True}

    @app.get("/api/dev/communities")
    def dev_communities(request: Request):
        if not settings.dev_password:
            raise HTTPException(status_code=404)
        if not fresh(request, "dev_at"):
            raise HTTPException(status_code=401, detail="Geliştirici girişi gerekiyor.")
        return {"communities": store.stats(), "persistent": store.persistent}

    @app.post("/api/dev/communities/{cid}/status")
    async def dev_status(cid: int, request: Request):
        dev_guard(request)
        body = await parse_body(request, StatusBody)
        if store.community(cid=cid) is None:
            raise HTTPException(status_code=404)
        store.set_status(cid, body.status)
        return {"ok": True}

    @app.delete("/api/dev/communities/{cid}")
    async def dev_delete(cid: int, request: Request):
        dev_guard(request)
        if store.community(cid=cid) is None:
            raise HTTPException(status_code=404)
        store.delete_community(cid)
        return {"ok": True}

    return app


def get_app() -> FastAPI:  # uvicorn --factory app.main:get_app
    return create_app()
