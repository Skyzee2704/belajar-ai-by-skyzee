"""Vercel serverless function: Telegram webhook untuk BelajarAI_SkyBOT.

POST /api/index.py (atau /api/telegram/webhook via rewrite di vercel.json)
menerima update Telegram, memverifikasi header
`X-Telegram-Bot-Api-Secret-Token` terhadap TELEGRAM_WEBHOOK_SECRET, lalu
memprosesnya via python-telegram-bot Application (initialize sekali per
instance warm, lalu process_update per request).

GET /admin/<token-64-hex>: halaman admin read-only (daftar user Neon) di
balik path rahasia 256-bit + login password — yang ditanam di kode hanya
HASH PBKDF2 passwordnya dan SHA-256 token path, bukan password/token itu
sendiri; sesi berupa cookie HMAC HttpOnly + Secure; 5x login gagal dari
satu IP -> kunci 15 menit (tabel admin_login_attempts di Neon).

Admin dipecah jadi 3 halaman bersih TANPA hash/token di URL (Sky,
5 Des 2026): /admin/member (daftar user), /admin/broadcast (form kirim
pesan), /admin/stats (ranking repo terpopuler). Ketiganya dilindungi
SESSION COOKIE 7 hari yang sama — login sekali di /admin atau
/admin/login (password + lockout IP seperti di atas), lalu cookie yang
menjaga sesi. URL lama /admin/<token> tetap jalan sebagai pintu masuk:
GET ke sana memverifikasi token, lalu set cookie sesi + redirect 302 ke
/admin/member.

GET /go (atau /api/index.py?go=1): redirect Shopee bertanda tangan,
catat klik di Postgres sebelum mengirim respons 302.
Mode polling lokal tetap jalan lewat `python bot.py`.

POST /admin/<token-64-hex>/broadcast: broadcast sekali-kirim ke semua user
Neon (body JSON {"send_id", "message", "parse_mode": "HTML"}; send_id sama
tidak pernah dikirim dua kali dari awal — tabel `broadcasts`). Kirim yang
terpotong batas 30 detik Vercel bisa DILANJUTKAN: progres ditulis per user
(sent, failed, last_user_id), POST duplikat atas klaim 'sending' berumur
> 35 detik melanjutkan dari posisi terakhir; klaim lama tanpa last_user_id
lanjut dari indeks sent+failed (risiko duplikat maks ~9 user). UI compose-nya ada di
/admin/broadcast (form multipart ke URL itu): textarea + toolbar
format HTML Telegram + preview live + gambar opsional (file upload atau URL;
pesan jadi caption, maks 1024 karakter; file maks 4 MB).

GET /r/<nama-repo>: redirect analitik repo (Sky, 5 Des 2026) — catat 1 click
event di tabel `repo_events` lalu 302 ke URL asli entri. Ranking repo
terpopuler (top 20 sepanjang waktu + top 10 dalam 7 hari, agregat saja —
hanya membaca `repo_events`, tanpa data seed/buatan) tampil di /admin/stats.
Metode v2 sejak 6 Des 2026: filter bot/preview dan dedup; histori tetap digabung.
"""

from __future__ import annotations

import time
_import_started = time.perf_counter()

import asyncio
import hashlib
import hmac
import html
import json
import os
import re
import sys
import threading
import uuid
from datetime import datetime, timezone
from email.parser import BytesParser
from email.policy import default as _email_policy_default
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse, urlsplit
from zoneinfo import ZoneInfo

# bot.py ada di root project; api/ bukan package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bot as bot_module  # noqa: E402
from telegram import Update  # noqa: E402

_application = None
_loop: asyncio.AbstractEventLoop | None = None
_loop_thread: threading.Thread | None = None
_loop_lock = threading.Lock()
_application_lock: asyncio.Lock | None = None
_startup_timings: dict[str, float] = {}


def _get_loop() -> asyncio.AbstractEventLoop:
    """Satu event loop permanen per instance (thread sendiri).

    WAJIB: asyncpg pool + PTB Application terikat ke event loop pembuatnya.
    Kalau tiap request bikin loop baru (asyncio.run), pool dari request
    sebelumnya mati ("Event loop is closed"). Dengan loop permanen ini,
    Application + pool bertahan antar request selama instance warm.
    """
    with _loop_lock:
        return _get_loop_locked()


def _get_loop_locked() -> asyncio.AbstractEventLoop:
    global _loop, _loop_thread
    if _loop is None:
        _loop = asyncio.new_event_loop()

        def _run_loop() -> None:
            asyncio.set_event_loop(_loop)
            assert _loop is not None
            _loop.run_forever()

        _loop_thread = threading.Thread(target=_run_loop, daemon=True, name="bot-loop")
        _loop_thread.start()
    return _loop


def _run(coro):
    """Jalankan coroutine di loop permanen, tunggu hasilnya (max 30 dtk)."""
    loop = _get_loop()
    future = asyncio.run_coroutine_threadsafe(coro, loop)
    return future.result(timeout=30)


def _run_cancellable(coro):
    """Seperti _run, tapi coroutine DIBATALKAN kalau melewati 30 detik.

    Dipakai untuk kirim broadcast: tanpa pembatalan, coroutine yang timeout
    tetap jalan di loop dan bisa mengirim bersamaan dengan resume dari
    POST berikutnya (duplikat). Dengan pembatalan, yang tertinggal hanya
    progres per user yang sudah tersimpan — resume melanjutkan dari sana.
    Sisa risiko: pesan yang sedang terkirim saat dibatalkan mungkin sudah
    sampai tapi progresnya belum tertulis -> maksimal 1 duplikat.
    """
    loop = _get_loop()
    future = asyncio.run_coroutine_threadsafe(coro, loop)
    try:
        return future.result(timeout=30)
    except TimeoutError:
        future.cancel()
        raise


async def _get_application():
    """Application PTB singleton per instance (initialize sekali, dipakai ulang)."""
    global _application, _application_lock
    if _application_lock is None:
        _application_lock = asyncio.Lock()
    if _application is None:
        async with _application_lock:
            if _application is None:
                started = time.perf_counter()
                application = bot_module.build_application()
                build_ms = (time.perf_counter() - started) * 1000
                try:
                    started = time.perf_counter()
                    await application.initialize()
                    telegram_init_ms = (time.perf_counter() - started) * 1000
                    # initialize() tidak memanggil post_init secara otomatis.
                    if application.post_init:
                        await application.post_init(application)
                except Exception:
                    await application.shutdown()
                    await bot_module.post_shutdown(application)
                    raise
                _application = application
                _startup_timings.update(
                    build_application_ms=build_ms,
                    telegram_initialize_ms=telegram_init_ms,
                    **application.bot_data.get("startup_timings", {}),
                )
    return _application


async def _process_update(data: dict[str, Any]) -> None:
    application = await _get_application()
    update = Update.de_json(data, application.bot)
    await application.process_update(update)


def _secret_ok(received: str | None) -> bool:
    expected = bot_module.TELEGRAM_WEBHOOK_SECRET
    if not expected:
        return False
    if not received:
        return False
    return hmac.compare_digest(received, expected)


# --- Admin /admin (read-only, daftar user) ---
# Keamanan: password TIDAK PERNAH tertulis plaintext di mana pun. Yang
# ditanam di kode hanya HASH PBKDF2-HMAC-SHA256-nya (salt + iterasi di bawah).
# Sesi login berupa HMAC atas digest itu, bukan digest itu sendiri — jadi
# nilai cookie maupun isi respons TIDAK PERNAH mengandung password/hash.
#
# Lapisan tambahan (Sky, 2 Des 2026):
#  - Secret path 256-bit: /admin HANYA dilayani di /admin/<token-64-hex>.
#    Yang ditanam di kode hanya SHA-256 hex token itu, bukan tokennya.
#    Tanpa token / token salah -> 404 (tidak bocor bahwa endpoint itu ada).
#  - Rate limit + lockout persist di Neon (tabel admin_login_attempts):
#    5x gagal -> kunci IP 15 menit, dicek SEBELUM verifikasi password.
_ADMIN_PBKDF2_SALT = b"belajar-ai-admin-v1"
_ADMIN_PBKDF2_ITERATIONS = 100000
_ADMIN_PASSWORD_DIGEST = bytes.fromhex(
    "30bd8b81a55d6c2d4a6318c16ed4d19d935bfeff4124a04b92d9ce8a13e07947"
)
_ADMIN_PATH_TOKEN_SHA256 = (
    "5d67d08ec435465418a43c90921e59d47b4cafb0f1e3c432f3f60d9afe3f2e64"
)
_ADMIN_SESSION_LABEL = b"admin-session"
_ADMIN_COOKIE = "admin_session"
_ADMIN_COOKIE_MAX_AGE = 7 * 24 * 3600  # 7 hari
_ADMIN_MAX_ATTEMPTS = 5
_ADMIN_LOCKOUT_MINUTES = 15


def _admin_password_matches(password: str) -> bool:
    """Cek password terhadap digest PBKDF2 yang ditanam di kode."""
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        _ADMIN_PBKDF2_SALT,
        _ADMIN_PBKDF2_ITERATIONS,
    )
    return hmac.compare_digest(digest, _ADMIN_PASSWORD_DIGEST)


def _admin_session_value() -> str:
    """Nilai cookie sesi: HMAC-SHA256(digest, 'admin-session')."""
    return hmac.new(
        _ADMIN_PASSWORD_DIGEST, _ADMIN_SESSION_LABEL, hashlib.sha256
    ).hexdigest()


def _admin_session_valid(value: str | None) -> bool:
    return bool(value) and hmac.compare_digest(value, _admin_session_value())


def _admin_cookie_value(headers) -> str | None:
    raw = headers.get("Cookie") or ""
    for part in raw.split(";"):
        name, _, val = part.strip().partition("=")
        if name == _ADMIN_COOKIE:
            return val.strip() or None
    return None


def _admin_session_cookie_header() -> str:
    """Header Set-Cookie sesi admin: Path=/admin supaya satu cookie
    berlaku untuk /admin/member, /admin/broadcast, dan /admin/stats."""
    return (
        f"{_ADMIN_COOKIE}={_admin_session_value()}; HttpOnly; Secure; "
        f"SameSite=Lax; Path=/admin; Max-Age={_ADMIN_COOKIE_MAX_AGE}"
    )


