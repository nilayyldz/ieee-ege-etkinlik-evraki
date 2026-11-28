"""Persistent storage: club accounts, their advisor/board, and anonymous usage counts.

What is stored
* communities: name, advisor (name + phone), board members, password *hashes*, status,
  a contact address for the approval process.
* usage_events: (community, time, document kind) — only to count usage.

What is NEVER stored: petition contents, participants, TC numbers, CVs, supervisors.

Without ``DATABASE_URL`` an in-memory SQLite database is used (demo, tests, or a
deployment without a database; data is then lost on restart). In production a free
PostgreSQL (e.g. Neon) is used.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    delete,
    func,
    insert,
    inspect,
    select,
    text,
    update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool

from app.config_loader import ClubConfig, ConfigError, config_from_data
from app.text_tr import fold

metadata = MetaData()

communities = Table(
    "communities",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("slug", String(40), unique=True, nullable=False),
    Column("name", String(120), nullable=False),
    Column("name_text", String(120), nullable=False, default=""),
    Column("advisor_name", String(120), nullable=False, default=""),
    Column("advisor_phone", String(25), nullable=False, default=""),
    Column("member_pw", String(200)),  # None: şifresiz (yalnızca demo/test)
    Column("admin_pw", String(200)),  # None: yönetim paneli kapalı
    Column("status", String(10), nullable=False, default="pending"),
    # Tek iletişim kişisi (yalnızca geliştirici panelinde görünür; onay ve destek için)
    Column("contact", String(200), nullable=False, default=""),  # e-posta
    Column("contact_name", String(120), nullable=False, default=""),
    Column("contact_role", String(120), nullable=False, default=""),
    Column("contact_phone", String(25), nullable=False, default=""),
    Column("created_at", DateTime(), nullable=False),
    # KVKK: onaylanan aydınlatma metni sürümü ve onay zamanı (kanıt için)
    Column("kvkk_version", String(20), nullable=False, default=""),
    Column("kvkk_at", DateTime()),
)

board_members = Table(
    "board_members",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("community_id", ForeignKey("communities.id", ondelete="CASCADE"), nullable=False),
    Column("position", Integer, nullable=False),
    Column("name", String(120), nullable=False),
    Column("role", String(120), nullable=False),
    Column("phone", String(25), nullable=False),
)

usage_events = Table(
    "usage_events",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("community_id", ForeignKey("communities.id", ondelete="CASCADE"), nullable=False),
    Column("created_at", DateTime(), nullable=False),
    Column("kind", String(30), nullable=False),
)

SLUG_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{1,38})[a-z0-9]")
STATUSES = ("pending", "active", "disabled")
MAX_MEMBERS = 30


class StoreError(ValueError):
    """User-facing storage problem (safe to show)."""


def slugify(name: str) -> str:
    words = [fold(w) for w in name.split()]
    slug = "-".join(w for w in words if w)[:40].strip("-")
    return slug if SLUG_RE.fullmatch(slug) else "topluluk"


def _engine(url: str | None) -> Engine:
    if not url:
        return create_engine(
            "sqlite+pysqlite://",
            poolclass=StaticPool,
            connect_args={"check_same_thread": False},
        )
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    return create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=2, pool_recycle=300)


def _contact_values(contact: dict | None) -> dict:
    contact = contact or {}
    return {
        "contact": contact.get("eposta", ""), "contact_name": contact.get("ad", ""),
        "contact_role": contact.get("gorev", ""), "contact_phone": contact.get("telefon", ""),
    }


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)  # UTC, saat dilimsiz (SQLite + Postgres)


def validate_club(data: dict) -> ClubConfig:
    """Same rules as yk.yaml (required fields, phone format); raises StoreError."""
    if len(data.get("yonetim_kurulu") or []) > MAX_MEMBERS:
        raise StoreError(f"En fazla {MAX_MEMBERS} YK üyesi eklenebilir.")
    try:
        return config_from_data(data)
    except ConfigError as exc:
        raise StoreError(str(exc)) from None


class Store:
    def __init__(self, url: str | None = None) -> None:
        self.persistent = bool(url)
        self.engine = _engine(url)
        metadata.create_all(self.engine)
        self._migrate()

    def _migrate(self) -> None:
        """Add columns introduced after the first release (existing rows are kept)."""
        added = {
            "communities": [
                ("contact_name", "VARCHAR(120) NOT NULL DEFAULT ''"),
                ("contact_role", "VARCHAR(120) NOT NULL DEFAULT ''"),
                ("contact_phone", "VARCHAR(25) NOT NULL DEFAULT ''"),
            ],
        }
        insp = inspect(self.engine)
        with self.engine.begin() as c:
            for table, columns in added.items():
                have = {col["name"] for col in insp.get_columns(table)}
                for name, ddl in columns:
                    if name not in have:  # sabit adlar: kullanıcı girdisi yok
                        c.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))

    # ------------------------------------------------------------------ okuma
    def is_empty(self) -> bool:
        with self.engine.connect() as c:
            return c.execute(select(func.count()).select_from(communities)).scalar_one() == 0

    def community(self, *, cid: int | None = None, slug: str | None = None):
        q = select(communities)
        q = q.where(communities.c.id == cid) if cid is not None else q.where(
            communities.c.slug == slug
        )
        with self.engine.connect() as c:
            row = c.execute(q).mappings().first()
        return dict(row) if row else None

    def active_communities(self) -> list[dict]:
        q = (
            select(communities.c.id, communities.c.slug, communities.c.name,
                   communities.c.member_pw)
            .where(communities.c.status == "active")
            .order_by(communities.c.name)
        )
        with self.engine.connect() as c:
            return [dict(r) for r in c.execute(q).mappings()]

    def data(self, cid: int) -> dict:
        """Config mapping in the same shape as yk.yaml."""
        row = self.community(cid=cid)
        if row is None:
            raise StoreError("Topluluk bulunamadı.")
        q = (
            select(board_members)
            .where(board_members.c.community_id == cid)
            .order_by(board_members.c.position)
        )
        with self.engine.connect() as c:
            members = [
                {"ad": m.name, "gorev": m.role, "telefon": m.phone} for m in c.execute(q)
            ]
        return {
            "topluluk_adi": row["name"],
            "topluluk_adi_metin": row["name_text"],
            "danisman": {"unvan_ad": row["advisor_name"], "telefon": row["advisor_phone"]},
            "yonetim_kurulu": members,
        }

    def club(self, cid: int) -> ClubConfig:
        return validate_club(self.data(cid))

    # ------------------------------------------------------------------ yazma
    def _write_members(self, conn, cid: int, members: Iterable) -> None:
        conn.execute(delete(board_members).where(board_members.c.community_id == cid))
        for i, m in enumerate(members):
            conn.execute(insert(board_members).values(
                community_id=cid, position=i, name=m.ad, role=m.gorev, phone=m.telefon,
            ))

    def create_community(
        self, *, slug: str, data: dict, member_pw: str | None, admin_pw: str | None,
        status: str = "pending", contact: dict | None = None, kvkk_version: str = "",
    ) -> int:
        if not SLUG_RE.fullmatch(slug):
            raise StoreError(
                "Kullanıcı adı 4-40 karakter olmalı; yalnızca küçük harf, rakam ve tire içerebilir."
            )
        club = validate_club(data)
        if self.community(slug=slug) is not None:
            raise StoreError("Bu kullanıcı adı kullanılıyor; başka bir ad seçin.")
        with self.engine.begin() as c:
            cid = c.execute(insert(communities).values(
                slug=slug, name=club.topluluk_adi, name_text=club.topluluk_adi_metin,
                advisor_name=club.danisman.unvan_ad, advisor_phone=club.danisman.telefon,
                member_pw=member_pw, admin_pw=admin_pw, status=status,
                **_contact_values(contact),
                created_at=_now(), kvkk_version=kvkk_version,
                kvkk_at=_now() if kvkk_version else None,
            )).inserted_primary_key[0]
            self._write_members(c, cid, club.yonetim_kurulu)
        return cid

    def update_club(self, cid: int, data: dict) -> ClubConfig:
        club = validate_club(data)
        with self.engine.begin() as c:
            c.execute(update(communities).where(communities.c.id == cid).values(
                name=club.topluluk_adi, name_text=club.topluluk_adi_metin,
                advisor_name=club.danisman.unvan_ad, advisor_phone=club.danisman.telefon,
            ))
            self._write_members(c, cid, club.yonetim_kurulu)
        return club

    def set_passwords(self, cid: int, *, member_pw: str | None = None,
                      admin_pw: str | None = None) -> None:
        values = {k: v for k, v in (("member_pw", member_pw), ("admin_pw", admin_pw)) if v}
        if values:
            with self.engine.begin() as c:
                c.execute(update(communities).where(communities.c.id == cid).values(**values))

    def set_slug(self, cid: int, slug: str) -> None:
        """Kullanıcı adını değiştir (benzersiz olmalı)."""
        if not SLUG_RE.fullmatch(slug):
            raise StoreError(
                "Kullanıcı adı 4-40 karakter olmalı; yalnızca küçük harf, rakam ve tire içerebilir."
            )
        other = self.community(slug=slug)
        if other is not None and other["id"] != cid:
            raise StoreError("Bu kullanıcı adı kullanılıyor; başka bir ad seçin.")
        with self.engine.begin() as c:
            c.execute(update(communities).where(communities.c.id == cid).values(slug=slug))

    def contact(self, cid: int) -> dict:
        row = self.community(cid=cid) or {}
        return {
            "ad": row.get("contact_name", ""), "gorev": row.get("contact_role", ""),
            "eposta": row.get("contact", ""), "telefon": row.get("contact_phone", ""),
        }

    def set_contact(self, cid: int, contact: dict) -> None:
        with self.engine.begin() as c:
            c.execute(update(communities).where(communities.c.id == cid).values(
                **_contact_values(contact)
            ))

    def set_status(self, cid: int, status: str) -> None:
        if status not in STATUSES:
            raise StoreError("Geçersiz durum.")
        with self.engine.begin() as c:
            c.execute(update(communities).where(communities.c.id == cid).values(status=status))

    def delete_community(self, cid: int) -> None:
        """KVKK silme talebi: topluluk, YK listesi ve kullanım kayıtları kalıcı silinir."""
        with self.engine.begin() as c:
            c.execute(delete(usage_events).where(usage_events.c.community_id == cid))
            c.execute(delete(board_members).where(board_members.c.community_id == cid))
            c.execute(delete(communities).where(communities.c.id == cid))

    # ------------------------------------------------------------------ kullanım
    def log_usage(self, cid: int, kind: str) -> None:
        with self.engine.begin() as c:
            c.execute(insert(usage_events).values(
                community_id=cid, created_at=_now(), kind=kind[:30]
            ))

    def stats(self) -> list[dict]:
        since = _now() - timedelta(days=30)
        u = usage_events.c
        total = func.count(u.id)
        last30 = func.count(u.id).filter(u.created_at >= since)
        last = func.max(u.created_at)
        q = (
            select(
                communities.c.id, communities.c.slug, communities.c.name,
                communities.c.status, communities.c.contact, communities.c.contact_name,
                communities.c.contact_role, communities.c.contact_phone,
                communities.c.created_at,
                communities.c.kvkk_version,
                total.label("total"), last30.label("last30"), last.label("last_used"),
            )
            .select_from(communities.outerjoin(usage_events, u.community_id == communities.c.id))
            .group_by(communities.c.id)
            .order_by(communities.c.created_at)
        )
        with self.engine.connect() as c:
            rows = [dict(r) for r in c.execute(q).mappings()]
        for r in rows:
            for k in ("created_at", "last_used"):
                r[k] = r[k].isoformat() if r[k] else None
        return rows
