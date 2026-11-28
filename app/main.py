"""FastAPI application: JSON API + static single-page UI.

Personal data (CSV content, supervisor TC/phone) only lives in memory for the duration
of a request. Nothing is written to disk except the short-lived LibreOffice temp dir.
"""

from __future__ import annotations

import logging
import re
import time
import traceback
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ValidationError
from starlette.middleware.sessions import SessionMiddleware

from app import log_filter
from app.attachments import AttachmentError
from app.config_loader import (
    EXAMPLE_CONFIG,
    ClubConfig,
    ConfigError,
    load_config,
    parse_config,
)
from app.csv_import import CsvError
from app.fill_info_form import default_purpose
from app.models import EventForm, GenerateRequest, PreviewRequest
from app.pdf import PdfError
from app.security import (
    RateLimiter,
    SecurityMiddleware,
    check_password,
    client_ip,
    ensure_csrf_token,
    is_authenticated,
    read_limited_body,
    verify_csrf,
)
from app.service import PdfUnavailable, Templates, pdf_available, preview
from app.service import generate as build_output
from app.settings import Settings, load_settings

STATIC_DIR = Path(__file__).resolve().parent / "static"
ROOT = STATIC_DIR.parent.parent
IMAGE_NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,60}\.(webp|png|svg)")
TZ = ZoneInfo("Europe/Istanbul")
logger = logging.getLogger("app")

RATE_LIMITS = {"login": 5, "preview": 30, "generate": 30, "purpose": 60}


class LoginBody(BaseModel):
    password: str = ""


class PurposeBody(BaseModel):
    etkinlik_adi: str = ""
    yer: str = ""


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


def create_app(
    settings: Settings | None = None,
    club: ClubConfig | None = None,
    templates: Templates | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    log_filter.install()
    if club is None:
        try:
            if settings.demo:
                # Demo: her zaman sahte örnek yapılandırma (gerçek yk.yaml mevcut olsa bile)
                club = parse_config(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
            elif settings.config_yaml:
                club = parse_config(settings.config_yaml)
            else:
                club = load_config(settings.config_path)
        except ConfigError:
            logger.error("Yapılandırma geçersiz; config/yk.yaml dosyasını kontrol edin.")
            raise
    for w in club.warnings:
        logger.warning("Yapılandırma uyarısı: %s", w)
    templates = templates or Templates.load()
    limiter = RateLimiter()

    app = FastAPI(
        title="Etkinlik Evrakı",
        debug=False,
        docs_url=None if settings.production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.production else "/openapi.json",
    )
    app.state.limiter = limiter
    app.state.settings = settings
    app.state.club = club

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

    # --- helpers --------------------------------------------------------------
    def guard(request: Request, bucket: str, *, auth: bool = True) -> None:
        limiter.check(bucket, client_ip(request, settings.trust_proxy), RATE_LIMITS[bucket])
        verify_csrf(request, settings.trust_proxy)
        if auth and not is_authenticated(request, settings):
            raise HTTPException(status_code=401, detail="Oturum açmanız gerekiyor.")

    async def parse_body(request: Request, model: type[BaseModel]):
        raw = await read_limited_body(request, settings.max_body_bytes)
        try:
            return model.model_validate_json(raw)
        except ValidationError as exc:
            raise HTTPException(
                status_code=422, detail={"detail": "Geçersiz istek.", "hatalar": _safe_errors(exc)}
            ) from None

    # --- routes -----------------------------------------------------------------
    @app.get("/healthz", include_in_schema=False)
    def healthz():
        return {"ok": True}

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    @app.get("/static/{name}", include_in_schema=False)
    def static(name: str):
        allowed = {
            "app.js": "text/javascript",
            "style.css": "text/css",
            "favicon.svg": "image/svg+xml",
        }
        if name not in allowed:  # sabit liste: path traversal mümkün değil
            raise HTTPException(status_code=404)
        return FileResponse(STATIC_DIR / name, media_type=allowed[name])

    # Maskot görselleri: başlangıçta klasördeki dosyalardan sabit bir liste çıkarılır;
    # istekteki ad yalnızca bu listede aranır (path traversal mümkün değil).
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
        # Yalnızca demo modunda: sahte katılımcı listesiyle tek tıkla deneme
        if not settings.demo or not example_csv.exists():
            raise HTTPException(status_code=404)
        return FileResponse(example_csv, media_type="text/csv")

    @app.get("/api/mascots", include_in_schema=False)
    def mascots():
        return {"images": sorted(n for n in images if n != "group.webp")}

    @app.get("/api/session")
    def session(request: Request):
        return {
            "csrf": ensure_csrf_token(request),
            "auth_required": settings.auth_required,
            "authenticated": is_authenticated(request, settings),
        }

    @app.post("/api/login")
    async def login(request: Request):
        guard(request, "login", auth=False)
        body = await parse_body(request, LoginBody)
        if not check_password(settings, body.password):
            logger.warning("Başarısız giriş denemesi.")
            raise HTTPException(status_code=401, detail="Şifre hatalı.")
        csrf = request.session.get("csrf")
        request.session.clear()  # session fixation'a karşı
        request.session.update({"auth_at": int(time.time()), "csrf": csrf})
        return {"ok": True}

    @app.post("/api/logout")
    async def logout(request: Request):
        verify_csrf(request, settings.trust_proxy)
        request.session.clear()
        return {"ok": True}

    @app.get("/api/config")
    def config(request: Request):
        if not is_authenticated(request, settings):
            raise HTTPException(status_code=401, detail="Oturum açmanız gerekiyor.")
        return {
            "topluluk_adi": club.title_name,
            "yonetim_kurulu": [
                {"index": i, "ad": m.ad, "gorev": m.gorev}
                for i, m in enumerate(club.yonetim_kurulu)
            ],
            "using_example": club.using_example and not settings.demo,
            "demo": settings.demo,
            "warnings": list(club.warnings),
            "today": datetime.now(TZ).date().isoformat(),
            "pdf_available": pdf_available(settings.enable_pdf),
        }

    @app.post("/api/purpose")
    async def purpose(request: Request):
        guard(request, "purpose")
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
        return {"amac": default_purpose(ev, club)}

    @app.post("/api/preview")
    async def preview_route(request: Request):
        guard(request, "preview")
        req = await parse_body(request, PreviewRequest)
        try:
            return preview(req, club)
        except CsvError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.post("/api/generate")
    async def generate(request: Request):
        guard(request, "generate")
        req = await parse_body(request, GenerateRequest)
        if req.event.yk_index >= len(club.yonetim_kurulu):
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
        headers = {"Content-Disposition": content_disposition(result.filename)}
        return Response(result.data, media_type=result.media_type, headers=headers)

    return app


def get_app() -> FastAPI:  # uvicorn --factory app.main:get_app
    return create_app()