# Halaman admin bersih (Sky, 5 Des 2026): tanpa hash/token di URL,
# dilindungi cookie sesi yang sama.
_ADMIN_CLEAN_PAGES = ("login", "member", "broadcast", "stats")


def _admin_clean_page(path: str, query: str) -> str | None:
    """Nama halaman admin bersih dari request, atau None.

    Dua bentuk: path langsung /admin/<halaman> (juga /admin = login),
    dan — lewat rewrite Vercel — /api/index.py?admin_page=<halaman>.
    """
    parts = path.split("/")
    if len(parts) == 3 and parts[1] == "admin" and parts[2] in _ADMIN_CLEAN_PAGES:
        return parts[2]
    if path == "/admin":
        return "login"
    if path == "/api/index.py":
        vals = parse_qs(query).get("admin_page") or []
        if vals and vals[0] in _ADMIN_CLEAN_PAGES:
            return vals[0]
    return None


async def _fetch_admin_users() -> list[dict[str, Any]]:
    """Daftar user dari tabel Neon `users` (read-only)."""
    pool = await bot_module.get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT user_id, username, unlocked_at, unlock_expires_at "
            "FROM users ORDER BY unlocked_at DESC"
        )
    return [dict(r) for r in rows]


_REPO_AUTOMATED_UA = re.compile(
    r"bot|crawler|spider|preview|facebookexternalhit", re.IGNORECASE,
)


def _repo_ua_family(user_agent: str) -> str:
    """Keluarga browser saja, tanpa versi atau UA lengkap."""
    ua = user_agent.lower()
    for family, markers in (
        ("edge", ("edg/", "edga/", "edgios/")),
        ("opera", ("opr/", "opera")),
        ("firefox", ("firefox/", "fxios/")),
        ("chrome", ("chrome/", "crios/", "chromium/")),
        ("safari", ("safari/",)),
        ("telegram", ("telegram",)),
    ):
        if any(marker in ua for marker in markers):
            return family
    return "other" if ua.strip() else "empty"


def _repo_click_fingerprint(ip: str, user_agent: str) -> str:
    return hashlib.sha256(
        (ip + "\0" + _repo_ua_family(user_agent)).encode("utf-8")
    ).hexdigest()


async def _repo_events_ensure_table() -> None:
    """Tabel analitik repo (juga dibuat di init_db_pg; pengaman cold start)."""
    pool = await bot_module.get_pool()
    async with pool.acquire() as conn:
        await conn.execute(bot_module._REPO_ANALYTICS_SCHEMA)


async def _fetch_top_repos() -> dict[str, list[dict[str, Any]]]:
    """Ranking repo terpopuler (agregat saja — tanpa riwayat per user).

    all: top 20 sepanjang waktu; week: top 10 dalam 7 hari terakhir.
    """
    await _repo_events_ensure_table()
    pool = await bot_module.get_pool()
    all_query = (
        "SELECT repo_name, "
        "COUNT(*) AS clicks "
        "FROM repo_events WHERE event_type = 'click' GROUP BY repo_name "
        "ORDER BY clicks DESC, repo_name ASC LIMIT 20"
    )
    week_query = (
        "SELECT repo_name, "
        "COUNT(*) AS clicks "
        "FROM repo_events WHERE event_type = 'click' "
        "AND created_at >= now() - interval '7 days' "
        "GROUP BY repo_name "
        "ORDER BY clicks DESC, repo_name ASC LIMIT 10"
    )
    async with pool.acquire() as conn:
        all_rows = await conn.fetch(all_query)
        week_rows = await conn.fetch(week_query)
    return {"all": [dict(r) for r in all_rows], "week": [dict(r) for r in week_rows]}


async def _admin_ensure_attempts_table() -> None:
    """Tabel rate limit (juga dibuat di init_db_pg; ini pengaman cold start)."""
    pool = await bot_module.get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS admin_login_attempts ("
            "ip TEXT PRIMARY KEY, attempts INTEGER NOT NULL DEFAULT 0, "
            "locked_until TIMESTAMPTZ)"
        )


async def _admin_is_locked(ip: str) -> bool:
    """True kalau IP masih dalam masa kunci 15 menit."""
    await _admin_ensure_attempts_table()
    pool = await bot_module.get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT 1 FROM admin_login_attempts WHERE ip = $1 "
            "AND locked_until IS NOT NULL AND locked_until > now()",
            ip,
        )
    return row is not None


async def _admin_record_failure(ip: str) -> None:
    """Login gagal: attempts+1; saat mencapai 5 -> kunci 15 menit, reset ke 0."""
    await _admin_ensure_attempts_table()
    pool = await bot_module.get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO admin_login_attempts (ip, attempts, locked_until) "
            "VALUES ($1, 1, NULL) "
            "ON CONFLICT (ip) DO UPDATE "
            "SET attempts = admin_login_attempts.attempts + 1 "
            "RETURNING attempts",
            ip,
        )
        if row is not None and row["attempts"] >= _ADMIN_MAX_ATTEMPTS:
            await conn.execute(
                "UPDATE admin_login_attempts SET locked_until = "
                f"now() + interval '{_ADMIN_LOCKOUT_MINUTES} minutes', "
                "attempts = 0 WHERE ip = $1",
                ip,
            )


async def _admin_clear_attempts(ip: str) -> None:
    """Login sukses: hapus catatan percobaan IP itu."""
    await _admin_ensure_attempts_table()
    pool = await bot_module.get_pool()
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM admin_login_attempts WHERE ip = $1", ip)


def _admin_path_token_from_path(path: str) -> str | None:
    """Token dari path /admin/<64-hex>; None kalau path bukan bentuk itu."""
    parts = path.split("/")
    if len(parts) == 3 and parts[1] == "admin" and len(parts[2]) == 64:
        token = parts[2]
        if all(c in "0123456789abcdef" for c in token):
            return token
    return None


def _admin_request_token(path: str, query: str) -> str | None:
    """Token admin dari request: dari path /admin/<token>, atau — hanya
    bila path-nya /api/index.py (yaitu lewat rewrite Vercel, yang mengubah
    path yang dilihat fungsi menjadi path tujuan) — dari query
    ?admin_token=<token> yang diteruskan rewrite
    /admin/:token -> /api/index.py?admin_token=:token."""
    token = _admin_path_token_from_path(path)
    if token is not None:
        return token
    if path == "/api/index.py":
        vals = parse_qs(query).get("admin_token") or []
        if vals and len(vals[0]) == 64 and all(
            c in "0123456789abcdef" for c in vals[0]
        ):
            return vals[0]
    return None


def _admin_path_token_valid(token: str | None) -> bool:
    if not token:
        return False
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return hmac.compare_digest(digest, _ADMIN_PATH_TOKEN_SHA256)


# --- Broadcast sekali-kirim (Sky, 5 Des 2026) ---
# POST /admin/<token-64-hex>/broadcast (atau lewat rewrite Vercel
# /admin/:token/broadcast -> /api/index.py?admin_token=:token&broadcast=1):
# kirim SATU pesan ke SEMUA user di tabel Neon `users`, sekali saja per
# send_id (idempotensi via tabel `broadcasts`). Token salah / bukan POST /
# bukan path broadcast -> 404, sama seperti /admin. Tidak ada token/secret
# baru — pakai token path admin yang sudah ada.
_BROADCAST_SEND_DELAY_SECONDS = 0.05
_BROADCAST_STALE_MINUTES = 10
# Umur klaim 'sending' minimum sebelum boleh di-resume (detik): pemilik
# lama pasti sudah mati karena batas Vercel 30 detik; di bawah ini pemilik
# mungkin masih hidup, jadi POST duplikat hanya mengembalikan progres.
_BROADCAST_RESUME_MIN_AGE_SECONDS = 35
_BROADCAST_MAX_SEND_ID_LEN = 128
_BROADCAST_MAX_PHOTO_BYTES = 4 * 1024 * 1024
_BROADCAST_CAPTION_MAX_LEN = 1024


def _admin_broadcast_token(path: str, query: str) -> str | None:
    """Token admin dari rute broadcast, atau None kalau bukan rute itu.

    Dua bentuk: path langsung /admin/<64-hex>/broadcast, dan — lewat rewrite
    Vercel — /api/index.py?admin_token=<token>&broadcast=1.
    """
    parts = path.split("/")
    if (
        len(parts) == 4
        and parts[1] == "admin"
        and parts[3] == "broadcast"
        and len(parts[2]) == 64
        and all(c in "0123456789abcdef" for c in parts[2])
    ):
        return parts[2]
    if path == "/api/index.py":
        vals = parse_qs(query)
        if (vals.get("broadcast") or [""])[0] == "1":
            toks = vals.get("admin_token") or []
            if toks and len(toks[0]) == 64 and all(
                c in "0123456789abcdef" for c in toks[0]
            ):
                return toks[0]
    return None


async def _broadcast_ensure_table() -> None:
    """Tabel idempotensi broadcast (juga dibuat di init_db_pg; ini pengaman
    cold start — pola yang sama dengan tabel admin_login_attempts)."""
    pool = await bot_module.get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS broadcasts ("
            "send_id TEXT PRIMARY KEY, "
            "sent_at TIMESTAMPTZ NOT NULL DEFAULT now(), "
            "total INTEGER NOT NULL DEFAULT 0, "
            "sent INTEGER NOT NULL DEFAULT 0, "
            "failed INTEGER NOT NULL DEFAULT 0, "
            "last_user_id BIGINT NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'sending', "
            "failures JSONB NOT NULL DEFAULT '[]'::jsonb)"
        )
        # Migrasi tabel lama (klaim sebelum 8 Des 2026 tanpa kolom ini):
        # posisi terakhir yang diproses, untuk resume broadcast terpotong.
        await conn.execute(
            "ALTER TABLE broadcasts "
            "ADD COLUMN IF NOT EXISTS last_user_id BIGINT NOT NULL DEFAULT 0"
        )


