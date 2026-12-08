"""Runtime settings from environment variables (never hard-coded secrets)."""

from __future__ import annotations

import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


class SettingsError(RuntimeError):
    pass


PLACEHOLDER_VALUES = frozenset({"change-me", "changeme", ""})  # .env.example değerleri


def _flag(env: Mapping[str, str], key: str, default: bool) -> bool:
    raw = env.get(key)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    env: str
    secret_key: str
    password: str | None
    trust_proxy: bool
    force_https: bool
    enable_pdf: bool
    config_path: Path | None
    config_yaml: str | None = None
    # Herkese açık portfolyo demosu: şifresiz, yalnızca SAHTE örnek yapılandırma.
    demo: bool = False
    # Kalıcı veritabanı (Neon/PostgreSQL). Yoksa bellek içi SQLite (yeniden başlatmada silinir).
    database_url: str | None = None
    # İlk kurulumda yk.yaml'dan aktarılan topluluğun yönetim paneli şifresi.
    admin_password: str | None = None
    # Geliştirici paneli (yalnızca proje sahibi). Yoksa panel kapalıdır.
    dev_password: str | None = None
    # KVKK aydınlatma metnindeki veri sorumlusu iletişim adresi (koda gömülmez).
    operator_contact: str = "proje sahibine GitHub deposu üzerinden"
    # CSV (2 MB) + özgeçmişler (toplam 15 MB) + afiş (10 MB); base64 ile ~%33 büyür.
    max_body_bytes: int = 40 * 1024 * 1024
    session_max_age: int = 2 * 3600  # girişten en fazla 2 saat sonra yeniden şifre

    @property
    def production(self) -> bool:
        return self.env == "production"

    @property
    def auth_required(self) -> bool:
        return bool(self.password)


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    app_env = env.get("APP_ENV", "production").strip().lower()
    production = app_env == "production"

    secret = env.get("SECRET_KEY", "")
    password = env.get("APP_PASSWORD") or None
    demo = _flag(env, "DEMO_MODE", False)
    if demo:
        password = None  # demo şifresizdir; gerçek yapılandırma asla yüklenmez
    if production:
        if len(secret) < 32 or secret in PLACEHOLDER_VALUES:
            raise SettingsError("Production için en az 32 karakterlik SECRET_KEY gerekli.")
        if not demo and (not password or password in PLACEHOLDER_VALUES or len(password) < 10):
            raise SettingsError("Production için en az 10 karakterlik APP_PASSWORD gerekli.")
    elif not secret:
        secret = secrets.token_urlsafe(48)  # geliştirme: her açılışta yeni anahtar

    cfg = env.get("YK_CONFIG_PATH")
    return Settings(
        env=app_env,
        secret_key=secret,
        password=password,
        trust_proxy=_flag(env, "TRUST_PROXY", False),
        force_https=_flag(env, "FORCE_HTTPS", production),
        enable_pdf=_flag(env, "ENABLE_PDF", True),
        config_path=None if demo else (Path(cfg) if cfg else None),
        config_yaml=None if demo else (env.get("YK_CONFIG_YAML") or None),
        demo=demo,
        database_url=None if demo else (env.get("DATABASE_URL") or None),
        admin_password=None if demo else (env.get("ADMIN_PASSWORD") or None),
        dev_password=None if demo else (env.get("DEV_PASSWORD") or None),
        operator_contact=env.get("OPERATOR_CONTACT") or "proje sahibine GitHub deposu üzerinden",
    )
