"""Telegram Bot untuk Skill AI & Repo GitHub Bermanfaat.

Bot ini menyediakan akses ke katalog bersama web dan Mini App melalui kuis Shopee.

GATING SHOPEE:
Server memverifikasi HMAC link redirect dan mencatat klik di `shopee_clicks`.
Konfirmasi hanya membuka soal jika klik cocok dengan user, link, dan waktu
soal aktif. Catatan ini membuktikan akses ke redirect kita; kunjungan selesai
di Shopee atau pembelian tidak diverifikasi. Setelah membuka link, user
menjawab pertanyaan "Nama brand di link Shopee ini apa?" dengan memilih 1 dari
4 tombol brand. Jawaban benar -> unlock 1 jam (default UNLOCK_HOURS=1); jawaban
salah -> soal baru dengan link Shopee acak yang BERBEDA (tidak pernah link yang
sama berturut-turut; user tidak pernah dikunci permanen). Semua jawaban + unlock
dicatat di Postgres (Neon) — tabel `quiz_answers`, `quiz_state`, `click_logs`,
`users` (dulu SQLite lokal, kini Neon Postgres via asyncpg).

"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
from html.parser import HTMLParser
import json
import logging
import os
import random
import re
import secrets
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlparse

import asyncpg
from catalog_bot import Catalog, button, category_icon
from dotenv import load_dotenv
from telegram import (
    BotCommand,
    ForceReply,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
    WebAppInfo,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ---------------------------------------------------------------------------
# Konfigurasi & Konstanta
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
# Lokal: .env.local didahulukan (berisi secret asli), lalu .env.
# Vercel: env var datang dari dashboard, file .env* tidak ada — aman dilewati.
load_dotenv(BASE_DIR / ".env.local")
load_dotenv(BASE_DIR / ".env")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
# Secret verifikasi webhook Telegram (header X-Telegram-Bot-Api-Secret-Token).
TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
# Domain aplikasi (dipakai link redirect pendek /shopee-link<N>/<kode>).
APP_BASE_URL = "https://sky-belajar-ai-bot.vercel.app"
# Mini App Telegram = web Next.js di domain yang sama. Frontend belum
# mendeteksi initData otomatis, jadi mode Mini App dipicu parameter ?tg=1
# (samakan dengan menu button bot).
MINI_APP_URL = f"{APP_BASE_URL}/?tg=1"
MINI_APP_BUTTON_TEXT = "📱 Buka Mini App"
# Syarat tambahan buka akses (Sky, 21 Des 2026): join channel Telegram
# @SkyzeeReal, dicek lewat Bot API getChatMember. Belum join = tidak bisa
# lanjut ke kuis di bot, Mini App, maupun web.
TELEGRAM_CHANNEL_USERNAME = "SkyzeeReal"
TELEGRAM_CHANNEL_URL = "https://t.me/SkyzeeReal"
TELEGRAM_CHANNEL_CHAT_ID = "@SkyzeeReal"
# Endpoint lama (HMAC, query string) — dipertahankan supaya tombol di pesan
# lama yang sudah terkirim tetap bisa diverifikasi server.
SHOPEE_GO_ENDPOINT = "https://sky-belajar-ai-bot.vercel.app/api/index.py"
# Neon Postgres (pooled). WAJIB diisi untuk mode webhook & polling baru.
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
CATALOG_TITLE = "Skill AI & Repo GitHub Bermanfaat"
# Single Source of Truth untuk semua versi (Bot Telegram, Mini App, Web App, API):
# semua kategori, repo, tutorial, dan Marketplace AI dibaca otomatis dari app/lib/data.json.
APP_DATA_PATH = BASE_DIR / "app" / "lib" / "data.json"


@lru_cache(maxsize=1)
def _read_catalog(path: Path, modified_ns: int, size: int) -> dict[str, Any]:
    # File metadata is part of the cache key. Never write computed counts back to disk.
    data = json.loads(path.read_text(encoding="utf-8"))
    for category in data.get("categories", []):
        for repo in category.get("repos", category.get("repositories")) or []:
            if not isinstance(repo.get("extra_skills"), list) or not repo["extra_skills"]:
                continue
            legacy = repo.get("skills_from_this_repo") or {}
            examples = repo.get("examples", legacy.get("examples")) or []
            # Examples may be a partial sample of an existing bundle.
            seen = {name.strip().casefold() for name in examples}
            additions = []
            for name in repo["extra_skills"]:
                if not isinstance(name, str):
                    continue
                name = name.strip()
                if name and name.casefold() not in seen:
                    additions.append(name)
                    seen.add(name.casefold())
            try:
                base = int(repo.get("skills", legacy.get("count")) or 0)
            except (ValueError, TypeError):
                base = 0
            repo["skills"] = base + len(additions)
            repo["examples"] = [*examples, *additions]
    return data


def catalog_data() -> dict[str, Any]:
    info = APP_DATA_PATH.stat()
    return _read_catalog(APP_DATA_PATH, info.st_mtime_ns, info.st_size)


APP_DATA = catalog_data()
REPOS_CATALOG = APP_DATA
BOT_COMMANDS = [
    BotCommand("start", "Mulai bot & buka menu utama"),
    BotCommand("kategori", "Jelajahi kategori"),
    BotCommand("skill", "Cari di katalog, misalnya /skill Excel"),
    BotCommand("status", "Cek status akses & sisa waktu"),
]


def _pick_lang(val: Any, lang: str = "id") -> str:
    if isinstance(val, dict):
        return str(val.get(lang) or val.get("id") or val.get("en") or "").strip()
    return str(val or "").strip()


TUTORIALS: list[dict[str, str]] = [
    {
        "id": str(t.get("id") or "").strip(),
        "title": _pick_lang(t.get("title")),
        "body": _pick_lang(t.get("body")),
    }
    for t in APP_DATA.get("tutorials", [])
    if t.get("id")
]
TUTORIALS_BY_ID = {t["id"]: t for t in TUTORIALS}


def _is_valid_http_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _parse_shopee_links(raw: str) -> list[dict[str, str]]:
    """Parse env SHOPEE_LINKS: format "Brand|https://...,Brand|https://...".

    Entri yang brand-nya kosong / URL-nya tidak valid dilewati.
    """
    links: list[dict[str, str]] = []
    for part in (raw or "").split(","):
        part = part.strip()
        if not part or "|" not in part:
            continue
        brand, url = part.split("|", 1)
        brand, url = brand.strip(), url.strip()
        if brand and _is_valid_http_url(url):
            links.append({"brand": brand, "url": url})
    return links


# Link affiliate Shopee (4 brand) — sumber utama: env SHOPEE_LINKS.
# Link-link ini adalah URL share publik (bukan rahasia); daftar yang sama
# dipakai sebagai fallback kalau env kosong/rusak, supaya kuis tetap jalan.
DEFAULT_SHOPEE_LINKS: list[dict[str, str]] = [
    {"brand": "Credifox", "url": "https://s.shopee.co.id/5fqkTUxbAQ"},
    {"brand": "Tyeso", "url": "https://s.shopee.co.id/9fMtF3lmVj"},
    {"brand": "Raingel", "url": "https://s.shopee.co.id/8fUM3GgXVy"},
    {"brand": "Cuculemon", "url": "https://s.shopee.co.id/7VIOf9aTou"},
]

SHOPEE_LINKS = _parse_shopee_links(os.getenv("SHOPEE_LINKS", ""))
if not SHOPEE_LINKS:
    SHOPEE_LINKS = list(DEFAULT_SHOPEE_LINKS)

# ---------------------------------------------------------------------------
# Katalog repo (link-only) — sumber: original-repos-catalog.json.
# 9 kategori, 77 repo. Kategori Bug Bounty / Animation / Tool / Games Building /
# Design / Dokumen / Marketing / Development berisi repo/skill ORIGINAL orang
# lain (bukan repo Sky); kategori Make Fun berisi repo make.fun milik Sky
# sendiri yang masih ada. Bot TIDAK mengambil isi repo — hanya menampilkan
# nama, author, deskripsi, dan tautan GitHub.
# ---------------------------------------------------------------------------
CATEGORY_DESCRIPTIONS: dict[str, str] = {
    "bug-bounty": "Repo original skill bug bounty & security: hunting, audit, triage, dan report.",
    "animation": "Motion graphics, animasi 2D/3D web, dan cerita animasi pendek.",
    "video-audio": "Produksi video AI, rendering, klip otomatis, musik, dan analisis audio.",
    "design": "Skill desain visual & tema: UI, seni generatif, media terbuka, dan styling antarmuka.",
    "dokumen": "Skill olah dokumen: Word, PowerPoint, spreadsheet, PDF, dan penulisan dokumen.",
    "marketing": "Skill marketing: copywriting, SEO, CRO, email, dan konten sosial.",
    "development": "Skill pengembangan software: rencana, TDD, debugging, dan code review.",
    "ai-agent-mcp": "Server MCP, sinkronisasi skill, pembuatan skill, dan pola pikir AI agent.",
    "riset-data": "Riset tren sosial, web scraping modern, dan analisa data pasar prediksi.",
    "tool": "Utilitas keamanan offline, humanizer teks, dan otomatisasi harian.",
    "games-building": "Pengembangan game, Three.js, React 3D, dan aset Blender.",
    "make-fun": "Repo make.fun milik Sky yang masih ada.",
}


def _category_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")


def _build_repo_index() -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Bangun mapping kategori + index datar repo otomatis dari app/lib/data.json."""
    categories: dict[str, dict[str, Any]] = {}
    flat: list[dict[str, Any]] = []
    for cat in REPOS_CATALOG.get("categories", []):
        cat_name = str(cat.get("name") or "").strip()
        cat_id = _category_slug(cat_name)
        cat_name = _pick_lang(cat.get("label")) or cat_name
        repos: list[dict[str, Any]] = []
        raw_repos = cat.get("repos") if "repos" in cat else cat.get("repositories", [])
        for r in raw_repos or []:
            skills_from = r.get("skills_from_this_repo") or {}
            skills_count = r.get("skills") if "skills" in r else skills_from.get("count")
            examples = r.get("examples") if "examples" in r else skills_from.get("examples")
            desc_val = _pick_lang(r.get("desc")) if "desc" in r else str(
                r.get("description_id") or r.get("description_original") or ""
            ).strip()
            author = str(r.get("author") or "").strip()
            name = str(r.get("name") or "").strip()
            repo_slug = str(r.get("repo") or (f"{author}/{name}" if author and name else name)).strip()
            item = {
                "name": name,
                "repo": repo_slug,
                "author": author,
                "url": str(r.get("url") or "").strip(),
                "category": cat_id,
                "category_name": cat_name,
                "description": desc_val,
                "license": str(r.get("license") or "").strip(),
                "stars": r.get("stars"),
                "skills_count": skills_count,
                "skill_examples": list(examples or []),
            }
            if item["name"] and item["url"]:
                repos.append(item)
                flat.append(item)
        cat_desc = _pick_lang(cat.get("desc")) or CATEGORY_DESCRIPTIONS.get(
            cat_id, f"Kumpulan repo dan skill AI untuk {cat_name}."
        )
        categories[cat_id] = {
            "id": cat_id,
            "name": cat_name,
            "description": cat_desc,
            "count": len(repos),
            "repositories": repos,
        }
    return categories, flat


CATEGORY_REPOS, REPO_INDEX = _build_repo_index()
REPO_CATEGORIES: list[dict[str, Any]] = list(CATEGORY_REPOS.values())


def _parse_int_env(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
        return max(minimum, value)
    except ValueError:
        return default


UNLOCK_HOURS = _parse_int_env("UNLOCK_HOURS", 1, minimum=1)
# Durasi akses Mini App + web email (Sky, 16 Des 2026): 12 jam, ditulis
# ke DB yang sama dengan bot (users untuk Telegram, web_users untuk web).
MINI_APP_UNLOCK_HOURS = 12
WEB_UNLOCK_HOURS = 12

# Akses lifetime permanen (hardcoded, bukan dari env).
LIFETIME_EMAILS: frozenset[str] = frozenset({
    "rizianazubistra27@gmail.com",
})
LIFETIME_TELEGRAM_USERNAMES: frozenset[str] = frozenset({
    "skyzee2704",
})
LIFETIME_EXPIRES_AT = datetime(2099, 12, 31, 23, 59, 59, tzinfo=timezone.utc)


def is_lifetime_email(email: str | None) -> bool:
    norm = normalize_email(email or "")
    return bool(norm and norm in LIFETIME_EMAILS)


def is_lifetime_telegram(username: str | None) -> bool:
    clean = (username or "").strip().lstrip("@").lower()
    return bool(clean and clean in LIFETIME_TELEGRAM_USERNAMES)

DB_PATH = BASE_DIR / "unlocked.db"  # legacy: tidak dipakai lagi (Postgres), dipertahankan agar signature fungsi DB lama tetap kompatibel.

TELEGRAM_MAX_MESSAGE_LEN = 4096
MAX_SEARCH_RESULTS = 25
CATEGORY_PAGE_SIZE = 6

# ---------------------------------------------------------------------------
# Broadcast sekali-kirim (Sky, 5 Des 2026)
# ---------------------------------------------------------------------------
# Pesan follow X/Threads yang SUDAH di-approve Sky kata per kata (5 Des 2026
# ~21:22 WITA). Username ditampilkan sebagai link HTML yang bisa diklik.
# Dikirim SEKALI ke semua user lewat endpoint POST /admin/<token>/broadcast
# di api/index.py (idempotensi via tabel `broadcasts` + send_id).
BROADCAST_SOCIAL_MESSAGE_HTML = (
    "Hai! \U0001f44b Makasih udah pakai bot Belajar AI \U0001f64f\n\n"
    "Kalau berkenan, bantu support aku dengan follow akun X dan Threads aku yaa, "
    "biar nggak ketinggalan update terbaru:\n\n"
    "\U0001d54f X: <a href=\"https://x.com/SkyzeeReal\">@SkyzeeReal</a>\n"
    "\U0001f9f5 Threads: <a href=\"https://www.threads.net/@rizianazubistra\">"
    "@rizianazubistra</a>\n\n"
    "Makasih banyak! \u2728"
)


def build_broadcast_social_message() -> str:
    """Teks broadcast follow X/Threads (HTML, parse_mode=HTML)."""
    return BROADCAST_SOCIAL_MESSAGE_HTML

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("telegram_ai_skill_bot")

# ---------------------------------------------------------------------------
# Kategori lokal (sumber kebenaran = original-repos-catalog.json).
# Dipakai /kategori, tombol Cari Repo, /skill.
# ---------------------------------------------------------------------------
FALLBACK_CATEGORIES: list[dict[str, Any]] = [
    {
        "id": cat_id,
        "name": entry["name"],
        "description": entry["description"],
        "count": entry["count"],
    }
    for cat_id, entry in CATEGORY_REPOS.items()
]


# ---------------------------------------------------------------------------
# Database Postgres (Neon, asyncpg) — Status Unlock & Log Klik
# ---------------------------------------------------------------------------

_pool: asyncpg.Pool | None = None
_pool_loop: Any = None  # event loop yang membuat pool (pool terikat ke loop-nya)
_pool_init_lock: asyncio.Lock | None = None
_pool_init_loop: Any = None
_last_pool_init_ms: float = 0
_last_schema_init_ms: float = 0


def _sanitize_database_url(url: str) -> str:
    """Bersihkan DSN Neon untuk asyncpg.

    asyncpg tidak mengenal param `channel_binding` (Neon menambahkannya di
    connection string) — param itu dibuang. `sslmode=require` dipertahankan.
    """
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    if not url:
        return url
    parts = urlsplit(url)
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k != "channel_binding"
    ]
    return urlunsplit(parts._replace(query=urlencode(query)))