def _broadcast_result(row: dict[str, Any], *, duplicate: bool) -> dict[str, Any]:
    """Hasil broadcast dari satu baris tabel `broadcasts`."""
    failures = row.get("failures") or []
    if isinstance(failures, str):
        failures = json.loads(failures)
    return {
        "ok": True,
        "send_id": row["send_id"],
        "total": int(row["total"]),
        "sent": int(row["sent"]),
        "failed": int(row["failed"]),
        "failures": list(failures),
        "duplicate": duplicate,
    }


async def _broadcast_send(
    send_id: str, message: str, parse_mode: str,
    photo: bytes | str | None = None,
) -> dict[str, Any]:
    """Kirim satu pesan ke semua user; send_id yang sama tidak pernah
    dikirim dua kali dari awal. Klaim send_id dulu (INSERT ... ON CONFLICT
    DO NOTHING), baru kirim — jadi dua request bersamaan pun hanya satu
    yang mengirim.

    Resume (8 Des 2026): total user sudah 230, loop kirim tidak muat dalam
    batas 30 detik Vercel — pemilik klaim bisa mati di tengah jalan dengan
    status 'sending'. Progres ditulis SETIAP user (sent, failed,
    last_user_id), jadi POST duplikat atas klaim 'sending' yang umurnya
    > 35 detik (pemilik lama pasti sudah mati — batas Vercel 30 detik)
    MELANJUTKAN kirim dari posisi terakhir, bukan dari awal:
      - last_user_id > 0: lanjut dari user berikutnya (ORDER BY user_id).
      - last_user_id = 0 tapi sent+failed > 0 dan total > 0 (klaim kode
        lama, progres tiap 10 user): lanjut dari indeks sent+failed —
        batas bawah jumlah yang sudah diproses, jadi risiko duplikat
        maksimal ~9 user (yang diproses setelah write progres terakhir).
    Klaim 'sending' muda (<= 35 detik) hanya mengembalikan progres —
    pemiliknya mungkin masih hidup. Klaim tanpa info posisi sama sekali
    (last_user_id = 0 dan sent+failed = 0) yang basi (> 10 menit) tetap
    ditandai 'stale' dan TIDAK PERNAH dikirim ulang.
    Resume diklaim atomik (UPDATE sent_at WHERE sent_at = nilai lama):
    dua POST duplikat bersamaan hanya satu yang melanjutkan; yang kalah
    mengembalikan progres. Total ditulis di awal supaya tetap benar walau
    request kehabisan waktu.
    `photo`: bytes (file upload) atau str URL -> send_photo dengan caption;
    None -> send_message seperti biasa.
    """
    await _broadcast_ensure_table()
    pool = await bot_module.get_pool()
    resume: tuple[str, int] | None = None  # ("id", last_user_id) / ("index", skip)
    sent = 0
    failed = 0
    failures: list[dict[str, Any]] = []
    total = 0
    async with pool.acquire() as conn:
        claimed = await conn.fetchrow(
            "INSERT INTO broadcasts (send_id) VALUES ($1) "
            "ON CONFLICT (send_id) DO NOTHING RETURNING send_id",
            send_id,
        )
        if claimed is None:
            row = await conn.fetchrow(
                "SELECT send_id, total, sent, failed, status, failures, "
                "sent_at, last_user_id FROM broadcasts WHERE send_id = $1",
                send_id,
            )
            assert row is not None  # baru saja diklaim request lain
            row = dict(row)
            if row["status"] == "sending":
                age = datetime.now(timezone.utc) - row["sent_at"]
                age_s = age.total_seconds()
                if age_s <= _BROADCAST_RESUME_MIN_AGE_SECONDS:
                    # Pemilik mungkin masih hidup: jangan sentuh kirimannya.
                    return {**_broadcast_result(row, duplicate=True),
                            "status": "sending"}
                stored_failures = row.get("failures") or []
                if isinstance(stored_failures, str):
                    stored_failures = json.loads(stored_failures)
                last_uid = int(row.get("last_user_id") or 0)
                done_count = int(row["sent"]) + int(row["failed"])
                if last_uid > 0:
                    resume = ("id", last_uid)
                elif done_count > 0 and int(row["total"]) > 0:
                    # Klaim kode lama: tanpa last_user_id, posisi =
                    # indeks sent+failed (batas bawah; duplikat maks ~9).
                    resume = ("index", done_count)
                else:
                    # Tanpa info posisi sama sekali: klaim basi -> 'stale',
                    # TIDAK PERNAH kirim ulang.
                    if age_s > _BROADCAST_STALE_MINUTES * 60:
                        row = await conn.fetchrow(
                            "UPDATE broadcasts SET status = 'stale' "
                            "WHERE send_id = $1 "
                            "RETURNING send_id, total, sent, failed, status, failures",
                            send_id,
                        )
                        assert row is not None
                        return {
                            **_broadcast_result(dict(row), duplicate=True),
                            "status": "stale",
                        }
                    return {**_broadcast_result(row, duplicate=True),
                            "status": "sending"}
                # Klaim resume atomik: hanya satu POST duplikat yang
                # melanjutkan; yang kalah mengembalikan progres.
                claimed_resume = await conn.fetchval(
                    "UPDATE broadcasts SET sent_at = now() "
                    "WHERE send_id = $1 AND status = 'sending' "
                    "AND sent_at = $2 RETURNING send_id",
                    send_id,
                    row["sent_at"],
                )
                if claimed_resume is None:
                    fresh = await conn.fetchrow(
                        "SELECT send_id, total, sent, failed, status, "
                        "failures FROM broadcasts WHERE send_id = $1",
                        send_id,
                    )
                    assert fresh is not None
                    return {**_broadcast_result(dict(fresh), duplicate=True),
                            "status": "sending"}
                sent = int(row["sent"])
                failed = int(row["failed"])
                failures = list(stored_failures)
                total = int(row["total"])
            else:
                return _broadcast_result(row, duplicate=True)
    # Kami pemilik klaim ini (baru atau resume): baca semua user, kirim
    # satu per satu dari posisi awal/lanjutan.
    async with pool.acquire() as conn:
        all_rows = await conn.fetch("SELECT user_id FROM users ORDER BY user_id")
    if resume is None:
        rows = all_rows
        total = len(rows)
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE broadcasts SET total = $1 WHERE send_id = $2",
                total,
                send_id,
            )
    elif resume[0] == "id":
        rows = [r for r in all_rows if int(r["user_id"]) > resume[1]]
        if total <= 0:
            total = len(all_rows)
    else:  # ("index", skip) — klaim lama, lewati N user pertama.
        rows = all_rows[resume[1]:]
        if total <= 0:
            total = len(all_rows)
    application = await _get_application()
    for row in rows:
        user_id = int(row["user_id"])
        try:
            if photo is not None:
                await application.bot.send_photo(
                    chat_id=user_id, photo=photo, caption=message,
                    parse_mode=parse_mode,
                )
            else:
                await application.bot.send_message(
                    chat_id=user_id, text=message, parse_mode=parse_mode,
                    disable_web_page_preview=True,
                )
            sent += 1
        except Exception as exc:  # noqa: BLE001 - satu user gagal != batal
            failed += 1
            failures.append({"user_id": user_id, "error": str(exc)[:200]})
        # Progres DB per user (sent, failed, last_user_id) — supaya POST
        # duplikat bisa melanjutkan dari posisi terakhir.
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE broadcasts SET sent = $1, failed = $2, "
                "last_user_id = $3 WHERE send_id = $4",
                sent,
                failed,
                user_id,
                send_id,
            )
        await asyncio.sleep(_BROADCAST_SEND_DELAY_SECONDS)
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE broadcasts SET total = $1, sent = $2, failed = $3, "
            "status = 'done', failures = $4::jsonb WHERE send_id = $5 "
            "RETURNING send_id, total, sent, failed, failures",
            total,
            sent,
            failed,
            json.dumps(failures),
            send_id,
        )
    assert row is not None
    return _broadcast_result(dict(row), duplicate=False)


def _parse_multipart_form(
    raw: bytes, content_type: str
) -> tuple[dict[str, str], dict[str, tuple[str, str, bytes]]]:
    """Parse multipart/form-data (stdlib email, tanpa dependensi baru).

    Kembalikan (fields, files) — files: {name: (filename, content_type,
    bytes)}. Part file kosong (input file tanpa pilihan) tidak masuk files.
    """
    head = (
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n"
    ).encode("utf-8", errors="replace")
    msg = BytesParser(policy=_email_policy_default).parsebytes(head + raw)
    fields: dict[str, str] = {}
    files: dict[str, tuple[str, str, bytes]] = {}
    if not msg.is_multipart():
        return fields, files
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        payload = part.get_payload(decode=True) or b""
        filename = part.get_filename()
        if filename:
            files[name] = (filename, part.get_content_type(), payload)
        else:
            fields[name] = payload.decode("utf-8", errors="replace")
    return fields, files


def _broadcast_photo_url_ok(url: str) -> bool:
    """URL gambar harus http(s) dengan host — selain itu ditolak."""
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


