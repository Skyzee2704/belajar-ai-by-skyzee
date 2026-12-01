"""Telegram Bot untuk Skill AI & Repo GitHub Bermanfaat.

Bot ini menyediakan akses ke katalog 465 skill AI (yang di-host per kategori
di GitHub) dengan mekanisme gating kuis affiliate Shopee.

CATATAN JUJUR TENTANG GATING SHOPEE:
Klik link affiliate Shopee TIDAK BISA diverifikasi secara server-side tanpa
integrasi API / webhook resmi dari Shopee Affiliate Program. Oleh karena itu,
bot ini TIDAK memverifikasi klik — yang diverifikasi bot adalah JAWABAN KUIS:
user membuka link Shopee yang ditampilkan (rotasi 4 link affiliate), lalu
menjawab pertanyaan "Nama brand di link Shopee ini apa?" dengan memilih 1 dari
4 tombol brand. Jawaban benar -> unlock 1 jam (default UNLOCK_HOURS=1); jawaban
salah -> soal baru dengan link Shopee acak yang BERBEDA (tidak pernah link yang
sama berturut-turut; user tidak pernah dikunci permanen). Semua jawaban + unlock
dicatat di Postgres (Neon) — tabel `quiz_answers`, `quiz_state`, `click_logs`,
`users` (dulu SQLite lokal, kini Neon Postgres via asyncpg).

Jangan pernah mengklaim ke user atau pihak lain bahwa bot ini melakukan
verifikasi klik Shopee secara server-side.
"""

from __future__ import annotations

import asyncio
import hashlib
import html
import json
import logging
import os
import random
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import aiohttp
import asyncpg
from dotenv import load_dotenv
from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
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
# Neon Postgres (pooled). WAJIB diisi untuk mode webhook & polling baru.
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
SKILLS_OWNER = os.getenv("SKILLS_OWNER", "Skyzee2704").strip() or "Skyzee2704"
CATALOG_TITLE = "Skill AI & Repo GitHub Bermanfaat"
CATALOG_SNAPSHOT = json.loads((BASE_DIR / "catalog.json").read_text(encoding="utf-8"))
USEFUL_REPOSITORIES = CATALOG_SNAPSHOT["useful_repositories"]
BOT_COMMANDS = [
    BotCommand("start", "Mulai bot & buka menu utama"),
    BotCommand("kategori", "Lihat kategori skill"),
    BotCommand("skill", "Baca ringkasan skill (contoh: /skill bb-methodology)"),
    BotCommand("status", "Cek status akses & sisa waktu"),
]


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
# Kategori skill -> repo GitHub per kategori (SATU repo per kategori).
# Nama repo dipersingkat atas order Sky 1 Des 2026 16:20 WITA
# (dulu: sky-ai-skills-<kategori>). Sumber mapping: skills-mapping.json.
# Layout tiap repo (hasil split-skills.py): skill ada di ROOT repo,
#   https://github.com/<owner>/<repo>/<skill>/SKILL.md
#   https://raw.githubusercontent.com/<owner>/<repo>/main/<skill>/SKILL.md
# Manifest per repo (dibuat saat push): index.json.
# ---------------------------------------------------------------------------
CATEGORY_REPOS: dict[str, dict[str, Any]] = {
    "bug-bounty": {
        "repo": "sky-bug-bounty",
        "name": "Bug Bounty & Hunting",
        "description": "Workflow bounty end-to-end: recon, hunting per vuln class (hunt-*), validasi temuan, triage, dan report ke HackerOne/Bugcrowd/Immunefi.",
        "count": 103,
    },
    "web-offensive": {
        "repo": "sky-web-offensive",
        "name": "Web & API Offensive",
        "description": "Playbook serangan web/API: XSS, SQLi, SSRF, SSTI, XXE, auth bypass, JWT/OAuth, GraphQL.",
        "count": 58,
    },
    "infra-redteam": {
        "repo": "sky-infra-redteam",
        "name": "Infrastructure, Cloud & Red Team",
        "description": "Serangan infrastruktur: Active Directory, cloud, Kubernetes, jaringan, privilege escalation, forensik.",
        "count": 41,
    },
    "web3-smart-contract": {
        "repo": "sky-web3-contract",
        "name": "Web3, Smart Contract & NFT",
        "description": "Audit smart contract multi-chain (EVM, Solana, TON, Cairo, Cosmos, Substrate, Algorand).",
        "count": 21,
    },
    "game-dev-3d": {
        "repo": "sky-game-dev-3d",
        "name": "🎮 Game Development",
        "description": "Bikin game dan aset 3D: Three.js, Godot, Unity, Unreal, Roblox, Phaser, Bevy, Blender.",
        "count": 103,
    },
    "ai-agent-automation": {
        "repo": "sky-ai-agent",
        "name": "AI Agent & Automation",
        "description": "Skill tentang AI agent itu sendiri: LLM security/red-team, MCP, prompt injection, orkestrasi agent.",
        "count": 21,
    },
    "coding-devtools": {
        "repo": "sky-coding-devtools",
        "name": "Coding, Testing & Dev Tools",
        "description": "Tooling developer: bahasa modern, fuzzing, property/mutation testing, patch & review, GitHub workflow.",
        "count": 40,
    },
    "security-audit-defense": {
        "repo": "sky-security-audit",
        "name": "Security Audit & Defense",
        "description": "Audit defensif dan pertahanan: SAST/scanner (Semgrep, CodeQL, Trailmark), code review, SOC/SIEM, IR.",
        "count": 46,
    },
    "compliance-governance": {
        "repo": "sky-compliance",
        "name": "Compliance, Privacy & Governance",
        "description": "Kepatuhan dan tata kelola: HIPAA, PCI DSS, NIST CSF, kontrol audit, privasi/GDPR.",
        "count": 8,
    },
    "crypto-binary": {
        "repo": "sky-crypto-binary",
        "name": "Crypto, Binary & Reverse Engineering",
        "description": "Eksploitasi binary dan kriptografi: heap/stack/ROP, kernel exploit, sandbox escape, analisis kripto.",
        "count": 23,
    },
    "culture-index": {
        "repo": "sky-culture-index",
        "name": "Culture Index & People Analytics",
        "description": "Interpretasi survei Culture Index: profil perilaku individu & tim, deteksi burnout (Survey vs Job, EU), profil hiring, coaching manajer, dan mediasi konflik. Satu-satunya skill HR/non-teknis di koleksi ini.",
        "count": 1,
    },
}