async def get_pool() -> asyncpg.Pool:
    """Connection pool asyncpg (lazy, satu per proses/instance).

    statement_cache_size=0: Neon pooler (PgBouncer, transaction mode) tidak
    mendukung prepared-statement cache asyncpg.

    Pool terikat ke event loop pembuatnya: kalau dipanggil dari loop lain
    (mis. tiap request webhook bikin loop baru), pool dibuat ulang.
    """
    global _pool, _pool_loop, _pool_init_lock, _pool_init_loop, _last_pool_init_ms
    loop = asyncio.get_running_loop()
    if _pool is not None and _pool_loop is loop:
        return _pool
    if _pool_init_loop is not loop:
        _pool_init_lock = asyncio.Lock()
        _pool_init_loop = loop
    async with _pool_init_lock:
        if _pool is None or _pool_loop is not loop:
            if not DATABASE_URL:
                raise RuntimeError("DATABASE_URL belum diatur (Neon Postgres).")
            started = time.perf_counter()
            _pool = await asyncpg.create_pool(
                _sanitize_database_url(DATABASE_URL),
                min_size=1,
                max_size=5,
                statement_cache_size=0,
                command_timeout=30,
            )
            _pool_loop = loop
            _last_pool_init_ms = (time.perf_counter() - started) * 1000
    return _pool


async def close_pool() -> None:
    """Tutup pool (dipakai post_shutdown polling lokal)."""
    global _pool, _pool_loop
    if _pool is not None:
        await _pool.close()
        _pool = None
        _pool_loop = None


_REPO_ANALYTICS_SCHEMA = """
CREATE TABLE IF NOT EXISTS repo_events (
    id SERIAL PRIMARY KEY,
    repo_name TEXT NOT NULL,
    event_type TEXT NOT NULL,
    user_id BIGINT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    method TEXT DEFAULT 'v1'
);
ALTER TABLE repo_events ADD COLUMN IF NOT EXISTS method TEXT DEFAULT 'v1';
ALTER TABLE repo_events ADD COLUMN IF NOT EXISTS source TEXT;
CREATE INDEX IF NOT EXISTS repo_events_ranking
    ON repo_events (repo_name, event_type, created_at);
CREATE TABLE IF NOT EXISTS repo_click_dedup (
    repo_name TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    second_bucket BIGINT NOT NULL,
    claimed_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (repo_name, fingerprint, second_bucket)
);
CREATE INDEX IF NOT EXISTS repo_click_dedup_expiry ON repo_click_dedup (claimed_at);
"""


async def init_db_pg() -> None:
    """Inisialisasi schema yang sama dalam satu round trip per cold instance."""
    global _last_schema_init_ms
    pool = await get_pool()
    started = time.perf_counter()
    async with pool.acquire() as conn:
        await conn.execute(
            """
CREATE TABLE IF NOT EXISTS catalog_feedback (
                id BIGSERIAL PRIMARY KEY,
                kind TEXT NOT NULL CONSTRAINT catalog_feedback_kind_valid CHECK (kind IN ('link', 'tutorial', 'suggestion')),
                source TEXT NOT NULL CHECK (source IN ('web', 'miniapp', 'bot')),
                sender TEXT NOT NULL,
                item_name TEXT NOT NULL DEFAULT '',
                item_url TEXT NOT NULL DEFAULT '',
                message TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            );
-- Existing installs used a check constraint that only accepted link and tutorial.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'catalog_feedback'::regclass
                   AND conname = 'catalog_feedback_kind_valid') THEN
        LOCK TABLE catalog_feedback IN ACCESS EXCLUSIVE MODE;
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'catalog_feedback'::regclass
                       AND conname = 'catalog_feedback_kind_valid') THEN
            ALTER TABLE catalog_feedback DROP CONSTRAINT IF EXISTS catalog_feedback_kind_check;
            ALTER TABLE catalog_feedback ADD CONSTRAINT catalog_feedback_kind_valid
                CHECK (kind IN ('link', 'tutorial', 'suggestion'));
        END IF;
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS catalog_feedback_sender_recent
            ON catalog_feedback (sender, created_at DESC);
CREATE TABLE IF NOT EXISTS bot_library (
                user_id BIGINT PRIMARY KEY,
                preferences JSONB NOT NULL DEFAULT '{}'::jsonb
            );
CREATE TABLE IF NOT EXISTS users (
                user_id BIGINT PRIMARY KEY,
                username TEXT,
                unlocked_at TIMESTAMPTZ NOT NULL,
                unlock_expires_at TIMESTAMPTZ NOT NULL
            );
-- Jangan memberi timestamp migrasi pada pengguna lama.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = 'users'::regclass
                   AND attname = 'last_seen_at' AND NOT attisdropped) THEN
        ALTER TABLE users ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ;
    END IF;
END $$;
CREATE TABLE IF NOT EXISTS admin_login_attempts (
                ip TEXT PRIMARY KEY,
                attempts INTEGER NOT NULL DEFAULT 0,
                locked_until TIMESTAMPTZ
            );
CREATE TABLE IF NOT EXISTS click_logs (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                username TEXT,
                clicked_at TIMESTAMPTZ NOT NULL,
                unlock_expires_at TIMESTAMPTZ NOT NULL
            );
CREATE TABLE IF NOT EXISTS quiz_state (
                user_id BIGINT PRIMARY KEY,
                username TEXT,
                brand TEXT NOT NULL,
                link_url TEXT NOT NULL,
                shown_at TIMESTAMPTZ NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                link_opened INTEGER NOT NULL DEFAULT 0,
                go_code TEXT
            );
CREATE TABLE IF NOT EXISTS shopee_clicks (
                user_id BIGINT NOT NULL,
                link_url TEXT NOT NULL,
                clicked_at TIMESTAMPTZ NOT NULL
            );
CREATE INDEX IF NOT EXISTS shopee_clicks_lookup
            ON shopee_clicks (user_id, link_url, clicked_at);
CREATE TABLE IF NOT EXISTS quiz_answers (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                username TEXT,
                link_url TEXT NOT NULL,
                brand_shown TEXT NOT NULL,
                answer TEXT NOT NULL,
                correct INTEGER NOT NULL,
                answered_at TIMESTAMPTZ NOT NULL
            );
CREATE TABLE IF NOT EXISTS broadcasts (
                send_id TEXT PRIMARY KEY,
                sent_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                total INTEGER NOT NULL DEFAULT 0,
                sent INTEGER NOT NULL DEFAULT 0,
                failed INTEGER NOT NULL DEFAULT 0,
                last_user_id BIGINT NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'sending',
                failures JSONB NOT NULL DEFAULT '[]'::jsonb
            );
CREATE TABLE IF NOT EXISTS web_users (
                email TEXT PRIMARY KEY,
                unlock_until TIMESTAMPTZ,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now()
            );
CREATE TABLE IF NOT EXISTS web_quiz_state (
                email TEXT PRIMARY KEY,
                brand TEXT NOT NULL,
                link_url TEXT NOT NULL,
                shown_at TIMESTAMPTZ NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                link_opened INTEGER NOT NULL DEFAULT 0,
                go_code TEXT
            );
CREATE TABLE IF NOT EXISTS web_shopee_clicks (
                email TEXT NOT NULL,
                link_url TEXT NOT NULL,
                clicked_at TIMESTAMPTZ NOT NULL
            );
CREATE INDEX IF NOT EXISTS web_shopee_clicks_lookup
            ON web_shopee_clicks (email, link_url, clicked_at);
CREATE TABLE IF NOT EXISTS web_quiz_answers (
                id BIGSERIAL PRIMARY KEY,
                email TEXT NOT NULL,
                link_url TEXT NOT NULL,
                brand_shown TEXT NOT NULL,
                answer TEXT NOT NULL,
                correct INTEGER NOT NULL,
                answered_at TIMESTAMPTZ NOT NULL
            );
            """
        )
        await conn.execute(_REPO_ANALYTICS_SCHEMA)
        # Migrasi tabel lama (Neon sudah punya quiz_state tanpa kolom ini):
        # tandai apakah user sudah mengetuk tombol "Buka Link Shopee" soal aktifnya.
        await conn.execute(
            "ALTER TABLE quiz_state "
            "ADD COLUMN IF NOT EXISTS link_opened INTEGER NOT NULL DEFAULT 0"
        )
        # Kode pendek acak per soal, untuk link redirect /shopee-link<N>/<kode>.
        await conn.execute(
            "ALTER TABLE quiz_state ADD COLUMN IF NOT EXISTS go_code TEXT"
        )
        # Posisi terakhir broadcast yang diproses (resume kirim terpotong,
        # 8 Des 2026): user_id terakhir yang sudah dicoba kirim.
        await conn.execute(
            "ALTER TABLE broadcasts "
            "ADD COLUMN IF NOT EXISTS last_user_id BIGINT NOT NULL DEFAULT 0"
        )
        # Target broadcast admin (telegram/web/all, 16 Des 2026).
        await conn.execute(
            "ALTER TABLE broadcasts ADD COLUMN IF NOT EXISTS target TEXT"
        )
        # Penanda syarat join channel untuk user web (Sky, 21 Des 2026).
        # Web tidak login Telegram, jadi tidak dicek lewat API Telegram:
        # user klik join lalu konfirmasi, penanda ini yang menyimpan.
        await conn.execute(
            "ALTER TABLE web_users "
            "ADD COLUMN IF NOT EXISTS telegram_joined_at TIMESTAMPTZ"
        )
    _last_schema_init_ms = (time.perf_counter() - started) * 1000
    logger.info("Postgres siap (Neon)")

async def init_db(db_path: Path = DB_PATH) -> None:
    """Kompatibilitas lama: init_db() kini memanggil init_db_pg() (db_path diabaikan)."""
    await init_db_pg()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso_utc(raw: str | datetime) -> datetime:
    """Parse ISO string ATAU datetime (Postgres TIMESTAMPTZ -> datetime aware)."""
    if isinstance(raw, datetime):
        dt = raw
    else:
        dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def record_unlock_click(
    user_id: int,
    username: str | None,
    db_path: Path = DB_PATH,
    *,
    hours: int | None = None,
) -> tuple[datetime, datetime]:
    """Catat unlock selama UNLOCK_HOURS jam (default 1 jam) setelah user MENJAWAB KUIS DENGAN BENAR.

    PENTING: Tidak ada verifikasi server-side ke Shopee di sini. Yang
    diverifikasi bot adalah jawaban kuis brand-nya, BUKAN kliknya. Fungsi ini
    hanya mencatat unlock ke tabel `click_logs` dan `users`.
    """
    now = _utc_now()
    expires_at = now + timedelta(hours=hours if hours is not None else UNLOCK_HOURS)

    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                INSERT INTO users (user_id, username, unlocked_at, unlock_expires_at)
                VALUES ($1, $2, $3, $4)
                ON CONFLICT(user_id) DO UPDATE SET
                    username = excluded.username,
                    unlocked_at = excluded.unlocked_at,
                    unlock_expires_at = excluded.unlock_expires_at
                """,
                user_id,
                username or "",
                now,
                expires_at,
            )
            await conn.execute(
                """
                INSERT INTO click_logs (user_id, username, clicked_at, unlock_expires_at)
                VALUES ($1, $2, $3, $4)
                """,
                user_id,
                username or "",
                now,
                expires_at,
            )

    logger.info(
        "Unlock kuis dicatat | user_id=%s username=%s expires_at=%s",
        user_id,
        username or "-",
        expires_at.isoformat(),
    )
    return now, expires_at


async def get_unlock_status(
    user_id: int,
    db_path: Path = DB_PATH,
    username: str | None = None,
) -> dict[str, Any]:
    """Catat interaksi bot/Mini App hanya selama akses masih berlaku."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """WITH activity AS (
                   UPDATE users SET last_seen_at = now()
                   WHERE user_id = $1 AND unlock_expires_at > now()
                     AND unlock_expires_at > unlocked_at
                     AND (last_seen_at IS NULL OR last_seen_at < now())
               )
               SELECT u.user_id, u.username, u.unlocked_at, u.unlock_expires_at,
                      (SELECT COUNT(*) FROM click_logs WHERE user_id = $1) AS total_clicks
               FROM (SELECT $1::bigint AS id) AS requested
               LEFT JOIN users u ON u.user_id = requested.id""",
            user_id,
        )
    total_clicks = int(row["total_clicks"] or 0)
    now = _utc_now()

    if is_lifetime_telegram(username) or is_lifetime_telegram(row["username"]):
        unlocked_at = _parse_iso_utc(row["unlocked_at"]) if row["unlocked_at"] else now
        return {
            "is_unlocked": True,
            "ever_unlocked": True,
            "lifetime": True,
            "unlocked_at": unlocked_at,
            "unlock_expires_at": LIFETIME_EXPIRES_AT,
            "remaining": LIFETIME_EXPIRES_AT - now,
            "total_clicks": total_clicks,
        }

    if row["user_id"] is None:
        return {
            "is_unlocked": False,
            "ever_unlocked": False,
            "lifetime": False,
            "unlocked_at": None,
            "unlock_expires_at": None,
            "remaining": timedelta(0),
            "total_clicks": total_clicks,
        }

    unlocked_at = _parse_iso_utc(row["unlocked_at"])
    expires_at = _parse_iso_utc(row["unlock_expires_at"])
    remaining = expires_at - now
    is_unlocked = remaining.total_seconds() > 0

    return {
        "is_unlocked": is_unlocked,
        "ever_unlocked": True,
        "lifetime": False,
        "unlocked_at": unlocked_at,
        "unlock_expires_at": expires_at,
        "remaining": remaining if is_unlocked else timedelta(0),
        "total_clicks": total_clicks,
    }


def format_duration(delta: timedelta) -> str:
    """Format timedelta menjadi teks bahasa Indonesia yang mudah dibaca."""
    total_seconds = max(0, int(delta.total_seconds()))
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours > 0:
        return f"{hours} jam {minutes} menit"
    if minutes > 0:
        return f"{minutes} menit {seconds} detik"
    return f"{seconds} detik"


_WITA_MONTHS = [
    "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
]


def _format_wita(dt: datetime) -> str:
    """Format datetime aware ke jam user (WITA, UTC+8), mis. '02 Des 2026, 03:15 WITA'.

    Jam di bot mengikuti jam user, bukan UTC.
    """
    local = _parse_iso_utc(dt).astimezone(timezone(timedelta(hours=8)))
    return (
        f"{local.day:02d} {_WITA_MONTHS[local.month - 1]} {local.year}, "
        f"{local.hour:02d}:{local.minute:02d} WITA"
    )


# ---------------------------------------------------------------------------
# Kuis Shopee — Rotasi 4 Link Affiliate, 1 Soal (tebak brand)
# ---------------------------------------------------------------------------

async def _count_quiz_answers(user_id: int, db_path: Path = DB_PATH) -> int:
    """Jumlah jawaban kuis yang pernah diberikan user (dasar rotasi link)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        total = await conn.fetchval(
            "SELECT COUNT(*) FROM quiz_answers WHERE user_id = $1",
            user_id,
        )
    return int(total or 0)


