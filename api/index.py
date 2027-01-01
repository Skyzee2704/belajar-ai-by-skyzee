"""Vercel serverless function: Telegram webhook untuk BelajarAI_SkyBOT.

POST /api/index.py (atau /api/telegram/webhook via rewrite di vercel.json)
menerima update Telegram, memverifikasi header
`X-Telegram-Bot-Api-Secret-Token` terhadap TELEGRAM_WEBHOOK_SECRET, lalu
memprosesnya via python-telegram-bot Application (initialize sekali per
instance warm, lalu process_update per request).

GET /admin, /admin/login, /admin/member, /admin/broadcast, /admin/stats:
panel admin yang HANYA dapat diakses oleh email admin terverifikasi
(`rizianazubistra27@gmail.com`) melalui sesi login Web (`web_session` cookie
HttpOnly + Secure bertanda tangan HMAC-SHA256 hasil verifikasi Privy Email
OTP, atau header `Authorization: Bearer` JWT ES256 Privy). Tanpa password
admin terpisah dan tanpa token/hash rahasia yang ditanam di kode.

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
import base64
import hashlib
import hmac
import html
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from email.parser import BytesParser
from email.policy import default as _email_policy_default
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse, urlsplit
from zoneinfo import ZoneInfo

# bot.py ada di root project; api/ bukan package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bot as bot_module  # noqa: E402
from telegram import Update  # noqa: E402

try:
    import jwt as _pyjwt  # noqa: E402
except ImportError:  # pragma: no cover - fallback lokal tanpa PyJWT
    _pyjwt = None

_privy_key_cache: tuple[str, float] | None = None
_privy_email_cache: dict[str, tuple[str, float]] = {}
_privy_cache_lock = threading.Lock()
_PRIVY_API_BASE = "https://api.privy.io/v1"
_PRIVY_USER_AGENT = "BelajarAI-Server/1.0"
_WEB_SESSION_COOKIE = "web_session"
_WEB_SESSION_MAX_AGE = 30 * 24 * 3600  # 30 hari


def _web_session_secret() -> bytes | None:
    raw = (
        os.getenv("PRIVY_APP_SECRET")
        or bot_module.TELEGRAM_WEBHOOK_SECRET
        or ""
    ).strip()
    if not raw:
        return None
    return hmac.new(
        raw.encode("utf-8"), b"belajar-ai-web-session-v1", hashlib.sha256
    ).digest()


def _make_web_session_token(email: str) -> str | None:
    key = _web_session_secret()
    if not key:
        return None
    exp = int(time.time()) + _WEB_SESSION_MAX_AGE
    payload = base64.urlsafe_b64encode(f"{email}|{exp}".encode("utf-8")).decode("ascii").rstrip("=")
    sig = hmac.new(key, payload.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def _verify_web_session_cookie(headers: Any) -> str | None:
    key = _web_session_secret()
    if not key or not headers:
        return None
    raw_cookie = headers.get("Cookie") or ""
    token = ""
    for part in raw_cookie.split(";"):
        name, sep, val = part.strip().partition("=")
        if sep and name == _WEB_SESSION_COOKIE:
            token = val.strip()
            break
    if not token or "." not in token:
        return None
    payload, sig = token.rsplit(".", 1)
    expected = hmac.new(key, payload.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        padded = payload + "=" * (-len(payload) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        email_raw, exp_str = decoded.rsplit("|", 1)
        if int(exp_str) <= int(time.time()):
            return None
        return bot_module.normalize_email(email_raw)
    except Exception:  # noqa: BLE001
        return None


def _web_session_cookie_header(email: str) -> str | None:
    token = _make_web_session_token(email)
    if not token:
        return None
    return (
        f"{_WEB_SESSION_COOKIE}={token}; HttpOnly; Secure; "
        f"SameSite=Lax; Path=/; Max-Age={_WEB_SESSION_MAX_AGE}"
    )


def _web_session_clear_header() -> str:
    return (
        f"{_WEB_SESSION_COOKIE}=; HttpOnly; Secure; "
        "SameSite=Lax; Path=/; Max-Age=0"
    )


def _privy_credentials() -> tuple[str, str]:
    app_id = (
        os.getenv("PRIVY_APP_ID") or os.getenv("NEXT_PUBLIC_PRIVY_APP_ID") or ""
    ).strip()
    secret = os.getenv("PRIVY_APP_SECRET", "").strip()
    return app_id, secret


def _privy_api_get(path: str, app_id: str, secret: str) -> dict[str, Any] | None:
    token = base64.b64encode(f"{app_id}:{secret}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        f"{_PRIVY_API_BASE}{path}",
        headers={
            "Authorization": f"Basic {token}",
            "privy-app-id": app_id,
            "Accept": "application/json",
            "User-Agent": _PRIVY_USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, ValueError, OSError):
        bot_module.logger.warning("Gagal memanggil Privy API %s", path)
        return None


def _normalize_pem(raw: str) -> str:
    text = raw.replace("\\n", "\n").strip()
    m = re.match(
        r"-----BEGIN ([A-Z0-9 ]+)-----(.*?)-----END \1-----",
        text,
        flags=re.DOTALL,
    )
    if not m:
        return text
    label = m.group(1)
    body = re.sub(r"\s+", "", m.group(2))
    lines = [body[i : i + 64] for i in range(0, len(body), 64)]
    return f"-----BEGIN {label}-----\n" + "\n".join(lines) + f"\n-----END {label}-----\n"


def _privy_verification_key(app_id: str, secret: str) -> str | None:
    global _privy_key_cache
    env_key = os.getenv("PRIVY_VERIFICATION_KEY", "").strip()
    if env_key:
        return _normalize_pem(env_key)
    now = time.monotonic()
    with _privy_cache_lock:
        if _privy_key_cache and _privy_key_cache[1] > now:
            return _privy_key_cache[0]
    data = _privy_api_get(f"/apps/{app_id}", app_id, secret)
    key = (data or {}).get("verification_key")
    if isinstance(key, str) and key.strip():
        cleaned = _normalize_pem(key)
        with _privy_cache_lock:
            _privy_key_cache = (cleaned, now + 3600)
        return cleaned
    return None


def _privy_user_email(did: str, app_id: str, secret: str) -> str | None:
    now = time.monotonic()
    with _privy_cache_lock:
        cached = _privy_email_cache.get(did)
        if cached and cached[1] > now:
            return cached[0]
    data = _privy_api_get(f"/users/{did}", app_id, secret)
    if not isinstance(data, dict):
        return None
    linked = data.get("linked_accounts") or []
    for acc in linked:
        if isinstance(acc, dict) and acc.get("type") == "email":
            email = bot_module.normalize_email(str(acc.get("address") or ""))
            if email:
                with _privy_cache_lock:
                    _privy_email_cache[did] = (email, now + 600)
                return email
    return None


def _verify_privy_bearer(headers: Any) -> str | None:
    """Verifikasi JWT ES256 Privy di header Authorization dan kembalikan email terverifikasi."""
    app_id, secret = _privy_credentials()
    if not (app_id and secret) or _pyjwt is None:
        return None
    auth_header = (headers.get("Authorization") or "").strip() if headers else ""
    if not auth_header.lower().startswith("bearer "):
        return None
    token = auth_header[7:].strip()
    if not token:
        return None
    key = _privy_verification_key(app_id, secret)
    if not key:
        return None
    try:
        claims = _pyjwt.decode(
            token,
            key,
            algorithms=["ES256"],
            audience=app_id,
            issuer="privy.io",
            leeway=30,
        )
    except Exception:  # noqa: BLE001
        return None
    did = str(claims.get("sub") or "").strip()
    if not did:
        return None
    return _privy_user_email(did, app_id, secret)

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


# --- Admin /admin (member, broadcast, stats) ---
# Keamanan: akses panel admin HANYA diizinkan untuk email admin terdaftar
# (hardcoded) yang terverifikasi lewat cookie sesi web (`web_session` bertanda
# tangan HMAC-SHA256 dari secret server) atau Bearer JWT ES256 Privy.
# Tidak ada password admin terpisah, tidak ada hash/token di source code, dan
# cookie tidak mungkin dipalsukan tanpa secret server (PRIVY_APP_SECRET /
# TELEGRAM_WEBHOOK_SECRET).
_ADMIN_EMAILS: frozenset[str] = frozenset({
    "rizianazubistra27@gmail.com",
})
_ADMIN_MAX_ATTEMPTS = 5
_ADMIN_LOCKOUT_MINUTES = 15


def _admin_authenticated_email(headers: Any) -> str | None:
    """Kembalikan email admin terverifikasi dari cookie web_session / Bearer Privy, atau None."""
    email = _verify_web_session_cookie(headers)
    if email and email in _ADMIN_EMAILS:
        return email
    auth_hdr = (headers.get("Authorization") or "").strip() if headers else ""
    if auth_hdr.lower().startswith("bearer "):
        token = auth_hdr[7:].strip()
        if token:
            privy_email = _verify_privy_access_token(token)
            if privy_email and privy_email in _ADMIN_EMAILS:
                return privy_email
    return None


def _is_admin_request(headers: Any) -> bool:
    return _admin_authenticated_email(headers) is not None


# Halaman admin bersih (Sky, 5 Des 2026): tanpa hash/token di URL,
# dilindungi cookie sesi yang sama.
_ADMIN_CLEAN_PAGES = ("login", "member", "broadcast", "stats", "feedback")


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
    """User gabungan Telegram + web email dari DB asli (read-only).

    Didefinisikan penuh di _fetch_admin_members; wrapper ini menjaga
    pemanggil lama tetap jalan.
    """
    return await _fetch_admin_members()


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
    """Ranking repo terpopuler (agregat saja, tanpa riwayat per user).

    all: top 10 sepanjang waktu; week: top 10 dalam 7 hari terakhir.
    """
    await _repo_events_ensure_table()
    pool = await bot_module.get_pool()
    all_query = (
        "SELECT repo_name, "
        "COUNT(*) AS clicks "
        "FROM repo_events WHERE event_type = 'click' GROUP BY repo_name "
        "ORDER BY clicks DESC, repo_name ASC LIMIT 10"
    )
    async with pool.acquire() as conn:
        all_rows = await conn.fetch(all_query)
        week_rows = await bot_module.weekly_repo_clicks(conn)
    return {"all": [dict(r) for r in all_rows], "week": [dict(r) for r in week_rows]}


async def _fetch_content_stats(
    event_type: str, label_map: dict[str, str], limit: int = 10,
) -> dict[str, Any]:
    """Statistik klik agregat untuk tutorial atau marketplace dari repo_events."""
    await _repo_events_ensure_table()
    pool = await bot_module.get_pool()
    async with pool.acquire() as conn:
        totals = await conn.fetchrow(
            "SELECT COUNT(*) AS total, "
            "COUNT(*) FILTER (WHERE created_at >= now() - interval '7 days') AS week "
            "FROM repo_events WHERE event_type = $1",
            event_type,
        )
        split_rows = await conn.fetch(
            "SELECT COALESCE(source, 'bot') AS source, COUNT(*) AS clicks "
            "FROM repo_events WHERE event_type = $1 GROUP BY source",
            event_type,
        )
        all_rows = await conn.fetch(
            "SELECT repo_name AS item_id, COUNT(*) AS clicks "
            "FROM repo_events WHERE event_type = $1 GROUP BY repo_name "
            "ORDER BY clicks DESC, repo_name ASC LIMIT $2",
            event_type, limit,
        )
        week_rows = await conn.fetch(
            "SELECT repo_name AS item_id, COUNT(*) AS clicks "
            "FROM repo_events WHERE event_type = $1 "
            "AND created_at >= now() - interval '7 days' "
            "GROUP BY repo_name ORDER BY clicks DESC, repo_name ASC LIMIT $2",
            event_type, limit,
        )
    split = {"bot": 0, "miniapp": 0, "web": 0}
    for r in split_rows:
        src = r["source"] if r["source"] in ("miniapp", "web") else "bot"
        split[src] += int(r["clicks"])

    def _map_rows(rows: list[Any]) -> list[dict[str, Any]]:
        out = []
        for r in rows:
            iid = str(r["item_id"])
            out.append({
                "id": iid,
                "label": label_map.get(iid, iid),
                "clicks": int(r["clicks"]),
            })
        return out

    return {
        "total_clicks": int(totals["total"] or 0),
        "clicks_7d": int(totals["week"] or 0),
        "source_split": split,
        "all": _map_rows(all_rows),
        "week": _map_rows(week_rows),
    }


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
    """Jalur token legacy /admin/<64-hex> sudah dinonaktifkan (auth berbasis email)."""
    return False


# --- Broadcast sekali-kirim (Sky, 5 Des 2026) ---
# POST /admin/<token-64-hex>/broadcast (atau lewat rewrite Vercel
# /admin/:token/broadcast -> /api/index.py?admin_token=:token&broadcast=1):
# kirim SATU pesan ke SEMUA user di tabel Neon `users`, sekali saja per
# send_id (idempotensi via tabel `broadcasts`). Token salah / bukan POST /
# bukan path broadcast -> 404, sama seperti /admin. Tidak ada token/secret
# baru — pakai token path admin yang sudah ada.
_BROADCAST_SEND_DELAY_SECONDS = 0.05
_BROADCAST_BATCH_SIZE = 120
_BROADCAST_BATCH_MAX = 200
# 15 pesan paralel per 1.0 detik = tepat 30 pesan per 2 detik (aman di bawah
# limit 30 pesan/detik Telegram, tanpa burst spike, dan 120 user selesai ~8 dtk).
_BROADCAST_WAVE_SIZE = 15
_BROADCAST_WAVE_INTERVAL = 1.0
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
        # Target broadcast (telegram/web/all) + jumlah penerima web tercatat.
        await conn.execute(
            "ALTER TABLE broadcasts ADD COLUMN IF NOT EXISTS target TEXT"
        )
        await conn.execute(
            "ALTER TABLE broadcasts "
            "ADD COLUMN IF NOT EXISTS web_total INTEGER NOT NULL DEFAULT 0"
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
        "target": row.get("target") or "telegram",
        "web_total": int(row.get("web_total") or 0),
        # Penerima web dicatat, TIDAK diemail (belum ada jalur email asli).
        "web_sent": 0,
    }


async def _broadcast_send(
    send_id: str, message: str, parse_mode: str,
    photo: bytes | str | None = None,
    target: str = "telegram",
    batch_size: int | None = None,
) -> dict[str, Any]:
    """Kirim satu pesan ke semua user; send_id yang sama tidak pernah
    dikirim dua kali dari awal. Klaim send_id dulu (INSERT ... ON CONFLICT
    DO NOTHING), baru kirim — jadi dua request bersamaan pun hanya satu
    yang mengirim.

    Jika `batch_size` diisi (mode AJAX progres real-time): tiap panggilan
    mengirim maksimal `batch_size` user (mis. 20) dengan `status='batching'`,
    menyimpan progres ke Neon, lalu langsung mengembalikan JSON progres
    (sent/failed/total/remaining) supaya tidak pernah kena timeout 30 detik
    Vercel dan UI bisa menampilkan counter live (20/1473 -> ... -> 1473/1473).
    """
    if target not in ("telegram", "web", "all"):
        target = "telegram"
    is_batch_mode = isinstance(batch_size, int) and batch_size > 0
    initial_status = "batching" if is_batch_mode else "sending"
    await _broadcast_ensure_table()
    await bot_module.init_db_pg()
    pool = await bot_module.get_pool()
    resume: tuple[str, int] | None = None  # ("id", last_user_id) / ("index", skip)
    sent = 0
    failed = 0
    failures: list[dict[str, Any]] = []
    total = 0
    web_total = 0
    async with pool.acquire() as conn:
        claimed = await conn.fetchrow(
            "INSERT INTO broadcasts (send_id, target, status) VALUES ($1, $2, $3) "
            "ON CONFLICT (send_id) DO NOTHING RETURNING send_id",
            send_id, target, initial_status,
        )
        if claimed is None:
            row = await conn.fetchrow(
                "SELECT send_id, total, sent, failed, status, failures, "
                "sent_at, last_user_id, target, web_total "
                "FROM broadcasts WHERE send_id = $1",
                send_id,
            )
            assert row is not None  # baru saja diklaim request lain
            row = dict(row)
            if is_batch_mode and row["status"] == "batching":
                claimed_batch = await conn.fetchval(
                    "UPDATE broadcasts SET sent_at = now() "
                    "WHERE send_id = $1 AND status = 'batching' "
                    "AND sent_at = $2 RETURNING send_id",
                    send_id,
                    row["sent_at"],
                )
                if claimed_batch is None:
                    return {
                        **_broadcast_result(row, duplicate=True),
                        "status": "sending",
                        "done": int(row["sent"]) + int(row["failed"]),
                        "remaining": max(0, int(row["total"]) - int(row["sent"]) - int(row["failed"])),
                    }
                stored_failures = row.get("failures") or []
                if isinstance(stored_failures, str):
                    stored_failures = json.loads(stored_failures)
                sent = int(row["sent"])
                failed = int(row["failed"])
                failures = list(stored_failures)
                total = int(row["total"])
                web_total = int(row.get("web_total") or 0)
                last_uid = int(row.get("last_user_id") or 0)
                resume = ("id", last_uid) if last_uid > 0 else ("index", sent + failed)
            elif row["status"] == "sending":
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
                    resume = ("index", done_count)
                else:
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
                web_total = int(row.get("web_total") or 0)
            else:
                res = _broadcast_result(row, duplicate=True)
                res["status"] = row.get("status") or "done"
                res["done"] = int(row["sent"]) + int(row["failed"])
                res["remaining"] = 0
                return res
    # Kami pemilik klaim ini (baru atau resume/batch): baca user Telegram.
    if target == "web":
        async with pool.acquire() as conn:
            if resume is None:
                web_total = int(await conn.fetchval(
                    "SELECT COUNT(*) FROM web_users w WHERE "
                    + _EVER_UNLOCKED_WEB_WHERE) or 0)
            row = await conn.fetchrow(
                "UPDATE broadcasts SET total = 0, sent = 0, failed = 0, "
                "web_total = $2, status = 'done', failures = '[]'::jsonb "
                "WHERE send_id = $1 RETURNING send_id, total, sent, failed, "
                "failures, target, web_total",
                send_id,
                web_total,
            )
        assert row is not None
        res = _broadcast_result(dict(row), duplicate=False)
        res["status"] = "done"
        res["done"] = 0
        res["remaining"] = 0
        return res

    # Normalisasi CRLF -> LF (Enter Windows) dan escape `&` polos yang bukan
    # HTML entity supaya Telegram parse_mode=HTML tidak gagal karena "A & B".
    tg_text = re.sub(
        r"&(?!(?:amp|lt|gt|quot|#\d+|#x[0-9a-fA-F]+);)",
        "&amp;",
        message.replace("\r\n", "\n").replace("\r", "\n"),
    ) if parse_mode == "HTML" else message

    if is_batch_mode:
        assert batch_size is not None
        async with pool.acquire() as conn:
            if resume is None and target == "all":
                web_total = int(await conn.fetchval(
                    "SELECT COUNT(*) FROM web_users w WHERE "
                    + _EVER_UNLOCKED_WEB_WHERE) or 0)
                await conn.execute(
                    "UPDATE broadcasts SET web_total = $1 WHERE send_id = $2",
                    web_total, send_id,
                )
            if resume is None:
                total = int(await conn.fetchval(
                    "SELECT COUNT(*) FROM users u WHERE "
                    + _EVER_UNLOCKED_TG_WHERE) or 0)
                await conn.execute(
                    "UPDATE broadcasts SET total = $1 WHERE send_id = $2",
                    total, send_id,
                )
                fetched = await conn.fetch(
                    "SELECT u.user_id FROM users u WHERE "
                    + _EVER_UNLOCKED_TG_WHERE
                    + " ORDER BY u.user_id LIMIT $1",
                    batch_size + 1,
                )
            elif resume[0] == "id":
                if total <= 0:
                    total = int(await conn.fetchval(
                        "SELECT COUNT(*) FROM users u WHERE "
                        + _EVER_UNLOCKED_TG_WHERE) or 0)
                fetched = await conn.fetch(
                    "SELECT u.user_id FROM users u WHERE "
                    + _EVER_UNLOCKED_TG_WHERE
                    + " AND u.user_id > $1 ORDER BY u.user_id LIMIT $2",
                    resume[1], batch_size + 1,
                )
            else:  # ("index", skip)
                if total <= 0:
                    total = int(await conn.fetchval(
                        "SELECT COUNT(*) FROM users u WHERE "
                        + _EVER_UNLOCKED_TG_WHERE) or 0)
                fetched = await conn.fetch(
                    "SELECT u.user_id FROM users u WHERE "
                    + _EVER_UNLOCKED_TG_WHERE
                    + " ORDER BY u.user_id OFFSET $1 LIMIT $2",
                    resume[1], batch_size + 1,
                )

        has_more = len(fetched) > batch_size
        chunk = list(fetched[:batch_size])
        application = await _get_application()
        photo_file_id: str | None = (
            photo
            if isinstance(photo, str) and not photo.startswith(("http://", "https://"))
            else None
        )
        active_photo: bytes | str | None = photo
        last_uid = (
            int(chunk[-1]["user_id"])
            if chunk
            else (resume[1] if resume and resume[0] == "id" else 0)
        )

        async def _send_one(uid: int) -> tuple[int, bool, str | None, str | None]:
            for attempt in range(2):
                try:
                    if active_photo is not None:
                        msg_res = await application.bot.send_photo(
                            chat_id=uid, photo=active_photo, caption=tg_text,
                            parse_mode=parse_mode,
                        )
                        fid = None
                        if getattr(msg_res, "photo", None):
                            fid = msg_res.photo[-1].file_id
                        return uid, True, None, fid
                    await application.bot.send_message(
                        chat_id=uid, text=tg_text, parse_mode=parse_mode,
                        disable_web_page_preview=True,
                    )
                    return uid, True, None, None
                except Exception as exc:  # noqa: BLE001
                    retry_after = getattr(exc, "retry_after", None)
                    if retry_after is not None and attempt == 0:
                        await asyncio.sleep(min(float(retry_after) + 0.2, 5.0))
                        continue
                    return uid, False, str(exc)[:200], None
            return uid, False, "retry_failed", None

        # Kalau ada gambar baru (bytes/URL), kirim 1 user dulu untuk ambil
        # Telegram file_id supaya sisa batch & batch berikutnya tidak upload ulang.
        start_idx = 0
        if active_photo is not None and photo_file_id is None and chunk:
            prime_limit = min(3, len(chunk))
            while start_idx < prime_limit and photo_file_id is None:
                uid, ok_one, err_one, fid = await _send_one(int(chunk[start_idx]["user_id"]))
                start_idx += 1
                if ok_one:
                    sent += 1
                    if fid:
                        photo_file_id = fid
                        active_photo = fid
                else:
                    failed += 1
                    if len(failures) < 100:
                        failures.append({"user_id": uid, "error": err_one or "failed"})

        # Kirim dalam gelombang 15 user per 1.0 detik = tepat 30 pesan per 2 detik.
        remaining_chunk = chunk[start_idx:]
        for wave_idx in range(0, len(remaining_chunk), _BROADCAST_WAVE_SIZE):
            wave_started = time.monotonic()
            wave = remaining_chunk[wave_idx : wave_idx + _BROADCAST_WAVE_SIZE]
            results = await asyncio.gather(*(_send_one(int(r["user_id"])) for r in wave))
            for uid, ok_one, err_one, fid in results:
                if ok_one:
                    sent += 1
                    if fid and not photo_file_id:
                        photo_file_id = fid
                        active_photo = fid
                else:
                    failed += 1
                    if len(failures) < 100:
                        failures.append({"user_id": uid, "error": err_one or "failed"})
            if wave_idx + _BROADCAST_WAVE_SIZE < len(remaining_chunk):
                elapsed = time.monotonic() - wave_started
                wait_s = _BROADCAST_WAVE_INTERVAL - elapsed
                if wait_s > 0:
                    await asyncio.sleep(wait_s)

        done_now = sent + failed
        if has_more:
            total = max(total, done_now + 1)
            remaining_after = max(1, total - done_now)
        else:
            total = max(total, done_now)
            remaining_after = 0
        next_status = "batching" if has_more else "done"
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "UPDATE broadcasts SET total = $1, sent = $2, failed = $3, "
                "last_user_id = $4, status = $5, failures = $6::jsonb, sent_at = now() "
                "WHERE send_id = $7 "
                "RETURNING send_id, total, sent, failed, failures, target, web_total",
                total,
                sent,
                failed,
                last_uid,
                next_status,
                json.dumps(failures),
                send_id,
            )
        assert row is not None
        res = _broadcast_result(dict(row), duplicate=False)
        res["status"] = "sending" if has_more else "done"
        res["done"] = done_now
        res["remaining"] = remaining_after
        if photo_file_id:
            res["photo_file_id"] = photo_file_id
        return res

    async with pool.acquire() as conn:
        if resume is None and target == "all":
            web_total = int(await conn.fetchval(
                "SELECT COUNT(*) FROM web_users w WHERE "
                + _EVER_UNLOCKED_WEB_WHERE) or 0)
            await conn.execute(
                "UPDATE broadcasts SET web_total = $1 WHERE send_id = $2",
                web_total, send_id,
            )
        all_rows = await conn.fetch(
            "SELECT u.user_id FROM users u WHERE " + _EVER_UNLOCKED_TG_WHERE
            + " ORDER BY u.user_id")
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
    else:  # ("index", skip)
        rows = all_rows[resume[1]:]
        if total <= 0:
            total = len(all_rows)
    application = await _get_application()

    for row in rows:
        user_id = int(row["user_id"])
        try:
            if photo is not None:
                await application.bot.send_photo(
                    chat_id=user_id, photo=photo, caption=tg_text,
                    parse_mode=parse_mode,
                )
            else:
                await application.bot.send_message(
                    chat_id=user_id, text=tg_text, parse_mode=parse_mode,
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
            "RETURNING send_id, total, sent, failed, failures, target, web_total",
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


# Shared artwork and layout are served from public/. Keep fonts self-hosted.
_ADMIN_LOGO = "/skyzee-pilot.svg"
_ADMIN_FONTS = r"""
@font-face{font-family:'Instrument Sans Variable';font-style:normal;font-display:swap;font-weight:400 700;src:url(data:font/woff2;base64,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) format('woff2-variations');unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}
@font-face{font-family:'IBM Plex Mono';font-style:normal;font-display:swap;font-weight:400;src:url(data:font/woff2;base64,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) format('woff2');unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}
@font-face{font-family:'IBM Plex Mono';font-style:normal;font-display:swap;font-weight:500;src:url(data:font/woff2;base64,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) format('woff2');unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}
"""


_ADMIN_NAV_ITEMS = (
    ("member", "Pengguna"),
    ("broadcast", "Broadcast"),
    ("stats", "Statistik"),
    ("feedback", "Masukan"),
)


def _admin_header(active: str = "") -> str:
    """Header situs admin: logo Sky + nama, sama seperti web Next.js."""
    return (
        '<header class="site"><div class="header-in">'
        '<a class="logo" href="/"><img src="' + _ADMIN_LOGO + '" alt="Logo Sky, Belajar AI" width="40" height="40">'
        '<span><span class="logo-title">Belajar <b>AI</b></span>'
        '<small>oleh Skyzee</small></span></a>'
        '<div class="spacer"></div><a class="admin-exit" href="/">← Kembali ke katalog</a>'
        '</div></header>'
    )


def _admin_heading(active: str, title: str, lead: str) -> str:
    links = []
    for page, label in _ADMIN_NAV_ITEMS:
        current = ' class="active" aria-current="page"' if page == active else ""
        # Feedback uses its own paged endpoint, outside the three local panels.
        tab = f' data-admin-tab="{page}"' if page != "feedback" else ""
        links.append(
            f'<a{current} href="/admin/{page}"{tab}>'
            '<svg aria-hidden="true" viewBox="0 0 32 32" shape-rendering="crispEdges">'
            f'<use href="/admin-icons.svg#{page}"/></svg>{label}</a>'
        )
    return (
        '<main class="app"><div class="admin-heading">'
        '<div class="admin-tools"><p class="eyebrow">Panel Admin</p>'
        '<button type="button" class="admin-refresh" onclick="location.reload()">'
        '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M20 11a8 8 0 1 0-2 7M20 5v6h-6"/></svg>'
        'Perbarui data</button></div>'
        f'<h1 id="admin-page-title">{title}</h1><p class="lead" id="admin-page-lead">{lead}</p></div>'
        '<nav class="admin-nav" aria-label="Admin"><div class="admin-tabs">'
        + "".join(links)
        + '</div></nav>'
    )


def _admin_feedback_list(entries, older: bool = False) -> str:
    rows = []
    kinds = {"link": "Link rusak", "tutorial": "Permintaan tutorial", "suggestion": "Kritik dan saran"}
    sources = {"web": "Web", "miniapp": "Mini App", "bot": "Telegram"}
    for entry in entries[:30]:
        item = html.escape(entry["item_name"])
        url = html.escape(entry["item_url"])
        context = f'<strong>{item}</strong><br><small style="overflow-wrap:anywhere">{url}</small><br>' if item else ""
        message = html.escape(entry["message"]).replace("\n", "<br>")
        sender = html.escape(entry["sender"].removeprefix("tg:").removeprefix("web:"))
        rows.append(
            "<tr><td>" + _admin_time_wita(entry["created_at"]) + "</td>"
            f'<td>{kinds[entry["kind"]]}</td><td>{sources[entry["source"]]}<br><small>{sender}</small></td>'
            f'<td class="message">{context}{message}</td></tr>'
        )
    if not rows:
        rows.append('<tr><td colspan="4" class="empty-state">Belum ada masukan di halaman ini.</td></tr>')
    links = []
    if older:
        links.append('<a href="/admin/feedback">Masukan terbaru</a>')
    if len(entries) > 30:
        links.append(f'<a href="/admin/feedback?before={entries[29]["id"]}">Masukan lebih lama</a>')
    pager = '<div class="admin-pager">' + " ".join(links) + '</div>' if links else ""
    return ('<section class="table-card feedback"><div class="table-scroll"><table>'
            '<caption>Daftar masukan</caption><thead><tr><th scope="col">Waktu</th><th scope="col">Jenis</th>'
            '<th scope="col">Pengirim</th><th scope="col">Masukan</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table></div>" + pager + "</section>")


def _admin_feedback_page_html(entries, older: bool = False, *, preview: bool = False) -> str:
    return _admin_page(
        "Admin | Masukan",
        _admin_header("feedback")
        + ('<div class="admin-demo">Demo lokal · Masukan pengguna tidak dimuat.</div>' if preview else '')
        + _admin_heading("feedback", "Masukan", "Kritik, saran, dan laporan link rusak dari pengguna.")
        + _admin_feedback_list(entries, older) + "</main>",
    )


def _admin_page(title: str, content: str) -> str:
    return (
        '<!doctype html><html lang="id"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="theme-color" content="#100f0f">'
        '<link rel="icon" type="image/svg+xml" href="' + _ADMIN_LOGO + '">'
        f'<title>{html.escape(title)}</title><style>{_ADMIN_FONTS}</style>'
        '<link rel="stylesheet" href="/admin-v2.css">'
        '</head><body>' + content +
        '<footer class="site-footer">Belajar AI · @BelajarAI_SkyBOT</footer></body></html>'
    )


def _admin_login_html(current_email: str | None = None) -> str:
    """Halaman informasi akses admin (tanpa form password; wajib login email admin)."""
    if current_email:
        card = (
            '<section class="card login-card" aria-labelledby="login-title">'
            '<h2 id="login-title">Akses ditolak</h2>'
            '<p class="err" role="alert">Akun <b>' + html.escape(current_email) + '</b> '
            'tidak memiliki izin untuk mengakses panel admin.</p>'
            '<p class="muted">Masuk menggunakan email admin terdaftar di halaman utama untuk membuka panel ini.</p>'
            '<div style="margin-top:20px"><a class="btn ghost" href="/">← Kembali ke Katalog</a></div>'
            '</section>'
        )
    else:
        card = (
            '<section class="card login-card" aria-labelledby="login-title">'
            '<h2 id="login-title">Login dengan Email Admin</h2>'
            '<p class="muted">Panel admin tidak memakai password terpisah. '
            'Masuk terlebih dahulu dengan email admin terverifikasi di halaman utama, '
            'lalu kembali ke halaman ini.</p>'
            '<div style="margin-top:22px"><a class="btn" href="/">Masuk dengan Email →</a></div>'
            '</section>'
        )
    return _admin_page(
        "Admin | Belajar AI",
        '<main class="login-wrap"><div class="login-inner">'
        '<a class="logo" href="/"><img src="' + _ADMIN_LOGO + '" alt="Logo Sky, Belajar AI" width="52" height="52">'
        '<span><span class="logo-title">Belajar <b>AI</b></span>'
        '<small>oleh Skyzee</small></span></a>'
        '<p class="eyebrow">Panel Admin</p>'
        '<h1>Akses <em>admin</em></h1>'
        '<p class="lead">Kelola akses belajar dari satu tempat.</p>'
        + card
        + '</div></main>',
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


_ADMIN_SEND_ICON = (
    '<svg viewBox="0 0 24 24" aria-hidden="true">'
    '<path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4Z"/></svg>'
)
_ADMIN_MAIL_ICON = (
    '<svg viewBox="0 0 24 24" aria-hidden="true">'
    '<rect x="3" y="5" width="18" height="14" rx="2"/>'
    '<path d="m3 7 9 6 9-6"/></svg>'
)


_ADMIN_USERS_PER_PAGE = 20


def _page_window(current: int, total: int) -> list[int | str]:
    """Nomor halaman ringkas format Sky: dua pertama, titik-titik,
    dua terakhir, halaman aktif di tengah tetap kelihatan.

    Contoh halaman 40 dari 72: [1, 2, "…", 40, "…", 71, 72].
    """
    if total <= 6:
        return list(range(1, total + 1))
    keep = sorted({1, 2, total - 1, total, current}
                  & set(range(1, total + 1)))
    out: list[int | str] = []
    for n in keep:
        if out and isinstance(out[-1], int):
            if n - out[-1] == 2:
                out.append(out[-1] + 1)
            elif n - out[-1] > 2:
                out.append("…")
        out.append(n)
    return out


_ADMIN_MEMBER_LEAD = (
    "Semua pengguna yang pernah lolos kuis. Akses aktif di atas, lalu kedaluwarsa. "
    "Tiap kelompok diurutkan dari aktivitas terbaru."
)


def _admin_list_html(users: list[dict[str, Any]], page: int = 1) -> str:
    """Gunakan panel yang sama untuk halaman lama dan admin terpadu."""
    return _admin_page(
        "Admin | Daftar User",
        _admin_header("member")
        + _admin_heading("member", "Daftar pengguna", _ADMIN_MEMBER_LEAD)
        + _admin_member_panel_html(users, page=page)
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
var targetEl=document.getElementById("bcast-target");
var form=document.getElementById("bcast-form");
var errBox=document.getElementById("bcast-inline-err");
var confirmBg=document.getElementById("bcast-confirm-bg");
var confirmSummary=document.getElementById("bcast-confirm-summary");
var confirmCancel=document.getElementById("bcast-confirm-cancel");
var confirmGo=document.getElementById("bcast-confirm-go");
var linkBg=document.getElementById("bcast-link-bg");
var linkUrlIn=document.getElementById("bcast-link-url");
var linkTextIn=document.getElementById("bcast-link-text");
var linkCancel=document.getElementById("bcast-link-cancel");
var linkInsert=document.getElementById("bcast-link-insert");
var progBg=document.getElementById("bcast-prog-bg");
var progTitle=document.getElementById("bcast-prog-title");
var progSub=document.getElementById("bcast-prog-sub");
var progCount=document.getElementById("bcast-prog-count");
var progPct=document.getElementById("bcast-prog-pct");
var progFill=document.getElementById("bcast-prog-fill");
var progSent=document.getElementById("bcast-prog-sent");
var progFail=document.getElementById("bcast-prog-fail");
var progRem=document.getElementById("bcast-prog-rem");
var progClose=document.getElementById("bcast-prog-close");
var sending=false,savedSel=[0,0];
function fmtNum(n){return Number(n||0).toLocaleString("id-ID");}
function showErr(msg){if(msg){errBox.textContent=msg;errBox.classList.add("show");}else{errBox.textContent="";errBox.classList.remove("show");}}
function hasPhoto(){return (photo.files&&photo.files.length>0)||photoUrl.value.trim()!=="";}
function renderPreview(raw){
var txt=raw.replace(/\r\n/g,"\n");
if(!txt){prev.innerHTML="";return;}
var ALLOWED={B:1,STRONG:1,I:1,EM:1,U:1,INS:1,S:1,STRIKE:1,DEL:1,CODE:1,PRE:1,BLOCKQUOTE:1,"TG-SPOILER":1,A:1};
var doc=new DOMParser().parseFromString("<div>"+txt+"</div>","text/html");
function walk(node){
if(node.nodeType===3){
var frag=document.createDocumentFragment();
var parts=node.nodeValue.split(/(https?:\/\/[^\s<]+)/g);
for(var i=0;i<parts.length;i++){
if(/^https?:\/\//.test(parts[i])){
var clean=parts[i].replace(/[.,;:!?)]+$/,""),trail=parts[i].slice(clean.length);
var a=document.createElement("a");a.href=clean;a.target="_blank";a.rel="noopener noreferrer";a.textContent=clean;
frag.appendChild(a);
if(trail)frag.appendChild(document.createTextNode(trail));
}else if(parts[i]){frag.appendChild(document.createTextNode(parts[i]));}
}
return frag;
}
if(node.nodeType!==1)return document.createDocumentFragment();
var tag=node.tagName.toUpperCase();
if(!ALLOWED[tag]){
var out=document.createDocumentFragment();
for(var c=0;c<node.childNodes.length;c++)out.appendChild(walk(node.childNodes[c]));
return out;
}
var el=document.createElement(tag.toLowerCase());
if(tag==="A"){
var href=(node.getAttribute("href")||"").trim();
if(/^(https?:\/\/|tg:\/\/)/i.test(href)){el.setAttribute("href",href);el.target="_blank";el.rel="noopener noreferrer";}
}
if(tag==="TG-SPOILER"){el.addEventListener("click",function(){this.classList.toggle("revealed");});}
for(var j=0;j<node.childNodes.length;j++)el.appendChild(walk(node.childNodes[j]));
return el;
}
prev.innerHTML="";
var root=doc.body.firstChild;
if(root){for(var k=0;k<root.childNodes.length;k++)prev.appendChild(walk(root.childNodes[k]));}
}
function update(){showErr("");renderPreview(ta.value);var lim=hasPhoto()?1024:4096;limit.textContent=lim;count.textContent=ta.value.length;}
ta.addEventListener("input",update);
photo.addEventListener("change",update);
photoUrl.addEventListener("input",update);
function wrap(o,c,placeholder){
var s=ta.selectionStart,e=ta.selectionEnd;
var sel=ta.value.substring(s,e)||placeholder||"teks";
ta.setRangeText(o+sel+c,s,e,"end");
ta.focus();update();
}
function openLinkModal(){
savedSel=[ta.selectionStart,ta.selectionEnd];
linkUrlIn.value="https://";
linkTextIn.value=ta.value.substring(savedSel[0],savedSel[1])||"";
linkBg.classList.add("open");
setTimeout(function(){linkUrlIn.focus();linkUrlIn.select();},50);
}
linkCancel.addEventListener("click",function(){linkBg.classList.remove("open");ta.focus();});
linkBg.addEventListener("click",function(ev){if(ev.target===linkBg){linkBg.classList.remove("open");ta.focus();}});
linkInsert.addEventListener("click",function(){
var url=linkUrlIn.value.trim();
if(!/^(https?:\/\/|tg:\/\/)/i.test(url)||url.indexOf('"')!==-1){linkUrlIn.focus();return;}
var label=linkTextIn.value.trim()||url;
ta.setRangeText('<a href="'+url+'">'+label+"</a>",savedSel[0],savedSel[1],"end");
linkBg.classList.remove("open");
ta.focus();update();
});
var btns=document.querySelectorAll("#bcast-form [data-fmt]");
for(var i=0;i<btns.length;i++){btns[i].addEventListener("click",function(){
var f=this.getAttribute("data-fmt");
if(f==="link"){openLinkModal();}
else if(f==="code"){wrap("<code>","</code>","kode");}
else if(f==="pre"){wrap("<pre>","</pre>","kode");}
else if(f==="blockquote"){wrap("<blockquote>","</blockquote>","kutipan");}
else if(f==="tg-spoiler"){wrap("<tg-spoiler>","</tg-spoiler>","spoiler");}
else{wrap("<"+f+">","</"+f+">");}
});}
ta.addEventListener("keydown",function(ev){
if(!(ev.ctrlKey||ev.metaKey))return;
var k=ev.key.toLowerCase();
if(k==="b"){ev.preventDefault();wrap("<b>","</b>");}
else if(k==="i"){ev.preventDefault();wrap("<i>","</i>");}
else if(k==="u"){ev.preventDefault();wrap("<u>","</u>");}
else if(k==="k"){ev.preventDefault();openLinkModal();}
});
function setProgress(done,total,sent,failed,isDone,note){
var pct=total>0?Math.min(100,Math.round((done/total)*100)):(isDone?100:0);
progCount.textContent=fmtNum(done)+" / "+fmtNum(total);
progPct.textContent=pct+"%";
progFill.style.width=pct+"%";
progFill.classList.toggle("done",!!isDone);
progSent.textContent="Terkirim: "+fmtNum(sent);
progFail.textContent="Gagal: "+fmtNum(failed);
progRem.textContent="Sisa: "+fmtNum(Math.max(0,total-done));
if(isDone){
progTitle.textContent="Broadcast Selesai";
progSub.innerHTML=note||"Semua penerima telah selesai diproses.";
progClose.style.display="inline-flex";
}else{
progTitle.textContent="Mengirim Broadcast...";
progSub.innerHTML='<span class="bcast-spin"></span>'+(note||"Pengiriman berjalan otomatis per batch. Jangan tutup tab ini.");
progClose.style.display="none";
}
}
async function runBatchBroadcast(){
if(sending)return;
sending=true;
confirmBg.classList.remove("open");
var totalEst=parseInt(form.getAttribute("data-user-count")||"0",10);
var target=targetEl.value||"telegram";
var lastDone=0,lastTot=(target==="web"?0:totalEst),lastSent=0,lastFail=0;
setProgress(lastDone,lastTot,lastSent,lastFail,false,"Menyiapkan pengiriman...");
progBg.classList.add("open");
var sendId="admin-ui-"+Date.now().toString(36)+Math.random().toString(36).slice(2,10);
var cachedFileId="";
var retries=0;
try{
while(true){
var fd=new FormData();
fd.append("send_id",sendId);
fd.append("target",target);
fd.append("message",ta.value);
if(cachedFileId){
fd.append("photo_file_id",cachedFileId);
}else if(photo.files&&photo.files.length>0){
fd.append("photo",photo.files[0]);
}else if(photoUrl.value.trim()){
fd.append("photo_url",photoUrl.value.trim());
}
var res=await fetch("/admin/broadcast",{
method:"POST",
credentials:"same-origin",
headers:{"X-Broadcast-Ajax":"1"},
body:fd
});
var data=await res.json().catch(function(){return null;});
if(!res.ok||!data||data.ok!==true){
if(res.status>=500&&retries<3){
retries+=1;
setProgress(lastDone,lastTot,lastSent,lastFail,false,"Koneksi tersendat, mencoba ulang ("+retries+"/3)...");
await new Promise(function(r){setTimeout(r,1500);});
continue;
}
throw new Error((data&&data.error)||("HTTP "+res.status));
}
retries=0;
if(data.photo_file_id){cachedFileId=data.photo_file_id;}
lastTot=Number(data.total||0);
lastSent=Number(data.sent||0);
lastFail=Number(data.failed||0);
lastDone=Number(data.done!=null?data.done:(lastSent+lastFail));
if(data.status==="done"){
var doneMsg="Selesai! Terkirim ke <b>"+fmtNum(lastSent)+"</b> user Telegram"
+(lastFail?" (<b>"+fmtNum(lastFail)+"</b> gagal)":"")
+(data.web_total?". Penerima web tercatat: <b>"+fmtNum(data.web_total)+"</b>":"")+".";
setProgress(lastTot,lastTot,lastSent,lastFail,true,doneMsg);
break;
}
setProgress(lastDone,lastTot,lastSent,lastFail,false,"Mengirim batch berikutnya... Jangan tutup halaman ini.");
}
}catch(err){
progTitle.textContent="Pengiriman Terhenti";
progSub.textContent="Terjadi kesalahan: "+((err&&err.message)||"gagal menghubungi server");
progClose.style.display="inline-flex";
}finally{
sending=false;
}
}
form.addEventListener("submit",function(ev){
ev.preventDefault();
showErr("");
var msg=ta.value;
var lim=hasPhoto()?1024:4096;
if(!msg.trim()){showErr("Pesan tidak boleh kosong.");ta.focus();return;}
if(msg.length>lim){showErr("Pesan terlalu panjang (maks "+lim+" karakter).");ta.focus();return;}
if(photo.files&&photo.files.length>0){
var f=photo.files[0];
if(!f.type||f.type.indexOf("image/")!==0){showErr("File harus berupa gambar.");return;}
if(f.size>4*1024*1024){showErr("Ukuran gambar maksimal 4 MB.");return;}
}
var targetLabel=targetEl.options[targetEl.selectedIndex].text;
var totalEst=parseInt(form.getAttribute("data-user-count")||"0",10);
if(targetEl.value==="web"){
confirmSummary.innerHTML="Pesan akan dicatat untuk target <b>"+targetLabel+"</b>.";
}else{
confirmSummary.innerHTML="Pesan akan dikirim ke <b>"+targetLabel+"</b> ("+fmtNum(totalEst)+" user Telegram). Pengiriman berjalan otomatis per batch dengan progres langsung.";
}
confirmBg.classList.add("open");
});
confirmCancel.addEventListener("click",function(){confirmBg.classList.remove("open");});
confirmBg.addEventListener("click",function(ev){if(ev.target===confirmBg){confirmBg.classList.remove("open");}});
confirmGo.addEventListener("click",runBatchBroadcast);
progClose.addEventListener("click",function(){if(!sending){progBg.classList.remove("open");}});
document.addEventListener("keydown",function(ev){
if(ev.key==="Escape"&&!sending){confirmBg.classList.remove("open");linkBg.classList.remove("open");progBg.classList.remove("open");}
});
update();
})();
"""