# Skill yang di-pin ke urutan teratas halaman 1 kategori tertentu (prefix nama).
# Game Development: skill Roblox terpadu (roblox-*) harus kelihatan di halaman 1,
# jangan ketimbun di halaman belakang.
CATEGORY_PINNED_PREFIXES: dict[str, tuple[str, ...]] = {
    "game-dev-3d": ("roblox-",),
}


def category_raw_base(cat_id: str) -> str | None:
    """Base URL raw.githubusercontent untuk repo kategori tertentu."""
    entry = CATEGORY_REPOS.get(cat_id)
    if not entry:
        return None
    return f"https://raw.githubusercontent.com/{SKILLS_OWNER}/{entry['repo']}/main"


def category_github_url(cat_id: str) -> str | None:
    """URL halaman GitHub repo kategori tertentu."""
    entry = CATEGORY_REPOS.get(cat_id)
    if not entry:
        return None
    return f"https://github.com/{SKILLS_OWNER}/{entry['repo']}"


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
CACHE_TTL_SECONDS = _parse_int_env("CACHE_TTL_SECONDS", 3600, minimum=0)

DB_PATH = BASE_DIR / "unlocked.db"  # legacy: tidak dipakai lagi (Postgres), dipertahankan agar signature fungsi DB lama tetap kompatibel.
# Cache skill GitHub: di Vercel filesystem hanya /tmp yang bisa ditulis.
CACHE_DIR = Path("/tmp/bot-cache") if os.getenv("VERCEL") else BASE_DIR / "cache"

HTTP_TIMEOUT_SECONDS = 15
TELEGRAM_MAX_MESSAGE_LEN = 4096
SKILL_PREVIEW_CHARS = 4000
MAX_SEARCH_RESULTS = 25
SKILLS_PER_PAGE = 20

SAFE_SLUG_RE = re.compile(r"^[A-Za-z0-9._-]+$")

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
# Fallback Data (digunakan jika fetch ke GitHub gagal / belum tersedia)
# ---------------------------------------------------------------------------

# Fallback = mapping kategori->repo di atas (sumber kebenaran lokal,
# selaras dengan skills-mapping.json). Dipakai /kategori, tombol Cari Skill, /skill
# kalau fetch manifest per repo gagal / repo belum di-push.
FALLBACK_CATEGORIES: list[dict[str, Any]] = [
    {
        "id": cat_id,
        "repo": entry["repo"],
        "name": entry["name"],
        "description": entry["description"],
        "count": entry["count"],
    }
    for cat_id, entry in CATEGORY_REPOS.items()
]