def _shuffled_brand_options(
    correct_brand: str | None = None,
    max_options: int = 4,
) -> list[str]:
    """Pilih maksimal 4 brand unik (selalu memuat jawaban benar) lalu acak urutannya."""
    unique_brands = list(dict.fromkeys(link["brand"] for link in SHOPEE_LINKS))
    if correct_brand:
        distractors = [b for b in unique_brands if b != correct_brand]
        k = max(0, min(max_options - 1, len(distractors)))
        options = [correct_brand, *random.sample(distractors, k)]
    else:
        options = random.sample(unique_brands, min(max_options, len(unique_brands)))
    random.shuffle(options)
    return options


def _shopee_go_signature(user_id: int, brand: str) -> str:
    if not TELEGRAM_WEBHOOK_SECRET:
        raise RuntimeError("TELEGRAM_WEBHOOK_SECRET belum diatur.")
    return hmac.new(
        TELEGRAM_WEBHOOK_SECRET.encode("utf-8"),
        f"{user_id}:{brand}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_shopee_go_signature(user_id: int, brand: str, signature: str) -> bool:
    """Tolak identitas/brand tak dikenal dan secret kosong (fail closed)."""
    if (
        not TELEGRAM_WEBHOOK_SECRET
        or not 0 < user_id <= 9223372036854775807
        or not any(link["brand"] == brand for link in SHOPEE_LINKS)
        or not re.fullmatch(r"[0-9a-f]{64}", signature)
    ):
        return False
    return hmac.compare_digest(_shopee_go_signature(user_id, brand), signature)


_GO_CODE_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def _new_go_code() -> str:
    """Kode pendek acak (8 karakter) — token penanda satu soal kuis.

    Dipakai sebagai segmen terakhir link redirect pendek /shopee-link<N>/<kode>.
    Acak per soal (bukan turunan user/brand), jadi tidak bisa ditebak dari
    luar; soal baru (jawab salah / /start) selalu mendapat kode baru, sehingga
    kode soal lama otomatis tidak berlaku lagi.
    """
    return "".join(secrets.choice(_GO_CODE_ALPHABET) for _ in range(8))


def _shopee_link_index(brand: str) -> int:
    """Nomor link Shopee 1-based sesuai urutan di SHOPEE_LINKS (1..4)."""
    for i, link in enumerate(SHOPEE_LINKS, start=1):
        if link["brand"] == brand:
            return i
    raise ValueError(f"brand Shopee tidak dikenal: {brand}")


def build_shopee_go_url(question: dict[str, Any]) -> str:
    """Link redirect pendek untuk soal ini: /shopee-link<N>/<kode>.

    Contoh: https://sky-belajar-ai-bot.vercel.app/shopee-link1/aB3x9QzY
    Server (api/index.py, rewrite di vercel.json) memakai kode untuk
    menemukan soal aktif user, mencatat klik, lalu 302 ke Shopee.
    """
    code = question.get("go_code")
    if not code:
        raise ValueError("soal kuis belum punya go_code")
    return (
        f"{APP_BASE_URL}/shopee-link{_shopee_link_index(question['brand'])}/{code}"
    )


async def resolve_shopee_go_code(code: str) -> dict[str, Any] | None:
    """Cari soal aktif dari kode redirect pendek; None kalau kode tak dikenal."""
    if not re.fullmatch(r"[A-Za-z0-9]{8}", code or ""):
        return None
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT user_id, username, brand, link_url, shown_at "
            "FROM quiz_state WHERE go_code = $1 "
            "ORDER BY shown_at DESC LIMIT 1",
            code,
        )
    if row:
        return {
            "kind": "telegram",
            "user_id": int(row["user_id"]),
            "username": row["username"],
            "brand": row["brand"],
            "link_url": row["link_url"],
            "shown_at": _parse_iso_utc(row["shown_at"]).isoformat(),
        }
    # Soal web email memakai redirect yang sama (go_code unik per soal).
    async with pool.acquire() as conn:
        web_row = await conn.fetchrow(
            "SELECT email, brand, link_url, shown_at "
            "FROM web_quiz_state WHERE go_code = $1 "
            "ORDER BY shown_at DESC LIMIT 1",
            code,
        )
    if not web_row:
        return None
    return {
        "kind": "web",
        "email": web_row["email"],
        "brand": web_row["brand"],
        "link_url": web_row["link_url"],
        "shown_at": _parse_iso_utc(web_row["shown_at"]).isoformat(),
    }


async def record_shopee_click(user_id: int, link_url: str) -> None:
    """Catat sebelum redirect, termasuk saat GET menjadi request cold pertama."""
    await init_db_pg()
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO shopee_clicks (user_id, link_url, clicked_at) "
            "VALUES ($1, $2, clock_timestamp())", user_id, link_url,
        )


def skill_redirect_url(name: str) -> str:
    """URL redirect bot untuk sebuah repo (analitik klik, Sky 5 Des 2026).

    Semua link repo di pesan bot memakai URL ini; GET /r/<nama> mencatat
    1 click event lalu 302 ke URL asli entri. Label tautan tetap mengikuti
    host URL asli (GitHub / Google Drive / Link).
    """
    return f"{APP_BASE_URL}/r/{quote(name, safe='')}?src=bot"


def find_repo_by_name(name: str) -> dict[str, Any] | None:
    """Entri katalog berdasarkan `name` (case-insensitive), atau None."""
    needle = (name or "").strip().lower()
    if not needle:
        return None
    for item in REPO_INDEX:
        if item["name"].lower() == needle:
            return item
    return None


def marketplace_redirect_url(mp_id: str) -> str:
    """URL redirect bot untuk sebuah platform Marketplace AI."""
    return f"{APP_BASE_URL}/m/{quote(mp_id, safe='')}?src=bot"


def find_marketplace_by_id(mp_id: str) -> dict[str, str] | None:
    """Cari platform Marketplace AI berdasarkan id atau nama (case-insensitive)."""
    needle = (mp_id or "").strip().lower()
    if not needle:
        return None
    for item in SKILL_MARKETPLACES:
        if item.get("id", "").lower() == needle or item.get("name", "").lower() == needle:
            return item
    return None


async def record_content_event(
    kind: str,
    item_id: str,
    user_id: int | None = None,
    *,
    method: str = "v2",
    fingerprint: str | None = None,
    source: str | None = None,
) -> bool:
    """Catat klik konten dan menu di repo_events."""
    if kind not in ("tutorial", "marketplace", "prompt_menu", "prompt_theme"):
        raise ValueError("Jenis klik tidak dikenal.")
    clean_id = (item_id or "").strip()
    if not clean_id:
        return False
    dedup_key = f"{kind}:{clean_id}"
    await init_db_pg()
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            if fingerprint is not None:
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                    dedup_key + ":" + fingerprint,
                )
                claimed_at = await conn.fetchval("SELECT clock_timestamp()")
                await conn.execute(
                    "DELETE FROM repo_click_dedup "
                    "WHERE claimed_at < $1::timestamptz - interval '60 seconds'",
                    claimed_at,
                )
                if await conn.fetchval(
                    "SELECT EXISTS (SELECT 1 FROM repo_click_dedup "
                    "WHERE repo_name = $1 AND fingerprint = $2 "
                    "AND claimed_at > $3::timestamptz - interval '1 second')",
                    dedup_key, fingerprint, claimed_at,
                ):
                    return False
                claimed = await conn.fetchval(
                    "INSERT INTO repo_click_dedup "
                    "(repo_name, fingerprint, second_bucket, claimed_at) "
                    "VALUES ($1, $2, floor(extract(epoch FROM $3::timestamptz))::bigint, $3) "
                    "ON CONFLICT (repo_name, fingerprint, second_bucket) DO NOTHING "
                    "RETURNING 1",
                    dedup_key, fingerprint, claimed_at,
                )
                if claimed is None:
                    return False
            await conn.execute(
                "INSERT INTO repo_events (repo_name, event_type, user_id, method, source) "
                "VALUES ($1, $2, $3, $4, $5)",
                clean_id, kind, user_id, method,
                source if source in ("bot", "miniapp", "web") else None,
            )
    return True


async def weekly_repo_clicks(conn) -> list[dict[str, Any]]:
    """Satu peringkat klik sumber untuk admin, app, dan bot."""
    rows = await conn.fetch(
        "SELECT repo_name, COUNT(*) AS clicks FROM repo_events "
        "WHERE event_type = 'click' AND created_at >= now() - interval '7 days' "
        "AND created_at <= now() AND repo_name = ANY($1::text[]) "
        "GROUP BY repo_name ORDER BY clicks DESC, repo_name ASC LIMIT 10",
        [item["name"] for item in REPO_INDEX],
    )
    return [{"repo_name": row["repo_name"], "clicks": int(row["clicks"])} for row in rows]


async def fetch_weekly_ranking():
    pool = await get_pool()
    async with pool.acquire() as conn:
        return await weekly_repo_clicks(conn)


async def record_repo_event(
    repo_name: str, event_type: str, user_id: int | None = None,
    *, method: str = "v1", fingerprint: str | None = None,
    source: str | None = None,
) -> bool:
    """Catat 1 event klik repo di tabel repo_events.

    Click dari redirect tidak kenal user (GET polos dari client Telegram)
    jadi user_id boleh None. V2 mengklaim dedup dan menyimpan event dalam
    satu transaksi; False berarti duplikat. Tidak menyimpan IP/UA mentah.
    """
    if event_type != "click":
        raise ValueError("Analitik repo hanya menerima event click.")
    if method == "v2" and not fingerprint:
        raise ValueError("Klik v2 memerlukan fingerprint.")
    await init_db_pg()
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            if fingerprint is not None:
                # Lock lintas instance per repo + fingerprint. Periksa waktu
                # setelah lock agar request paralel/batas bucket tetap aman.
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                    repo_name + ":" + fingerprint,
                )
                claimed_at = await conn.fetchval("SELECT clock_timestamp()")
                await conn.execute(
                    "DELETE FROM repo_click_dedup "
                    "WHERE claimed_at < $1::timestamptz - interval '60 seconds'", claimed_at,
                )
                if await conn.fetchval(
                    "SELECT EXISTS (SELECT 1 FROM repo_click_dedup "
                    "WHERE repo_name = $1 AND fingerprint = $2 "
                    "AND claimed_at > $3::timestamptz - interval '1 second')",
                    repo_name, fingerprint, claimed_at,
                ):
                    return False
                claimed = await conn.fetchval(
                    "INSERT INTO repo_click_dedup "
                    "(repo_name, fingerprint, second_bucket, claimed_at) "
                    "VALUES ($1, $2, floor(extract(epoch FROM $3::timestamptz))::bigint, $3) "
                    "ON CONFLICT (repo_name, fingerprint, second_bucket) DO NOTHING "
                    "RETURNING 1", repo_name, fingerprint, claimed_at,
                )
                if claimed is None:
                    return False
            await conn.execute(
                "INSERT INTO repo_events (repo_name, event_type, user_id, method, source) "
                "VALUES ($1, $2, $3, $4, $5)",
                repo_name, event_type, user_id, method,
                source if source in ("bot", "miniapp", "web") else None,
            )
    return True


async def has_verified_shopee_click(
    user_id: int, link_url: str, shown_at: str | datetime,
) -> bool:
    pool = await get_pool()
    async with pool.acquire() as conn:
        return bool(await conn.fetchval(
            "SELECT EXISTS (SELECT 1 FROM shopee_clicks "
            "WHERE user_id = $1 AND link_url = $2 AND clicked_at >= $3)",
            user_id, link_url, _parse_iso_utc(shown_at),
        ))


def _get_chat_member_sync(user_id: int) -> dict[str, Any] | None:
    """Panggil Bot API getChatMember untuk channel syarat join.

    Mengembalikan dict member Telegram, atau None kalau pengecekan gagal
    (jaringan, bot belum jadi admin channel, dsb.). Token tidak pernah
    dicatat ke log.
    """
    if not TELEGRAM_BOT_TOKEN:
        return None
    url = (
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getChatMember"
        f"?chat_id={quote(TELEGRAM_CHANNEL_CHAT_ID)}&user_id={int(user_id)}"
    )
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return None
        description = str(payload.get("description") or "").lower()
        if "user not found" in description or "not a member" in description \
                or "user_not_participant" in description:
            return {"status": "left"}
        logger.warning("getChatMember ditolak Telegram: %s", description)
        return None
    except Exception:  # noqa: BLE001 - jaringan/timeout: cek gagal, bukan bukti belum join
        logger.warning("getChatMember gagal dihubungi", exc_info=True)
        return None
    if not payload.get("ok"):
        logger.warning(
            "getChatMember tidak ok: %s", payload.get("description"))
        return None
    result = payload.get("result")
    return result if isinstance(result, dict) else None


async def check_telegram_membership(user_id: int) -> bool | None:
    """True = sudah join @SkyzeeReal, False = belum join, None = cek gagal.

    Hanya True yang boleh lanjut ke kuis. None (mis. bot belum jadi admin
    channel sehingga daftar member tidak bisa dibaca) juga tidak boleh
    lanjut, tapi pesannya beda: suruh coba lagi, bukan tuduh belum join.
    """
    member = await asyncio.to_thread(_get_chat_member_sync, user_id)
    if member is None:
        return None
    status = str(member.get("status") or "")
    if status in ("creator", "administrator", "member"):
        return True
    if status == "restricted":
        return bool(member.get("is_member"))
    if status in ("left", "kicked"):
        return False
    return None


def telegram_join_payload(joined: bool | None) -> dict[str, Any]:
    """Status syarat join untuk frontend web/Mini App."""
    return {
        "joined": joined is True,
        "join_url": TELEGRAM_CHANNEL_URL,
        "channel": f"@{TELEGRAM_CHANNEL_USERNAME}",
    }


async def get_web_telegram_status(email: str) -> dict[str, Any]:
    """Status join channel untuk user web.

    Web tidak login Telegram, jadi membership tidak bisa dicek lewat API
    Telegram (Sky, 21 Des 2026: versi web tanpa cek API tidak apa-apa).
    joined = user sudah klik join lalu konfirmasi di halaman web.
    """
    await init_db_pg()
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT telegram_joined_at FROM web_users WHERE email = $1",
            email,
        )
    return telegram_join_payload(bool(row and row["telegram_joined_at"]))


async def mark_web_telegram_joined(email: str) -> dict[str, Any]:
    """Tandai user web sudah join channel (konfirmasi dari halaman web)."""
    await init_db_pg()
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO web_users (email, telegram_joined_at) "
            "VALUES ($1, now()) "
            "ON CONFLICT(email) DO UPDATE SET "
            "telegram_joined_at = COALESCE("
            "web_users.telegram_joined_at, excluded.telegram_joined_at)",
            email,
        )
    return telegram_join_payload(True)