# SkyBOT Mint live stylesheet (verified 2026-12-02).
# Original Syne / Plus Jakarta Sans / IBM Plex Mono Latin WOFF2 faces are
# embedded as data URLs: no remote fonts, images, scripts or stylesheets.
_ADMIN_STYLE = r"""
@font-face {
  font-family: 'IBM Plex Mono';
  font-style: normal;
  font-weight: 400;
  font-display: swap;
  src: url(data:font/woff2;base64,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) format('woff2');
  unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD;
}
@font-face {
  font-family: 'IBM Plex Mono';
  font-style: normal;
  font-weight: 500;
  font-display: swap;
  src: url(data:font/woff2;base64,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) format('woff2');
  unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD;
}
@font-face {
  font-family: 'Plus Jakarta Sans';
  font-style: normal;
  font-weight: 400 700;
  font-display: swap;
  src: url(data:font/woff2;base64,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) format('woff2');
  unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD;
}
@font-face {
  font-family: 'Syne';
  font-style: normal;
  font-weight: 500 800;
  font-display: swap;
  src: url(data:font/woff2;base64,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) format('woff2');
  unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD;
}
:root{--black:#070707;--ink:#0e0e0e;--panel:#141414;--panel-2:#1a1a1a;--line:#2a2a2a;--line-soft:#222;--cream:#f5e6d3;--cream-dim:#cbbba6;--orange:#ff6b1a;--orange-hot:#ff8a3d;--orange-glow:#ff6b1a47;--ok:#3ddc97;--bad:#ff5c5c;--warn:#f0b429;--muted:#8a8075;--radius:14px;--font-display:"Syne", system-ui, sans-serif;--font-body:"Plus Jakarta Sans", system-ui, sans-serif;--font-mono:"IBM Plex Mono", ui-monospace, monospace}*{box-sizing:border-box}html,body{background:var(--black);color:var(--cream);font-family:var(--font-body);min-height:100%;margin:0;padding:0;font-size:15px;line-height:1.5}a{color:var(--orange);text-decoration:none}a:hover{color:var(--orange-hot)}h1,h2,h3{font-family:var(--font-display);letter-spacing:-.02em;margin:0 0 .6em;font-weight:700}button,.btn{font-family:var(--font-body);cursor:pointer;background:var(--orange);color:#120800;border:0;border-radius:999px;padding:10px 18px;font-weight:600;transition:transform .15s,box-shadow .15s,background .15s}button:hover,.btn:hover{background:var(--orange-hot);box-shadow:0 0 0 4px var(--orange-glow)}button:disabled{opacity:.45;cursor:not-allowed;box-shadow:none}button.ghost,.btn.ghost{color:var(--cream);border:1px solid var(--line);background:0 0}button.ghost:hover{border-color:var(--orange);color:var(--orange);box-shadow:none}button.danger{background:var(--bad);color:#fff}input,select,textarea{background:var(--ink);color:var(--cream);border:1px solid var(--line);font:inherit;border-radius:10px;width:100%;padding:10px 12px}input[type=radio],input[type=checkbox]{width:auto;accent-color:var(--orange);flex:none;margin:0;padding:0}input:focus,select:focus,textarea:focus{border-color:var(--orange);box-shadow:0 0 0 3px var(--orange-glow);outline:none}.mono{font-family:var(--font-mono);font-size:12.5px}.muted{color:var(--muted)}.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}.card{background:linear-gradient(180deg, var(--panel) 0%, var(--panel-2) 100%);border:1px solid var(--line);border-radius:var(--radius);margin-bottom:16px;padding:18px 20px;position:relative;overflow:hidden}.card:before{content:"";background:linear-gradient(90deg, transparent, var(--orange-glow), transparent);width:100%;height:1px;position:absolute;inset:0 auto auto 0}.pill{border:1px solid var(--line);color:var(--cream-dim);border-radius:999px;align-items:center;gap:6px;padding:2px 10px;font-size:12px;display:inline-flex}.pill.accent{border-color:var(--orange);color:var(--orange);background:#ff6b1a14}.row{flex-wrap:wrap;align-items:center;gap:10px;display:flex}.grid{grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;display:grid}.kv{background:var(--ink);border:1px solid var(--line-soft);border-radius:10px;padding:10px 12px}.kv b{color:var(--muted);text-transform:uppercase;letter-spacing:.06em;margin-bottom:4px;font-size:11px;font-weight:600;display:block}.err{color:#ffb4b4;background:#2a1010;border:1px solid #5c1f1f;border-radius:10px;margin:8px 0;padding:10px 14px}.notice{color:#f5d9a6;background:#24180c;border:1px solid #5a3a14;border-radius:10px;margin:8px 0;padding:10px 14px}table{border-collapse:collapse;width:100%}th,td{text-align:left;border-bottom:1px solid var(--line-soft);vertical-align:top;padding:10px 8px}th{color:var(--muted);text-transform:uppercase;letter-spacing:.06em;font-size:11px;font-weight:600}.shell-nav{border-bottom:1px solid var(--line);-webkit-backdrop-filter:blur(12px);backdrop-filter:blur(12px);z-index:20;background:#070707d9;align-items:center;gap:8px;padding:12px 20px;display:flex;position:sticky;top:0}.shell-nav .brand{font-family:var(--font-display);color:var(--cream);align-items:center;gap:10px;margin-right:12px;font-weight:800;display:flex}.shell-nav .brand img{border-radius:10px;width:36px;height:36px}.shell-nav .spacer{flex:1}main.app{max-width:1180px;margin:0 auto;padding:24px 20px 60px}.hero{background:radial-gradient(ellipse 80% 50% at 50% -10%, var(--orange-glow), transparent 60%), radial-gradient(ellipse 40% 30% at 90% 80%, #f5e6d30f, transparent), var(--black);place-items:center;min-height:88vh;padding:40px 20px;display:grid}.hero-inner{text-align:center;max-width:920px}.hero h1{margin:16px 0;font-size:clamp(2.6rem,7vw,4.6rem);line-height:1.02}.hero h1 span{color:var(--orange)}.hero .lead{color:var(--cream-dim);max-width:540px;margin:0 auto 28px;font-size:1.15rem}.hero-logo{width:120px;height:120px;box-shadow:0 0 60px var(--orange-glow);border-radius:28px}
.site-footer{padding:18px 16px calc(18px + env(safe-area-inset-bottom));color:var(--muted);flex-wrap:wrap;justify-content:center;gap:8px;font-size:12px;display:flex}
.admin-login{min-height:calc(100svh - 60px)}
.admin-login .hero-inner{width:100%}
.admin-login .lead{margin-bottom:24px}
.login-card{max-width:440px;margin:0 auto;text-align:left}
.login-card label{display:block;color:var(--cream-dim);margin-bottom:8px}
.login-card button{width:100%;margin-top:16px}
.login-card .muted{font-size:12px;margin:14px 0 0}
.shell-nav .brand{margin:0}
.shell-nav .brand span{color:var(--orange)}.admin-nav{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.admin-nav a{text-decoration:none}.admin-nav a.pill:hover{color:var(--orange);border-color:var(--orange)}
.admin-heading{margin-bottom:24px}
.admin-heading h1{margin:12px 0 8px}
.admin-heading p{color:var(--cream-dim);margin:0}
.table-scroll{overflow-x:auto;scrollbar-width:thin;scrollbar-color:var(--orange) var(--line)}
.table-scroll:focus-visible,button:focus-visible{outline:2px solid var(--orange-hot);outline-offset:3px}
.table-scroll table{min-width:760px}
.table-scroll caption{text-align:left;color:var(--cream-dim);padding-bottom:16px}
.table-scroll td{overflow-wrap:anywhere;max-width:280px}
.table-scroll td:first-child{white-space:nowrap}
.table-scroll .date{white-space:nowrap;color:var(--muted)}
.pill.ok{color:var(--ok)}
.pill.muted{color:var(--muted)}
.empty-state{text-align:center;color:var(--muted);padding:32px 8px}
@media(max-width:720px){main.app{padding:14px 12px 24px}.card{border-radius:12px;padding:14px}.hero h1{font-size:2.1rem}.row{gap:8px}input,button{font-size:16px}.shell-nav{padding:12px}.admin-login{padding:32px 16px}}
.bcast-toolbar{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0}
.bcast-toolbar button{padding:6px 12px;border-radius:10px}
.bcast-preview{background:var(--ink);border:1px solid var(--line-soft);border-radius:10px;padding:12px 14px;min-height:48px;margin:10px 0;overflow-wrap:anywhere}
.bcast-preview:empty:before{content:"Preview pesan akan tampil di sini.";color:var(--muted)}
.bcast-counter{font-size:12px;margin:6px 0 0}
.bcast-help{font-size:12px}
#bcast-form label{display:block;color:var(--cream-dim);margin:12px 0 6px}
#bcast-form textarea{min-height:120px}
#bcast-form .bcast-submit{margin-top:16px}
"""


_ADMIN_NAV_ITEMS = (
    ("member", "👥 Member"),
    ("broadcast", "📣 Broadcast"),
    ("stats", "📊 Stats"),
)


def _admin_header(active: str = "") -> str:
    """Header + nav bar admin (link ke 3 halaman bersih)."""
    links = []
    for page, label in _ADMIN_NAV_ITEMS:
        cls = "pill accent" if page == active else "pill"
        links.append(
            f'<a class="{cls}" href="/admin/{page}">{label}</a>'
        )
    return (
        '<header class="shell-nav"><div class="brand">SkyBOT <span>Belajar AI</span>'
        '</div><nav class="admin-nav" aria-label="Admin">' + "".join(links) + '</nav>'
        '<div class="spacer"></div><span class="pill accent">Admin</span></header>'
    )


def _admin_page(title: str, content: str) -> str:
    return (
        '<!doctype html><html lang="id"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="theme-color" content="#070707">'
        f'<title>{html.escape(title)}</title><style>{_ADMIN_STYLE}</style>'
        '</head><body>' + content +
        '<footer class="site-footer">Belajar AI · SkyBOT</footer></body></html>'
    )


def _admin_login_html(admin_path: str, error: bool = False) -> str:
    # An omitted action submits to the current URL, preserving secret-path
    # routing without embedding the admin token in the HTML response.
    msg = '<p class="err" role="alert">Password salah.</p>' if error else ""
    return _admin_page(
        "Admin — Belajar AI",
        '<main class="hero admin-login"><div class="hero-inner">'
        '<p class="pill accent">Belajar AI · Admin</p>'
        '<h1>Admin<br><span>Belajar AI.</span></h1>'
        '<p class="lead">Kelola akses belajar dari satu tempat.</p>'
        '<section class="card login-card" aria-labelledby="login-title">'
        '<h2 id="login-title">Masuk ke admin</h2>'
        '<p class="muted">Gunakan password admin untuk melanjutkan.</p>' + msg +
        '<form method="post">'
        '<label for="admin-password">Password</label>'
        '<input id="admin-password" type="password" name="password" '
        'autocomplete="current-password" required>'
        '<button type="submit">Masuk</button></form>'
        '</section></div></main>',
    )


_ADMIN_TIMEZONE = ZoneInfo("Asia/Makassar")
_ADMIN_MONTHS_ID = (
    "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
)