FALLBACK_INDEX: list[dict[str, str]] = [
    {
        "name": "bb-methodology",
        "category": "bug-bounty",
        "path": "bb-methodology/SKILL.md",
        "description": "Metodologi bug bounty terstruktur dari recon sampai validasi.",
    },
    {
        "name": "bug-bounty-null200ok",
        "category": "bug-bounty",
        "path": "bug-bounty-null200ok/SKILL.md",
        "description": "Panduan hunting Web2 & Web3 berbasis bukti PoC.",
    },
    {
        "name": "evm-audit-skills",
        "category": "web3-smart-contract",
        "path": "evm-audit-skills/SKILL.md",
        "description": "Checklist audit smart contract EVM & DeFi.",
    },
    {
        "name": "blender-game-3d",
        "category": "game-dev-3d",
        "path": "blender-game-3d/SKILL.md",
        "description": "Pipeline pembuatan aset 3D di Blender untuk game engine.",
    },
    {
        "name": "ai-agent-orchestrator",
        "category": "ai-agent-automation",
        "path": "ai-agent-orchestrator/SKILL.md",
        "description": "Pola desain dan orkestrasi multi-agent AI.",
    },
    {
        "name": "code-review-defense",
        "category": "security-audit-defense",
        "path": "code-review-defense/SKILL.md",
        "description": "Panduan review keamanan kode dan mitigasi celah umum.",
    },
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


async def init_db_pg() -> None:
    """Inisialisasi schema yang sama dalam satu round trip per cold instance."""
    global _last_schema_init_ms
    pool = await get_pool()
    started = time.perf_counter()
    async with pool.acquire() as conn:
        await conn.execute(
            """
CREATE TABLE IF NOT EXISTS users (
                user_id BIGINT PRIMARY KEY,
                username TEXT,
                unlocked_at TIMESTAMPTZ NOT NULL,
                unlock_expires_at TIMESTAMPTZ NOT NULL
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
                attempts INTEGER NOT NULL DEFAULT 0
            );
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
            """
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
) -> tuple[datetime, datetime]:
    """Catat unlock selama UNLOCK_HOURS jam (default 1 jam) setelah user MENJAWAB KUIS DENGAN BENAR.

    PENTING: Tidak ada verifikasi server-side ke Shopee di sini. Yang
    diverifikasi bot adalah jawaban kuis brand-nya, BUKAN kliknya. Fungsi ini
    hanya mencatat unlock ke tabel `click_logs` dan `users`.
    """
    now = _utc_now()
    expires_at = now + timedelta(hours=UNLOCK_HOURS)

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
) -> dict[str, Any]:
    """Ambil status unlock user beserta sisa waktu dan total klik tercatat."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT u.user_id, u.username, u.unlocked_at, u.unlock_expires_at,
                      (SELECT COUNT(*) FROM click_logs WHERE user_id = $1) AS total_clicks
               FROM (SELECT $1::bigint AS id) AS requested
               LEFT JOIN users u ON u.user_id = requested.id""",
            user_id,
        )
    total_clicks = int(row["total_clicks"] or 0)

    if row["user_id"] is None:
        return {
            "is_unlocked": False,
            "ever_unlocked": False,
            "unlocked_at": None,
            "unlock_expires_at": None,
            "remaining": timedelta(0),
            "total_clicks": total_clicks,
        }

    unlocked_at = _parse_iso_utc(row["unlocked_at"])
    expires_at = _parse_iso_utc(row["unlock_expires_at"])
    now = _utc_now()
    remaining = expires_at - now
    is_unlocked = remaining.total_seconds() > 0

    return {
        "is_unlocked": is_unlocked,
        "ever_unlocked": True,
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


def _shuffled_brand_options() -> list[str]:
    """Keempat brand diacak urutannya untuk tombol jawaban."""
    options = [link["brand"] for link in SHOPEE_LINKS]
    random.shuffle(options)
    return options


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

    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO quiz_state (user_id, username, brand, link_url, shown_at, attempts)
            VALUES ($1, $2, $3, $4, $5, 0)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                brand = excluded.brand,
                link_url = excluded.link_url,
                shown_at = excluded.shown_at,
                attempts = 0
            """,
            user_id,
            username or "",
            link["brand"],
            link["url"],
            now,
        )

    logger.info(
        "Soal kuis diterbitkan | user_id=%s brand=%s link=%s (jawaban ke-%s)",
        user_id,
        link["brand"],
        link["url"],
        total + 1,
    )
    return {
        "brand": link["brand"],
        "link_url": link["url"],
        "options": _shuffled_brand_options(),
    }


async def get_quiz_state(
    user_id: int,
    db_path: Path = DB_PATH,
) -> dict[str, Any] | None:
    """Ambil soal kuis aktif user (None kalau belum ada soal)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT user_id, username, brand, link_url, shown_at, attempts"
            " FROM quiz_state WHERE user_id = $1",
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
        "options": _shuffled_brand_options(),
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
) -> dict[str, Any]:
    """Nilai satu jawaban kuis.

    Mengembalikan dict:
      - {"status": "no_question"} — user belum punya soal aktif (suruh /start).
      - {"status": "correct", "expires_at": ...} — jawaban benar: unlock selama
        UNLOCK_HOURS jam (default 1 jam), soal dihapus, jawaban dicatat (correct=1).
      - {"status": "wrong", "question": {...}} — jawaban SALAH: jawaban dicatat
        (correct=0), soal lama dihapus, dan diterbitkan SOAL BARU dengan link
        Shopee acak yang BERBEDA dari soal sebelumnya (mencegah tebak-tebakan
        eliminasi pada 1 link). Counter attempts di-reset ke 0 untuk soal baru.
        Jawaban benar TIDAK PERNAH dikembalikan/diungkap di sini.
        User tidak pernah dikunci: boleh salah berkali-kali.
    """
    state = await get_quiz_state(user_id, db_path)
    if state is None:
        return {"status": "no_question"}

    is_correct = answer.strip() == state["brand"]
    now = _utc_now()
    new_link: dict[str, str] | None = (
        None
        if is_correct
        else _pick_random_different_link(state["link_url"], state["brand"])
    )

    pool = await get_pool()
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
                    INSERT INTO quiz_state (user_id, username, brand, link_url, shown_at, attempts)
                    VALUES ($1, $2, $3, $4, $5, 0)
                    """,
                    user_id,
                    username or "",
                    new_link["brand"],
                    new_link["url"],
                    now,
                )

    if is_correct:
        _, expires_at = await record_unlock_click(user_id, username, db_path)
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
        "options": _shuffled_brand_options(),
    }
    return {"status": "wrong", "question": new_question}


# ---------------------------------------------------------------------------
# Fetcher & Cache Lokal (./cache/)
# ---------------------------------------------------------------------------


def _cache_file_for_key(cache_key: str, ext: str = "txt") -> Path:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        # Vercel: filesystem read-only di luar /tmp — cache dimatikan (fetch tetap jalan).
        logger.warning("Tidak bisa membuat cache dir %s: %s", CACHE_DIR, exc)
    digest = hashlib.sha256(cache_key.encode("utf-8")).hexdigest()[:24]
    safe_prefix = re.sub(r"[^A-Za-z0-9_-]+", "_", cache_key)[:40].strip("_")
    filename = f"{safe_prefix}_{digest}.{ext}" if safe_prefix else f"{digest}.{ext}"
    return CACHE_DIR / filename


def _read_cache(path: Path, allow_stale: bool = False) -> str | None:
    if not path.exists():
        return None
    if not allow_stale and CACHE_TTL_SECONDS > 0:
        age = time.time() - path.stat().st_mtime
        if age > CACHE_TTL_SECONDS:
            return None
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        logger.warning("Gagal membaca cache %s: %s", path, exc)
        return None


def _write_cache(path: Path, content: str) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    except OSError as exc:
        logger.warning("Gagal menulis cache %s: %s", path, exc)


async def fetch_text_cached(
    session: aiohttp.ClientSession,
    url: str,
    cache_key: str,
    ext: str = "txt",
) -> tuple[str | None, str]:
    """Ambil teks dari URL dengan cache lokal TTL.

    Mengembalikan tuple `(content, source)` dengan `source` bernilai:
    `"cache"`, `"remote"`, `"stale-cache"`, atau `"error"`.
    """
    cache_path = _cache_file_for_key(cache_key, ext=ext)

    cached = _read_cache(cache_path, allow_stale=False)
    if cached is not None:
        return cached, "cache"

    try:
        timeout = aiohttp.ClientTimeout(total=HTTP_TIMEOUT_SECONDS)
        async with session.get(url, timeout=timeout) as resp:
            if resp.status == 200:
                text = await resp.text(encoding="utf-8", errors="replace")
                _write_cache(cache_path, text)
                return text, "remote"
            logger.warning("HTTP %s saat fetch %s", resp.status, url)
    except (aiohttp.ClientError, TimeoutError) as exc:
        logger.warning("Gagal fetch %s: %s", url, exc)

    stale = _read_cache(cache_path, allow_stale=True)
    if stale is not None:
        return stale, "stale-cache"

    return None, "error"


async def fetch_json_cached(
    session: aiohttp.ClientSession,
    url: str,
    cache_key: str,
) -> tuple[Any | None, str]:
    """Ambil dan parse JSON dari URL dengan cache lokal."""
    raw, source = await fetch_text_cached(session, url, cache_key, ext="json")
    if raw is None:
        return None, "error"
    try:
        return json.loads(raw), source
    except json.JSONDecodeError as exc:
        logger.warning("JSON tidak valid dari %s: %s", url, exc)
        return None, "error"


def normalize_categories(payload: Any) -> list[dict[str, Any]]:
    """Normalisasi format categories.json menjadi list dict yang seragam."""
    raw_items = payload.get("categories") if isinstance(payload, dict) else payload
    if not isinstance(raw_items, list):
        return []

    result: list[dict[str, Any]] = []
    for item in raw_items:
        if isinstance(item, str):
            result.append({"id": item, "name": item, "description": "", "count": None})
        elif isinstance(item, dict):
            cat_id = str(item.get("id") or item.get("slug") or item.get("name") or "").strip()
            if not cat_id:
                continue
            name = str(item.get("name_id") or item.get("name") or cat_id).strip()
            desc = str(item.get("description") or "").strip()
            count = item.get("count")
            if count is None and isinstance(item.get("skills"), list):
                count = len(item["skills"])
            result.append(
                {
                    "id": cat_id,
                    "repo": str(item.get("repo") or CATEGORY_REPOS.get(cat_id, {}).get("repo") or "").strip(),
                    "name": name,
                    "description": desc,
                    "count": count,
                }
            )
    return result


def _build_index_item(
    name: Any,
    category: Any = "",
    description: Any = "",
    path: Any = "",
) -> dict[str, str]:
    name_clean = str(name or "").strip()
    path_clean = str(path or "").strip() or (f"{name_clean}/SKILL.md" if name_clean else "")
    return {
        "name": name_clean,
        "category": str(category or "").strip(),
        "description": str(description or "").strip(),
        "path": path_clean,
    }


def normalize_index(payload: Any) -> list[dict[str, str]]:
    """Normalisasi berbagai bentuk index.json menjadi list `{name, category, description, path}`."""
    items: list[dict[str, str]] = []

    if isinstance(payload, dict):
        top_category = str(payload.get("category") or "").strip()
        # Format 1: {"skills": [{"name": ..., "category": ..., "description": ..., "path": ...}]}
        if isinstance(payload.get("skills"), list):
            raw_list = payload["skills"]
            for entry in raw_list:
                if isinstance(entry, dict) and entry.get("name"):
                    items.append(
                        _build_index_item(
                            entry["name"],
                            entry.get("category") or top_category,
                            entry.get("description"),
                            entry.get("path"),
                        )
                    )
        # Format 2: {"categories": [{"id": "bug-bounty", "skills": ["argus", ...]}]}
        elif isinstance(payload.get("categories"), list):
            for cat in payload["categories"]:
                if not isinstance(cat, dict):
                    continue
                cat_id = str(cat.get("id") or cat.get("slug") or "").strip()
                for skill in cat.get("skills") or []:
                    if isinstance(skill, str):
                        items.append(_build_index_item(skill, cat_id))
                    elif isinstance(skill, dict) and skill.get("name"):
                        items.append(
                            _build_index_item(
                                skill["name"],
                                skill.get("category") or cat_id,
                                skill.get("description"),
                                skill.get("path"),
                            )
                        )
        # Format 3: {"skill-name": "category-id", ...}
        else:
            for key, val in payload.items():
                if isinstance(val, str):
                    items.append(_build_index_item(key, val))
                elif isinstance(val, dict):
                    items.append(
                        _build_index_item(
                            key,
                            val.get("category"),
                            val.get("description"),
                            val.get("path"),
                        )
                    )
    elif isinstance(payload, list):
        for entry in payload:
            if isinstance(entry, dict) and entry.get("name"):
                items.append(
                    _build_index_item(
                        entry["name"],
                        entry.get("category"),
                        entry.get("description"),
                        entry.get("path"),
                    )
                )

    return [item for item in items if item["name"]]


async def load_categories(session: aiohttp.ClientSession) -> tuple[list[dict[str, Any]], bool]:
    """Kategori = mapping CATEGORY_REPOS (sumber kebenaran, selaras skills-mapping.json).

    Tidak fetch categories.json: 11 repo terpisah tidak punya satu manifest
    pusat. Kalau suatu repo nanti menerbitkan categories.json sendiri,
    isinya tetap harus cocok dengan mapping ini.
    """
    return FALLBACK_CATEGORIES, False


_index_cache: list[dict[str, str]] | None = None
_index_cached_at: float = 0


async def load_skill_index(session: aiohttp.ClientSession) -> tuple[list[dict[str, str]], bool]:
    """Gabungkan index.json dari tiap repo kategori (parallel, cached per repo).

    Format index.json per repo (dibuat saat push): {"skills": [{"name", "path", "description"}]}
    atau {"categories": [...]} atau {"skill-name": "category-id"} — lihat normalize_index.
    Repo yang belum punya index.json / belum di-push dilewati diam-diam.
    """
    global _index_cache, _index_cached_at
    # Snapshot dibangun dari mapping yang sama dengan 11 index.json. Cold instance
    # langsung melayani katalog; refresh remote tetap paralel setelah TTL 1 jam.
    if _index_cache is None:
        _index_cache = normalize_index(CATALOG_SNAPSHOT)
        _index_cached_at = time.monotonic()
    if CACHE_TTL_SECONDS <= 0 or time.monotonic() - _index_cached_at < CACHE_TTL_SECONDS:
        return _index_cache, False

    async def _one(cat_id: str) -> list[dict[str, str]]:
        base = category_raw_base(cat_id)
        if not base:
            return []
        data, _ = await fetch_json_cached(session, f"{base}/index.json", f"index_json_{cat_id}")
        parsed = normalize_index(data) if data is not None else []
        if not parsed:
            parsed = [item for item in _index_cache if item["category"] == cat_id]
        for item in parsed:
            if not item.get("category"):
                item["category"] = cat_id
            if not item.get("path"):
                item["path"] = f"{item['name']}/SKILL.md"
        return parsed

    results = await asyncio.gather(*[_one(cat_id) for cat_id in CATEGORY_REPOS], return_exceptions=True)
    merged: list[dict[str, str]] = []
    for res in results:
        if isinstance(res, list):
            merged.extend(res)
    if merged:
        _index_cache = merged
        _index_cached_at = time.monotonic()
        return _index_cache, False
    return FALLBACK_INDEX, True


def skill_github_url(item: dict[str, str]) -> str | None:
    """Bangun URL blob GitHub untuk file SKILL.md dari sebuah entri index."""
    cat_id = (item.get("category") or "").strip()
    entry = CATEGORY_REPOS.get(cat_id)
    if not entry:
        return None
    name = (item.get("name") or "").strip()
    raw_path = (item.get("path") or f"{name}/SKILL.md").strip().lstrip("/")
    if not raw_path:
        raw_path = f"{name}/SKILL.md"
    return f"https://github.com/{SKILLS_OWNER}/{entry['repo']}/blob/main/{raw_path}"


def raw_url_to_github_blob_url(raw_url: str) -> str:
    """Konversi URL raw.githubusercontent.com menjadi link halaman file GitHub."""
    parsed = urlparse(raw_url)
    if parsed.netloc == "raw.githubusercontent.com":
        parts = [p for p in parsed.path.split("/") if p]
        # Format: /{owner}/{repo}/{branch}/{path...}
        if len(parts) >= 4:
            owner, repo, branch = parts[0], parts[1], parts[2]
            file_path = "/".join(parts[3:])
            return f"https://github.com/{owner}/{repo}/blob/{branch}/{file_path}"
    return raw_url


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
    """
    if wrong:
        header = (
            "❌ <b>Jawaban kamu salah!</b>\n\n"
            "🔄 Ini adalah <b>soal BARU</b> dengan <b>link Shopee yang BERBEDA</b>.\n"
            "👉 Klik dulu link Shopee baru di bawah ini, lalu <b>BACA nama brandnya</b> "
            "baik-baik di halaman Shopee itu, baru pilih jawabannya:"
        )
    elif expired:
        header = (
            f"⏳ Akses kamu sudah habis (berlaku {UNLOCK_HOURS} jam per jawaban benar). "
            "Jawab 1 soal kuis lagi untuk membuka akses:"
        )
    else:
        header = (
            f"👋 Selamat datang di <b>{html.escape(CATALOG_TITLE)}</b>!\n\n"
            f"Untuk membuka akses katalog selama <b>{UNLOCK_HOURS} jam</b>, "
            "jawab dulu 1 soal kuis ini:"
        )

    link_block = (
        f'\n\n🛒 Link Shopee: <a href="{html.escape(question["link_url"])}">'
        f"{html.escape(question['link_url'])}</a>"
    )
    question_block = "\n\n❓ <b>Nama brand di link Shopee ini apa?</b>"

    note_block = (
        "\n\nℹ️ <i>Yang dicek bot adalah jawaban kuismu, bukan kliknya — "
        "klik Shopee tidak bisa diverifikasi server-side. "
        f"Jawaban benar = akses aktif {UNLOCK_HOURS} jam.</i>"
    )
    return header + link_block + question_block + note_block