def _admin_broadcast_html(user_count: int, *, preview: bool = False) -> str:
    """Seksi compose broadcast di halaman /admin/broadcast: form multipart
    + toolbar format HTML resmi Telegram + preview live + modal konfirmasi
    web & progress bar batch anti-timeout.
    """
    return (
        '<section class="card" aria-labelledby="broadcast-title">'
        '<h2 id="broadcast-title">Tulis pesan</h2>'
        '<p class="muted">Kirim satu pesan ke <b>' + f"{user_count:,}".replace(",", ".") + ' user</b> '
        'Telegram. Pengiriman dilakukan bertahap. Untuk web, pesan hanya dicatat.</p>'
        '<form id="bcast-form" method="post" enctype="multipart/form-data" '
        'data-user-count="' + str(user_count) + '">'
        '<div class="bcast-compose"><label for="bcast-target">Kirim ke</label>'
        '<select id="bcast-target" name="target">'
        '<option value="telegram">Telegram saja</option>'
        '<option value="all">Semua user (Telegram terkirim, web tercatat)</option>'
        '<option value="web">Web email saja (tercatat, belum diemail)</option>'
        '</select>'
        '<label for="bcast-message">Pesan (Format Resmi Telegram HTML)</label>'
        '<div class="row bcast-toolbar" role="toolbar" aria-label="Format teks Telegram">'
        '<button type="button" data-fmt="b" title="Tebal (Ctrl+B)"><b>B</b></button>'
        '<button type="button" data-fmt="i" title="Miring (Ctrl+I)"><i>I</i></button>'
        '<button type="button" data-fmt="u" title="Garis bawah (Ctrl+U)"><u>U</u></button>'
        '<button type="button" data-fmt="s" title="Coret"><s>S</s></button>'
        '<button type="button" data-fmt="code" title="Kode (tap-to-copy di Telegram)"><span class="mono">kode</span></button>'
        '<button type="button" data-fmt="pre" title="Blok kode"><span class="mono">blok</span></button>'
        '<button type="button" data-fmt="blockquote" title="Kutipan Telegram">Kutipan</button>'
        '<button type="button" data-fmt="tg-spoiler" title="Spoiler Telegram">Spoiler</button>'
        '<button type="button" data-fmt="link" title="Sisipkan Link (Ctrl+K)">Link</button>'
        '</div>'
        '<textarea id="bcast-message" name="message" rows="8" '
        'placeholder="Tulis pesan untuk semua user... (Enter untuk baris baru, Ctrl+B/I/U/K untuk format)"></textarea>'
        '<p class="muted bcast-counter"><span id="bcast-count">0</span> / '
        '<span id="bcast-limit">4096</span> karakter</p>'
        '<details><summary>Panduan format HTML</summary><div class="bcast-guide">'
        '<span>&lt;b&gt;tebal&lt;/b&gt;</span>'
        '<span>&lt;i&gt;miring&lt;/i&gt;</span>'
        '<span>&lt;u&gt;garis bawah&lt;/u&gt;</span>'
        '<span>&lt;s&gt;coret&lt;/s&gt;</span>'
        '<span>&lt;code&gt;salin&lt;/code&gt;</span>'
        '<span>&lt;blockquote&gt;kutipan&lt;/blockquote&gt;</span>'
        '<span>&lt;tg-spoiler&gt;spoiler&lt;/tg-spoiler&gt;</span>'
        '<span>&lt;a href="https://..."&gt;link&lt;/a&gt;</span>'
        '</div></details></div>'
        '<div class="bcast-preview-wrap">'
        '<div class="bcast-preview-label"><span>Pratinjau di Telegram</span><span>Enter &amp; link otomatis aktif</span></div>'
        '<div class="bcast-preview" id="bcast-preview" aria-label="Preview pesan"></div>'
        '<label for="bcast-photo">Gambar (opsional)</label>'
        '<input id="bcast-photo" type="file" name="photo" accept="image/*">'
        '<label for="bcast-photo-url">atau URL gambar (opsional)</label>'
        '<input id="bcast-photo-url" type="url" name="photo_url" placeholder="https://...">'
        '<p class="muted bcast-help">Kalau ada gambar, pesan jadi caption foto '
        '(maks 1024 karakter). Kalau file dan URL sama-sama diisi, file yang dipakai. '
        'Ukuran file maksimal 4 MB.</p></div>'
        '<div id="bcast-inline-err" class="bcast-inline-err" role="alert"></div>'
        + ('<button type="button" class="bcast-submit" disabled>Pengiriman nonaktif di demo</button>'
           if preview else '<button type="submit" class="bcast-submit">Tinjau dan kirim</button>')
        + '</form>'
        '<div id="bcast-confirm-bg" class="bcast-modal-bg" role="dialog" aria-modal="true" aria-labelledby="bcast-confirm-title">'
        '<div class="bcast-modal">'
        '<h3 id="bcast-confirm-title">Konfirmasi Kirim Broadcast</h3>'
        '<p id="bcast-confirm-summary"></p>'
        '<div class="bcast-modal-actions">'
        '<button type="button" id="bcast-confirm-cancel" class="ghost">Batal</button>'
        '<button type="button" id="bcast-confirm-go">Ya, Kirim Sekarang</button>'
        '</div></div></div>'
        '<div id="bcast-link-bg" class="bcast-modal-bg" role="dialog" aria-modal="true" aria-labelledby="bcast-link-title">'
        '<div class="bcast-modal">'
        '<h3 id="bcast-link-title">Sisipkan Link</h3>'
        '<label for="bcast-link-url" style="margin-top:8px">URL</label>'
        '<input id="bcast-link-url" type="url" placeholder="https://...">'
        '<label for="bcast-link-text">Teks yang tampil</label>'
        '<input id="bcast-link-text" type="text" placeholder="Contoh: @SkyzeeReal">'
        '<div class="bcast-modal-actions">'
        '<button type="button" id="bcast-link-cancel" class="ghost">Batal</button>'
        '<button type="button" id="bcast-link-insert">Sisipkan</button>'
        '</div></div></div>'
        '<div id="bcast-prog-bg" class="bcast-modal-bg" role="dialog" aria-modal="true" aria-labelledby="bcast-prog-title">'
        '<div class="bcast-modal">'
        '<h3 id="bcast-prog-title">Mengirim Broadcast...</h3>'
        '<p id="bcast-prog-sub"></p>'
        '<div class="bcast-prog-head">'
        '<span id="bcast-prog-count" class="bcast-prog-count">0 / 0</span>'
        '<span id="bcast-prog-pct" class="bcast-prog-pct">0%</span>'
        '</div>'
        '<div class="bcast-prog-track"><div id="bcast-prog-fill" class="bcast-prog-fill"></div></div>'
        '<div class="bcast-prog-chips">'
        '<span id="bcast-prog-sent" class="bcast-prog-chip ok">Terkirim: 0</span>'
        '<span id="bcast-prog-fail" class="bcast-prog-chip bad">Gagal: 0</span>'
        '<span id="bcast-prog-rem" class="bcast-prog-chip">Sisa: 0</span>'
        '</div>'
        '<div class="bcast-modal-actions">'
        '<button type="button" id="bcast-prog-close" style="display:none">Selesai</button>'
        '</div></div></div>'
        '<script>' + _ADMIN_BROADCAST_JS + '</script>'
        '</section>'
    )