def _admin_time_wita(value: datetime | None) -> str:
    """Format timestamp untuk tampilan saja; nilai/status asli tetap UTC."""
    if value is None:
        return "—"
    local = value.astimezone(_ADMIN_TIMEZONE)
    return f"{local:%d} {_ADMIN_MONTHS_ID[local.month - 1]} {local:%Y, %H:%M} WITA"


def _admin_list_html(users: list[dict[str, Any]]) -> str:
    """Halaman /admin/member: daftar user saja."""
    now = datetime.now(timezone.utc)
    rows = []
    for u in users:
        expires = u["unlock_expires_at"]
        active = expires is not None and expires > now
        status = "Aktif" if active else "Kadaluarsa"
        status_class = "ok" if active else "muted"
        rows.append(
            '<tr><td class="mono">{}</td><td>{}</td>'
            '<td class="mono date">{}</td><td class="mono date">{}</td>'
            '<td><span class="pill {}">{}</span></td></tr>'.format(
                html.escape(str(u["user_id"])),
                html.escape(str(u["username"] or "—")),
                html.escape(_admin_time_wita(u["unlocked_at"])),
                html.escape(_admin_time_wita(u["unlock_expires_at"])),
                status_class,
                status,
            )
        )
    if not rows:
        rows.append('<tr><td colspan="5" class="empty-state">Belum ada user.</td></tr>')
    return _admin_page(
        "Admin — Daftar User",
        _admin_header("member")
        + '<main class="app"><div class="admin-heading">'
        '<span class="pill accent">Belajar AI · Admin</span>'
        '<h1>Daftar User</h1><p>Daftar akses belajar pengguna Telegram.</p></div>'
        '<section class="card" aria-labelledby="users-title">'
        '<h2 id="users-title">Admin · User</h2>'
        '<div class="table-scroll" role="region" aria-label="Daftar user" tabindex="0">'
        '<table>'
        f'<caption>Total: {len(users)} user</caption>'
        '<thead><tr><th scope="col">User ID</th><th scope="col">Username</th>'
        '<th scope="col">Mulai</th><th scope="col">Berakhir</th>'
        '<th scope="col">Status</th></tr></thead><tbody>'
        + "".join(rows) + '</tbody></table></div></section>'
        + '</main>',
    )


# JS form broadcast: toolbar format, preview live, penghitung karakter,
# konfirmasi sebelum kirim. Tanpa dependensi eksternal.
_ADMIN_BROADCAST_JS = r"""
(function(){
var ta=document.getElementById("bcast-message");
var prev=document.getElementById("bcast-preview");
var count=document.getElementById("bcast-count");
var limit=document.getElementById("bcast-limit");
var photo=document.getElementById("bcast-photo");
var photoUrl=document.getElementById("bcast-photo-url");
var form=document.getElementById("bcast-form");
function hasPhoto(){return (photo.files&&photo.files.length>0)||photoUrl.value.trim()!=="";}
function update(){prev.innerHTML=ta.value;var lim=hasPhoto()?1024:4096;limit.textContent=lim;count.textContent=ta.value.length;}
ta.addEventListener("input",update);
photo.addEventListener("change",update);
photoUrl.addEventListener("input",update);
function wrap(o,c){var s=ta.selectionStart,e=ta.selectionEnd;var sel=ta.value.substring(s,e)||"teks";ta.setRangeText(o+sel+c,s,e,"end");ta.focus();update();}
var btns=document.querySelectorAll("#bcast-form [data-fmt]");
for(var i=0;i<btns.length;i++){btns[i].addEventListener("click",function(){
var f=this.getAttribute("data-fmt");
if(f==="link"){var url=prompt("URL link:","https://");if(!url||url.indexOf('"')!==-1){alert("URL tidak valid.");return;}var s=ta.selectionStart,e=ta.selectionEnd;var sel=ta.value.substring(s,e)||"teks link";ta.setRangeText('<a href="'+url+'">'+sel+"</a>",s,e,"end");ta.focus();update();}
else if(f==="code"){wrap("<code>","</code>");}
else{wrap("<"+f+">","</"+f+">");}
});}
form.addEventListener("submit",function(ev){if(!confirm("Kirim pesan ini ke "+form.getAttribute("data-user-count")+" user?")){ev.preventDefault();}});
update();
})();
"""


def _admin_broadcast_html(user_count: int) -> str:
    """Seksi compose broadcast di halaman /admin/broadcast: form multipart
    + toolbar format HTML Telegram + preview live + gambar opsional.

    Form tidak punya action (submit ke URL halaman saat ini) supaya tidak
    ada URL yang tertulis di HTML — routing membedakan form ini dari login
    lewat halaman + Content-Type multipart.
    """
    return (
        '<section class="card" aria-labelledby="broadcast-title">'
        '<h2 id="broadcast-title">📣 Kirim Pesan ke Semua User</h2>'
        '<p class="muted">Kirim satu pesan ke <b>' + str(user_count) + ' user</b> '
        'Telegram. Pesan dikirim sekali saja per pengiriman.</p>'
        '<form id="bcast-form" method="post" enctype="multipart/form-data" '
        'data-user-count="' + str(user_count) + '">'
        '<label for="bcast-message">Pesan</label>'
        '<div class="row bcast-toolbar" role="toolbar" aria-label="Format teks">'
        '<button type="button" data-fmt="b" title="Tebal"><b>B</b></button>'
        '<button type="button" data-fmt="i" title="Miring"><i>I</i></button>'
        '<button type="button" data-fmt="u" title="Garis bawah"><u>U</u></button>'
        '<button type="button" data-fmt="s" title="Coret"><s>S</s></button>'
        '<button type="button" data-fmt="code" title="Kode"><span class="mono">kode</span></button>'
        '<button type="button" data-fmt="link" title="Link">🔗 Link</button>'
        '</div>'
        '<textarea id="bcast-message" name="message" rows="6" '
        'placeholder="Tulis pesan untuk semua user..."></textarea>'
        '<p class="muted bcast-counter"><span id="bcast-count">0</span> / '
        '<span id="bcast-limit">4096</span> karakter</p>'
        '<p class="muted bcast-help">Format yang didukung Telegram (HTML): '
        '&lt;b&gt; / &lt;strong&gt; tebal, &lt;i&gt; / &lt;em&gt; miring, '
        '&lt;u&gt; / &lt;ins&gt; garis bawah, &lt;s&gt; / &lt;strike&gt; / &lt;del&gt; coret, '
        '&lt;a href="https://..."&gt;teks&lt;/a&gt; link, &lt;code&gt; kode, '
        '&lt;pre&gt; blok kode, &lt;blockquote&gt; kutipan, &lt;tg-spoiler&gt; spoiler. '
        'Untuk menulis &amp;, &lt;, &gt; sebagai teks, pakai &amp;amp;, &amp;lt;, &amp;gt;.</p>'
        '<div class="bcast-preview" id="bcast-preview" aria-label="Preview pesan"></div>'
        '<label for="bcast-photo">Gambar (opsional)</label>'
        '<input id="bcast-photo" type="file" name="photo" accept="image/*">'
        '<label for="bcast-photo-url">atau URL gambar (opsional)</label>'
        '<input id="bcast-photo-url" type="url" name="photo_url" placeholder="https://...">'
        '<p class="muted bcast-help">Kalau ada gambar, pesan jadi caption foto '
        '(maks 1024 karakter). Kalau file dan URL sama-sama diisi, file yang dipakai. '
        'Ukuran file maksimal 4 MB.</p>'
        '<button type="submit" class="bcast-submit">Kirim ke Semua User</button>'
        '</form>'
        '<script>' + _ADMIN_BROADCAST_JS + '</script>'
        '</section>'
    )


def _admin_broadcast_page_html(user_count: int) -> str:
    """Halaman /admin/broadcast: form kirim pesan saja."""
    return _admin_page(
        "Admin — Kirim Pesan",
        _admin_header("broadcast")
        + '<main class="app"><div class="admin-heading">'
        '<span class="pill accent">Belajar AI · Admin</span>'
        '<h1>Kirim Pesan</h1><p>Kirim satu pesan ke semua user Telegram.</p></div>'
        + _admin_broadcast_html(user_count) + '</main>',
    )


def _admin_top_repos_table(rows: list[dict[str, Any]], caption: str) -> str:
    """Satu tabel ranking (peringkat, repo, klik)."""
    body_rows = []
    for rank, row in enumerate(rows, start=1):
        body_rows.append(
            '<tr><td>{}</td><td class="mono">{}</td><td>{}</td></tr>'.format(
                rank,
                html.escape(str(row["repo_name"])),
                int(row["clicks"]),
            )
        )
    if not body_rows:
        body_rows.append('<tr><td colspan="3" class="empty-state">Belum ada data.</td></tr>')
    return (
        '<div class="table-scroll" role="region" aria-label="'
        + html.escape(caption) + '" tabindex="0">'
        '<table>'
        f'<caption>{html.escape(caption)}</caption>'
        '<thead><tr><th scope="col">#</th><th scope="col">Repo</th>'
        '<th scope="col">Klik</th></tr></thead><tbody>'
        + "".join(body_rows) + '</tbody></table></div>'
    )


def _admin_top_repos_html(top: dict[str, list[dict[str, Any]]] | None) -> str:
    """Seksi ranking repo terpopuler (agregat saja).

    Angka di sini HANYA dari tabel `repo_events` (query agregat GROUP BY di
    `_fetch_top_repos`) — tidak ada data seed/buatan di mana pun. Klik
    berasal dari redirect /r/<nama>, setelah filter UA dan dedup v2.
    Histori metode lama tetap digabung, tanpa reset data.
    """
    rows_all = (top or {}).get("all") or []
    rows_week = (top or {}).get("week") or []
    return (
        '<section class="card" aria-labelledby="top-repos-title">'
        '<h2 id="top-repos-title">📊 Repo Terpopuler</h2>'
        '<p class="muted">Repo yang paling sering diklik user. '
        'Hanya angka agregat per repo — tanpa riwayat klik per user.</p>'
        '<p class="muted">Metode v2 sejak 6 Des 2026: klik setelah filter '
        'bot/preview dan dedup 1 detik. Data lama tetap digabung.</p>'
        '<h3>Sepanjang waktu (top 20)</h3>'
        + _admin_top_repos_table(rows_all, "Top 20 sepanjang waktu")
        + '<h3>7 hari terakhir (top 10)</h3>'
        + _admin_top_repos_table(rows_week, "Top 10 dalam 7 hari terakhir")
        + '</section>'
    )