def build_quiz_keyboard(question: dict[str, Any]) -> InlineKeyboardMarkup:
    """Keyboard kuis: tombol buka link + 4 tombol brand (diacak), 2 per baris."""
    buttons: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton("🛒 Buka Link Shopee", url=question["link_url"])]
    ]
    options = question.get("options") or _shuffled_brand_options()
    for i in range(0, len(options), 2):
        row = [
            InlineKeyboardButton(brand, callback_data=f"quiz:{brand}")
            for brand in options[i : i + 2]
        ]
        buttons.append(row)
    return InlineKeyboardMarkup(buttons)


async def build_quiz_prompt(
    user_id: int,
    username: str | None,
    *,
    expired: bool = False,
    db_path: Path = DB_PATH,
) -> tuple[str, InlineKeyboardMarkup]:
    """Bangun pesan + keyboard kuis untuk user yang belum unlock.

    Pakai soal aktif yang sudah ada kalau ada; kalau belum ada, terbitkan
    soal baru (rotasi link berikutnya). Kalau user menjawab salah, answer_quiz
    mengganti soal aktif dengan soal baru berlink Shopee acak yang berbeda.
    """
    question = await get_quiz_state(user_id, db_path)
    if question is None:
        question = await issue_quiz_question(user_id, username, db_path)
    return build_quiz_text(question, expired=expired), build_quiz_keyboard(question)