async def issue_quiz_question(
    user_id: int,
    username: str | None,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """Terbitkan soal kuis baru untuk user (rotasi round-robin per user).

    Link dipilih dari SHOPEE_LINKS berdasarkan jumlah jawaban kuis user
    sebelumnya: index = total_jawaban % jumlah_link. Jadi tiap soal baru
    (mis. setelah unlock habis / jawaban benar) memakai link berikutnya.
    Soal + brand yang benar disimpan di `quiz_state` supaya jawabannya
    bisa dicek tanpa pernah ditampilkan ke user.
    """
    total = await _count_quiz_answers(user_id, db_path)
    link = SHOPEE_LINKS[total % len(SHOPEE_LINKS)]
    now = _utc_now()
    go_code = _new_go_code()

    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO quiz_state (user_id, username, brand, link_url, shown_at, attempts, go_code)
            VALUES ($1, $2, $3, $4, $5, 0, $6)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                brand = excluded.brand,
                link_url = excluded.link_url,
                shown_at = excluded.shown_at,
                attempts = 0,
                link_opened = 0,
                go_code = excluded.go_code
            """,
            user_id,
            username or "",
            link["brand"],
            link["url"],
            now,
            go_code,
        )

    logger.info(
        "Soal kuis diterbitkan | user_id=%s brand=%s link=%s (jawaban ke-%s)",
        user_id,
        link["brand"],
        link["url"],
        total + 1,
    )
    return {
        "user_id": user_id,
        "brand": link["brand"],
        "link_url": link["url"],
        "options": _shuffled_brand_options(link["brand"]),
        "link_opened": False,
        "go_code": go_code,
    }


async def reissue_quiz_question(
    user_id: int,
    username: str | None,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """Terbitkan ULANG soal kuis dengan link Shopee yang BERBEDA dari soal aktif.

    Dipakai saat user mengetik /start lagi padahal belum menjawab benar: soal
    lama diganti soal baru (link berbeda, TERKUNCI lagi — link_opened=0).
    Kalau belum ada soal aktif, sama saja dengan issue_quiz_question.
    """
    current = await get_quiz_state(user_id, db_path)
    if current is None:
        return await issue_quiz_question(user_id, username, db_path)

    link = _pick_random_different_link(current["link_url"], current["brand"])
    now = _utc_now()
    go_code = _new_go_code()

    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO quiz_state (user_id, username, brand, link_url, shown_at, attempts, link_opened, go_code)
            VALUES ($1, $2, $3, $4, $5, 0, 0, $6)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                brand = excluded.brand,
                link_url = excluded.link_url,
                shown_at = excluded.shown_at,
                attempts = 0,
                link_opened = 0,
                go_code = excluded.go_code
            """,
            user_id,
            username or "",
            link["brand"],
            link["url"],
            now,
            go_code,
        )

    logger.info(
        "Soal kuis diterbitkan ULANG (/start) | user_id=%s brand=%s link=%s",
        user_id,
        link["brand"],
        link["url"],
    )
    return {
        "user_id": user_id,
        "brand": link["brand"],
        "link_url": link["url"],
        "options": _shuffled_brand_options(link["brand"]),
        "link_opened": False,
        "go_code": go_code,
    }


async def get_quiz_state(
    user_id: int,
    db_path: Path = DB_PATH,
) -> dict[str, Any] | None:
    """Ambil soal kuis aktif user (None kalau belum ada soal).

    Soal lama (dibuat sebelum kolom go_code ada) yang belum punya kode akan
    diberi kode di sini (lazy backfill) supaya tombol redirect-nya tetap jalan.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT user_id, username, brand, link_url, shown_at, attempts, link_opened, go_code"
            " FROM quiz_state WHERE user_id = $1",
            user_id,
        )
        go_code = row["go_code"] if row else None
        if row and not go_code:
            go_code = _new_go_code()
            await conn.execute(
                "UPDATE quiz_state SET go_code = $1 WHERE user_id = $2",
                go_code,
                user_id,
            )
    if not row:
        return None
    return {
        "user_id": row["user_id"],
        "username": row["username"],
        "brand": row["brand"],
        "link_url": row["link_url"],
        "shown_at": _parse_iso_utc(row["shown_at"]).isoformat(),
        "attempts": int(row["attempts"]),
        "options": _shuffled_brand_options(row["brand"]),
        "link_opened": bool(row["link_opened"]),
        "go_code": go_code,
    }


def _pick_random_different_link(current_url: str, current_brand: str) -> dict[str, str]:
    """Pilih acak link Shopee yang BERBEDA dari soal yang baru saja gagal."""
    candidates = [
        link
        for link in SHOPEE_LINKS
        if link["url"] != current_url and link["brand"] != current_brand
    ]
    if not candidates:
        candidates = [link for link in SHOPEE_LINKS if link["url"] != current_url]
    if not candidates:
        candidates = list(SHOPEE_LINKS)
    return random.choice(candidates)


async def answer_quiz(
    user_id: int,
    username: str | None,
    answer: str,
    db_path: Path = DB_PATH,
    *,
    unlock_hours: int | None = None,
) -> dict[str, Any]:
    """Nilai satu jawaban kuis.

    Mengembalikan dict:
      - {"status": "no_question"} — user belum punya soal aktif (suruh /start).
      - {"status": "not_opened"} — user belum mengetuk tombol "Buka Link Shopee"
        soal aktifnya: jawaban TIDAK dinilai, tidak dicatat.
      - {"status": "correct", "expires_at": ...} — jawaban benar: unlock selama
        UNLOCK_HOURS jam (default 1 jam), soal dihapus, jawaban dicatat (correct=1).
      - {"status": "wrong", "question": {...}} — jawaban SALAH: jawaban dicatat
        (correct=0), soal lama dihapus, dan diterbitkan SOAL BARU dengan link
        Shopee acak yang BERBEDA dari soal sebelumnya (mencegah tebak-tebakan
        eliminasi pada 1 link). Counter attempts di-reset ke 0 untuk soal baru,
        dan soal baru itu TERKUNCI lagi (link_opened=0) sampai user mengetuk
        tombol "Buka Link Shopee"-nya.
        Jawaban benar TIDAK PERNAH dikembalikan/diungkap di sini.
        User tidak pernah dikunci: boleh salah berkali-kali.
    """
    state = await get_quiz_state(user_id, db_path)
    if state is None:
        return {"status": "no_question"}

    if not state.get("link_opened"):
        return {"status": "not_opened"}

    is_correct = answer.strip() == state["brand"]
    now = _utc_now()
    new_link: dict[str, str] | None = (
        None
        if is_correct
        else _pick_random_different_link(state["link_url"], state["brand"])
    )

    pool = await get_pool()
    new_go_code = _new_go_code()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                INSERT INTO quiz_answers
                    (user_id, username, link_url, brand_shown, answer, correct, answered_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                """,
                user_id,
                username or "",
                state["link_url"],
                state["brand"],
                answer.strip(),
                1 if is_correct else 0,
                now,
            )
            await conn.execute("DELETE FROM quiz_state WHERE user_id = $1", user_id)
            if not is_correct and new_link is not None:
                await conn.execute(
                    """
                    INSERT INTO quiz_state (user_id, username, brand, link_url, shown_at, attempts, go_code)
                    VALUES ($1, $2, $3, $4, $5, 0, $6)
                    """,
                    user_id,
                    username or "",
                    new_link["brand"],
                    new_link["url"],
                    now,
                    new_go_code,
                )

    if is_correct:
        _, expires_at = await record_unlock_click(user_id, username, db_path, hours=unlock_hours)
        logger.info(
            "Kuis BENAR | user_id=%s brand=%s expires_at=%s",
            user_id,
            state["brand"],
            expires_at.isoformat(),
        )
        return {"status": "correct", "expires_at": expires_at}

    assert new_link is not None
    logger.info(
        "Kuis SALAH | user_id=%s jawab=%s -> soal baru brand=%s link=%s",
        user_id,
        answer.strip(),
        new_link["brand"],
        new_link["url"],
    )
    new_question = {
        "user_id": user_id,
        "username": username or "",
        "brand": new_link["brand"],
        "link_url": new_link["url"],
        "shown_at": now.isoformat(),
        "attempts": 0,
        "options": _shuffled_brand_options(new_link["brand"]),
        "link_opened": False,
        "go_code": new_go_code,
    }
    return {"status": "wrong", "question": new_question}



# ---------------------------------------------------------------------------
# Mini App + web email — state unlock di DB yang sama (Sky, 16 Des 2026)
# ---------------------------------------------------------------------------

INIT_DATA_MAX_AGE_SECONDS = 24 * 3600


def validate_telegram_init_data(
    init_data: str,
    bot_token: str | None = None,
    *,
    max_age_seconds: int = INIT_DATA_MAX_AGE_SECONDS,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Validasi initData Mini App (HMAC-SHA256, skema resmi Telegram).

    secret = HMAC_SHA256(key="WebAppData", msg=bot_token);
    hash   = HMAC_SHA256(key=secret, msg=data_check_string) hex,
    data_check_string = pasangan k=v (selain hash) terurut, dipisah "\\n".
    auth_date tidak boleh basi (> max_age) atau dari masa depan.
    Mengembalikan {user_id, username, first_name, auth_date} atau None.
    User ID HANYA diambil dari initData yang lolos validasi ini.
    """
    token = TELEGRAM_BOT_TOKEN if bot_token is None else bot_token
    if not token or not init_data or len(init_data) > 8192:
        return None
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        return None
    fields: dict[str, str] = {}
    for key, value in pairs:
        if key in fields:
            return None
        fields[key] = value
    received_hash = fields.pop("hash", "")
    if not re.fullmatch(r"[0-9a-f]{64}", received_hash or ""):
        return None
    data_check_string = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", token.encode("utf-8"), hashlib.sha256).digest()
    expected = hmac.new(
        secret, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, received_hash):
        return None
    try:
        auth_date = int(fields.get("auth_date", ""))
        user = json.loads(fields.get("user", ""))
    except (ValueError, TypeError):
        return None
    if not isinstance(user, dict):
        return None
    user_id = user.get("id")
    if not isinstance(user_id, int) or not 0 < user_id <= 9223372036854775807:
        return None
    current = int((now or _utc_now()).timestamp())
    if auth_date > current + 300 or current - auth_date > max_age_seconds:
        return None
    username = user.get("username")
    first_name = user.get("first_name")
    return {
        "user_id": user_id,
        "username": username if isinstance(username, str) else None,
        "first_name": first_name if isinstance(first_name, str) else None,
        "auth_date": auth_date,
    }


async def ensure_telegram_user(user_id: int, username: str | None) -> None:
    """Pastikan baris users ada (Mini App user baru = terkunci, bukan error).

    Baris baru: unlocked_at = unlock_expires_at = sekarang (sudah habis), kecuali
    username lifetime yang langsung diberi unlock_expires_at = LIFETIME_EXPIRES_AT.
    Baris lama: hanya username diperbarui, unlock tidak disentuh (kecuali lifetime).
    """
    now = _utc_now()
    expires = LIFETIME_EXPIRES_AT if is_lifetime_telegram(username) else now
    pool = await get_pool()
    async with pool.acquire() as conn:
        if is_lifetime_telegram(username):
            await conn.execute(
                """
                INSERT INTO users (user_id, username, unlocked_at, unlock_expires_at)
                VALUES ($1, $2, $3, $4)
                ON CONFLICT(user_id) DO UPDATE SET
                    username = excluded.username,
                    unlock_expires_at = GREATEST(users.unlock_expires_at, excluded.unlock_expires_at)
                """,
                user_id, username or "", now, expires,
            )
        else:
            await conn.execute(
                """
                INSERT INTO users (user_id, username, unlocked_at, unlock_expires_at)
                VALUES ($1, $2, $3, $3)
                ON CONFLICT(user_id) DO UPDATE SET username = excluded.username
                """,
                user_id, username or "", now,
            )


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(raw: str) -> str | None:
    email = (raw or "").strip().lower()
    if len(email) > 254 or not _EMAIL_RE.match(email):
        return None
    return email


async def ensure_web_user(email: str) -> dict[str, Any]:
    """Buat/perbarui baris web_users, kembalikan status unlock-nya."""
    await init_db_pg()
    pool = await get_pool()
    async with pool.acquire() as conn:
        if is_lifetime_email(email):
            row = await conn.fetchrow(
                """
                INSERT INTO web_users (email, unlock_until) VALUES ($1, $2)
                ON CONFLICT(email) DO UPDATE SET
                    last_seen_at = now(),
                    unlock_until = GREATEST(COALESCE(web_users.unlock_until, excluded.unlock_until), excluded.unlock_until)
                RETURNING email, unlock_until, created_at, last_seen_at
                """,
                email, LIFETIME_EXPIRES_AT,
            )
        else:
            row = await conn.fetchrow(
                """
                INSERT INTO web_users (email) VALUES ($1)
                ON CONFLICT(email) DO UPDATE SET last_seen_at = CASE
                    WHEN web_users.unlock_until > now() THEN now()
                    ELSE web_users.last_seen_at
                END
                RETURNING email, unlock_until, created_at, last_seen_at
                """,
                email,
            )
    return _web_status_from_row(row)


def _web_status_from_row(row: Any) -> dict[str, Any]:
    if is_lifetime_email(row["email"]):
        return {
            "email": row["email"],
            "is_unlocked": True,
            "lifetime": True,
            "unlock_until": LIFETIME_EXPIRES_AT,
            "remaining": LIFETIME_EXPIRES_AT - _utc_now(),
        }
    unlock_until = row["unlock_until"]
    expires = _parse_iso_utc(unlock_until) if unlock_until else None
    remaining = (expires - _utc_now()) if expires else timedelta(0)
    is_unlocked = remaining.total_seconds() > 0
    return {
        "email": row["email"],
        "is_unlocked": is_unlocked,
        "lifetime": False,
        "unlock_until": expires,
        "remaining": remaining if is_unlocked else timedelta(0),
    }


async def get_web_unlock_status(email: str) -> dict[str, Any]:
    if is_lifetime_email(email):
        return {
            "email": email,
            "is_unlocked": True,
            "lifetime": True,
            "unlock_until": LIFETIME_EXPIRES_AT,
            "remaining": LIFETIME_EXPIRES_AT - _utc_now(),
        }
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT email, unlock_until, created_at, last_seen_at "
            "FROM web_users WHERE email = $1",
            email,
        )
    if row is None:
        return {"email": email, "is_unlocked": False, "lifetime": False,
                "unlock_until": None, "remaining": timedelta(0)}
    return _web_status_from_row(row)


async def _count_web_quiz_answers(email: str) -> int:
    pool = await get_pool()
    async with pool.acquire() as conn:
        total = await conn.fetchval(
            "SELECT COUNT(*) FROM web_quiz_answers WHERE email = $1", email,
        )
    return int(total or 0)


async def issue_web_quiz_question(email: str) -> dict[str, Any]:
    """Soal kuis web baru (rotasi round-robin per email, seperti bot)."""
    total = await _count_web_quiz_answers(email)
    link = SHOPEE_LINKS[total % len(SHOPEE_LINKS)]
    now = _utc_now()
    go_code = _new_go_code()
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO web_quiz_state (email, brand, link_url, shown_at, attempts, go_code)
            VALUES ($1, $2, $3, $4, 0, $5)
            ON CONFLICT(email) DO UPDATE SET
                brand = excluded.brand, link_url = excluded.link_url,
                shown_at = excluded.shown_at, attempts = 0,
                link_opened = 0, go_code = excluded.go_code
            """,
            email, link["brand"], link["url"], now, go_code,
        )
    return {"email": email, "brand": link["brand"], "link_url": link["url"],
            "options": _shuffled_brand_options(link["brand"]), "link_opened": False,
            "go_code": go_code, "shown_at": now.isoformat()}