def _admin_broadcast_page_html(user_count: int) -> str:
    """Halaman /admin/broadcast: form kirim pesan saja."""
    return _admin_page(
        "Admin | Kirim Pesan",
        _admin_header("broadcast")
        + _admin_heading(
            "broadcast", "Broadcast",
            "Kirim satu pesan ke semua user Telegram.",
        )
        + _admin_broadcast_html(user_count) + '</main>',
    )


def _admin_ranking_table(
    rows: list[dict[str, Any]], caption: str, col_label: str = "Repo",
    label_key: str = "repo_name",
) -> str:
    """Kartu ranking visual dengan lencana peringkat (#1-#3) + progress bar proporsional."""
    if not rows:
        inner = '<div class="rank-empty">Belum ada data klik tercatat.</div>'
    else:
        max_clicks = max(1, max(int(r["clicks"]) for r in rows))
        items_html = []
        for rank, row in enumerate(rows, start=1):
            val = str(row.get(label_key) or row.get("label") or row.get("repo_name") or "")
            clicks = int(row["clicks"])
            pct = max(5, round((clicks / max_clicks) * 100))
            badge_cls = f" r{rank}" if rank <= 3 else ""
            item_cls = " top1" if rank == 1 else ""
            items_html.append(
                f'<div class="rank-item{item_cls}">'
                '<div class="rank-top">'
                f'<span class="rank-badge{badge_cls}">#{rank}</span>'
                f'<span class="rank-name" title="{html.escape(val, quote=True)}">{html.escape(val)}</span>'
                f'<span class="rank-val">{clicks:,}</span>'.replace(",", ".")
                + '</div>'
                f'<div class="rank-bar"><span style="width:{pct}%"></span></div>'
                '</div>'
            )
        inner = '<div class="rank-list">' + "".join(items_html) + '</div>'
    return (
        '<div class="rank-box">'
        '<div class="rank-box-head">'
        f'<h3>{html.escape(caption)}</h3>'
        f'<span>Top 10 · {html.escape(col_label)}</span>'
        '</div>'
        + inner
        + '</div>'
    )