def build_main_menu_text(remaining: timedelta | None = None) -> str:
    """Bangun teks menu utama setelah user berhasil unlock."""
    remaining_line = (
        f"⏱️ Sisa waktu akses: <b>{format_duration(remaining)}</b>\n\n"
        if remaining is not None
        else ""
    )
    return (
        f"📚 <b>Menu Utama — {html.escape(CATALOG_TITLE)}</b>\n"
        f"{remaining_line}"
        "Pilih menu atau perintah yang ingin kamu gunakan:\n"
        "• 📂 <b>Kategori</b> (tombol / <code>/kategori</code>) — Lihat 11 kategori skill AI\n"
        "• 🔎 <b>Cari Skill</b> (tombol di bawah) — Cari skill berdasarkan kata kunci\n"
        "• 📦 <b>Repo Berguna</b> — Repo GitHub bermanfaat beserta deskripsi dan tautannya\n"
        "• /skill &lt;nama&gt; — Baca ringkasan SKILL.md (contoh: <code>/skill bb-methodology</code>)\n"
        "• /status — Cek status unlock &amp; sisa waktu"
    )


def build_main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📂 Kategori", callback_data="menu:kategori"),
                InlineKeyboardButton("🔎 Cari Skill", callback_data="menu:cari"),
            ],
            [
                InlineKeyboardButton("📦 Repo Berguna", callback_data="menu:repos"),
                InlineKeyboardButton("⏱️ Status Akses", callback_data="menu:status"),
            ],
        ]
    )