async def get_web_quiz_state(email: str) -> dict[str, Any] | None:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT email, brand, link_url, shown_at, attempts, link_opened, go_code "
            "FROM web_quiz_state WHERE email = $1",
            email,
        )
        go_code = row["go_code"] if row else None
        if row and not go_code:
            go_code = _new_go_code()
            await conn.execute(
                "UPDATE web_quiz_state SET go_code = $1 WHERE email = $2",
                go_code, email,
            )
    if not row:
        return None
    return {"email": row["email"], "brand": row["brand"],
            "link_url": row["link_url"],
            "shown_at": _parse_iso_utc(row["shown_at"]).isoformat(),
            "attempts": int(row["attempts"]),
            "options": _shuffled_brand_options(row["brand"]),
            "link_opened": bool(row["link_opened"]), "go_code": go_code}


async def record_web_shopee_click(email: str, link_url: str) -> None:
    await init_db_pg()
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO web_shopee_clicks (email, link_url, clicked_at) "
            "VALUES ($1, $2, clock_timestamp())", email, link_url,
        )


async def has_verified_web_shopee_click(
    email: str, link_url: str, shown_at: str | datetime,
) -> bool:
    pool = await get_pool()
    async with pool.acquire() as conn:
        return bool(await conn.fetchval(
            "SELECT EXISTS (SELECT 1 FROM web_shopee_clicks "
            "WHERE email = $1 AND link_url = $2 AND clicked_at >= $3)",
            email, link_url, _parse_iso_utc(shown_at),
        ))


async def mark_web_quiz_link_opened(email: str) -> bool:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE web_quiz_state SET link_opened = 1 WHERE email = $1 "
            "RETURNING email",
            email,
        )
    return row is not None


async def answer_web_quiz(email: str, answer: str) -> dict[str, Any]:
    """Nilai jawaban kuis web. Benar: unlock_until = sekarang + 12 jam di
    web_users. Salah: soal baru link berbeda, terkunci lagi. Sama seperti bot."""
    state = await get_web_quiz_state(email)
    if state is None:
        return {"status": "no_question"}
    if not state.get("link_opened"):
        return {"status": "not_opened"}
    is_correct = answer.strip() == state["brand"]
    now = _utc_now()
    new_link = None if is_correct else _pick_random_different_link(
        state["link_url"], state["brand"])
    new_go_code = _new_go_code()
    expires_at = now + timedelta(hours=WEB_UNLOCK_HOURS)
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                INSERT INTO web_quiz_answers
                    (email, link_url, brand_shown, answer, correct, answered_at)
                VALUES ($1, $2, $3, $4, $5, $6)
                """,
                email, state["link_url"], state["brand"], answer.strip(),
                1 if is_correct else 0, now,
            )
            await conn.execute(
                "DELETE FROM web_quiz_state WHERE email = $1", email)
            if is_correct:
                await conn.execute(
                    """
                    INSERT INTO web_users (email, unlock_until, last_seen_at)
                    VALUES ($1, $2, $3)
                    ON CONFLICT(email) DO UPDATE SET
                        unlock_until = excluded.unlock_until,
                        last_seen_at = excluded.last_seen_at
                    """,
                    email, expires_at, now,
                )
            elif new_link is not None:
                await conn.execute(
                    """
                    INSERT INTO web_quiz_state
                        (email, brand, link_url, shown_at, attempts, go_code)
                    VALUES ($1, $2, $3, $4, 0, $5)
                    """,
                    email, new_link["brand"], new_link["url"], now, new_go_code,
                )
    if is_correct:
        return {"status": "correct", "expires_at": expires_at}
    assert new_link is not None
    return {"status": "wrong", "question": {
        "email": email, "brand": new_link["brand"],
        "link_url": new_link["url"], "shown_at": now.isoformat(),
        "attempts": 0, "options": _shuffled_brand_options(new_link["brand"]),
        "link_opened": False, "go_code": new_go_code,
    }}


# ---------------------------------------------------------------------------
# Katalog repo (lokal, tanpa fetch)
# ---------------------------------------------------------------------------


async def load_categories() -> tuple[list[dict[str, Any]], bool]:
    """Kategori = 9 kategori dari original-repos-catalog.json (sumber kebenaran lokal)."""
    return FALLBACK_CATEGORIES, False


async def load_skill_index() -> tuple[list[dict[str, Any]], bool]:
    """Index repo = 77 repo dari original-repos-catalog.json (lokal, tanpa fetch)."""
    return REPO_INDEX, False


def skill_github_url(item: dict[str, Any]) -> str | None:
    """URL GitHub repo dari sebuah entri index."""
    url = (item.get("url") or "").strip()
    return url or None


# ---------------------------------------------------------------------------
# UI Helpers (Pesan Gating & Menu Utama)
# ---------------------------------------------------------------------------


def build_quiz_text(
    question: dict[str, Any],
    *,
    expired: bool = False,
    wrong: bool = False,
) -> str:
    """Bangun teks soal kuis (murni teks — bisa di-unit-test tanpa Telegram).

    `wrong=True` dipakai saat jawaban sebelumnya salah: teks WAJIB memberi tahu
    bahwa jawaban salah DAN ini adalah SOAL BARU dengan link Shopee yang BERBEDA,
    menyuruh user klik link baru itu dan baca nama brandnya di sana, dan TIDAK BOLEH
    mengungkap jawaban benar (nama brand benar tidak ditulis di teks ini —
    brand hanya ada di tombol jawaban).

    GATING (Sky, 2 Des 2026): soal TERKUNCI sampai user membuka link Shopee.
    Tombol "Buka Link Shopee" menuju redirect bertanda tangan yang mencatat
    klik sebelum membuka Shopee. Tombol "✅ Saya Sudah Buka Linknya" (callback
    `quiz:open`) memeriksa catatan itu untuk soal aktif. Selama
    `link_opened` False, teks TIDAK menampilkan URL Shopee mentah dan TIDAK
    menampilkan pertanyaan — hanya instruksi dua langkah itu. Setelah dibuka,
    tampil lengkap (link + pertanyaan) seperti biasa.
    """
    if wrong:
        header = (
            "❌ <b>Jawaban kamu salah!</b>\n\n"
            "🔄 Ini adalah <b>soal BARU</b> dengan <b>link Shopee yang BERBEDA</b>.\n"
            "👉 Klik dulu tombol 🛒 <b>Buka Link</b> di bawah, lalu <b>BACA nama brandnya</b> "
            "baik-baik di halaman Shopee itu, baru pilih jawabannya:"
        )
    elif expired:
        header = (
            f"⏳ Akses kamu sudah habis (berlaku {UNLOCK_HOURS} jam per jawaban benar). "
            "Jawab 1 soal kuis lagi untuk membuka akses:"
        )
    else:
        header = (
            "👋 Selamat datang di Belajar AI by Skyzee!\n\n"
            f"Untuk membuka akses Belajar AI selama {UNLOCK_HOURS} jam, "
            "silahkan menjawab 1 soal kuis ini terlebih dahulu:"
        )

    if not question.get("link_opened"):
        if question.get("telegram_joined"):
            telegram_line = (
                "\n\n✅ Kamu sudah berhasil join ke channel <b>@SkyzeeReal</b>."
            )
        else:
            telegram_line = (
                "\n\n📢 Join juga Telegram <b>@SkyzeeReal</b> lewat tombol "
                "di bawah — belum join, kuisnya belum bisa lanjut."
            )
        return (
            header
            + telegram_line
            + "\n\n👉 Klik dulu tombol 🛒 <b>Buka Link</b> di bawah ini — "
            "link Shopee akan terbuka. Ingat <b>nama brand produk</b>, lalu kembali ke sini dan ketuk "
            "tombol ✅ <b>Sudah Join Channel &amp; Buka Link</b>, baru soal "
            "kuisnya bisa dijawab."
        )

    link_block = (
        f'\n\n🛒 Link Shopee: <a href="{html.escape(question["link_url"])}">'
        f"{html.escape(question['link_url'])}</a>"
    )
    question_block = "\n\n❓ Sebutkan nama brand dari link shopee diatas?"

    return header + link_block + question_block


def build_telegram_join_button(joined: bool) -> InlineKeyboardButton:
    """Tombol join channel syarat akses.

    Awalnya tanpa centang; ✅ hanya muncul setelah getChatMember
    membuktikan user sudah join @SkyzeeReal.
    """
    label = (
        "✅ Sudah Join Channel" if joined
        else f"📢 Join Channel @{TELEGRAM_CHANNEL_USERNAME}"
    )
    return InlineKeyboardButton(label, url=TELEGRAM_CHANNEL_URL)


def build_mini_app_button() -> InlineKeyboardButton:
    """Tombol Web App membuka Mini App Belajar AI (web di domain yang sama)."""
    return InlineKeyboardButton(
        MINI_APP_BUTTON_TEXT, web_app=WebAppInfo(url=MINI_APP_URL)
    )


def build_quiz_keyboard(question: dict[str, Any]) -> InlineKeyboardMarkup:
    """Keyboard kuis.

    Terkunci (`link_opened` False): tombol URL "Buka Link Shopee" (mengetuknya
    BENAR-BENAR membuka Shopee) + tombol callback "✅ Saya Sudah Buka Linknya"
    (`quiz:open`) yang diketuk setelah user kembali dari Shopee. Tombol
    jawaban belum tampil, jadi kuis belum bisa dijawab.
    Terbuka: tombol URL Shopee + 4 tombol brand (diacak), 2 per baris.
    Keduanya ditutup tombol Web App "📱 Buka Mini App" sebagai pilihan
    tambahan (Sky, 16 Des 2026) tanpa mengubah alur kuis.
    """
    joined = bool(question.get("telegram_joined"))
    join_row = [build_telegram_join_button(joined)]
    if not question.get("link_opened"):
        return InlineKeyboardMarkup(
            [
                join_row,
                [InlineKeyboardButton(
                    "🛒 Buka Link",
                    url=build_shopee_go_url(question),
                )],
                [
                    InlineKeyboardButton(
                        "✅ Sudah Join Channel & Buka Link",
                        callback_data="quiz:open",
                    )
                ],
                [build_mini_app_button()],
            ]
        )
    # Sudah masuk menu kuis: tombol join channel tidak ditampilkan lagi
    # (Sky, 21 Des 2026).
    buttons: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton("🛒 Buka Link", url=question["link_url"])],
    ]
    options = question.get("options") or _shuffled_brand_options(question.get("brand"))
    for i in range(0, len(options), 2):
        row = [
            InlineKeyboardButton(brand, callback_data=f"quiz:{brand}")
            for brand in options[i : i + 2]
        ]
        buttons.append(row)
    buttons.append([build_mini_app_button()])
    return InlineKeyboardMarkup(buttons)


async def build_quiz_prompt(
    user_id: int,
    username: str | None,
    *,
    expired: bool = False,
    force_new: bool = False,
    db_path: Path = DB_PATH,
) -> tuple[str, InlineKeyboardMarkup]:
    """Bangun pesan + keyboard kuis untuk user yang belum unlock.

    Pakai soal aktif yang sudah ada kalau ada; kalau belum ada, terbitkan
    soal baru (rotasi link berikutnya). Kalau user menjawab salah, answer_quiz
    mengganti soal aktif dengan soal baru berlink Shopee acak yang berbeda.

    `force_new=True` (dipakai /start): SELALU terbitkan soal BARU dengan link
    BERBEDA dari soal aktif, TERKUNCI lagi — jadi mengetik /start sebelum
    menjawab benar akan mengunci ulang kuis dengan link yang berubah.
    """
    if force_new:
        question = await reissue_quiz_question(user_id, username, db_path)
    else:
        question = await get_quiz_state(user_id, db_path)
        if question is None:
            question = await issue_quiz_question(user_id, username, db_path)
    question["telegram_joined"] = (
        await check_telegram_membership(user_id) is True
    )
    return build_quiz_text(question, expired=expired), build_quiz_keyboard(question)


def _load_marketplaces() -> tuple[list[dict[str, str]], list[str]]:
    items: list[dict[str, str]] = []
    for m in APP_DATA.get("marketplaces", []):
        methods = " / ".join(
            _pick_lang(pm) for pm in (m.get("payout_methods") or []) if _pick_lang(pm)
        )
        fee_txt = _pick_lang(m.get("fee"))
        payout_detail = _pick_lang(m.get("payout"))
        badge_parts = [p for p in (_pick_lang(m.get("share")), _pick_lang(m.get("focus"))) if p]
        items.append({
            "id": str(m.get("id") or _category_slug(str(m.get("name") or ""))).strip(),
            "name": str(m.get("name") or "").strip(),
            "url": str(m.get("url") or "").strip(),
            "badge": " · ".join(badge_parts[:2]),
            "fee": fee_txt,
            "payout": methods or payout_detail,
            "payout_detail": payout_detail,
            "desc": _pick_lang(m.get("desc")),
        })
    raw_tips = APP_DATA.get("marketplace_tips") or {}
    tips = [str(t).strip() for t in (raw_tips.get("id") if isinstance(raw_tips, dict) else raw_tips) if str(t).strip()]
    return items, tips


SKILL_MARKETPLACES, SKILL_MARKETPLACE_TIPS = _load_marketplaces()


def build_main_menu_text(
    remaining: timedelta | None = None,
    *,
    lifetime: bool = False,
) -> str:
    """Bangun teks menu utama setelah user berhasil unlock."""
    if lifetime:
        remaining_line = "♾️ Status akses: <b>Lifetime</b>\n\n"
    elif remaining is not None:
        remaining_line = f"⏱️ Sisa waktu akses: <b>{format_duration(remaining)}</b>\n\n"
    else:
        remaining_line = ""
    return (
        "📚 <b>Belajar AI oleh Skyzee</b>\n"
        f"{len(REPO_INDEX)} resource · {len(TUTORIALS)} tutorial · {len(SKILL_MARKETPLACES)} marketplace\n\n"
        f"{remaining_line}"
        "Mau cari apa hari ini?\nKetik <code>/skill Excel</code> atau pilih menu di bawah."
    )


def build_main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔎 Cari", callback_data="menu:cari"), button("🧰 Skill & Tool", "categories")],
        [button("📚 Tutorial", "tutorial"), button("🛍️ Market AI", "market")],
        [button("💬 Prompt AI", "prompts"), button("♥ Favorit", "saved")],
        [button("✨ Terbaru", "new"), button("🔥 Terpopuler 7 Hari", "popular")],
        [button("🎲 Acak", "random"), InlineKeyboardButton("⏱ Status akses", callback_data="menu:status")],
        [button("💬 Masukan", "feedback"), build_mini_app_button()],
    ])


SEARCH_PROMPT = (
    "🔎 <b>Cari di katalog</b>\n\nKetik nama repo, tutorial, marketplace, atau tugas yang ingin kamu selesaikan."
    "\n\nCoba <code>Excel</code>, <code>potong video podcast</code>, atau <code>hapus baris duplikat</code>."
)


def build_marketplace_menu() -> tuple[str, InlineKeyboardMarkup]:
    """Bangun pesan 1-bubble daftar marketplace AI otomatis dari app/lib/data.json."""
    header = (
        "💸 <b>Marketplace Karya &amp; Produk AI</b>\n"
        "Sudah bikin agent skill, prompt, workflow automation, atau template AI? "
        "Ini platform aktif yang bisa langsung kamu pakai buat jualan:"
    )
    tips_block = (
        "💡 <b>Tips Sebelum Mulai:</b>\n"
        + "\n".join(f"• {html.escape(tip)}" for tip in SKILL_MARKETPLACE_TIPS)
        if SKILL_MARKETPLACE_TIPS
        else ""
    )

    def _render(compact: bool) -> str:
        blocks = [header]
        for i, m in enumerate(SKILL_MARKETPLACES, start=1):
            fee_part = f" | {m['fee']}" if m.get("fee") else ""
            tracked_url = marketplace_redirect_url(m["id"]) if m.get("id") else m["url"]
            if compact:
                blocks.append(
                    f"{i}. <b><a href=\"{html.escape(tracked_url, quote=True)}\">{html.escape(m['name'])}</a></b> "
                    f"(<i>{html.escape(m['badge'])}</i>)\n"
                    f"💳 <b>Payout:</b> {html.escape(m['payout'])}{html.escape(fee_part)}"
                )
            else:
                blocks.append(
                    f"{i}. <b><a href=\"{html.escape(tracked_url, quote=True)}\">{html.escape(m['name'])}</a></b> "
                    f"(<i>{html.escape(m['badge'])}</i>)\n"
                    f"{html.escape(m['desc'])}\n"
                    f"💳 <b>Payout:</b> {html.escape(m['payout'])}{html.escape(fee_part)}"
                )
        if tips_block:
            blocks.append(tips_block)
        return "\n\n".join(blocks)

    text = _render(compact=False)
    if len(text) > TELEGRAM_MAX_MESSAGE_LEN:
        text = _render(compact=True)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="menu:main")]])
    return text, kb


def build_tutorials_menu() -> tuple[str, InlineKeyboardMarkup]:
    """Bangun pesan + keyboard daftar tutorial inline (1 bubble + Back)."""
    text = (
        "📚 <b>Tutorial</b>\n\n"
        "Pilih tutorial di bawah — isinya tampil langsung di bot:"
    )
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(f"📖 {t['title']}", callback_data=f"tut:{t['id']}")]
        for t in TUTORIALS
    ]
    rows.append([InlineKeyboardButton("⬅️ Back", callback_data="menu:main")])
    return text, InlineKeyboardMarkup(rows)


# Tag HTML yang diizinkan Telegram (Bot API, parse_mode=HTML) untuk isi
# tutorial: b/strong, i/em, u, s/strike/del, code, pre, a, blockquote.
# Atribut HANYA href pada <a>, dan hanya URL http(s). Segala yang lain
# di-escape jadi teks biasa supaya tidak pernah lolos sebagai markup.
_TELEGRAM_HTML_ALLOWED_TAGS = frozenset(
    {"b", "strong", "i", "em", "u", "s", "strike", "del",
     "code", "pre", "a", "blockquote"}
)


class _TelegramHtmlSanitizer(HTMLParser):
    """Sanitizer HTML ala Telegram (stdlib saja).

    Tag yang diizinkan diteruskan apa adanya (atribut dibuang kecuali href
    http(s) pada <a>); sisanya di-escape jadi teks biasa. Tag yang tidak
    tertutup ditutup otomatis di akhir; end tag tanpa pasangan di-escape.
    Di dalam <pre> tidak ada entity lain yang diteruskan (aturan Telegram).
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._out: list[str] = []
        self._stack: list[str] = []

    def _escaped_tag(self, raw: str) -> None:
        self._out.append(html.escape(raw))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        raw = self.get_starttag_text() or f"<{tag}>"
        if tag not in _TELEGRAM_HTML_ALLOWED_TAGS:
            self._escaped_tag(raw)
            return
        if "pre" in self._stack or (self._stack and tag == self._stack[-1]):
            # Di dalam <pre> tidak ada tag lain; tag yang sama tidak
            # boleh bersarang langsung (Telegram menolak entity rusak).
            self._escaped_tag(raw)
            return
        if tag == "a":
            if "a" in self._stack:
                self._escaped_tag(raw)
                return
            href = None
            for name, value in attrs:
                if name == "href" and value is not None:
                    href = value.strip()
                    break
            if not href:
                self._escaped_tag(raw)
                return
            parsed = urlparse(href)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                self._escaped_tag(raw)
                return
            self._out.append(f'<a href="{html.escape(href, quote=True)}">')
            self._stack.append("a")
            return
        self._out.append(f"<{tag}>")
        self._stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag not in _TELEGRAM_HTML_ALLOWED_TAGS:
            self._out.append(html.escape(f"</{tag}>"))
            return
        if "pre" in self._stack and tag != "pre":
            self._out.append(html.escape(f"</{tag}>"))
            return
        if tag not in self._stack:
            self._out.append(html.escape(f"</{tag}>"))
            return
        # Tutup tag ini beserta semua tag yang dibuka di dalamnya.
        while self._stack:
            open_tag = self._stack.pop()
            self._out.append(f"</{open_tag}>")
            if open_tag == tag:
                break

    def handle_data(self, data: str) -> None:
        self._out.append(html.escape(data))

    def handle_comment(self, data: str) -> None:
        self._out.append(html.escape(f"<!--{data}-->"))

    def handle_decl(self, decl: str) -> None:
        self._out.append(html.escape(f"<!{decl}>"))

    def handle_pi(self, data: str) -> None:
        self._out.append(html.escape(f"<?{data}?>"))

    def result(self) -> str:
        while self._stack:
            self._out.append(f"</{self._stack.pop()}>")
        return "".join(self._out)