def _admin_top_repos_table(rows: list[dict[str, Any]], caption: str) -> str:
    return _admin_ranking_table(rows, caption, col_label="Repo", label_key="repo_name")


def _admin_stats_block_html(
    block_id: str,
    title: str,
    subtitle: str,
    col_label: str,
    label_key: str,
    data: dict[str, Any] | None,
    extra_note: str = "",
    show_rankings: bool = True,
    filter_kind: str | None = None,
) -> str:
    def _fmt_n(n: int) -> str:
        return f"{int(n):,}".replace(",", ".")

    rows_all = (data or {}).get("all") or []
    rows_week = (data or {}).get("week") or []
    split = (data or {}).get("source_split") or {}
    total_clicks = int((data or {}).get("total_clicks", 0))
    clicks_7d = int((data or {}).get("clicks_7d", 0))
    split_sum = max(1, sum(int(split.get(k, 0)) for k in ("bot", "miniapp", "web")))
    labels = {"bot": "Bot Telegram", "miniapp": "Mini App", "web": "Web"}

    segs = []
    chips = []
    for k in ("bot", "miniapp", "web"):
        cnt = int(split.get(k, 0))
        pct = round((cnt / split_sum) * 100) if total_clicks > 0 else 0
        if cnt > 0:
            segs.append(f'<div class="src-seg {k}" style="width:{max(2, pct)}%"></div>')
        chips.append(
            f'<span class="src-chip"><i class="{k}"></i>{labels[k]} '
            f'<b>{_fmt_n(cnt)}</b> <span class="pct">({pct}%)</span></span>'
        )

    src_panel = (
        '<div class="src-panel">'
        '<div class="src-panel-top"><span>Distribusi sumber klik</span>'
        f'<span>{html.escape(extra_note) if extra_note else "Agregat real-time"}</span></div>'
        '<div class="src-stack">' + "".join(segs) + '</div>'
        '<div class="src-legend">' + "".join(chips) + '</div>'
        '</div>'
    )
    return (
        f'<section class="stats-block" data-stats-kind="{html.escape(filter_kind or block_id)}" '
        f'aria-labelledby="stats-{html.escape(block_id)}-title">'
        '<div class="stats-block-head">'
        f'<div><h2 id="stats-{html.escape(block_id)}-title">{html.escape(title)}</h2>'
        f'<p>{html.escape(subtitle)}</p></div>'
        '<div class="stats-totals">'
        f'<div class="stats-total-pill"><small>Total Klik</small><b>{_fmt_n(total_clicks)}</b></div>'
        f'<div class="stats-total-pill hot"><small>7 Hari Terakhir</small><b>{_fmt_n(clicks_7d)}</b></div>'
        '</div></div>'
        + src_panel
        + (('<div class="rank-cols">'
            + _admin_ranking_table(rows_week, "Terpopuler 7 Hari", col_label=col_label, label_key=label_key)
            + _admin_ranking_table(rows_all, "Sepanjang waktu", col_label=col_label, label_key=label_key)
            + '</div>') if show_rankings else '')
        + '</section>'
    )