def build_useful_repositories_menu() -> tuple[str, InlineKeyboardMarkup]:
    text = "📦 <b>Repo Berguna</b>\n"
    text += "<i>Repo karya orang lain — hanya tautan + deskripsi, isinya tidak disalin.</i>\n\n"
    text += "\n\n".join(
        f'<b>{html.escape(repo["name"])}</b> — oleh @{html.escape(repo["author"])}\n{html.escape(repo["description"])}\n'
        f'<a href="{html.escape(repo["url"])}">Buka GitHub</a>'
        for repo in USEFUL_REPOSITORIES
    )
    return text, build_search_results_keyboard()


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


def _format_skill_link_line(
    item: dict[str, str],
    *,
    desc_limit: int | None = 60,
    include_category: bool = False,
) -> str:
    """Format 1 baris skill sebagai bullet + link GitHub (+ deskripsi opsional)."""
    name = item["name"]
    url = skill_github_url(item)
    if url:
        label = f'<a href="{html.escape(url)}">{html.escape(name)}</a>'
    else:
        label = f"<code>{html.escape(name)}</code>"

    cat_part = (
        f" <i>[{html.escape(item['category'])}]</i>"
        if include_category and item.get("category")
        else ""
    )
    desc_part = ""
    if desc_limit and item.get("description"):
        short_desc = _truncate_text(item["description"], desc_limit)
        if short_desc:
            desc_part = f" — {html.escape(short_desc)}"
    return f"• {label}{cat_part}{desc_part}"


def _assemble_skill_lines_within_limit(
    header: str,
    items: list[dict[str, str]],
    footer: str,
    *,
    include_category: bool = False,
    desc_limits: tuple[int | None, ...] = (60, 35, None),
) -> str:
    """Gabungkan header + daftar skill + footer agar selalu <= TELEGRAM_MAX_MESSAGE_LEN."""
    for limit in desc_limits:
        lines = [
            _format_skill_link_line(
                item, desc_limit=limit, include_category=include_category
            )
            for item in items
        ]
        candidate = "\n".join(part for part in (header, "\n".join(lines), footer) if part)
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
        add_len = len(line) + (1 if kept else 0)
        if used + add_len > budget:
            break
        kept.append(line)
        used += add_len
    return "\n".join(part for part in (header, "\n".join(kept), footer) if part)[:TELEGRAM_MAX_MESSAGE_LEN]


def build_categories_menu() -> tuple[str, InlineKeyboardMarkup]:
    """Bangun pesan + inline keyboard daftar 11 kategori skill + tombol Menu Utama."""
    text = (
        "📂 <b>Daftar Kategori Skill AI</b>\n\n"
        "Pilih kategori di bawah untuk melihat daftar skill sebagai link GitHub:"
    )
    rows: list[list[InlineKeyboardButton]] = []
    for cat in FALLBACK_CATEGORIES:
        count_part = f" ({cat['count']})" if cat.get("count") is not None else ""
        label = f"📁 {cat['name']}{count_part}"
        rows.append([InlineKeyboardButton(label, callback_data=f"cat:{cat['id']}:0")])
    rows.append([InlineKeyboardButton("⬅️ Back", callback_data="menu:main")])
    return text, InlineKeyboardMarkup(rows)