def _telegram_html(body: str | None) -> str:
    """Render isi tutorial sebagai HTML yang aman untuk parse_mode=HTML.

    Hanya tag Telegram yang diizinkan yang lolos; sisanya jadi teks biasa.
    Tidak pernah raise: kalau parsing gagal, fallback ke html.escape penuh.
    """
    if not body:
        return ""
    try:
        parser = _TelegramHtmlSanitizer()
        parser.feed(str(body))
        parser.close()
        return parser.result()
    except Exception:
        return html.escape(str(body))


def build_tutorial_detail(tut_id: str) -> tuple[str, InlineKeyboardMarkup]:
    """Bangun pesan isi tutorial inline + tombol Back ke daftar tutorial."""
    tut = TUTORIALS_BY_ID.get(tut_id)
    if tut is None:
        return build_tutorials_menu()
    text = f"📖 <b>{html.escape(tut['title'])}</b>\n\n" f"{_telegram_html(tut['body'])}"
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("⬅️ Back", callback_data="menu:tutorial")]]
    )
    return text, keyboard


CATALOG = Catalog(APP_DATA, _telegram_html, skill_redirect_url, marketplace_redirect_url)


async def catalog_screen(user_id: int, route: str, search: str | None = None):
    theme_id = CATALOG.opened_prompt(route)
    if route == "prompts" or theme_id:
        kind, item_id = ("prompt_theme", theme_id) if theme_id else ("prompt_menu", "prompts")
        try:
            await record_content_event(
                kind, item_id, source="bot",
                fingerprint=hashlib.sha256(f"tg:{user_id}:prompts".encode()).hexdigest(),
            )
        except Exception:
            logger.exception("Gagal mencatat klik Prompt AI")
    if route.split(":")[0] == "popular":
        try:
            ranking = await fetch_weekly_ranking()
        except Exception:
            logger.exception("Gagal memuat klik 7 hari")
            ranking = None
        return CATALOG.render(route, {"weekly": ranking})
    if route == "random":
        route = f"open:{random.choice(list(CATALOG.items))}:random"
    # Gunakan transaksi per pengguna supaya tap bersamaan tidak menimpa favorit.
    if search is None and route.split(":")[0] not in {
        "open", "save", "remove", "results", "saved"
    }:
        return CATALOG.render(route, {})
    pool = await get_pool()
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute(
            "INSERT INTO bot_library(user_id) VALUES($1) ON CONFLICT DO NOTHING", user_id
        )
        raw = await conn.fetchval(
            "SELECT preferences::text FROM bot_library WHERE user_id=$1 FOR UPDATE", user_id
        )
        original = json.loads(raw)
        state = {key: original[key] for key in ("saved", "results") if key in original}
        text, keyboard = CATALOG.render(route, state, search)
        if state != original:
            await conn.execute(
                "UPDATE bot_library SET preferences=$2::jsonb WHERE user_id=$1",
                user_id, json.dumps(state),
            )
    if route.startswith("open:"):
        item = CATALOG.items.get(route.split(":")[1], {})
        if item.get("type") == "Tutorial":
            await track_tutorial(user_id, item["id"])
    return text, keyboard


async def track_tutorial(user_id, tut_id):
    try:
        fp = hashlib.sha256(f"tg:{user_id}:{tut_id}".encode("utf-8")).hexdigest()
        await record_content_event(
            "tutorial", tut_id, user_id=user_id, method="v2", fingerprint=fp, source="bot",
        )
    except Exception:
        logger.exception("Gagal mencatat klik tutorial %s", tut_id)


async def _safe_edit_message_text(query, text: str, **kwargs) -> bool:
    """Edit pesan dari callback query; abaikan error 'message is not modified'.

    Dipakai semua navigasi menu (1 bubble): klik tombol yang sama dua kali
    atau konten yang tidak berubah tidak boleh melempar error ke user.
    Mengembalikan True kalau edit berhasil / tidak ada perubahan, False kalau
    gagal karena alasan lain (error dilempar ulang).
    """
    try:
        await query.edit_message_text(text, **kwargs)
        return True
    except BadRequest as exc:
        if "message is not modified" in str(exc):
            return False
        raise


def _truncate_text(text: str, max_len: int) -> str:
    """Ringkas teks satu baris agar tidak melebihi max_len karakter."""
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= max_len:
        return cleaned
    if max_len <= 3:
        return cleaned[:max_len]
    return cleaned[: max_len - 3].rstrip() + "..."


def _link_label(url: str) -> str:
    """Label tautan mengikuti host URL (Sky, 5 Des 2026): file Drive
    berlabel Google Drive, repo GitHub tetap GitHub, sisanya Link."""
    host = (url or "").lower()
    if "drive.google.com" in host:
        return "🔗 Google Drive"
    if "github.com" in host:
        return "🔗 GitHub"
    return "🔗 Link"


def _format_skill_link_line(
    item: dict[str, Any],
    *,
    desc_limit: int | None = 60,
    include_category: bool = False,
) -> str:
    """Format 1 repo sebagai blok 3 baris (Sky, 2 Des 2026): nama tebal,
    deskripsi, link — label mengikuti host URL — tanpa 'oleh @author'."""
    name = item["name"]
    url = skill_github_url(item)
    lines = [f"<b>{html.escape(name)}</b>"]
    if desc_limit and item.get("description"):
        short_desc = _truncate_text(item["description"], desc_limit)
        if short_desc:
            lines.append(html.escape(short_desc))
    if url:
        lines.append(
            f'<a href="{html.escape(skill_redirect_url(name))}">{_link_label(url)}</a>'
        )
    return "\n".join(lines)


def _assemble_skill_lines_within_limit(
    header: str,
    items: list[dict[str, Any]],
    footer: str,
    *,
    include_category: bool = False,
    desc_limits: tuple[int | None, ...] = (60, 35, None),
) -> str:
    """Gabungkan header + daftar repo + footer agar selalu <= TELEGRAM_MAX_MESSAGE_LEN."""
    for limit in desc_limits:
        lines = [
            _format_skill_link_line(
                item, desc_limit=limit, include_category=include_category
            )
            for item in items
        ]
        candidate = "\n\n".join(
            part
            for part in (header.strip(), "\n\n".join(lines), footer.strip())
            if part
        )
        if len(candidate) <= TELEGRAM_MAX_MESSAGE_LEN:
            return candidate

    # Fallback ekstrem: nama saja, hentikan sebelum melampaui 4096 karakter.
    kept: list[str] = []
    budget = TELEGRAM_MAX_MESSAGE_LEN - len(header) - len(footer) - 4
    used = 0
    for item in items:
        line = _format_skill_link_line(
            item, desc_limit=None, include_category=include_category
        )
        add_len = len(line) + (2 if kept else 0)
        if used + add_len > budget:
            break
        kept.append(line)
        used += add_len
    return "\n\n".join(
        part for part in (header.strip(), "\n\n".join(kept), footer.strip()) if part
    )[:TELEGRAM_MAX_MESSAGE_LEN]


def build_categories_menu() -> tuple[str, InlineKeyboardMarkup]:
    """Bangun pesan + inline keyboard daftar 9 kategori repo + tombol Menu Utama."""
    text = (
        "📂 <b>Daftar Kategori Repo</b>\n\n"
        "Pilih kategori di bawah untuk melihat daftar repo sebagai link GitHub:"
    )
    rows: list[list[InlineKeyboardButton]] = []
    for cat in FALLBACK_CATEGORIES:
        count_part = f" ({cat['count']})" if cat.get("count") is not None else ""
        label = f"{category_icon(cat['id'])} {cat['name']}{count_part}"
        rows.append([InlineKeyboardButton(label, callback_data=f"cat:{cat['id']}:0")])
    rows.append([InlineKeyboardButton("⬅️ Back", callback_data="menu:main")])
    return text, InlineKeyboardMarkup(rows)


def build_category_skills_page(
    cat_id: str,
    repos: list[dict[str, Any]],
    page: int = 0,
    *,
    is_fallback: bool = False,
) -> tuple[str, InlineKeyboardMarkup]:
    """Bangun halaman daftar repo untuk satu kategori (paginasi, 6 repo/halaman).

    Halaman di luar jangkauan dijepit ke halaman valid terdekat. Header
    menampilkan "Halaman X dari Y" kalau kategori punya >1 halaman; baris
    navigasi ⬅️/➡️ muncul hanya kalau ada halaman sebelum/berikutnya.
    """
    cat_meta = CATEGORY_REPOS.get(cat_id)
    cat_name = cat_meta["name"] if cat_meta else cat_id
    cat_repos = sorted(
        [item for item in repos if item.get("category") == cat_id],
        key=lambda item: item["name"].lower(),
    )

    total_pages = max(1, (len(cat_repos) + CATEGORY_PAGE_SIZE - 1) // CATEGORY_PAGE_SIZE)
    page = max(0, min(int(page), total_pages - 1))
    page_repos = cat_repos[page * CATEGORY_PAGE_SIZE:(page + 1) * CATEGORY_PAGE_SIZE]

    header = f"{category_icon(cat_id)} <b>{html.escape(cat_name)}</b> — {len(cat_repos)} repo"
    if total_pages > 1:
        header += f" — Halaman {page + 1} dari {total_pages}"
    header += "\n"
    footer = "\n💡 Detail repo: <code>/skill &lt;nama repo&gt;</code>"

    if not cat_repos:
        text = f"{header}\nBelum ada repo untuk kategori ini.\n{footer}"
    else:
        text = _assemble_skill_lines_within_limit(
            header,
            page_repos,
            footer,
            include_category=False,
            desc_limits=(1000, 120, 60),
        )

    rows: list[list[InlineKeyboardButton]] = []
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️", callback_data=f"cat:{cat_id}:{page - 1}"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("➡️", callback_data=f"cat:{cat_id}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append(
        [
            InlineKeyboardButton("⬅️ Back", callback_data="menu:kategori"),
            InlineKeyboardButton("🏠 Menu Utama", callback_data="menu:main"),
        ]
    )
    return text, InlineKeyboardMarkup(rows)


def search_skills(skills: list[dict[str, Any]], query_text: str) -> list[dict[str, Any]]:
    """Cari repo berdasarkan substring (case-insensitive) pada nama/repo/author/kategori/deskripsi."""
    needle = (query_text or "").strip().lower()
    if not needle:
        return []
    return [
        item
        for item in skills
        if needle in item["name"].lower()
        or needle in str(item.get("repo") or "").lower()
        or needle in str(item.get("author") or "").lower()
        or needle in str(item.get("category_name") or "").lower()
        or needle in str(item.get("category") or "").lower()
        or needle in str(item.get("description") or "").lower()
    ]


def build_search_results_text(
    query_text: str,
    matches: list[dict[str, Any]],
    *,
    is_fallback: bool = False,
) -> str:
    """Bangun teks hasil pencarian repo sebagai link GitHub (max 25 hasil, <= 4096 char)."""
    if not matches:
        return (
            f"❌ Tidak ditemukan repo dengan kata kunci <code>{html.escape(query_text)}</code>."
        )

    shown = matches[:MAX_SEARCH_RESULTS]
    header = (
        f"🔎 <b>Hasil pencarian:</b> <code>{html.escape(query_text)}</code> "
        f"(menampilkan {len(shown)} dari {len(matches)} hasil)\n"
    )
    footer_parts: list[str] = []
    if len(matches) > MAX_SEARCH_RESULTS:
        footer_parts.append(
            f"\nℹ️ <i>Masih ada {len(matches) - MAX_SEARCH_RESULTS} hasil lainnya. "
            "Coba kata kunci lebih spesifik.</i>"
        )
    footer_parts.append("\n💡 Detail repo: <code>/skill &lt;nama repo&gt;</code>")
    footer = "\n".join(footer_parts)

    return _assemble_skill_lines_within_limit(
        header,
        shown,
        footer,
        include_category=True,
        desc_limits=(1000, 120, 60, 35),
    )


def build_search_prompt_keyboard() -> InlineKeyboardMarkup:
    """Keyboard prompt kata kunci: tombol Back ke menu utama (1 bubble)."""
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("⬅️ Back", callback_data="menu:main")]]
    )