def _admin_top_repos_html(top: dict[str, Any] | None) -> str:
    """Ringkasan klik, distribusi sumber, dan peringkat konten."""
    def _fmt_n(n: int) -> str:
        return f"{int(n):,}".replace(",", ".")

    t_data = (top or {}).get("tutorials") or {}
    m_data = (top or {}).get("marketplaces") or {}
    p_data = (top or {}).get("prompts") or {}
    total_7d = (
        int((top or {}).get("clicks_7d", 0))
        + int(t_data.get("clicks_7d", 0))
        + int(m_data.get("clicks_7d", 0))
        + int(p_data.get("clicks_7d", 0))
    )
    kpi = (
        '<div class="admin-summary stats-summary">'
        '<div class="admin-stat"><b>' + _fmt_n((top or {}).get("total_clicks", 0)) + '</b>'
        '<span>Klik Repo</span></div>'
        '<div class="admin-stat"><b>' + _fmt_n(t_data.get("total_clicks", 0)) + '</b>'
        '<span>Klik Tutorial</span></div>'
        '<div class="admin-stat"><b>' + _fmt_n(m_data.get("total_clicks", 0)) + '</b>'
        '<span>Klik Marketplace</span></div>'
        '<div class="admin-stat"><b>' + _fmt_n(p_data.get("total_clicks", 0)) + '</b>'
        '<span>Klik Prompt AI</span></div>'
        '<div class="admin-stat hot"><b>' + _fmt_n(total_7d) + '</b>'
        '<span>Total 7 Hari</span></div></div>'
    )
    subtabs = (
        '<div class="stats-subtabs" role="group" aria-label="Filter statistik">'
        '<button type="button" class="active" data-stats-filter="all">Semua</button>'
        '<button type="button" data-stats-filter="repo">Repo</button>'
        '<button type="button" data-stats-filter="tutorial">Tutorial</button>'
        '<button type="button" data-stats-filter="marketplace">Marketplace AI</button>'
        '<button type="button" data-stats-filter="prompts">Prompt AI</button>'
        '</div>'
    )
    repo_card = _admin_stats_block_html(
        "repo",
        "Repo Terpopuler",
        "Peringkat 7 hari ini juga tampil di katalog. Klik dihitung saat pengguna membuka tautan sumber.",
        "Repo",
        "repo_name",
        top,
        extra_note="Klik berulang dalam 1 detik dihitung sekali.",
    )
    tut_card = _admin_stats_block_html(
        "tutorial",
        "Tutorial Terpopuler",
        "Tutorial yang paling sering dibuka user di Bot Telegram, Mini App, dan Web.",
        "Tutorial",
        "label",
        t_data,
    )
    mp_card = _admin_stats_block_html(
        "marketplace",
        "Marketplace AI Terpopuler",
        "Platform Marketplace AI yang paling sering diklik user di Bot Telegram, Mini App, dan Web.",
        "Marketplace",
        "label",
        m_data,
    )
    prompt_card = _admin_stats_block_html(
        "prompts", "Klik menu Prompt AI",
        "Dihitung saat pengguna menekan menu Prompt AI di web, Mini App, atau bot Telegram.",
        "", "", p_data, extra_note="Klik berulang dalam 1 detik dihitung sekali.",
        show_rankings=False,
    )
    theme_card = _admin_stats_block_html(
        "prompt-themes", "Tema Prompt AI Terpopuler",
        "Nama tema yang dibuka pengguna. Klik tema dihitung terpisah dari klik menu sejak pelacakan tema aktif.",
        "Tema", "label", (top or {}).get("prompt_themes"),
        extra_note="Perubahan rasio dan durasi tidak dihitung.", filter_kind="prompts",
    )
    return kpi + subtabs + repo_card + tut_card + mp_card + prompt_card + theme_card


def _admin_stats_page_html(top: dict[str, Any] | None) -> str:
    """Halaman /admin/stats standalone."""
    return _admin_page(
        "Admin | Statistik",
        _admin_header("stats")
        + _admin_heading(
            "stats", "Statistik",
            "Ringkasan klik repo, tutorial, Marketplace AI, dan menu Prompt AI.",
        )
        + _admin_top_repos_html(top) + '</main>',
    )


_ADMIN_SPA_JS = r"""
(function(){
var META={
  member:{title:"Daftar pengguna",lead:"Semua pengguna yang pernah lolos kuis. Akses aktif di atas, lalu kedaluwarsa. Tiap kelompok diurutkan dari aktivitas terbaru."},
  broadcast:{title:"Broadcast",lead:"Siapkan pengumuman dan periksa tampilannya sebelum mengirim."},
  stats:{title:"Statistik",lead:"Bandingkan klik repo, tutorial, marketplace, dan menu Prompt AI dari web, Mini App, dan bot."}
};
var hTitle=document.getElementById("admin-page-title");
var hLead=document.getElementById("admin-page-lead");
var tabs=document.querySelectorAll("[data-admin-tab]");
var panels=document.querySelectorAll("[data-panel]");
var memberPanel=document.getElementById("panel-member");
var loadedAt=Date.now(), expiryTimer, refreshing=false;

// Only refresh the member panel so switching tabs never discards a broadcast draft.
async function checkExpiry(){
  clearTimeout(expiryTimer);
  if(refreshing || document.hidden || !memberPanel.classList.contains("active"))return;
  var table=memberPanel.querySelector("[data-next-expiry-ms]");
  if(!table)return;
  var elapsed=Date.now()-loadedAt;
  var delay=Number(table.dataset.nextExpiryMs)-elapsed;
  if(delay>0){
    expiryTimer=setTimeout(checkExpiry,Math.min(delay,2147483647));
    return;
  }
  refreshing=true;
  try{
    var response=await fetch("/admin/member?page="+table.dataset.page,{cache:"no-store"});
    if(!response.ok)throw Error();
    var doc=new DOMParser().parseFromString(await response.text(),"text/html");
    var fresh=doc.getElementById("panel-member");
    if(!fresh)throw Error();
    memberPanel.replaceChildren(...fresh.childNodes);
    loadedAt=Date.now();
    expiryTimer=setTimeout(checkExpiry,0);
  }catch(error){
    expiryTimer=setTimeout(checkExpiry,15000);
  }finally{
    refreshing=false;
  }
}
document.addEventListener("visibilitychange",checkExpiry);
window.addEventListener("pageshow",checkExpiry);
function activate(name){
  if(!META[name])name="member";
  for(var i=0;i<tabs.length;i++){
    var selected=tabs[i].getAttribute("data-admin-tab")===name;
    tabs[i].classList.toggle("active",selected);
    if(selected)tabs[i].setAttribute("aria-current","page");
    else tabs[i].removeAttribute("aria-current");
  }
  for(var j=0;j<panels.length;j++){
    panels[j].classList.toggle("active",panels[j].getAttribute("data-panel")===name);
  }
  if(hTitle)hTitle.textContent=META[name].title;
  if(hLead)hLead.textContent=META[name].lead;
  document.title="Admin | "+META[name].title;
  checkExpiry();
}
var initialTab=document.querySelector("[data-admin-tab].active").dataset.adminTab;
function restoreTab(){
  var legacy=location.hash.slice(1);
  var name=location.pathname.split("/")[2];
  if(Object.hasOwn(META,legacy)){
    name=legacy;
    history.replaceState(null,"","/admin/"+name+(name==="member"?location.search:""));
  }
  activate(Object.hasOwn(META,name)?name:initialTab);
}
for(var i=0;i<tabs.length;i++){
  tabs[i].addEventListener("click",function(ev){
    if(ev.button!==0||ev.metaKey||ev.ctrlKey||ev.shiftKey||ev.altKey)return;
    ev.preventDefault();
    if(location.pathname!==this.pathname)history.pushState(null,"",this.href);
    activate(this.dataset.adminTab);
  });
}
window.addEventListener("popstate",restoreTab);
window.addEventListener("hashchange",restoreTab);
restoreTab();

var sBtns=document.querySelectorAll("[data-stats-filter]");
var sBlocks=document.querySelectorAll("[data-stats-kind]");
for(var k=0;k<sBtns.length;k++){
  sBtns[k].setAttribute("aria-pressed",sBtns[k].classList.contains("active"));
  sBtns[k].addEventListener("click",function(){
    var f=this.getAttribute("data-stats-filter");
    for(var a=0;a<sBtns.length;a++){
      sBtns[a].classList.toggle("active",sBtns[a]===this);
      sBtns[a].setAttribute("aria-pressed",sBtns[a]===this);
    }
    for(var b=0;b<sBlocks.length;b++){
      var kind=sBlocks[b].getAttribute("data-stats-kind");
      sBlocks[b].classList.toggle("hidden",f!=="all"&&kind!==f);
    }
  });
}
})();
"""