def build_category_skills_page(
    cat_id: str,
    skills: list[dict[str, str]],
    page: int = 0,
    *,
    is_fallback: bool = False,
) -> tuple[str, InlineKeyboardMarkup]:
    """Bangun halaman daftar skill (paginasi 20/halaman) untuk satu kategori."""
    cat_meta = CATEGORY_REPOS.get(cat_id)
    cat_name = cat_meta["name"] if cat_meta else cat_id
    cat_skills = [item for item in skills if item.get("category") == cat_id]

    # Skill yang di-pin (mis. roblox-* di Game Development) diurutkan paling
    # atas supaya kelihatan di halaman 1, sisanya alfabetis.
    pinned = CATEGORY_PINNED_PREFIXES.get(cat_id, ())
    pinned_count = 0
    if pinned:
        pinned_count = sum(
            1
            for item in cat_skills
            if any(item["name"].startswith(p) for p in pinned)
        )
        cat_skills = sorted(
            cat_skills,
            key=lambda item: (
                0 if any(item["name"].startswith(p) for p in pinned) else 1,
                item["name"].lower(),
            ),
        )

    total_pages = max(1, (len(cat_skills) + SKILLS_PER_PAGE - 1) // SKILLS_PER_PAGE)
    safe_page = max(0, min(page, total_pages - 1))
    start = safe_page * SKILLS_PER_PAGE
    page_items = cat_skills[start : start + SKILLS_PER_PAGE]

    header = (
        f"📂 <b>{html.escape(cat_name)}</b> — "
        f"Halaman {safe_page + 1} dari {total_pages}\n"
    )
    if pinned and safe_page == 0 and pinned_count:
        header += f"🤖 {pinned_count} skill Roblox (roblox-*) diurutkan paling atas.\n"
    footer_parts = ["\n💡 Buka detail di bot: <code>/skill &lt;nama&gt;</code>"]
    if is_fallback:
        footer_parts.append(
            "⚠️ <i>Sumber: index fallback lokal (index.json GitHub belum bisa diambil).</i>"
        )
    footer = "\n".join(footer_parts)

    if not page_items:
        text = (
            f"{header}\nBelum ada daftar skill untuk kategori ini.\n{footer}"
        )
    else:
        text = _assemble_skill_lines_within_limit(
            header,
            page_items,
            footer,
            include_category=False,
            desc_limits=(60, 35, None),
        )

    rows: list[list[InlineKeyboardButton]] = []
    nav_row: list[InlineKeyboardButton] = []
    if safe_page > 0:
        nav_row.append(
            InlineKeyboardButton("⬅️ Prev", callback_data=f"cat:{cat_id}:{safe_page - 1}")
        )
    if safe_page + 1 < total_pages:
        nav_row.append(
            InlineKeyboardButton("Next ➡️", callback_data=f"cat:{cat_id}:{safe_page + 1}")
        )
    if nav_row:
        rows.append(nav_row)
    rows.append(
        [
            InlineKeyboardButton("⬅️ Back", callback_data="menu:kategori"),
            InlineKeyboardButton("🏠 Menu Utama", callback_data="menu:main"),
        ]
    )
    return text, InlineKeyboardMarkup(rows)


def search_skills(skills: list[dict[str, str]], query_text: str) -> list[dict[str, str]]:
    """Cari skill berdasarkan substring (case-insensitive) pada nama/kategori/deskripsi."""
    needle = (query_text or "").strip().lower()
    if not needle:
        return []
    return [
        item
        for item in skills
        if needle in item["name"].lower()
        or needle in item.get("category", "").lower()
        or needle in item.get("description", "").lower()
    ]


def build_search_results_text(
    query_text: str,
    matches: list[dict[str, str]],
    *,
    is_fallback: bool = False,
) -> str:
    """Bangun teks hasil pencarian skill sebagai link GitHub (max 25 hasil, <= 4096 char)."""
    if not matches:
        fallback_note = (
            "\n\n⚠️ <i>Pencarian saat ini memakai index fallback lokal (index.json GitHub belum tersedia).</i>"
            if is_fallback
            else ""
        )
        return (
            f"❌ Tidak ditemukan skill dengan kata kunci <code>{html.escape(query_text)}</code>."
            f"{fallback_note}"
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
    footer_parts.append("\n💡 Baca detail di bot dengan: <code>/skill &lt;nama&gt;</code>")
    if is_fallback:
        footer_parts.append(
            "⚠️ <i>Sumber: index fallback lokal (index.json GitHub belum bisa diambil).</i>"
        )
    footer = "\n".join(footer_parts)

    return _assemble_skill_lines_within_limit(
        header,
        shown,
        footer,
        include_category=True,
        desc_limits=(60, 35, None),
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

    status = await get_unlock_status(user.id)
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


def _get_http_session(context: ContextTypes.DEFAULT_TYPE) -> aiohttp.ClientSession:
    session: aiohttp.ClientSession | None = context.application.bot_data.get("http_session")
    if session is None or session.closed:
        session = aiohttp.ClientSession(trust_env=True)
        context.application.bot_data["http_session"] = session
    return session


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

    status = await get_unlock_status(user.id)
    if status["is_unlocked"]:
        await message.reply_text(
            f"Halo, <b>{html.escape(user.first_name or 'teman')}</b>! Akses kamu masih aktif.\n\n"
            + build_main_menu_text(status["remaining"]),
            parse_mode=ParseMode.HTML,
            reply_markup=build_main_menu_keyboard(),
        )
        return

    text, keyboard = await build_quiz_prompt(
        user.id, user.username, expired=status["ever_unlocked"]
    )
    await message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )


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

    result = await answer_quiz(user.id, user.username, answer)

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
            f"Berlaku sampai: <code>{expires_at.strftime('%Y-%m-%d %H:%M UTC')}</code>\n\n"
        )
        await query.edit_message_text(
            unlock_header + build_main_menu_text(remaining),
            parse_mode=ParseMode.HTML,
            reply_markup=build_main_menu_keyboard(),
        )
        return

    # Salah: soal BARU dengan link Shopee acak yang BERBEDA; jangan pernah ungkap jawaban benar.
    question = result["question"]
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

    text, keyboard = build_categories_menu()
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
    status = await get_unlock_status(user.id)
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

    session = _get_http_session(context)
    skills, is_fallback = await load_skill_index(session)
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


async def msg_search_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler pesan teks biasa: proses pencarian jika awaiting_search aktif, selain itu diam.

    Hasil pencarian di-EDIT ke pesan prompt yang sama (1 bubble): pesan menu
    yang tadi diubah jadi prompt kata kunci, diubah lagi jadi hasil pencarian.
    """
    if not context.user_data or not context.user_data.get("awaiting_search"):
        return

    message = update.effective_message
    user = update.effective_user
    if not message or not user:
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

    status = await get_unlock_status(user.id)
    if not status["is_unlocked"]:
        prompt_text, prompt_kb = await build_quiz_prompt(
            user.id, user.username, expired=status["ever_unlocked"]
        )
        await _edit_prompt(prompt_text, keyboard=prompt_kb)
        return

    session = _get_http_session(context)
    skills, is_fallback = await load_skill_index(session)
    matches = search_skills(skills, query_text)
    text = build_search_results_text(query_text, matches, is_fallback=is_fallback)
    await _edit_prompt(text, keyboard=build_search_results_keyboard())


async def cmd_skill(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler /skill <nama>: ambil SKILL.md dari GitHub (cached), kirim 4000 char pertama + link."""
    if not await ensure_unlocked(update, context):
        return
    message = update.effective_message
    if not message:
        return

    if not context.args:
        await message.reply_text(
            "📄 Format: <code>/skill &lt;nama&gt;</code> atau <code>/skill &lt;kategori&gt;/&lt;nama&gt;</code>\n"
            "Contoh: <code>/skill bb-methodology</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    raw_arg = context.args[0].strip().strip("/")
    category: str | None = None
    skill_name: str = raw_arg

    if "/" in raw_arg:
        parts = raw_arg.split("/", 1)
        category, skill_name = parts[0].strip(), parts[1].strip()

    alias = CATALOG_SNAPSHOT.get("aliases", {}).get(skill_name)
    if alias and (category is None or category == alias["category"]):
        category, skill_name = alias["category"], alias["name"]

    if not SAFE_SLUG_RE.match(skill_name) or (category is not None and not SAFE_SLUG_RE.match(category)):
        await message.reply_text(
            "⚠️ Nama skill atau kategori tidak valid. Gunakan huruf, angka, titik, garis bawah, atau tanda hubung saja.",
            parse_mode=ParseMode.HTML,
        )
        return

    session = _get_http_session(context)

    # Jika kategori belum disebutkan, cari di index.json terlebih dahulu
    if not category:
        skills, _ = await load_skill_index(session)
        lower_target = skill_name.lower()
        for item in skills:
            if item["name"].lower() == lower_target and item.get("category"):
                category = item["category"]
                skill_name = item["name"]
                break

    # Jika masih belum ketemu di index, coba cek satu per satu berdasarkan daftar kategori
    candidate_categories: list[str] = []
    if category:
        candidate_categories.append(category)
    else:
        categories, _ = await load_categories(session)
        candidate_categories = [c["id"] for c in categories if c.get("id")]

    content: str | None = None
    source = "error"
    resolved_category: str | None = None
    resolved_raw_url: str = ""

    for cat_id in candidate_categories:
        base = category_raw_base(cat_id)
        if not base:
            continue
        # Skill ada di ROOT repo kategorinya: <repo>/<skill>/SKILL.md
        raw_url = f"{base}/{skill_name}/SKILL.md"
        text, src = await fetch_text_cached(
            session,
            raw_url,
            cache_key=f"skill_{cat_id}_{skill_name}",
            ext="md",
        )
        if text is not None:
            content = text
            source = src
            resolved_category = cat_id
            resolved_raw_url = raw_url
            break

    if content is None or resolved_category is None:
        tried_hint = (
            f"<code>{html.escape(category_raw_base(category) or '')}/{html.escape(skill_name)}/SKILL.md</code>"
            if category and category_raw_base(category)
            else f"skill <code>{html.escape(skill_name)}</code> di semua repo kategori"
        )
        await message.reply_text(
            f"❌ <b>SKILL.md tidak ditemukan</b> untuk {tried_hint}.\n\n"
            "Pastikan nama skill benar (cek lewat tombol <b>Cari Skill</b> di menu utama) dan "
            "repo GitHub kategori terkait sudah dipublikasikan.",
            parse_mode=ParseMode.HTML,
        )
        return

    github_url = raw_url_to_github_blob_url(resolved_raw_url)
    preview = content[:SKILL_PREVIEW_CHARS]
    is_truncated = len(content) > SKILL_PREVIEW_CHARS

    header = (
        f"📄 Skill: {skill_name} (kategori: {resolved_category})\n"
        f"Sumber: {source} | Total: {len(content)} karakter\n"
        f"{'-' * 36}\n"
    )
    footer = (
        f"\n\n{'... (dipotong pada 4000 karakter pertama)' if is_truncated else ''}\n"
        f"🔗 GitHub: {github_url}"
    ).strip()

    combined = f"{header}{preview}\n\n{footer}"

    # Jaga agar tidak pernah melampaui batas 4096 karakter Telegram API
    if len(combined) <= TELEGRAM_MAX_MESSAGE_LEN:
        await message.reply_text(combined, disable_web_page_preview=True)
    else:
        await message.reply_text(preview, disable_web_page_preview=True)
        meta_msg = (
            f"📄 Skill: {skill_name} (kategori: {resolved_category})\n"
            f"Sumber: {source} | Menampilkan {len(preview)} dari {len(content)} karakter\n"
            f"🔗 GitHub: {github_url}"
        )
        await message.reply_text(meta_msg, disable_web_page_preview=True)


async def _render_status_text(
    user_id: int, username: str | None = None
) -> tuple[str, InlineKeyboardMarkup | None]:
    status = await get_unlock_status(user_id)
    if status["is_unlocked"]:
        unlocked_str = status["unlocked_at"].strftime("%Y-%m-%d %H:%M UTC")
        expires_str = status["unlock_expires_at"].strftime("%Y-%m-%d %H:%M UTC")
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
        expires_str = status["unlock_expires_at"].strftime("%Y-%m-%d %H:%M UTC")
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
    status = await get_unlock_status(user.id)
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

    if action == "main":
        if context.user_data is not None:
            context.user_data.pop("awaiting_search", None)
            context.user_data.pop("search_prompt_message_id", None)
            context.user_data.pop("search_prompt_chat_id", None)
        await _safe_edit_message_text(
            query,
            build_main_menu_text(status["remaining"]),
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
    elif action == "repos":
        if context.user_data is not None:
            context.user_data.pop("awaiting_search", None)
        text, keyboard = build_useful_repositories_menu()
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
            "🔎 Ketik kata kunci skill yang ingin kamu cari "
            "(contoh: <code>bounty</code>, <code>blender</code>, atau <code>audit</code>):",
            parse_mode=ParseMode.HTML,
            reply_markup=build_search_prompt_keyboard(),
        )


# ---------------------------------------------------------------------------
# Lifecycle & Error Handler
# ---------------------------------------------------------------------------


async def post_init(application: Application) -> None:
    """Inisialisasi Postgres (Neon) dan HTTP session saat bot mulai jalan."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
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
    application.bot_data["http_session"] = aiohttp.ClientSession(trust_env=True)
    logger.info(
        "Bot siap | owner=%s | repos=%s | UNLOCK_HOURS=%s | CACHE_TTL_SECONDS=%s",
        SKILLS_OWNER,
        ",".join(entry["repo"] for entry in CATEGORY_REPOS.values()),
        UNLOCK_HOURS,
        CACHE_TTL_SECONDS,
    )


async def post_shutdown(application: Application) -> None:
    """Tutup HTTP session dan pool Postgres dengan rapi saat bot berhenti."""
    session: aiohttp.ClientSession | None = application.bot_data.get("http_session")
    if session and not session.closed:
        await session.close()
    await close_pool()
    logger.info("HTTP session ditutup. Bot berhenti.")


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

    application.add_handler(CallbackQueryHandler(cb_quiz_answer, pattern=r"^quiz:"))
    application.add_handler(CallbackQueryHandler(cb_menu_router, pattern=r"^menu:"))
    application.add_handler(CallbackQueryHandler(cb_category_skills, pattern=r"^cat:"))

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