def build_search_results_keyboard() -> InlineKeyboardMarkup:
    """Keyboard hasil pencarian: tombol Back ke menu utama (1 bubble)."""
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("⬅️ Back", callback_data="menu:main")]]
    )


async def ensure_unlocked(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Cek apakah user sedang unlock. Jika belum/expired, kirim prompt unlock."""
    user = update.effective_user
    message = update.effective_message
    if not user or not message:
        return False

    status = await get_unlock_status(user.id, username=user.username)
    if status["is_unlocked"]:
        return True

    text, keyboard = await build_quiz_prompt(
        user.id, user.username, expired=status["ever_unlocked"]
    )
    await message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )
    return False


# ---------------------------------------------------------------------------
# Command & Callback Handlers
# ---------------------------------------------------------------------------


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler /start: sambutan + cek status unlock."""
    user = update.effective_user
    message = update.effective_message
    if not user or not message:
        return

    if context.user_data is not None:
        context.user_data.pop("awaiting_search", None)

    status = await get_unlock_status(user.id, username=user.username)
    if status["is_unlocked"]:
        if status.get("lifetime"):
            await ensure_telegram_user(user.id, user.username)
        await message.reply_text(
            f"Halo, <b>{html.escape(user.first_name or 'teman')}</b>! Akses kamu masih aktif.\n\n"
            + build_main_menu_text(status["remaining"], lifetime=bool(status.get("lifetime"))),
            parse_mode=ParseMode.HTML,
            reply_markup=build_main_menu_keyboard(),
        )
        return

    text, keyboard = await build_quiz_prompt(
        user.id, user.username, expired=status["ever_unlocked"], force_new=True
    )
    await message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )


async def mark_quiz_link_opened(
    user_id: int, db_path: Path = DB_PATH, *,
    link_url: str | None = None, shown_at: str | datetime | None = None,
) -> bool:
    """Tandai soal aktif user sudah dibuka lewat tombol "Buka Link Shopee".

    Mengembalikan True kalau ada soal aktif yang ditandai, False kalau tidak ada.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE quiz_state SET link_opened = 1 WHERE user_id = $1 "
            "AND ($2::text IS NULL OR link_url = $2) "
            "AND ($3::timestamptz IS NULL OR shown_at = $3) "
            "RETURNING user_id",
            user_id,
            link_url,
            _parse_iso_utc(shown_at) if shown_at is not None else None,
        )
    return row is not None


async def _edit_quiz_message(query: Any, state: dict[str, Any], *,
                             wrong: bool = False) -> None:
    """Edit pesan kuis; abaikan penolakan Telegram kalau isinya sama persis
    (mis. user belum join lalu ketuk tombol konfirmasi lagi)."""
    try:
        await query.edit_message_text(
            build_quiz_text(state, wrong=wrong),
            parse_mode=ParseMode.HTML,
            reply_markup=build_quiz_keyboard(state),
            disable_web_page_preview=True,
        )
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():
            raise


async def cb_telegram_check(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handler tombol "Sudah Join Channel" (callback_data='tg:check').

    Tombol URL join tidak bisa dideteksi bot, jadi tombol inilah pemicu
    cek API: sudah join -> pesan langsung diperbarui jadi ✅ Sudah Join
    Channel tanpa menunggu tombol Shopee diketuk (Sky, 21 Des 2026).
    """
    query = update.callback_query
    user = update.effective_user
    if not query or not user or not query.data:
        return
    state = await get_quiz_state(user.id)
    if state is None:
        await query.answer("Soalnya sudah tidak aktif.")
        await query.edit_message_text(
            "Soal kuisnya sudah tidak aktif. Kirim /start untuk dapat soal baru ya.",
        )
        return
    joined = await check_telegram_membership(user.id)
    state["telegram_joined"] = joined is True
    current_text = (query.message.text or "") if query.message else ""
    wrong = "Jawaban kamu salah" in current_text
    if joined is True:
        await query.answer("✅ Kamu sudah berhasil join ke channel @SkyzeeReal.")
    elif joined is False:
        await query.answer(
            "Kamu belum join channel @SkyzeeReal. Join dulu ya 📢",
            show_alert=True,
        )
    else:
        await query.answer(
            "Cek join channel gagal, coba lagi sebentar ya.", show_alert=True,
        )
    await _edit_quiz_message(query, state, wrong=wrong)