def _admin_member_panel_html(users: list[dict[str, Any]], page: int = 1) -> str:
    """Kelompokkan semua peserta yang lolos kuis sebelum membagi halaman."""
    now = datetime.now(timezone.utc)
    summary_counts = _members_summary(users, now)
    users = _members_active_first(users, now)
    active_count = summary_counts["active"]
    refresh_attrs = ""
    if active_count:
        next_expiry = min(u["unlock_expires_at"] for u in users[:active_count])
        delay_ms = max(1, int((next_expiry - now).total_seconds() * 1000))
        refresh_attrs = f' data-next-expiry-ms="{delay_ms}"'
    pages = max(1, (len(users) + _ADMIN_USERS_PER_PAGE - 1) // _ADMIN_USERS_PER_PAGE)
    page = min(max(1, page), pages)
    page_users = users[(page - 1) * _ADMIN_USERS_PER_PAGE: page * _ADMIN_USERS_PER_PAGE]
    rows = []
    for u in page_users:
        active = _member_is_active(u, now)
        if u.get("source") == "web":
            member_label = str(u.get("email") or "")
            member_small = "Web email"
            ava_cls = "member-ava web"
            ava_icon = _ADMIN_MAIL_ICON
            source_badge = '<span class="source-badge web">' + _ADMIN_MAIL_ICON + 'Web email</span>'
        else:
            username = str(u["username"] or "")
            member_label = "@" + username if username else "Tanpa username"
            member_small = "ID " + str(u["user_id"])
            ava_cls = "member-ava"
            ava_icon = _ADMIN_SEND_ICON
            source_badge = '<span class="source-badge telegram">' + _ADMIN_SEND_ICON + 'Telegram</span>'
        rows.append(
            '<tr><td><div class="member-id">'
            '<span class="' + ava_cls + '">' + ava_icon + '</span>'
            '<span><span class="mono">{}</span>'
            '<small>{}</small></span></div></td>'
            '<td>{}</td>'
            '<td><span class="status-badge{}"><span class="dot"></span>{}</span></td>'
            '<td class="mono date">{}</td><td class="mono date">{}</td></tr>'.format(
                html.escape(member_label),
                html.escape(member_small),
                source_badge,
                " on" if active else "",
                "Aktif" if active else "Kedaluwarsa",
                html.escape(_admin_time_wita(u.get("last_active_at", u["unlocked_at"]))),
                html.escape(_admin_time_wita(u["unlock_expires_at"])),
            )
        )
    if not rows:
        rows.append('<tr><td colspan="5" class="empty-state">Belum ada pengguna yang lolos kuis.</td></tr>')
    if pages > 1:
        def _pager_link(n: int, label: str, cls: str = "") -> str:
            return f'<a class="{cls}" href="/admin/member?page={n}">{label}</a>'
        nums = "".join(
            '<span class="pager-ellipsis" aria-hidden="true">…</span>'
            if n == "…" else
            _pager_link(n, str(n), "current" if n == page else "")
            for n in _page_window(page, pages)
        )
        prev_link = (_pager_link(page - 1, "Sebelumnya") if page > 1
                     else '<a class="disabled" aria-disabled="true">Sebelumnya</a>')
        next_link = (_pager_link(page + 1, "Berikutnya") if page < pages
                     else '<a class="disabled" aria-disabled="true">Berikutnya</a>')
        first = (page - 1) * _ADMIN_USERS_PER_PAGE + 1 if users else 0
        last = min(page * _ADMIN_USERS_PER_PAGE, len(users))
        pager = (
            '<div class="admin-pager"><span>Menampilkan '
            f'{first} sampai {last} dari {len(users)} user</span>'
            f'<span class="pager-btns">{prev_link}{nums}{next_link}</span>'
            f'<span class="mono">Halaman {page} dari {pages}</span></div>'
        )
    else:
        pager = ""

    def _fmt_num(n: int) -> str:
        return f"{n:,}".replace(",", ".")

    summary = (
        '<div class="admin-summary">'
        '<div class="admin-stat"><b>' + _fmt_num(summary_counts["total"]) + '</b>'
        '<span>Total pengguna</span></div>'
        '<div class="admin-stat"><b>' + _fmt_num(summary_counts["telegram"]) + '</b>'
        '<span>Dari Telegram</span></div>'
        '<div class="admin-stat"><b>' + _fmt_num(summary_counts["web"]) + '</b>'
        '<span>Dari web</span></div>'
        '<div class="admin-stat hot"><b>' + _fmt_num(active_count) + '</b>'
        '<span>Akses aktif</span></div></div>'
    )
    return (
        summary
        + '<section class="table-card" aria-labelledby="users-title">'
        '<h2 id="users-title" hidden>Admin User</h2>'
        '<div class="table-scroll" role="region" aria-label="Daftar user" tabindex="0">'
        f'<table data-page="{page}"{refresh_attrs}>'
        f'<caption>Semua pengguna ({_fmt_num(len(users))})</caption>'
        '<thead><tr><th scope="col">User</th><th scope="col">Sumber</th>'
        '<th scope="col">Status akses</th><th scope="col" aria-sort="descending">Terakhir aktif ↓</th>'
        '<th scope="col">Berakhir</th></tr></thead><tbody>'
        + "".join(rows) + '</tbody></table></div>' + pager + '</section>'
    )


def _admin_spa_html(
    users: list[dict[str, Any]],
    stats: dict[str, Any] | None,
    initial_tab: str = "member",
    page: int = 1,
    *, preview: bool = False,
) -> str:
    """Satu halaman admin terpadu (member, broadcast, stats) tanpa reload pindah tab."""
    if initial_tab not in ("member", "broadcast", "stats"):
        initial_tab = "member"
    headings = {
        "member": (
            "Daftar pengguna",
            _ADMIN_MEMBER_LEAD,
        ),
        "broadcast": (
            "Broadcast",
            "Siapkan pengumuman dan periksa tampilannya sebelum mengirim.",
        ),
        "stats": (
            "Statistik",
            "Bandingkan klik repo, tutorial, marketplace, dan menu Prompt AI dari web, Mini App, dan bot.",
        ),
    }
    title, lead = headings[initial_tab]
    tg_count = sum(1 for u in users if u.get("source", "telegram") == "telegram")
    top_bundle = {
        "all": (stats or {}).get("top") or [],
        "week": (stats or {}).get("top_week") or [],
        "total_clicks": (stats or {}).get("total_clicks", 0),
        "clicks_7d": (stats or {}).get("clicks_7d", 0),
        "source_split": (stats or {}).get("source_split") or {},
        "tutorials": (stats or {}).get("tutorials") or {},
        "marketplaces": (stats or {}).get("marketplaces") or {},
        "prompts": (stats or {}).get("prompts") or {},
        "prompt_themes": (stats or {}).get("prompt_themes") or {},
    }
    return _admin_page(
        f"Admin | {title}",
        _admin_header(initial_tab)
        + ('<div class="admin-demo">Demo lokal · Hanya klik di perangkat ini. Pengiriman pesan nonaktif.</div>' if preview else '')
        + _admin_heading(initial_tab, title, lead)
        + f'<div id="panel-member" class="admin-panel{" active" if initial_tab == "member" else ""}" data-panel="member">'
        + _admin_member_panel_html(users, page=page)
        + '</div>'
        + f'<div id="panel-broadcast" class="admin-panel{" active" if initial_tab == "broadcast" else ""}" data-panel="broadcast">'
        + _admin_broadcast_html(tg_count, preview=preview)
        + '</div>'
        + f'<div id="panel-stats" class="admin-panel{" active" if initial_tab == "stats" else ""}" data-panel="stats">'
        + (_admin_top_repos_html(top_bundle) if stats is not None else
           '<p role="alert" class="err">Statistik belum bisa dimuat. Coba perbarui data.</p>')
        + '</div>'
        + '<script>' + _ADMIN_SPA_JS + '</script></main>',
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
                '<label for="bcast-photo-resume">Gambar, lampirkan ulang '
                'untuk melanjutkan</label>'
                '<input id="bcast-photo-resume" type="file" name="photo" '
                'accept="image/*">'
            )
        continue_form += (
            '<button type="submit" class="bcast-submit">'
            'Lanjutkan Pengiriman</button></form>'
        )
        return _admin_page(
            "Admin | Broadcast Berjalan",
            _admin_header("broadcast")
            + _admin_heading(
                "broadcast", "Masih Mengirim",
                "Pengiriman terpotong batas waktu server, sebagian sudah "
                "terkirim. Tekan Lanjutkan untuk mengirim ke user "
                "berikutnya tanpa duplikat.",
            ) +
            '<section class="card" aria-labelledby="result-title">'
            '<h2 id="result-title">Progres</h2>'
            + summary + continue_form +
            '<p><a class="btn ghost" href="/admin/broadcast">← Kembali ke Broadcast</a></p>'
            '</section></main>',
        )
    if status == "stale":
        return _admin_page(
            "Admin | Broadcast Terhenti",
            _admin_header("broadcast")
            + _admin_heading(
                "broadcast", "Tidak Bisa Dilanjutkan",
                "Pengiriman ini sudah terlalu lama terhenti dan tidak bisa "
                "dilanjutkan otomatis. Buat broadcast baru dari halaman "
                "Broadcast.",
            ) +
            '<section class="card" aria-labelledby="result-title">'
            '<h2 id="result-title">Ringkasan Terakhir</h2>'
            + summary +
            '<p><a class="btn ghost" href="/admin/broadcast">← Kembali ke Broadcast</a></p>'
            '</section></main>',
        )
    return _admin_page(
        "Admin | Hasil Broadcast",
        _admin_header("broadcast")
        + _admin_heading(
            "broadcast", "Hasil Broadcast",
            "Pesan sudah dikirim ke semua user.",
        ) +
        '<section class="card" aria-labelledby="result-title">'
        '<h2 id="result-title">Ringkasan</h2>'
        + summary +
        '<p><a class="btn ghost" href="/admin/broadcast">← Kembali ke Broadcast</a></p>'
        '</section></main>',
    )


def _admin_broadcast_error_html(message: str) -> str:
    """Halaman error pengiriman broadcast dari UI admin."""
    return _admin_page(
        "Admin | Gagal Kirim",
        _admin_header("broadcast")
        + _admin_heading("broadcast", "Gagal Mengirim", "") +
        '<section class="card"><p class="err" role="alert">'
        + html.escape(message) +
        '</p><p><a class="btn ghost" href="/admin/broadcast">← Kembali ke Broadcast</a></p>'
        '</section></main>',
    )



# ---------------------------------------------------------------------------
# Mini App + web email + admin API — state di DB Neon yang sama (16 Des 2026)
# ---------------------------------------------------------------------------

# Satu aturan untuk daftar, total pengguna dan penerima broadcast.
# Akses boleh sudah habis, tetapi harus pernah diberikan setelah kuis benar.
_EVER_UNLOCKED_TG_WHERE = (
    "(u.unlock_expires_at > u.unlocked_at "
    "AND EXISTS (SELECT 1 FROM quiz_answers q WHERE q.user_id = u.user_id "
    "AND q.correct = 1 AND q.answered_at <= u.unlocked_at))"
)
_EVER_UNLOCKED_WEB_WHERE = (
    "(w.unlock_until IS NOT NULL "
    "AND EXISTS (SELECT 1 FROM web_quiz_answers q WHERE q.email = w.email "
    "AND q.correct = 1 AND q.answered_at < w.unlock_until))"
)


async def _fetch_admin_members() -> list[dict[str, Any]]:
    """Pengguna yang pernah membuka akses lewat kuis, termasuk yang sudah kedaluwarsa."""
    await bot_module.init_db_pg()
    pool = await bot_module.get_pool()
    async with pool.acquire() as conn:
        tg_rows = await conn.fetch(
            "SELECT u.user_id, u.username, u.unlocked_at, u.unlock_expires_at, u.last_seen_at "
            "FROM users u WHERE " + _EVER_UNLOCKED_TG_WHERE
        )
        web_rows = await conn.fetch(
            """SELECT w.email, w.unlock_until, w.last_seen_at, MAX(q.answered_at) AS last_unlock
               FROM web_users w
               JOIN web_quiz_answers q ON q.email = w.email
               WHERE q.correct = 1 AND q.answered_at < w.unlock_until
               GROUP BY w.email, w.unlock_until, w.last_seen_at"""
        )
    members: list[dict[str, Any]] = []
    # Versi lama mencatat kunjungan setelah akses habis. Gunakan waktu
    # unlock yang terkonfirmasi jika kunjungan itu menimpa aktivitas sah.
    for r in tg_rows:
        members.append({
            "source": "telegram", "user_id": int(r["user_id"]),
            "username": r["username"] or "", "email": None,
            "unlocked_at": r["unlocked_at"],
            "unlock_expires_at": r["unlock_expires_at"],
            "last_active_at": r["last_seen_at"],
        })
    for r in web_rows:
        members.append({
            "source": "web", "user_id": None, "username": "",
            "email": r["email"],
            "unlocked_at": r["last_unlock"],
            "unlock_expires_at": r["unlock_until"],
            "last_active_at": r["last_seen_at"],
        })
    for member in members:
        seen = member["last_active_at"]
        if not seen or not member["unlocked_at"] <= seen < member["unlock_expires_at"]:
            member["last_active_at"] = member["unlocked_at"]
    members.sort(
        key=lambda m: (m["last_active_at"], m["unlocked_at"], m["user_id"] or 0, m["email"] or ""),
        reverse=True,
    )
    return members


def _member_is_active(member: dict[str, Any], now: datetime) -> bool:
    expires = member["unlock_expires_at"]
    return expires is not None and expires > now


def _members_active_first(members: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    # Stable sort mempertahankan urutan aktivitas terbaru dari _fetch_admin_members.
    return sorted(members, key=lambda m: _member_is_active(m, now), reverse=True)


def _members_summary(members: list[dict[str, Any]], now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(timezone.utc)
    return {
        "total": len(members),
        "telegram": sum(1 for m in members if m.get("source", "telegram") == "telegram"),
        "web": sum(1 for m in members if m.get("source") == "web"),
        "active": sum(_member_is_active(m, now) for m in members),
    }


_PUBLIC_STATS_CACHE_TTL = 60.0
_public_users_cache: tuple[int, float] | None = None
_public_users_lock = threading.Lock()
_PUBLIC_CORS_HEADERS: dict[str, str] = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
}


def _is_public_stats_request(path: str, params: dict[str, list[str]]) -> bool:
    if path in ("/api/public/stats", "/api/stats"):
        return True
    if path == "/api/index.py":
        vals = params.get("public_api") or []
        if vals and vals[0] == "stats":
            return True
    return False


def _catalog_public_stats() -> dict[str, int]:
    """Ringkasan katalog publik langsung dari app/lib/data.json (identik dengan app/page.js)."""
    data = bot_module.catalog_data()
    categories = data.get("categories") or []
    total_repos = 0
    attributed_skills = 0
    for cat in categories:
        raw_repos = cat.get("repos") if "repos" in cat else cat.get("repositories", [])
        repos = raw_repos or []
        total_repos += len(repos)
        for r in repos:
            skills_from = r.get("skills_from_this_repo") or {}
            raw_skills = r.get("skills") if "skills" in r else skills_from.get("count")
            try:
                attributed_skills += int(raw_skills or 0)
            except (TypeError, ValueError):
                pass
    tutorials = data.get("tutorials") or []
    marketplaces = data.get("marketplaces") or []
    return {
        "repos": total_repos,
        "skills_and_tools": attributed_skills + total_repos,
        "attributed_skills": attributed_skills,
        "categories": len(categories),
        "tutorials": len(tutorials),
        "marketplaces": len(marketplaces),
    }


_STARS_CACHE_TTL = 300.0
_stars_cache: tuple[dict[str, int], float] | None = None
_stars_lock = threading.Lock()


def _catalog_github_repos() -> list[str]:
    """Daftar unik "owner/repo" GitHub dari katalog (app/lib/data.json)."""
    seen: dict[str, None] = {}
    for cat in bot_module.APP_DATA.get("categories") or []:
        for r in cat.get("repos") or []:
            m = re.match(
                r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)",
                str(r.get("url") or ""),
            )
            if m:
                seen[f"{m.group(1)}/{m.group(2)}"] = None
    return list(seen)


def _fetch_github_stars() -> dict[str, int]:
    """Ambil stargazers_count live dari GitHub Search API.

    Satu query search bisa memuat banyak qualifier repo:, jadi seluruh
    katalog cukup beberapa request (bukan satu request per repo) dan
    aman dari rate limit unauthenticated. Kunci hasil huruf kecil
    "owner/repo" supaya frontend gampang mencocokkan.
    """
    repos = _catalog_github_repos()
    stars: dict[str, int] = {}
    for i in range(0, len(repos), 20):
        chunk = repos[i:i + 20]
        q = "+".join(f"repo:{name}" for name in chunk)
        url = (
            "https://api.github.com/search/repositories?q="
            + quote(q, safe=":+/")
            + "&per_page=100"
        )
        req = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "BelajarAI-Server/1.0",
        })
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.load(resp)
        for item in data.get("items") or []:
            full = str(item.get("full_name") or "").lower()
            if full:
                stars[full] = int(item.get("stargazers_count") or 0)
    return stars


def _is_stars_request(path: str, params: dict[str, list[str]]) -> bool:
    if path == "/api/stars":
        return True
    if path == "/api/index.py":
        vals = params.get("public_api") or []
        if vals and vals[0] == "stars":
            return True
    return False


async def _fetch_public_total_users() -> int:
    """Hitung total user gabungan (Telegram + Web yang pernah unlock) tanpa mengambil PII."""
    await bot_module.init_db_pg()
    pool = await bot_module.get_pool()
    async with pool.acquire() as conn:
        tg_count = await conn.fetchval(
            "SELECT COUNT(*) FROM users u WHERE " + _EVER_UNLOCKED_TG_WHERE
        )
        web_count = await conn.fetchval(
            "SELECT COUNT(*) FROM web_users w WHERE " + _EVER_UNLOCKED_WEB_WHERE
        )
    return int(tg_count or 0) + int(web_count or 0)


async def _fetch_admin_stats() -> dict[str, Any]:
    """Agregat klik katalog per jenis dan sumber untuk admin."""
    top = await _fetch_top_repos()
    pool = await bot_module.get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT COUNT(*) AS total, "
            "COUNT(*) FILTER (WHERE created_at >= now() - interval '7 days') AS week, "
            "COUNT(DISTINCT user_id) AS unique_clickers "
            "FROM repo_events WHERE event_type = 'click'"
        )
        split_rows = await conn.fetch(
            "SELECT COALESCE(source, 'bot') AS source, COUNT(*) AS clicks "
            "FROM repo_events WHERE event_type = 'click' GROUP BY source"
        )
        prompt_rows = await conn.fetch(
            "SELECT source, COUNT(*) AS total, "
            "COUNT(*) FILTER (WHERE created_at >= now() - interval '7 days') AS week "
            "FROM repo_events WHERE event_type = 'prompt_menu' AND repo_name = 'prompts' "
            "GROUP BY source"
        )
    prompt_split = {"bot": 0, "miniapp": 0, "web": 0}
    for r in prompt_rows:
        prompt_split[r["source"]] = int(r["total"])
    split = {"bot": 0, "miniapp": 0, "web": 0}
    for r in split_rows:
        src = r["source"] if r["source"] in ("miniapp", "web") else "bot"
        split[src] += int(r["clicks"])

    tut_labels = {t["id"]: t["title"] for t in bot_module.TUTORIALS}
    mp_labels = {m["id"]: m["name"] for m in bot_module.SKILL_MARKETPLACES if m.get("id")}
    tut_stats = await _fetch_content_stats("tutorial", tut_labels, limit=10)
    mp_stats = await _fetch_content_stats("marketplace", mp_labels, limit=10)
    theme_stats = await _fetch_content_stats("prompt_theme", bot_module.CATALOG.prompt_labels)

    return {
        "total_clicks": int(row["total"] or 0),
        "clicks_7d": int(row["week"] or 0),
        "unique_clickers": int(row["unique_clickers"] or 0),
        "top": top["all"][:10],
        "top_week": top["week"][:10],
        "source_split": split,
        "tutorials": tut_stats,
        "marketplaces": mp_stats,
        "prompt_themes": theme_stats,
        "prompts": {
            "total_clicks": sum(prompt_split.values()),
            "clicks_7d": sum(int(r["week"]) for r in prompt_rows),
            "source_split": prompt_split,
        },
    }


def _quiz_payload(question: dict[str, Any]) -> dict[str, Any]:
    """Payload kuis untuk frontend: TANPA brand jawaban / link Shopee asli."""
    payload: dict[str, Any] = {
        "go_url": bot_module.build_shopee_go_url(question),
        "link_opened": bool(question.get("link_opened")),
    }
    if payload["link_opened"]:
        payload["options"] = list(question.get("options") or [])
    return payload


async def _miniapp_session(user: dict[str, Any]) -> dict[str, Any]:
    await bot_module.init_db_pg()
    await bot_module.ensure_telegram_user(user["user_id"], user.get("username"))
    status = await bot_module.get_unlock_status(
        user["user_id"], username=user.get("username"))
    base = {
        "ok": True,
        "user": {"username": user.get("username"),
                 "first_name": user.get("first_name")},
        "unlocked": bool(status["is_unlocked"]),
        "lifetime": bool(status.get("lifetime")),
        "unlock_until": (status["unlock_expires_at"].isoformat()
                         if status["is_unlocked"] else None),
        "remaining_seconds": int(status["remaining"].total_seconds()),
    }
    if status["is_unlocked"]:
        return base
    joined = await bot_module.check_telegram_membership(user["user_id"])
    base["telegram"] = bot_module.telegram_join_payload(joined)
    question = await bot_module.get_quiz_state(user["user_id"])
    if question is None:
        question = await bot_module.issue_quiz_question(
            user["user_id"], user.get("username"))
    base["quiz"] = _quiz_payload(question)
    return base


async def _web_session(email: str) -> dict[str, Any]:
    status = await bot_module.ensure_web_user(email)
    base = {
        "ok": True,
        "user": {"email": email},
        "unlocked": bool(status["is_unlocked"]),
        "lifetime": bool(status.get("lifetime")),
        "unlock_until": (status["unlock_until"].isoformat()
                         if status["is_unlocked"] else None),
        "remaining_seconds": int(status["remaining"].total_seconds()),
    }
    if status["is_unlocked"]:
        return base
    base["telegram"] = await bot_module.get_web_telegram_status(email)
    question = await bot_module.get_web_quiz_state(email)
    if question is None:
        question = await bot_module.issue_web_quiz_question(email)
    base["quiz"] = _quiz_payload(question)
    return base