def _admin_stats_page_html(top: dict[str, list[dict[str, Any]]] | None) -> str:
    """Halaman /admin/stats: statistik repo saja."""
    return _admin_page(
        "Admin — Statistik Repo",
        _admin_header("stats")
        + '<main class="app"><div class="admin-heading">'
        '<span class="pill accent">Belajar AI · Admin</span>'
        '<h1>Statistik Repo</h1><p>Repo yang paling sering diklik user.</p></div>'
        + _admin_top_repos_html(top) + '</main>',
    )


def _admin_broadcast_result_html(
    result: dict[str, Any],
    message: str = "",
    photo_url: str = "",
    had_photo_upload: bool = False,
) -> str:
    """Halaman hasil kirim broadcast dari UI admin (tanpa token di mana pun).

    status 'sending' (kirim terpotong timeout 30 detik): halaman progres
    + form LANJUTKAN dengan send_id yang sama. status 'stale': beri tahu
    tidak bisa dilanjutkan otomatis, sarankan broadcast baru. Selain itu
    (selesai): ringkasan akhir seperti sebelumnya.
    """
    failures = result.get("failures") or []
    rows = []
    for f in failures:
        rows.append(
            '<tr><td class="mono">{}</td><td>{}</td></tr>'.format(
                html.escape(str(f.get("user_id", "—"))),
                html.escape(str(f.get("error", ""))[:200]),
            )
        )
    if rows:
        fail_block = (
            '<h3>User yang gagal</h3><div class="table-scroll">'
            '<table><thead><tr><th scope="col">User ID</th>'
            '<th scope="col">Error</th></tr></thead><tbody>'
            + "".join(rows) + '</tbody></table></div>'
        )
    elif result.get("failed"):
        fail_block = '<p class="muted">Detail gagal tidak tersedia.</p>'
    else:
        fail_block = '<p class="ok">Semua user berhasil menerima pesan.</p>'
    summary = (
        '<div class="grid">'
        '<div class="kv"><b>Total user</b>' + str(int(result.get("total", 0))) + '</div>'
        '<div class="kv"><b>Terkirim</b>' + str(int(result.get("sent", 0))) + '</div>'
        '<div class="kv"><b>Gagal</b>' + str(int(result.get("failed", 0))) + '</div>'
        '</div>' + fail_block
    )
    status = result.get("status") or "done"
    if status == "sending":
        # Kirim terpotong: form LANJUTKAN membawa send_id + pesan yang sama
        # (pesan/foto tidak disimpan di server, jadi dikirim ulang lewat
        # hidden field — bukan jalur kirim baru, _broadcast_send yang sama
        # melanjutkan dari posisi terakhir).
        send_id = str(result.get("send_id") or "")
        continue_form = (
            '<form method="post" enctype="multipart/form-data">'
            '<input type="hidden" name="send_id" value="'
            + html.escape(send_id, quote=True) + '">'
            '<input type="hidden" name="message" value="'
            + html.escape(message, quote=True) + '">'
        )
        if photo_url:
            continue_form += (
                '<input type="hidden" name="photo_url" value="'
                + html.escape(photo_url, quote=True) + '">'
            )
        if had_photo_upload:
            continue_form += (
                '<input type="hidden" name="had_photo_upload" value="1">'
                '<label for="bcast-photo-resume">Gambar — lampirkan ulang '
                'untuk melanjutkan</label>'
                '<input id="bcast-photo-resume" type="file" name="photo" '
                'accept="image/*">'
            )
        continue_form += (
            '<button type="submit" class="bcast-submit">'
            'Lanjutkan Pengiriman</button></form>'
        )
        return _admin_page(
            "Admin — Broadcast Berjalan",
            _admin_header("broadcast")
            + '<main class="app"><div class="admin-heading">'
            '<span class="pill accent">Belajar AI · Admin</span>'
            '<h1>Masih Mengirim</h1><p>Pengiriman terpotong batas waktu server — '
            'sebagian sudah terkirim. Tekan Lanjutkan untuk mengirim ke user '
            'berikutnya tanpa duplikat.</p></div>'
            '<section class="card" aria-labelledby="result-title">'
            '<h2 id="result-title">Progres</h2>'
            + summary + continue_form +
            '<p><a class="btn ghost" href="/admin/broadcast">← Kembali ke Broadcast</a></p>'
            '</section></main>',
        )
    if status == "stale":
        return _admin_page(
            "Admin — Broadcast Terhenti",
            _admin_header("broadcast")
            + '<main class="app"><div class="admin-heading">'
            '<span class="pill accent">Belajar AI · Admin</span>'
            '<h1>Tidak Bisa Dilanjutkan</h1><p>Pengiriman ini sudah terlalu lama '
            'terhenti dan tidak bisa dilanjutkan otomatis. Buat broadcast baru '
            'dari halaman Broadcast.</p></div>'
            '<section class="card" aria-labelledby="result-title">'
            '<h2 id="result-title">Ringkasan Terakhir</h2>'
            + summary +
            '<p><a class="btn ghost" href="/admin/broadcast">← Kembali ke Broadcast</a></p>'
            '</section></main>',
        )
    return _admin_page(
        "Admin — Hasil Broadcast",
        _admin_header("broadcast")
        + '<main class="app"><div class="admin-heading">'
        '<span class="pill accent">Belajar AI · Admin</span>'
        '<h1>Hasil Broadcast</h1><p>Pesan sudah dikirim ke semua user.</p></div>'
        '<section class="card" aria-labelledby="result-title">'
        '<h2 id="result-title">Ringkasan</h2>'
        + summary +
        '<p><a class="btn ghost" href="/admin/broadcast">← Kembali ke Broadcast</a></p>'
        '</section></main>',
    )


def _admin_broadcast_error_html(message: str) -> str:
    """Halaman error pengiriman broadcast dari UI admin."""
    return _admin_page(
        "Admin — Gagal Kirim",
        _admin_header("broadcast")
        + '<main class="app"><div class="admin-heading">'
        '<span class="pill accent">Belajar AI · Admin</span>'
        '<h1>Gagal Mengirim</h1></div>'
        '<section class="card"><p class="err" role="alert">'
        + html.escape(message) +
        '</p><p><a class="btn ghost" href="/admin/broadcast">← Kembali ke Broadcast</a></p>'
        '</section></main>',
    )