async def cb_quiz_open(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler tombol "✅ Saya Sudah Buka Linknya" (callback_data='quiz:open').

    Periksa klik redirect untuk user + link + waktu soal aktif sebelum
    menandai soal dibuka dan menampilkan link Shopee + tombol jawaban.
    """
    query = update.callback_query
    user = update.effective_user
    if not query or not user or not query.data:
        return

    state = await get_quiz_state(user.id)
    if state is None:
        await query.answer("Soalnya sudah tidak aktif.")
        await query.edit_message_text(
            "Soal kuisnya sudah tidak aktif. Kirim /start untuk dapat soal baru ya.",
        )
        return

    joined = await check_telegram_membership(user.id)
    current_text = (query.message.text or "") if query.message else ""
    wrong = "Jawaban kamu salah" in current_text
    if joined is not True:
        state["telegram_joined"] = False
        await query.answer(
            "Join Telegram @SkyzeeReal dulu ya 📢" if joined is False
            else "Cek join Telegram gagal, coba lagi sebentar ya.",
            show_alert=True,
        )
        await _edit_quiz_message(query, state, wrong=wrong)
        return
    state["telegram_joined"] = True

    if not await has_verified_shopee_click(user.id, state["link_url"], state["shown_at"]):
        await query.answer(
            "✅ Join Telegram terverifikasi. Buka link Shopee dulu ya 👆",
            show_alert=True,
        )
        await _edit_quiz_message(query, state, wrong=wrong)
        return

    # /start atau jawaban salah bisa mengganti soal selama pemeriksaan klik.
    opened = await mark_quiz_link_opened(
        user.id, link_url=state["link_url"], shown_at=state["shown_at"],
    )
    if not opened:
        await query.answer("Buka link Shopee dulu ya 👆", show_alert=True)
        return
    state["link_opened"] = True
    await query.answer("Link dibuka! Sekarang jawab kuisnya ya.")
    await _edit_quiz_message(query, state, wrong=wrong)


async def cb_quiz_answer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler tombol jawaban kuis (callback_data='quiz:<brand>').

    - Benar -> unlock selama UNLOCK_HOURS jam (default 1 jam) + tampilkan menu utama.
    - Salah -> JANGAN ungkap jawaban benar. Terbitkan SOAL BARU dengan link Shopee
      acak yang BERBEDA, suruh user klik link baru itu & baca nama brandnya.
    - Tanpa soal aktif -> suruh /start.
    """
    query = update.callback_query
    user = update.effective_user
    if not query or not user or not query.data:
        return

    answer = query.data.split(":", 1)[1].strip() if ":" in query.data else ""
    known_brands = {link["brand"] for link in SHOPEE_LINKS}
    if not answer or answer not in known_brands:
        await query.answer("Jawaban tidak dikenal. Coba lagi ya.")
        return

    joined = await check_telegram_membership(user.id)
    if joined is not True:
        await query.answer(
            "Join Telegram @SkyzeeReal dulu ya 📢" if joined is False
            else "Cek join Telegram gagal, coba lagi sebentar ya.",
            show_alert=True,
        )
        state = await get_quiz_state(user.id)
        if state is not None:
            state["telegram_joined"] = False
            await _edit_quiz_message(query, state)
        return

    result = await answer_quiz(user.id, user.username, answer)

    if result["status"] == "not_opened":
        await query.answer("Buka link Shopee dulu ya 👆", show_alert=True)
        return

    if result["status"] == "no_question":
        await query.answer("Soalnya sudah tidak aktif.")
        await query.edit_message_text(
            "Soal kuisnya sudah tidak aktif. Kirim /start untuk dapat soal baru ya.",
        )
        return

    if result["status"] == "correct":
        expires_at = result["expires_at"]
        remaining = expires_at - _utc_now()
        await query.answer("Benar! 🎉 Akses kamu dibuka.")
        unlock_header = (
            f"✅ <b>Unlocked! Berlaku {UNLOCK_HOURS} jam</b>\n"
            f"Berlaku sampai: <code>{_format_wita(expires_at)}</code>\n\n"
        )
        await query.edit_message_text(
            unlock_header + build_main_menu_text(remaining),
            parse_mode=ParseMode.HTML,
            reply_markup=build_main_menu_keyboard(),
        )
        return

    # Salah: soal BARU dengan link Shopee acak yang BERBEDA; jangan pernah ungkap jawaban benar.
    question = result["question"]
    question["telegram_joined"] = True
    await query.answer("Jawaban salah! Ini soal baru dengan link Shopee yang berbeda.")
    await query.edit_message_text(
        build_quiz_text(question, wrong=True),
        parse_mode=ParseMode.HTML,
        reply_markup=build_quiz_keyboard(question),
        disable_web_page_preview=True,
    )


async def cmd_kategori(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler /kategori: tampilkan inline button daftar 11 kategori skill."""
    if not await ensure_unlocked(update, context):
        return
    message = update.effective_message
    if not message:
        return

    if context.user_data is not None:
        context.user_data.pop("awaiting_search", None)

    text, keyboard = CATALOG.categories()
    await message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )


async def cb_category_skills(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler tombol kategori & paginasi (callback_data='cat:<id>:<page>')."""
    query = update.callback_query
    user = update.effective_user
    if not query or not user or not query.data:
        return

    await query.answer()

    if context.user_data is not None:
        context.user_data.pop("awaiting_search", None)

    # Cek status unlock (gate yang sama dengan menu lainnya) — 1 bubble: edit.
    status = await get_unlock_status(user.id, username=user.username)
    if not status["is_unlocked"]:
        prompt_text, prompt_kb = await build_quiz_prompt(
            user.id, user.username, expired=status["ever_unlocked"]
        )
        await _safe_edit_message_text(
            query,
            prompt_text,
            parse_mode=ParseMode.HTML,
            reply_markup=prompt_kb,
            disable_web_page_preview=True,
        )
        return

    parts = query.data.split(":")
    if len(parts) < 3:
        return
    cat_id = parts[1].strip()
    try:
        page = max(0, int(parts[2]))
    except ValueError:
        page = 0

    if cat_id not in CATEGORY_REPOS:
        text, keyboard = build_categories_menu()
        await _safe_edit_message_text(
            query,
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
        return

    skills, is_fallback = await load_skill_index()
    text, keyboard = build_category_skills_page(
        cat_id, skills, page, is_fallback=is_fallback
    )
    await _safe_edit_message_text(
        query,
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )


async def cb_tutorial(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler tombol tutorial (callback_data='tut:<id>') — tampil inline, 1 bubble."""
    query = update.callback_query
    user = update.effective_user
    if not query or not user or not query.data:
        return

    await query.answer()

    if context.user_data is not None:
        context.user_data.pop("awaiting_search", None)

    # Cek status unlock (gate yang sama dengan menu lainnya) — 1 bubble: edit.
    status = await get_unlock_status(user.id, username=user.username)
    if not status["is_unlocked"]:
        prompt_text, prompt_kb = await build_quiz_prompt(
            user.id, user.username, expired=status["ever_unlocked"]
        )
        await _safe_edit_message_text(
            query,
            prompt_text,
            parse_mode=ParseMode.HTML,
            reply_markup=prompt_kb,
            disable_web_page_preview=True,
        )
        return

    tut_id = query.data.split(":", 1)[1].strip()
    if tut_id in TUTORIALS_BY_ID:
        await track_tutorial(user.id, tut_id)
    text, keyboard = build_tutorial_detail(tut_id)
    await _safe_edit_message_text(
        query,
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )


async def save_catalog_feedback(kind: str, source: str, sender: str, item_id: str, message: str) -> str:
    """Validate catalog context and store feedback. Return an error code or empty string."""
    message = message.strip()
    if not 1 <= len(message) <= 1000 or "\x00" in message:
        return "invalid message"
    item = None
    if kind == "link":
        item = next((item for item in CATALOG.items.values()
                     if item["id"] == item_id and item.get("url")), None)
        if item is None:
            return "invalid item"
    elif kind not in ("tutorial", "suggestion") or item_id:
        return "invalid kind"

    await init_db_pg()
    pool = await get_pool()
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1)::bigint)", "catalog_feedback:" + sender)
        recent = await conn.fetchval(
            "SELECT count(*) FROM catalog_feedback WHERE sender = $1 "
            "AND created_at > now() - interval '168 hours'", sender)
        if recent >= 2:
            return "rate limited"
        await conn.execute(
            "INSERT INTO catalog_feedback(kind, source, sender, item_name, item_url, message) "
            "VALUES ($1, $2, $3, $4, $5, $6)",
            kind, source, sender, item["name"] if item else "",
            item["url"] if item else "", message,
        )
    return ""


async def receive_catalog_feedback(message, user, bot) -> bool:
    original = message.reply_to_message
    if message.chat.type != "private" or original is None or getattr(original.from_user, "id", None) != bot.id:
        return False
    lines = (original.text or "").splitlines()
    kinds = {"Masukan · Lapor link rusak": "link", "Masukan · Minta tutorial": "tutorial",
             "Masukan · Kritik dan saran": "suggestion"}
    kind = kinds.get(lines[0]) if lines else None
    if kind is None:
        return False
    item = CATALOG.items.get(lines[1].removeprefix("Kode: ")) if kind == "link" and len(lines) > 1 else None
    if kind == "link" and item is None:
        await message.reply_text("Item ini sudah berubah. Buka ulang katalog untuk melapor.")
        return True
    status = await get_unlock_status(user.id, username=user.username)
    if not status["is_unlocked"]:
        await message.reply_text("Buka akses katalog dulu dengan /start, lalu coba lagi.")
        return True
    error = await save_catalog_feedback(kind, "bot", f"tg:{user.id}", item["id"] if item else "", message.text or "")
    if not error:
        await message.reply_text("Terima kasih, masukanmu sudah masuk ke admin.")
    elif error == "rate limited":
        await message.reply_text("Kamu sudah mengirim 2 masukan dalam 7 hari terakhir.")
    else:
        await message.reply_text("Isi masukan dengan 1–1.000 karakter dan coba kirim lagi.")
    return True


async def msg_search_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler pesan teks biasa: proses pencarian jika awaiting_search aktif, selain itu diam.

    Hasil pencarian di-EDIT ke pesan prompt yang sama (1 bubble): pesan menu
    yang tadi diubah jadi prompt kata kunci, diubah lagi jadi hasil pencarian.
    """
    message = update.effective_message
    user = update.effective_user
    if not message or not user:
        return
    if getattr(message, "reply_to_message", None) is not None:
        try:
            if await receive_catalog_feedback(message, user, context.bot):
                return
        except Exception:
            logger.exception("Gagal menyimpan masukan bot")
            await message.reply_text("Masukan belum tersimpan. Balas prompt tadi untuk coba lagi.")
            return
    if not context.user_data or not context.user_data.get("awaiting_search"):
        return

    prompt_message_id = context.user_data.get("search_prompt_message_id")
    prompt_chat_id = context.user_data.get("search_prompt_chat_id") or user.id

    async def _edit_prompt(text: str, keyboard=None) -> None:
        """Edit pesan prompt cari; fallback reply_text kalau id prompt tidak tersimpan."""
        bot_obj = getattr(context, "bot", None)
        if prompt_message_id and bot_obj is not None:
            try:
                await bot_obj.edit_message_text(
                    chat_id=prompt_chat_id,
                    message_id=prompt_message_id,
                    text=text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=keyboard,
                    disable_web_page_preview=True,
                )
                return
            except BadRequest as exc:
                if "message is not modified" in str(exc):
                    return
                logger.warning("Gagal edit pesan prompt cari: %s", exc)
        await message.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )

    query_text = (message.text or "").strip()
    if not query_text:
        # Kata kunci kosong: minta ulang di pesan prompt yang sama, flag tetap aktif.
        await _edit_prompt(
            "🔎 Kata kunci kosong. Ketik kata kunci skill yang ingin kamu cari "
            "(contoh: <code>bounty</code>, <code>blender</code>, atau <code>audit</code>):",
            keyboard=build_search_prompt_keyboard(),
        )
        return

    context.user_data["awaiting_search"] = False

    status = await get_unlock_status(user.id, username=user.username)
    if not status["is_unlocked"]:
        prompt_text, prompt_kb = await build_quiz_prompt(
            user.id, user.username, expired=status["ever_unlocked"]
        )
        await _edit_prompt(prompt_text, keyboard=prompt_kb)
        return

    text, keyboard = await catalog_screen(user.id, "results", query_text)
    await _edit_prompt(text, keyboard=keyboard)


async def cmd_skill(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Pencarian lintas katalog melalui /skill."""
    if not await ensure_unlocked(update, context):
        return
    query = " ".join(context.args or []).strip()
    if context.user_data is not None:
        context.user_data.pop("awaiting_search", None)
    if query:
        text, keyboard = await catalog_screen(update.effective_user.id, "results", query)
    else:
        text = "🔎 Ketik <code>/skill Excel</code> atau gunakan tombol Cari."
        keyboard = build_main_menu_keyboard()
    await update.effective_message.reply_text(
        text, parse_mode=ParseMode.HTML, reply_markup=keyboard, disable_web_page_preview=True
    )


async def _render_status_text(
    user_id: int, username: str | None = None
) -> tuple[str, InlineKeyboardMarkup | None]:
    status = await get_unlock_status(user_id, username=username)
    if status.get("lifetime"):
        text = (
            "📊 <b>Status Akses Kamu</b>\n\n"
            "Status: <b>✅ UNLOCKED (Lifetime)</b>\n"
            "Masa aktif: <b>♾️ Selamanya</b>\n"
            f"Total konfirmasi klik tercatat: <b>{status['total_clicks']}</b>"
        )
        return text, build_main_menu_keyboard()
    if status["is_unlocked"]:
        unlocked_str = _format_wita(status["unlocked_at"])
        expires_str = _format_wita(status["unlock_expires_at"])
        text = (
            "📊 <b>Status Akses Kamu</b>\n\n"
            "Status: <b>✅ UNLOCKED (Aktif)</b>\n"
            f"Dibuka pada: <code>{unlocked_str}</code>\n"
            f"Berlaku sampai: <code>{expires_str}</code>\n"
            f"Sisa waktu: <b>{format_duration(status['remaining'])}</b>\n"
            f"Total konfirmasi klik tercatat: <b>{status['total_clicks']}</b>"
        )
        return text, build_main_menu_keyboard()

    if status["ever_unlocked"]:
        expires_str = _format_wita(status["unlock_expires_at"])
        prompt_text, prompt_kb = await build_quiz_prompt(
            user_id, username, expired=True
        )
        text = (
            "📊 <b>Status Akses Kamu</b>\n\n"
            "Status: <b>⏳ EXPIRED</b>\n"
            f"Terakhir berakhir: <code>{expires_str}</code>\n"
            f"Total konfirmasi klik tercatat: <b>{status['total_clicks']}</b>\n\n"
            + prompt_text
        )
        return text, prompt_kb

    prompt_text, prompt_kb = await build_quiz_prompt(user_id, username, expired=False)
    text = (
        "📊 <b>Status Akses Kamu</b>\n\n"
        "Status: <b>🔒 BELUM UNLOCK</b>\n\n"
        + prompt_text
    )
    return text, prompt_kb


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler /status: tampilkan status unlock user + sisa waktu."""
    user = update.effective_user
    message = update.effective_message
    if not user or not message:
        return

    text, keyboard = await _render_status_text(user.id, user.username)
    await message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )


async def cb_menu_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler tombol menu utama inline.

    SEMUA navigasi menu dilakukan dengan EDIT pesan yang sama (1 bubble):
    /start -> Kategori -> daftar skill -> Back, semua tetap 1 pesan.
    """
    query = update.callback_query
    user = update.effective_user
    if not query or not user or not query.data or not query.message:
        return

    await query.answer()
    action = query.data.split(":", 1)[1]

    if action == "status":
        if context.user_data is not None:
            context.user_data.pop("awaiting_search", None)
        text, keyboard = await _render_status_text(user.id, user.username)
        await _safe_edit_message_text(
            query,
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
        return

    # Menu konten tetap wajib lolos pengecekan unlock
    status = await get_unlock_status(user.id, username=user.username)
    if not status["is_unlocked"]:
        prompt_text, prompt_kb = await build_quiz_prompt(
            user.id, user.username, expired=status["ever_unlocked"]
        )
        await _safe_edit_message_text(
            query,
            prompt_text,
            parse_mode=ParseMode.HTML,
            reply_markup=prompt_kb,
            disable_web_page_preview=True,
        )
        return

    if query.data.startswith("v2:feedback:"):
        if query.message.chat.type != "private":
            return
        if context.user_data is not None:
            context.user_data.pop("awaiting_search", None)
        if action in ("feedback:suggestion", "feedback:tutorial"):
            prompt = "Masukan · Kritik dan saran\n\nBalas pesan ini dengan kritik atau saranmu."
        elif action.startswith("feedback:link:"):
            token = action.split(":", 2)[2]
            item = CATALOG.items.get(token)
            if not item or not item.get("url"):
                return
            prompt = f"Masukan · Lapor link rusak\nKode: {token}\n{item['name']}\n\nBalas pesan ini dan ceritakan apa yang terjadi."
        else:
            return
        await query.message.reply_text(prompt, reply_markup=ForceReply())
        return

    if query.data.startswith("v2:"):
        if context.user_data is not None:
            context.user_data.pop("awaiting_search", None)
        text, keyboard = await catalog_screen(user.id, action)
        await _safe_edit_message_text(
            query, text, parse_mode=ParseMode.HTML, reply_markup=keyboard,
            disable_web_page_preview=True,
        )
    elif action == "main":
        if context.user_data is not None:
            context.user_data.pop("awaiting_search", None)
            context.user_data.pop("search_prompt_message_id", None)
            context.user_data.pop("search_prompt_chat_id", None)
        await _safe_edit_message_text(
            query,
            build_main_menu_text(status["remaining"], lifetime=bool(status.get("lifetime"))),
            parse_mode=ParseMode.HTML,
            reply_markup=build_main_menu_keyboard(),
            disable_web_page_preview=True,
        )
    elif action == "kategori":
        if context.user_data is not None:
            context.user_data.pop("awaiting_search", None)
            context.user_data.pop("search_prompt_message_id", None)
            context.user_data.pop("search_prompt_chat_id", None)
        text, keyboard = build_categories_menu()
        await _safe_edit_message_text(
            query,
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
    elif action == "tutorial":
        if context.user_data is not None:
            context.user_data.pop("awaiting_search", None)
        text, keyboard = build_tutorials_menu()
        await _safe_edit_message_text(
            query, text, parse_mode=ParseMode.HTML, reply_markup=keyboard,
            disable_web_page_preview=True,
        )
    elif action == "jual":
        if context.user_data is not None:
            context.user_data.pop("awaiting_search", None)
        text, keyboard = build_marketplace_menu()
        await _safe_edit_message_text(
            query, text, parse_mode=ParseMode.HTML, reply_markup=keyboard,
            disable_web_page_preview=True,
        )
    elif action == "cari":
        # EDIT pesan menu yang sama jadi prompt kata kunci (1 bubble).
        # Simpan id pesan prompt supaya hasil pencarian nanti di-edit ke
        # pesan yang sama juga (bukan pesan baru).
        if context.user_data is not None:
            context.user_data["awaiting_search"] = True
            msg = query.message
            if msg is not None:
                context.user_data["search_prompt_message_id"] = getattr(
                    msg, "message_id", None
                )
                chat = getattr(msg, "chat", None)
                context.user_data["search_prompt_chat_id"] = (
                    getattr(chat, "id", None) or user.id
                )
        await _safe_edit_message_text(
            query,
            SEARCH_PROMPT,
            parse_mode=ParseMode.HTML,
            reply_markup=build_search_prompt_keyboard(),
        )


# ---------------------------------------------------------------------------
# Lifecycle & Error Handler
# ---------------------------------------------------------------------------


async def post_init(application: Application) -> None:
    """Inisialisasi Postgres (Neon) dan daftarkan command saat bot mulai jalan."""
    command_ms = 0
    async def register_commands():
        nonlocal command_ms
        started = time.perf_counter()
        await application.bot.set_my_commands(BOT_COMMANDS)
        command_ms = (time.perf_counter() - started) * 1000
    await asyncio.gather(init_db_pg(), register_commands())
    application.bot_data["startup_timings"] = {
        "pool_init_ms": _last_pool_init_ms,
        "schema_init_ms": _last_schema_init_ms,
        "set_my_commands_ms": command_ms,
    }
    logger.info(
        "Bot siap | katalog=%s repo dalam %s kategori | UNLOCK_HOURS=%s",
        len(REPO_INDEX),
        len(REPO_CATEGORIES),
        UNLOCK_HOURS,
    )


async def post_shutdown(application: Application) -> None:
    """Tutup pool Postgres dengan rapi saat bot berhenti."""
    await close_pool()
    logger.info("Bot berhenti.")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Global error handler agar error tak terduga tercatat rapi di console."""
    logger.exception("Terjadi error saat memproses update %s", update, exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "⚠️ Maaf, terjadi gangguan sementara saat memproses permintaan kamu. Coba lagi sebentar ya."
            )
        except Exception:
            logger.debug("Gagal mengirim pesan error ke user.", exc_info=True)


def _sanitize_no_proxy_env() -> None:
    """Buang entri NO_PROXY berbentuk [IPv6] (mis. `[::1]`, `[fd8b:...]`).

    httpx (dipakai python-telegram-bot) gagal parse entri itu saat membangun
    client (`InvalidURL: Invalid port: ':1]'`) sehingga bot crash sebelum
    polling. Proxy egress VM sendiri (HTTP_PROXY dkk.) tetap dipakai.
    """
    for key in ("NO_PROXY", "no_proxy"):
        raw = os.environ.get(key, "")
        if not raw:
            continue
        cleaned = ",".join(
            part for part in raw.split(",") if not part.strip().startswith("[")
        )
        os.environ[key] = cleaned


def build_application() -> Application:
    """Bangun Application python-telegram-bot (dipakai polling lokal & webhook Vercel)."""
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN belum diatur. Salin .env.example menjadi .env.local lalu isi token BotFather."
        )

    # Sanitasi NO_PROXY di sini (bukan hanya di main()) supaya path webhook
    # yang tidak lewat main() juga aman dari entri [IPv6] yang merusak httpx.
    _sanitize_no_proxy_env()

    application = (
        ApplicationBuilder()
        .token(TELEGRAM_BOT_TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    application.add_handler(CommandHandler("start", cmd_start))
    application.add_handler(CommandHandler("kategori", cmd_kategori))
    application.add_handler(CommandHandler("skill", cmd_skill))
    application.add_handler(CommandHandler("status", cmd_status))

    application.add_handler(CallbackQueryHandler(cb_telegram_check, pattern=r"^tg:check$"))
    application.add_handler(CallbackQueryHandler(cb_quiz_open, pattern=r"^quiz:open$"))
    application.add_handler(CallbackQueryHandler(cb_quiz_answer, pattern=r"^quiz:"))
    application.add_handler(CallbackQueryHandler(cb_menu_router, pattern=r"^(?:menu|v2):"))
    application.add_handler(CallbackQueryHandler(cb_category_skills, pattern=r"^cat:"))
    application.add_handler(CallbackQueryHandler(cb_tutorial, pattern=r"^tut:"))

    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, msg_search_input)
    )

    application.add_error_handler(error_handler)
    return application


def main() -> None:
    """Entry point utama bot menggunakan ApplicationBuilder + run_polling."""
    _sanitize_no_proxy_env()

    if len(SHOPEE_LINKS) < 4:
        logger.warning(
            "SHOPEE_LINKS hanya berisi %d link valid (diharapkan 4). "
            "Kuis tetap jalan dengan link yang ada; cek format env "
            "SHOPEE_LINKS='Brand|https://...,Brand|https://...'.",
            len(SHOPEE_LINKS),
        )
    else:
        logger.info(
            "Kuis Shopee siap | %d link: %s",
            len(SHOPEE_LINKS),
            ", ".join(link["brand"] for link in SHOPEE_LINKS),
        )

    application = build_application()

    logger.info("Menjalankan polling Telegram Bot...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