async def _miniapp_quiz_open(user: dict[str, Any]) -> dict[str, Any]:
    state = await bot_module.get_quiz_state(user["user_id"])
    if state is None:
        return {"ok": False, "error": "no_question"}
    joined = await bot_module.check_telegram_membership(user["user_id"])
    if joined is not True:
        return {"ok": True, "verified": False, "reason": "telegram",
                "telegram": bot_module.telegram_join_payload(joined)}
    if not await bot_module.has_verified_shopee_click(
            user["user_id"], state["link_url"], state["shown_at"]):
        return {"ok": True, "verified": False, "reason": "shopee",
                "telegram": bot_module.telegram_join_payload(True)}
    await bot_module.mark_quiz_link_opened(
        user["user_id"], link_url=state["link_url"], shown_at=state["shown_at"])
    state = await bot_module.get_quiz_state(user["user_id"])
    return {"ok": True, "verified": True, "quiz": _quiz_payload(state),
            "telegram": bot_module.telegram_join_payload(True)}


async def _web_quiz_open(email: str) -> dict[str, Any]:
    state = await bot_module.get_web_quiz_state(email)
    if state is None:
        return {"ok": False, "error": "no_question"}
    telegram = await bot_module.get_web_telegram_status(email)
    if not telegram["joined"]:
        return {"ok": True, "verified": False, "reason": "telegram",
                "telegram": telegram}
    if not await bot_module.has_verified_web_shopee_click(
            email, state["link_url"], state["shown_at"]):
        return {"ok": True, "verified": False, "reason": "shopee",
                "telegram": telegram}
    await bot_module.mark_web_quiz_link_opened(email)
    state = await bot_module.get_web_quiz_state(email)
    return {"ok": True, "verified": True, "quiz": _quiz_payload(state),
            "telegram": telegram}


async def _miniapp_telegram_check(user: dict[str, Any]) -> dict[str, Any]:
    joined = await bot_module.check_telegram_membership(user["user_id"])
    return {"ok": True, "joined": joined is True,
            "telegram": bot_module.telegram_join_payload(joined)}


async def _web_telegram_check(email: str) -> dict[str, Any]:
    # Web tidak login Telegram: konfirmasi join dicatat tanpa cek API
    # Telegram (Sky, 21 Des 2026). Frontend hanya memanggil ini setelah
    # tombol join diklik.
    telegram = await bot_module.mark_web_telegram_joined(email)
    return {"ok": True, "joined": True, "telegram": telegram}


async def _miniapp_quiz_answer(user: dict[str, Any], answer: str) -> dict[str, Any]:
    joined = await bot_module.check_telegram_membership(user["user_id"])
    if joined is not True:
        return {"ok": True, "status": "telegram_not_joined", "unlocked": False,
                "telegram": bot_module.telegram_join_payload(joined)}
    result = await bot_module.answer_quiz(
        user["user_id"], user.get("username"), answer,
        unlock_hours=bot_module.MINI_APP_UNLOCK_HOURS)
    if result["status"] == "correct":
        return {"ok": True, "status": "correct", "unlocked": True,
                "unlock_until": result["expires_at"].isoformat()}
    if result["status"] == "wrong":
        return {"ok": True, "status": "wrong", "unlocked": False,
                "quiz": _quiz_payload(result["question"])}
    return {"ok": False, "error": result["status"]}


async def _web_quiz_answer(email: str, answer: str) -> dict[str, Any]:
    telegram = await bot_module.get_web_telegram_status(email)
    if not telegram["joined"]:
        return {"ok": True, "status": "telegram_not_joined", "unlocked": False,
                "telegram": telegram}
    result = await bot_module.answer_web_quiz(email, answer)
    if result["status"] == "correct":
        return {"ok": True, "status": "correct", "unlocked": True,
                "unlock_until": result["expires_at"].isoformat()}
    if result["status"] == "wrong":
        return {"ok": True, "status": "wrong", "unlocked": False,
                "quiz": _quiz_payload(result["question"])}
    return {"ok": False, "error": result["status"]}