class handler(BaseHTTPRequestHandler):
    """Handler Vercel Python runtime (BaseHTTPRequestHandler)."""

    protocol_version = "HTTP/1.1"

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(
        self, status: int, body: str, extra_headers: dict[str, str] | None = None
    ) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_redirect(
        self, location: str, extra_headers: dict[str, str] | None = None
    ) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    @staticmethod
    def _route_path(raw_path: str) -> str:
        """Path URL tanpa query string, tanpa trailing slash (kecuali root)."""
        path = urlsplit(raw_path).path.rstrip("/") or "/"
        return path

    def _client_ip(self) -> str:
        """IP client: entri pertama X-Forwarded-For (Vercel edge), else socket."""
        xff = self.headers.get("X-Forwarded-For") or ""
        if xff.strip():
            return xff.split(",")[0].strip()
        return self.client_address[0]

    def _handle_admin_legacy_get(self, token: str) -> None:
        """GET /admin/<token> lama — pintu masuk backward compat.

        Token valid + sesi ada -> set cookie sesi (Path=/admin) + 303 ke
        /admin/member. Token valid tanpa sesi -> form login (seperti dulu).
        """
        admin_path = f"/admin/{token}"
        if _admin_session_valid(_admin_cookie_value(self.headers)):
            self._send_redirect(
                "/admin/member",
                {"Set-Cookie": _admin_session_cookie_header()},
            )
        else:
            self._send_html(200, _admin_login_html(admin_path))

    def _handle_admin_login_get(self) -> None:
        """GET /admin atau /admin/login: form login (atau ke /admin/member
        kalau sesi sudah valid)."""
        if _admin_session_valid(_admin_cookie_value(self.headers)):
            self._send_redirect("/admin/member")
        else:
            self._send_html(200, _admin_login_html("/admin/login"))

    def _handle_admin_member_get(self) -> None:
        """GET /admin/member: daftar user (cookie sesi wajib)."""
        if not _admin_session_valid(_admin_cookie_value(self.headers)):
            self._send_redirect("/admin/login")
            return
        try:
            users = _run(_fetch_admin_users())
        except Exception:  # noqa: BLE001 - jangan bocorkan detail DB
            bot_module.logger.exception("Gagal memuat daftar user admin")
            self._send_html(
                500,
                "<!doctype html><html><body><h1>Terjadi kesalahan.</h1>"
                "</body></html>",
            )
            return
        self._send_html(200, _admin_list_html(users))

    def _handle_admin_broadcast_get(self) -> None:
        """GET /admin/broadcast: form kirim pesan (cookie sesi wajib)."""
        if not _admin_session_valid(_admin_cookie_value(self.headers)):
            self._send_redirect("/admin/login")
            return
        try:
            users = _run(_fetch_admin_users())
        except Exception:  # noqa: BLE001 - jangan bocorkan detail DB
            bot_module.logger.exception("Gagal memuat daftar user admin")
            self._send_html(
                500,
                "<!doctype html><html><body><h1>Terjadi kesalahan.</h1>"
                "</body></html>",
            )
            return
        self._send_html(200, _admin_broadcast_page_html(len(users)))

    def _handle_admin_stats_get(self) -> None:
        """GET /admin/stats: ranking repo (cookie sesi wajib)."""
        if not _admin_session_valid(_admin_cookie_value(self.headers)):
            self._send_redirect("/admin/login")
            return
        try:
            top_repos = _run(_fetch_top_repos())
        except Exception:  # noqa: BLE001 - ranking gagal != halaman admin mati
            bot_module.logger.exception("Gagal memuat ranking repo admin")
            top_repos = None
        self._send_html(200, _admin_stats_page_html(top_repos))

    def _handle_admin_login_post(self, raw: bytes) -> None:
        """POST login password — dipakai /admin/<token> lama, /admin, dan
        /admin/login. Sukses: cookie sesi (Path=/admin) + 303 /admin/member.
        Gagal: 401 form login + pesan generik. Lockout tetap seperti dulu."""
        ip = self._client_ip()
        # 1. Lockout dicek SEBELUM verifikasi password (tanpa bocoran).
        try:
            locked = _run(_admin_is_locked(ip))
        except Exception:  # noqa: BLE001 - DB down = fail closed
            bot_module.logger.exception("Gagal cek lockout admin")
            self._send_html(
                500,
                "<!doctype html><html><body><h1>Terjadi kesalahan.</h1>"
                "</body></html>",
            )
            return
        if locked:
            self._send_html(
                429,
                "<!doctype html><html><body><h1>Terlalu banyak percobaan. "
                "Coba lagi nanti.</h1></body></html>",
            )
            return
        # 2. Verifikasi password (PBKDF2 100000 iterasi, bandingkan digest).
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip()
        password = ""
        if ctype == "application/x-www-form-urlencoded":
            parsed = parse_qs(raw.decode("utf-8", errors="replace"))
            password = (parsed.get("password") or [""])[0]
        if password and _admin_password_matches(password):
            try:
                _run(_admin_clear_attempts(ip))
            except Exception:  # noqa: BLE001 - login tetap jalan
                bot_module.logger.exception("Gagal hapus catatan login admin")
            self._send_redirect(
                "/admin/member",
                {"Set-Cookie": _admin_session_cookie_header()},
            )
        else:
            try:
                _run(_admin_record_failure(ip))
            except Exception:  # noqa: BLE001 - rate limit DB down = fail closed
                # Jangan diam-diam 401: kalau percobaan gagal tidak tercatat,
                # lockout tidak jalan. Gagal keras supaya terlihat di log/live.
                bot_module.logger.exception("Gagal catat percobaan login admin")
                self._send_html(
                    500,
                    "<!doctype html><html><body><h1>Terjadi kesalahan.</h1>"
                    "</body></html>",
                )
                return
            self._send_html(401, _admin_login_html("/admin/login", error=True))

    def _handle_admin_broadcast(self, raw: bytes) -> None:
        """POST /admin/<token>/broadcast: kirim satu pesan ke semua user.

        Body JSON: {"send_id": str, "message": str, "parse_mode": "HTML"}.
        send_id yang sama -> kembalikan hasil lama tanpa kirim ulang.
        """
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._send_json(400, {"ok": False, "error": "invalid json"})
            return
        if not isinstance(data, dict):
            self._send_json(400, {"ok": False, "error": "invalid body"})
            return
        send_id = data.get("send_id")
        message = data.get("message")
        parse_mode = data.get("parse_mode", "HTML")
        if (
            not isinstance(send_id, str)
            or not send_id
            or len(send_id) > _BROADCAST_MAX_SEND_ID_LEN
        ):
            self._send_json(400, {"ok": False, "error": "invalid send_id"})
            return
        if (
            not isinstance(message, str)
            or not message
            or len(message) > bot_module.TELEGRAM_MAX_MESSAGE_LEN
        ):
            self._send_json(400, {"ok": False, "error": "invalid message"})
            return
        if parse_mode != "HTML":
            self._send_json(400, {"ok": False, "error": "invalid parse_mode"})
            return
        photo_url = data.get("photo_url")
        photo: bytes | str | None = None
        if photo_url is not None:
            if not isinstance(photo_url, str) or not _broadcast_photo_url_ok(photo_url):
                self._send_json(400, {"ok": False, "error": "invalid photo_url"})
                return
            photo = photo_url
        if photo is not None and len(message) > _BROADCAST_CAPTION_MAX_LEN:
            self._send_json(
                400, {"ok": False, "error": "message too long for photo caption"}
            )
            return
        try:
            result = _run_cancellable(
                _broadcast_send(send_id, message, parse_mode, photo=photo)
            )
        except Exception:  # noqa: BLE001 - DB/Telegram down = fail closed
            bot_module.logger.exception("Gagal broadcast admin")
            self._send_json(500, {"ok": False, "error": "internal error"})
            return
        self._send_json(200, result)

    def _handle_admin_broadcast_form(self, raw: bytes, content_type: str) -> None:
        """POST form multipart dari UI admin: kirim pesan (+ gambar opsional)
        ke semua user. Hasilnya halaman HTML (bukan JSON).

        Form baru tidak membawa send_id — dibuat server-side (admin-ui-<uuid>)
        supaya tiap pengiriman dari UI selalu sekali-kirim dan tidak bisa
        diduplikasi dari browser. Form LANJUTKAN (dari halaman progres)
        membawa send_id yang sama -> _broadcast_send melanjutkan dari
        posisi terakhir (jalur resume yang sama dengan endpoint JSON),
        bukan kirim ulang. File upload menang atas URL gambar.

        Timeout 30 detik di tengah kirim (230 user) BUKAN error: coroutine
        dibatalkan (progres per user sudah tersimpan), progres diambil dari
        klaim yang sama, dan halaman progres ditampilkan — Sky bisa menekan
        LANJUTKAN tanpa duplikat ke penerima awal.
        """
        fields, files = _parse_multipart_form(raw, content_type)
        message = fields.get("message") or ""
        photo_url = (fields.get("photo_url") or "").strip()
        send_id = (fields.get("send_id") or "").strip()
        had_photo_upload = (fields.get("had_photo_upload") or "").strip() == "1"
        photo: bytes | str | None = None
        photo_file = files.get("photo")
        if photo_file is not None:
            _, ftype, data = photo_file
            if data:
                if not ftype.startswith("image/"):
                    self._send_html(
                        400,
                        _admin_broadcast_error_html("File harus berupa gambar."),
                    )
                    return
                if len(data) > _BROADCAST_MAX_PHOTO_BYTES:
                    self._send_html(
                        400,
                        _admin_broadcast_error_html(
                            "Ukuran gambar maksimal 4 MB."
                        ),
                    )
                    return
                photo = data
        if photo is None and had_photo_upload:
            # Resume kirim berfoto: file tidak tersimpan di server, jadi
            # gambar harus dilampirkan ulang — kalau tidak, penerima
            # berikut akan dapat pesan teks tanpa foto.
            self._send_html(
                400,
                _admin_broadcast_error_html(
                    "Lampirkan ulang gambarnya untuk melanjutkan."
                ),
            )
            return
        if photo is None and photo_url:
            if not _broadcast_photo_url_ok(photo_url):
                self._send_html(
                    400,
                    _admin_broadcast_error_html(
                        "URL gambar harus http(s) yang valid."
                    ),
                )
                return
            photo = photo_url
        max_len = (
            _BROADCAST_CAPTION_MAX_LEN
            if photo is not None
            else bot_module.TELEGRAM_MAX_MESSAGE_LEN
        )
        if not message.strip():
            self._send_html(
                400, _admin_broadcast_error_html("Pesan tidak boleh kosong.")
            )
            return
        if len(message) > max_len:
            self._send_html(
                400,
                _admin_broadcast_error_html(
                    "Pesan terlalu panjang (maks "
                    + ("1024 karakter sebagai caption foto." if photo is not None
                       else "4096 karakter.")
                ),
            )
            return
        if send_id:
            if (
                len(send_id) > _BROADCAST_MAX_SEND_ID_LEN
                or not send_id.startswith("admin-ui-")
            ):
                self._send_html(
                    400,
                    _admin_broadcast_error_html("send_id tidak valid."),
                )
                return
        else:
            send_id = f"admin-ui-{uuid.uuid4().hex}"
        # Foto upload tidak tersimpan di server: halaman progres harus tahu
        # apakah kirim awal memakai file (wajib lampir ulang) atau URL.
        resume_photo_upload = had_photo_upload or isinstance(photo, bytes)
        resume_photo_url = photo_url if isinstance(photo, str) else ""
        try:
            result = _run_cancellable(
                _broadcast_send(send_id, message, "HTML", photo=photo)
            )
        except TimeoutError:
            # Sebagian sudah terkirim; ambil progres tersimpan dari klaim
            # yang sama (umur < 35 detik -> jalur duplikat, cepat) dan
            # tampilkan halaman progres, bukan error.
            bot_module.logger.warning(
                "Broadcast form timeout, tampilkan progres: %s", send_id
            )
            try:
                result = _run(
                    _broadcast_send(send_id, message, "HTML", photo=photo)
                )
            except Exception:  # noqa: BLE001 - DB down = fail closed
                bot_module.logger.exception(
                    "Gagal ambil progres broadcast (form)"
                )
                self._send_html(
                    500, _admin_broadcast_error_html("Terjadi kesalahan.")
                )
                return
            self._send_html(
                200,
                _admin_broadcast_result_html(
                    result,
                    message=message,
                    photo_url=resume_photo_url,
                    had_photo_upload=resume_photo_upload,
                ),
            )
            return
        except Exception:  # noqa: BLE001 - DB/Telegram down = fail closed
            bot_module.logger.exception("Gagal broadcast admin (form)")
            self._send_html(
                500, _admin_broadcast_error_html("Terjadi kesalahan.")
            )
            return
        self._send_html(
            200,
            _admin_broadcast_result_html(
                result,
                message=message,
                photo_url=resume_photo_url,
                had_photo_upload=resume_photo_upload,
            ),
        )

    def _handle_shopee_go(self, query: str, path: str = "") -> None:
        """Redirect pendek /shopee-link<N>/<kode> (dan fallback HMAC lama).

        Jalur kode (baru): query `idx` + `code` (dari rewrite vercel.json) atau
        path /shopee-link<N>/<kode> langsung. Kode dicari di quiz_state; nomor
        link harus cocok dengan brand soal itu. Jalur HMAC (lama): query
        `u` + `b` + `s` — dipertahankan untuk tombol di pesan lama.
        Keduanya mencatat klik dulu, baru 302 ke Shopee; gagal mencatat = 500.
        """
        params = parse_qs(query, keep_blank_values=True)

        user_id: int | None = None
        link_url: str | None = None

        # --- Jalur kode pendek ---
        code = (params.get("code") or [None])[0]
        idx = (params.get("idx") or [None])[0]
        if code is None and path.startswith("/shopee-link"):
            parts = path.strip("/").split("/")
            if len(parts) == 2:
                idx = parts[0][len("shopee-link"):]
                code = parts[1]
        if code is not None:
            if idx is None or not idx.isdigit():
                self._send_html(404, "not found", {"Cache-Control": "no-store"})
                return
            try:
                state = _run(bot_module.resolve_shopee_go_code(code))
            except Exception:  # noqa: BLE001 - DB down = fail closed
                bot_module.logger.exception("Gagal memeriksa kode redirect Shopee")
                self._send_html(500, "coba lagi", {"Cache-Control": "no-store"})
                return
            if (
                state is None
                or bot_module._shopee_link_index(state["brand"]) != int(idx)
            ):
                self._send_html(404, "not found", {"Cache-Control": "no-store"})
                return
            user_id = int(state["user_id"])
            link_url = state["link_url"]
        else:
            # --- Jalur HMAC lama (tombol di pesan lama) ---
            if any(len(params.get(key, [])) != 1 for key in ("u", "b", "s")):
                self._send_html(404, "not found", {"Cache-Control": "no-store"})
                return
            try:
                user_id = int(params["u"][0])
            except ValueError:
                user_id = 0
            brand = params["b"][0]
            if not bot_module.verify_shopee_go_signature(
                user_id, brand, params["s"][0]
            ):
                self._send_html(404, "not found", {"Cache-Control": "no-store"})
                return
            link_url = next(link["url"] for link in bot_module.SHOPEE_LINKS
                            if link["brand"] == brand)
        try:
            _run(bot_module.record_shopee_click(user_id, link_url))
        except Exception:  # noqa: BLE001 - gagal mencatat = jangan redirect
            bot_module.logger.exception("Gagal mencatat klik redirect Shopee")
            self._send_html(500, "coba lagi", {"Cache-Control": "no-store"})
            return
        self.send_response(302)
        self.send_header("Location", link_url)
        # Setiap klik harus mencapai server, termasuk URL yang dipakai ulang.
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _handle_repo_go(self, query: str, path: str = "") -> None:
        """Redirect /r/<nama-repo> (analitik v2, Sky 6 Des 2026).

        Nama dicari di katalog; ketemu -> filter UA + dedup DB -> 302 ke URL
        asli entri. Tidak ketemu -> 404. Gagal mencatat TIDAK menghalangi
        redirect (analitik tidak boleh merusak link), tetapi wajib dicatat
        sebagai ERROR beserta traceback agar kegagalan insert terlihat.
        """
        params = parse_qs(query, keep_blank_values=True)
        name = (params.get("r") or [None])[0]
        if name is None and path.startswith("/r/"):
            parts = path.strip("/").split("/")
            if len(parts) == 2:
                name = unquote(parts[1])
        if not name:
            self._send_html(404, "not found", {"Cache-Control": "no-store"})
            return
        item = bot_module.find_repo_by_name(name)
        if item is None:
            self._send_html(404, "not found", {"Cache-Control": "no-store"})
            return
        user_agent = self.headers.get("User-Agent") or ""
        if _REPO_AUTOMATED_UA.search(user_agent):
            # Jangan tulis UA lengkap, IP, atau fingerprint ke log.
            bot_module.logger.info("Klik repo %s disaring: bot/preview/crawler", item["name"])
        else:
            try:
                _run(bot_module.record_repo_event(
                    item["name"], "click", method="v2",
                    fingerprint=_repo_click_fingerprint(self._client_ip(), user_agent),
                ))
            except Exception:  # noqa: BLE001 - gagal mencatat != link mati
                bot_module.logger.exception("Gagal mencatat klik repo %s", item["name"])
        self.send_response(302)
        self.send_header("Location", item["url"])
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802 - nama wajib BaseHTTPRequestHandler
        split = urlsplit(self.path)
        path = self._route_path(self.path)
        if path.startswith("/shopee-link") or path == "/go" or (
            path == "/api/index.py" and "go" in parse_qs(split.query, keep_blank_values=True)
        ):
            self._handle_shopee_go(split.query, path)
            return
        # Redirect analitik repo: /r/<nama> langsung atau rewrite Vercel
        # /r/:name -> /api/index.py?r=:name.
        if path.startswith("/r/") or path == "/r" or (
            path == "/api/index.py" and "r" in parse_qs(split.query, keep_blank_values=True)
        ):
            self._handle_repo_go(split.query, path)
            return
        # Broadcast hanya lewat POST; GET ke rute broadcast -> 404.
        if _admin_broadcast_token(path, split.query) is not None:
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        # /admin/<token> lama: pintu masuk backward compat — token valid
        # tanpa sesi -> form login; token valid + sesi -> 302 /admin/member.
        # Tanpa token / token salah -> 404 (endpoint tetap tersembunyi).
        token = _admin_request_token(path, split.query)
        if token is not None:
            if _admin_path_token_valid(token):
                self._handle_admin_legacy_get(token)
            else:
                self._send_json(404, {"ok": False, "error": "not found"})
            return
        # Lewat rewrite /admin/:token dengan token yang bukan 64-hex
        # (mis. /admin/xyz): 404, jangan jatuh ke health.
        if path == "/api/index.py" and "admin_token" in parse_qs(split.query):
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        # Halaman admin bersih (tanpa hash/token): /admin, /admin/login,
        # /admin/member, /admin/broadcast, /admin/stats.
        clean_page = _admin_clean_page(path, split.query)
        if clean_page is not None:
            if clean_page == "login":
                self._handle_admin_login_get()
            elif clean_page == "member":
                self._handle_admin_member_get()
            elif clean_page == "broadcast":
                self._handle_admin_broadcast_get()
            elif clean_page == "stats":
                self._handle_admin_stats_get()
            return
        if path in ("/", "/api/index.py", "/health", "/api/health"):
            self._send_json(200, {
                "ok": True, "service": "belajar-ai-bot-webhook",
                "catalog_title": bot_module.CATALOG_TITLE,
                "catalog_repositories": len(bot_module.REPO_INDEX),
                "catalog_categories": len(bot_module.REPO_CATEGORIES),
            })
            return
        self._send_json(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802 - nama wajib BaseHTTPRequestHandler
        # Baca body DULU (wajib, supaya koneksi keep-alive tidak salah parse
        # sisa body sebagai request berikutnya), baru routing/verifikasi.
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b""
        split = urlsplit(self.path)
        path = self._route_path(self.path)

        # Broadcast admin: hanya POST ke /admin/<token>/broadcast, dicek
        # SEBELUM login admin (rute ini juga membawa token di path/query).
        broadcast_token = _admin_broadcast_token(path, split.query)
        if broadcast_token is not None:
            if _admin_path_token_valid(broadcast_token):
                self._handle_admin_broadcast(raw)
            else:
                self._send_json(404, {"ok": False, "error": "not found"})
            return

        # Admin: hanya di path rahasia. Form broadcast dari UI (multipart)
        # dibedakan dari login (urlencoded + password) lewat Content-Type —
        # keduanya POST ke URL halaman admin saat ini, jadi token tidak
        # tertulis di HTML form mana pun.
        token = _admin_request_token(path, split.query)
        if token is not None:
            if not _admin_path_token_valid(token):
                self._send_json(404, {"ok": False, "error": "not found"})
                return
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip()
            if ctype == "multipart/form-data":
                self._handle_admin_broadcast_form(
                    raw, self.headers.get("Content-Type") or ""
                )
                return
            self._handle_admin_login_post(raw)
            return
        # Lewat rewrite /admin/:token dengan token yang bukan 64-hex: 404,
        # jangan sampai diproses sebagai update webhook.
        if path == "/api/index.py" and "admin_token" in parse_qs(split.query):
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        # Halaman admin bersih: login POST di /admin dan /admin/login;
        # form broadcast multipart di /admin/broadcast (cookie sesi wajib).
        clean_page = _admin_clean_page(path, split.query)
        if clean_page is not None:
            if clean_page == "login":
                self._handle_admin_login_post(raw)
                return
            if clean_page == "broadcast":
                if not _admin_session_valid(_admin_cookie_value(self.headers)):
                    self._send_redirect("/admin/login")
                    return
                ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip()
                if ctype == "multipart/form-data":
                    self._handle_admin_broadcast_form(
                        raw, self.headers.get("Content-Type") or ""
                    )
                    return
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        if path not in ("/", "/api/index.py", "/api/telegram/webhook"):
            self._send_json(404, {"ok": False, "error": "not found"})
            return

        # 1. Verifikasi secret webhook Telegram (fail closed).
        if not _secret_ok(self.headers.get("X-Telegram-Bot-Api-Secret-Token")):
            self._send_json(403, {"ok": False, "error": "forbidden"})
            return

        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._send_json(400, {"ok": False, "error": "invalid json"})
            return

        if not isinstance(data, dict) or "update_id" not in data:
            self._send_json(400, {"ok": False, "error": "not a telegram update"})
            return

        # 2. Proses update di loop permanen (DB Neon + handler kuis/skill
        #    sama seperti polling).
        try:
            _run(_process_update(data))
        except Exception as exc:  # noqa: BLE001 - jangan bocorkan detail ke Telegram
            bot_module.logger.exception("Gagal memproses update webhook: %s", exc)
            self._send_json(500, {"ok": False, "error": "internal error"})
            return

        # Authenticated no-op update: measure cold initialization without sending
        # a Telegram message or changing a user's quiz/unlock state.
        if set(data) == {"update_id"}:
            self._send_json(200, {"ok": True, "startup_timings": {
                "python_import_ms": _import_ms, **_startup_timings,
            }})
        else:
            self._send_json(200, {"ok": True})

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - override stdlib
        bot_module.logger.info("%s - %s", self.address_string(), format % args)


_import_ms = (time.perf_counter() - _import_started) * 1000