class handler(BaseHTTPRequestHandler):
    """Handler Vercel Python runtime (BaseHTTPRequestHandler)."""

    protocol_version = "HTTP/1.1"

    def _send_json(
        self,
        status: int,
        payload: dict[str, Any],
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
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

    def _render_admin_spa(self, initial_tab: str) -> None:
        """Render 1 halaman admin terpadu (member, broadcast, stats)."""
        if not _is_admin_request(self.headers):
            current_email = _verify_web_session_cookie(self.headers)
            status = 403 if current_email else 200
            self._send_html(status, _admin_login_html(current_email=current_email))
            return
        try:
            users = _run(_fetch_admin_users())
        except Exception:  # noqa: BLE001
            bot_module.logger.exception("Gagal memuat daftar user admin")
            self._send_html(
                500,
                "<!doctype html><html><body><h1>Terjadi kesalahan.</h1>"
                "</body></html>",
            )
            return
        try:
            stats = _run(_fetch_admin_stats())
        except Exception:  # noqa: BLE001
            bot_module.logger.exception("Gagal memuat statistik admin")
            stats = None
        params = parse_qs(urlsplit(self.path).query)
        try:
            page = int((params.get("page") or ["1"])[0])
        except ValueError:
            page = 1
        self._send_html(200, _admin_spa_html(users, stats, initial_tab=initial_tab, page=page),
                        {"Cache-Control": "private, no-store"})

    def _handle_admin_feedback_get(self) -> None:
        if not _is_admin_request(self.headers):
            current_email = _verify_web_session_cookie(self.headers)
            self._send_html(403 if current_email else 200,
                            _admin_login_html(current_email=current_email),
                            {"Cache-Control": "private, no-store"})
            return
        before = parse_qs(urlsplit(self.path).query).get("before", [""])[0]
        cursor = int(before) if re.fullmatch(r"[1-9][0-9]{0,17}", before) else None

        async def fetch_feedback():
            await bot_module.init_db_pg()
            pool = await bot_module.get_pool()
            async with pool.acquire() as conn:
                return await conn.fetch(
                    "SELECT id, kind, source, sender, item_name, item_url, message, created_at "
                    "FROM catalog_feedback WHERE ($1::bigint IS NULL OR id < $1) "
                    "ORDER BY id DESC LIMIT 31", cursor,
                )

        try:
            entries = _run(fetch_feedback())
        except Exception:
            bot_module.logger.exception("Gagal memuat masukan admin")
            self._send_html(500, _admin_page("Masukan", "<p>Masukan belum bisa dimuat. Coba lagi.</p>"),
                            {"Cache-Control": "private, no-store"})
            return
        page = _admin_feedback_page_html(entries, cursor is not None)
        self._send_html(200, page, {"Cache-Control": "private, no-store"})

    def _handle_admin_login_get(self) -> None:
        """GET /admin atau /admin/login: langsung tampilkan SPA admin jika
        email admin valid, selain itu tampilkan halaman info login email."""
        self._render_admin_spa("member")

    def _handle_admin_member_get(self) -> None:
        """GET /admin/member: halaman admin terpadu dengan tab member aktif."""
        self._render_admin_spa("member")

    def _handle_admin_broadcast_get(self) -> None:
        """GET /admin/broadcast: halaman admin terpadu dengan tab broadcast aktif."""
        self._render_admin_spa("broadcast")

    def _handle_admin_stats_get(self) -> None:
        """GET /admin/stats: halaman admin terpadu dengan tab stats aktif."""
        self._render_admin_spa("stats")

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
        target = data.get("target") or "telegram"
        if target not in ("telegram", "web", "all"):
            self._send_json(400, {"ok": False, "error": "invalid target"})
            return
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
                _broadcast_send(send_id, message, parse_mode, photo=photo, target=target)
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
        is_ajax = (self.headers.get("X-Broadcast-Ajax") or "").strip() == "1"

        def _err_resp(status: int, msg: str) -> None:
            if is_ajax:
                self._send_json(status, {"ok": False, "error": msg})
            else:
                self._send_html(status, _admin_broadcast_error_html(msg))

        fields, files = _parse_multipart_form(raw, content_type)
        target = (fields.get("target") or "telegram").strip()
        if target not in ("telegram", "web", "all"):
            target = "telegram"
        message = fields.get("message") or ""
        photo_url = (fields.get("photo_url") or "").strip()
        photo_file_id = (fields.get("photo_file_id") or "").strip()
        send_id = (fields.get("send_id") or "").strip()
        had_photo_upload = (fields.get("had_photo_upload") or "").strip() == "1"
        photo: bytes | str | None = photo_file_id if photo_file_id else None
        photo_file = files.get("photo")
        if photo is None and photo_file is not None:
            _, ftype, data = photo_file
            if data:
                if not ftype.startswith("image/"):
                    _err_resp(400, "File harus berupa gambar.")
                    return
                if len(data) > _BROADCAST_MAX_PHOTO_BYTES:
                    _err_resp(400, "Ukuran gambar maksimal 4 MB.")
                    return
                photo = data
        if photo is None and had_photo_upload:
            _err_resp(400, "Lampirkan ulang gambarnya untuk melanjutkan.")
            return
        if photo is None and photo_url:
            if not _broadcast_photo_url_ok(photo_url):
                _err_resp(400, "URL gambar harus http(s) yang valid.")
                return
            photo = photo_url
        max_len = (
            _BROADCAST_CAPTION_MAX_LEN
            if photo is not None
            else bot_module.TELEGRAM_MAX_MESSAGE_LEN
        )
        if not message.strip():
            _err_resp(400, "Pesan tidak boleh kosong.")
            return
        if len(message) > max_len:
            _err_resp(
                400,
                "Pesan terlalu panjang (maks "
                + ("1024 karakter sebagai caption foto." if photo is not None
                   else "4096 karakter."),
            )
            return
        if send_id:
            if (
                len(send_id) > _BROADCAST_MAX_SEND_ID_LEN
                or not send_id.startswith("admin-ui-")
            ):
                _err_resp(400, "send_id tidak valid.")
                return
        else:
            send_id = f"admin-ui-{uuid.uuid4().hex}"
        if is_ajax:
            try:
                result = _run_cancellable(
                    _broadcast_send(
                        send_id, message, "HTML", photo=photo,
                        target=target, batch_size=_BROADCAST_BATCH_SIZE,
                    )
                )
            except Exception:  # noqa: BLE001
                bot_module.logger.exception("Gagal batch broadcast admin")
                self._send_json(500, {"ok": False, "error": "Gagal mengirim batch."})
                return
            self._send_json(200, result)
            return
        # Foto upload tidak tersimpan di server: halaman progres harus tahu
        # apakah kirim awal memakai file (wajib lampir ulang) atau URL.
        resume_photo_upload = had_photo_upload or isinstance(photo, bytes)
        resume_photo_url = photo_url if isinstance(photo, str) else ""
        try:
            result = _run_cancellable(
                _broadcast_send(send_id, message, "HTML", photo=photo, target=target)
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
                    _broadcast_send(send_id, message, "HTML", photo=photo, target=target)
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


    def _json_body(self, raw: bytes) -> dict[str, Any] | None:
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def _submit_catalog_feedback(self, data: dict[str, Any], source: str, sender: str) -> None:
        kind, item, message = data.get("kind"), data.get("item_id", ""), data.get("message")
        if not all(isinstance(value, str) for value in (kind, item, message)):
            self._send_json(400, {"ok": False, "error": "invalid feedback"})
            return
        error = _run(bot_module.save_catalog_feedback(kind, source, sender, item, message))
        status = 429 if error == "rate limited" else 400 if error else 201
        self._send_json(status, {"ok": False, "error": error} if error else {"ok": True})

    def _handle_miniapp(self, action: str, raw: bytes) -> None:
        """POST /miniapp/session|quiz-open|quiz-answer {init_data, answer?}.

        Identitas HANYA dari initData tervalidasi HMAC; ID dari client
        tidak pernah dipercaya.
        """
        data = self._json_body(raw)
        if data is None:
            self._send_json(400, {"ok": False, "error": "invalid json"})
            return
        user = bot_module.validate_telegram_init_data(
            str(data.get("init_data") or ""))
        if user is None:
            self._send_json(401, {"ok": False, "error": "invalid init_data"})
            return
        try:
            if action == "feedback":
                status = _run(bot_module.get_unlock_status(user["user_id"], username=user.get("username")))
                if not status["is_unlocked"]:
                    self._send_json(403, {"ok": False, "error": "access expired"})
                    return
                self._submit_catalog_feedback(data, "miniapp", f'tg:{user["user_id"]}')
                return
            if action == "session":
                payload = _run(_miniapp_session(user))
            elif action == "quiz-open":
                payload = _run(_miniapp_quiz_open(user))
            elif action == "telegram-check":
                payload = _run(_miniapp_telegram_check(user))
            elif action == "quiz-answer":
                answer = data.get("answer")
                if not isinstance(answer, str) or not answer.strip():
                    self._send_json(400, {"ok": False, "error": "invalid answer"})
                    return
                payload = _run(_miniapp_quiz_answer(user, answer))
            else:
                self._send_json(404, {"ok": False, "error": "not found"})
                return
        except Exception:  # noqa: BLE001 - jangan bocorkan detail DB
            bot_module.logger.exception("Gagal endpoint Mini App %s", action)
            self._send_json(500, {"ok": False, "error": "internal error"})
            return
        self._send_json(200 if payload.get("ok") else 409, payload)

    def _handle_web(self, action: str, raw: bytes) -> None:
        """POST /web/session|quiz-open|quiz-answer|logout.

        Jika PRIVY_APP_ID & PRIVY_APP_SECRET aktif di server, terima token
        Privy (Authorization: Bearer ...) ATAU cookie sesi first-party
        `web_session` yang sudah ditandatangani HMAC setelah login Privy.
        """
        if action == "logout":
            self._send_json(
                200,
                {"ok": True},
                {"Set-Cookie": _web_session_clear_header()},
            )
            return
        data = self._json_body(raw)
        if data is None:
            self._send_json(400, {"ok": False, "error": "invalid json"})
            return
        app_id, secret = _privy_credentials()
        mint_cookie = False
        if app_id and secret:
            email = _verify_privy_bearer(self.headers)
            if email is not None:
                mint_cookie = True
            else:
                email = _verify_web_session_cookie(self.headers)
            if email is None:
                self._send_json(401, {"ok": False, "error": "unauthorized"})
                return
        else:
            email = bot_module.normalize_email(str(data.get("email") or ""))
            if email is None:
                self._send_json(400, {"ok": False, "error": "invalid email"})
                return
            mint_cookie = True
        try:
            if action == "feedback":
                if not _run(bot_module.get_web_unlock_status(email))["is_unlocked"]:
                    self._send_json(403, {"ok": False, "error": "access expired"})
                    return
                self._submit_catalog_feedback(data, "web", f"web:{email}")
                return
            if action == "session":
                payload = _run(_web_session(email))
            elif action == "quiz-open":
                payload = _run(_web_quiz_open(email))
            elif action == "telegram-check":
                payload = _run(_web_telegram_check(email))
            elif action == "quiz-answer":
                answer = data.get("answer")
                if not isinstance(answer, str) or not answer.strip():
                    self._send_json(400, {"ok": False, "error": "invalid answer"})
                    return
                payload = _run(_web_quiz_answer(email, answer))
            else:
                self._send_json(404, {"ok": False, "error": "not found"})
                return
        except Exception:  # noqa: BLE001
            bot_module.logger.exception("Gagal endpoint web %s", action)
            self._send_json(500, {"ok": False, "error": "internal error"})
            return
        extra_headers: dict[str, str] | None = None
        if payload.get("ok") and (mint_cookie or action == "session"):
            cookie_val = _web_session_cookie_header(email)
            if cookie_val:
                extra_headers = {"Set-Cookie": cookie_val}
        self._send_json(200 if payload.get("ok") else 409, payload, extra_headers)

    def _handle_admin_api(self, action: str, raw: bytes, method: str) -> None:
        """GET /admin/api/members|stats, POST /admin/api/broadcast.

        Wajib sesi email admin terverifikasi (cookie web_session atau Bearer JWT Privy).
        """
        if not _is_admin_request(self.headers):
            current_email = _verify_web_session_cookie(self.headers)
            if current_email:
                self._send_json(403, {"ok": False, "error": "forbidden"})
            else:
                self._send_json(401, {"ok": False, "error": "unauthorized"})
            return
        try:
            if method == "GET" and action == "members":
                members = _run(_fetch_admin_members())
                now = datetime.now(timezone.utc)
                self._send_json(200, {
                    "ok": True,
                    "summary": _members_summary(members, now),
                    "members": [{
                        "source": m["source"],
                        "identity": (m["email"] if m["source"] == "web"
                                     else ("@" + m["username"] if m["username"]
                                           else "Tanpa username")),
                        "user_id": m["user_id"],
                        "email": m["email"],
                        "active": _member_is_active(m, now),
                        "unlock_until": (m["unlock_expires_at"].isoformat()
                                         if m["unlock_expires_at"] else None),
                        "last_active_at": (m["last_active_at"].isoformat()
                                           if m["last_active_at"] else None),
                    } for m in _members_active_first(members, now)],
                })
                return
            if method == "GET" and action == "stats":
                stats = _run(_fetch_admin_stats())
                self._send_json(200, {"ok": True, **stats})
                return
            if method == "POST" and action == "broadcast":
                data = self._json_body(raw)
                if data is None:
                    self._send_json(400, {"ok": False, "error": "invalid json"})
                    return
                message = data.get("message")
                target = data.get("target") or "telegram"
                send_id = data.get("send_id") or f"admin-web-{uuid.uuid4().hex}"
                if (not isinstance(message, str) or not message.strip()
                        or len(message) > bot_module.TELEGRAM_MAX_MESSAGE_LEN
                        or target not in ("telegram", "web", "all")
                        or not isinstance(send_id, str)
                        or len(send_id) > _BROADCAST_MAX_SEND_ID_LEN):
                    self._send_json(400, {"ok": False, "error": "invalid broadcast"})
                    return
                batch_raw = data.get("batch_size")
                batch_size = (
                    max(1, min(_BROADCAST_BATCH_MAX, int(batch_raw)))
                    if isinstance(batch_raw, int) and batch_raw > 0
                    else None
                )
                result = _run_cancellable(
                    _broadcast_send(
                        send_id, message, "HTML", target=target,
                        batch_size=batch_size,
                    ))
                self._send_json(200, result)
                return
        except TimeoutError:
            self._send_json(202, {"ok": True, "status": "sending",
                                  "note": "Broadcast masih berjalan, cek lagi."})
            return
        except Exception:  # noqa: BLE001
            bot_module.logger.exception("Gagal admin API %s", action)
            self._send_json(500, {"ok": False, "error": "internal error"})
            return
        self._send_json(404, {"ok": False, "error": "not found"})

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
            link_url = state["link_url"]
            if state.get("kind") == "web":
                try:
                    _run(bot_module.record_web_shopee_click(
                        state["email"], link_url))
                except Exception:  # noqa: BLE001
                    bot_module.logger.exception(
                        "Gagal mencatat klik redirect Shopee web")
                    self._send_html(500, "coba lagi",
                                    {"Cache-Control": "no-store"})
                    return
                self.send_response(302)
                self.send_header("Location", link_url)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            user_id = int(state["user_id"])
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
                    source=(params.get("src") or [None])[0],
                ))
            except Exception:  # noqa: BLE001 - gagal mencatat != link mati
                bot_module.logger.exception("Gagal mencatat klik repo %s", item["name"])
        self.send_response(302)
        self.send_header("Location", item["url"])
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _handle_marketplace_go(self, query: str, path: str = "") -> None:
        """Redirect /m/<id> (analitik klik Marketplace AI)."""
        params = parse_qs(query, keep_blank_values=True)
        mp_id = (params.get("m") or [None])[0]
        if mp_id is None and path.startswith("/m/"):
            parts = path.strip("/").split("/")
            if len(parts) == 2:
                mp_id = unquote(parts[1])
        if not mp_id:
            self._send_html(404, "not found", {"Cache-Control": "no-store"})
            return
        item = bot_module.find_marketplace_by_id(mp_id)
        if item is None:
            self._send_html(404, "not found", {"Cache-Control": "no-store"})
            return
        user_agent = self.headers.get("User-Agent") or ""
        if not _REPO_AUTOMATED_UA.search(user_agent):
            try:
                _run(bot_module.record_content_event(
                    "marketplace", item["id"], method="v2",
                    fingerprint=_repo_click_fingerprint(self._client_ip(), user_agent),
                    source=(params.get("src") or [None])[0],
                ))
            except Exception:  # noqa: BLE001 - gagal mencatat != link mati
                bot_module.logger.exception("Gagal mencatat klik marketplace %s", item["id"])
        self.send_response(302)
        self.send_header("Location", item["url"])
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _handle_prompt_click(self, params: dict[str, list[str]]) -> None:
        source = (params.get("src") or [""])[0]
        if source not in ("miniapp", "web"):
            self._send_json(400, {"ok": False, "error": "invalid source"})
            return
        item_id = (params.get("item") or [""])[0]
        if "item" in params and item_id not in bot_module.CATALOG.prompt_labels:
            self._send_json(400, {"ok": False, "error": "unknown prompt"})
            return
        kind = "prompt_theme" if item_id else "prompt_menu"
        ua = self.headers.get("User-Agent") or ""
        if not _REPO_AUTOMATED_UA.search(ua):
            try:
                _run(bot_module.record_content_event(
                    kind, item_id or "prompts", source=source,
                    fingerprint=_repo_click_fingerprint(source + ":" + self._client_ip(), ua),
                ))
            except Exception:
                bot_module.logger.exception("Gagal mencatat klik menu Prompt AI")
                self._send_json(503, {"ok": False})
                return
        self._send_json(200, {"ok": True})

    def _handle_tutorial_track(self, query: str, path: str = "") -> None:
        """POST /t/<id>: catat 1 klik baca tutorial dari Web atau Mini App."""
        params = parse_qs(query, keep_blank_values=True)
        tut_id = (params.get("t") or [None])[0]
        if tut_id is None and path.startswith("/t/"):
            parts = path.strip("/").split("/")
            if len(parts) == 2:
                tut_id = unquote(parts[1])
        if not tut_id or tut_id not in bot_module.TUTORIALS_BY_ID:
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        user_agent = self.headers.get("User-Agent") or ""
        if not _REPO_AUTOMATED_UA.search(user_agent):
            try:
                _run(bot_module.record_content_event(
                    "tutorial", tut_id, method="v2",
                    fingerprint=_repo_click_fingerprint(self._client_ip(), user_agent),
                    source=(params.get("src") or [None])[0],
                ))
            except Exception:  # noqa: BLE001
                bot_module.logger.exception("Gagal mencatat klik tutorial %s", tut_id)
        self._send_json(200, {"ok": True})

    def _handle_public_stats(self) -> None:
        """GET /api/public/stats (dan alias /api/stats): statistik publik agregat tanpa PII."""
        global _public_users_cache
        catalog = _catalog_public_stats()
        now = time.monotonic()
        total_users: int | None = None
        stale_users: int | None = None
        fresh = False
        with _public_users_lock:
            if _public_users_cache is not None:
                cached_val, cached_exp = _public_users_cache
                if cached_exp > now:
                    total_users = cached_val
                    fresh = True
                else:
                    stale_users = cached_val
        if not fresh:
            try:
                total_users = _run(_fetch_public_total_users())
                with _public_users_lock:
                    _public_users_cache = (
                        total_users,
                        time.monotonic() + _PUBLIC_STATS_CACHE_TTL,
                    )
                fresh = True
            except Exception:  # noqa: BLE001
                bot_module.logger.exception("Gagal mengambil total user untuk /api/public/stats")
                total_users = stale_users
        headers = dict(_PUBLIC_CORS_HEADERS)
        headers["Cache-Control"] = (
            "public, max-age=60, s-maxage=300, stale-while-revalidate=600"
            if fresh
            else "no-store"
        )
        self._send_json(
            200,
            {
                "ok": True,
                "service": "belajar-ai",
                **catalog,
                "total_users": total_users,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            headers,
        )

    def _handle_stars(self) -> None:
        """GET /api/stars: jumlah star GitHub live per repo katalog.

        Di-cache 5 menit di server (plus CDN) supaya tidak menabrak rate
        limit GitHub; kalau fetch gagal, kirim cache lama atau kosong dan
        frontend memakai angka statis dari data.json.
        """
        global _stars_cache
        now = time.monotonic()
        stars: dict[str, int] | None = None
        fresh = False
        with _stars_lock:
            if _stars_cache is not None:
                cached_val, cached_exp = _stars_cache
                if cached_exp > now:
                    stars = cached_val
                    fresh = True
                else:
                    stars = cached_val
        if not fresh:
            try:
                fetched = _fetch_github_stars()
                if fetched:
                    stars = fetched
                    with _stars_lock:
                        _stars_cache = (fetched, time.monotonic() + _STARS_CACHE_TTL)
                    fresh = True
            except Exception:  # noqa: BLE001
                bot_module.logger.exception("Gagal mengambil star GitHub")
        headers = dict(_PUBLIC_CORS_HEADERS)
        headers["Cache-Control"] = (
            "public, max-age=300, s-maxage=300, stale-while-revalidate=600"
            if fresh else "no-store"
        )
        self._send_json(
            200,
            {
                "ok": True,
                "stars": stars or {},
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            headers,
        )

    def do_OPTIONS(self) -> None:  # noqa: N802 - nama wajib BaseHTTPRequestHandler
        split = urlsplit(self.path)
        path = self._route_path(self.path)
        params = parse_qs(split.query, keep_blank_values=True)
        if _is_public_stats_request(path, params) or _is_stars_request(path, params):
            self.send_response(204)
            for key, value in _PUBLIC_CORS_HEADERS.items():
                self.send_header(key, value)
            self.send_header("Access-Control-Max-Age", "86400")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._send_json(405, {"ok": False, "error": "method not allowed"})

    def do_GET(self) -> None:  # noqa: N802 - nama wajib BaseHTTPRequestHandler
        split = urlsplit(self.path)
        path = self._route_path(self.path)
        get_params = parse_qs(split.query, keep_blank_values=True)
        if _is_public_stats_request(path, get_params):
            self._handle_public_stats()
            return
        if path == "/api/popular" or (
            path == "/api/index.py" and get_params.get("public_api") == ["popular"]
        ):
            try:
                rows = _run(bot_module.fetch_weekly_ranking())
            except Exception:
                bot_module.logger.exception("Gagal mengambil peringkat 7 hari")
                self._send_json(503, {"ok": False}, {"Cache-Control": "no-store"})
                return
            self._send_json(200, {"ok": True, "top_week": rows}, {"Cache-Control": "no-store"})
            return
        if _is_stars_request(path, get_params):
            self._handle_stars()
            return
        if path.startswith("/admin/api/") or (
            path == "/api/index.py" and "admin_api" in get_params
        ):
            action = (path.rsplit("/", 1)[-1] if path.startswith("/admin/api/")
                      else get_params["admin_api"][0])
            self._handle_admin_api(action, b"", "GET")
            return
        if path.startswith(("/miniapp/", "/web/")) or (
            path == "/api/index.py"
            and ("miniapp" in get_params or "web" in get_params)
        ):
            self._send_json(405, {"ok": False, "error": "method not allowed"})
            return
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
        # Redirect analitik Marketplace AI: /m/<id>
        if path.startswith("/m/") or path == "/m" or (
            path == "/api/index.py" and "m" in parse_qs(split.query, keep_blank_values=True)
        ):
            self._handle_marketplace_go(split.query, path)
            return
        # Broadcast hanya lewat POST; GET ke rute broadcast -> 404.
        if _admin_broadcast_token(path, split.query) is not None:
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        # Jalur legacy /admin/<token> dinonaktifkan; selalu 404.
        if _admin_request_token(path, split.query) is not None or (
            path == "/api/index.py" and "admin_token" in parse_qs(split.query)
        ):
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
            elif clean_page == "feedback":
                self._handle_admin_feedback_get()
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
        post_params = parse_qs(split.query, keep_blank_values=True)
        if path == "/api/prompt-click" or (
            path == "/api/index.py" and post_params.get("prompt_click") == ["1"]
        ):
            self._handle_prompt_click(post_params)
            return
        if path.startswith("/t/") or (
            path == "/api/index.py" and "t" in post_params
        ):
            self._handle_tutorial_track(split.query, path)
            return
        if path.startswith("/miniapp/") or (
            path == "/api/index.py" and "miniapp" in post_params
        ):
            action = (path.rsplit("/", 1)[-1] if path.startswith("/miniapp/")
                      else post_params["miniapp"][0])
            self._handle_miniapp(action, raw)
            return
        if path.startswith("/web/") or (
            path == "/api/index.py" and "web" in post_params
        ):
            action = (path.rsplit("/", 1)[-1] if path.startswith("/web/")
                      else post_params["web"][0])
            self._handle_web(action, raw)
            return
        if path.startswith("/admin/api/") or (
            path == "/api/index.py" and "admin_api" in post_params
        ):
            action = (path.rsplit("/", 1)[-1] if path.startswith("/admin/api/")
                      else post_params["admin_api"][0])
            self._handle_admin_api(action, raw, "POST")
            return

        # Broadcast admin: hanya POST ke /admin/<token>/broadcast, dicek
        # SEBELUM login admin (rute ini juga membawa token di path/query).
        broadcast_token = _admin_broadcast_token(path, split.query)
        if broadcast_token is not None:
            if _admin_path_token_valid(broadcast_token):
                self._handle_admin_broadcast(raw)
            else:
                self._send_json(404, {"ok": False, "error": "not found"})
            return

        # Jalur legacy /admin/<token> dinonaktifkan; selalu 404.
        if _admin_request_token(path, split.query) is not None or (
            path == "/api/index.py" and "admin_token" in parse_qs(split.query)
        ):
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        # Halaman admin bersih: broadcast multipart di /admin/broadcast (wajib
        # sesi email admin terverifikasi); POST /admin/login tidak dipakai lagi.
        clean_page = _admin_clean_page(path, split.query)
        if clean_page is not None:
            if clean_page == "broadcast":
                is_ajax = (self.headers.get("X-Broadcast-Ajax") or "").strip() == "1"
                if not _is_admin_request(self.headers):
                    if is_ajax:
                        self._send_json(401, {"ok": False, "error": "unauthorized"})
                    else:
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
