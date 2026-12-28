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


# Tema admin sama dengan web Next.js (gelap oranye, Fraunces +
# Instrument Sans + IBM Plex Mono). Font dan logo di-embed sebagai
# data URL: tanpa font, gambar, script, atau stylesheet eksternal.
_ADMIN_LOGO = 'data:image/png;base64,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'
_ADMIN_STYLE = r"""
@font-face{font-family:'Fraunces Variable';font-style:normal;font-display:swap;font-weight:100 900;src:url(data:font/woff2;base64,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) format('woff2-variations');unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}
@font-face{font-family:'Fraunces Variable';font-style:italic;font-display:swap;font-weight:100 900;src:url(data:font/woff2;base64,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) format('woff2-variations');unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}
@font-face{font-family:'Instrument Sans Variable';font-style:normal;font-display:swap;font-weight:400 700;src:url(data:font/woff2;base64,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) format('woff2-variations');unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}
@font-face{font-family:'IBM Plex Mono';font-style:normal;font-display:swap;font-weight:400;src:url(data:font/woff2;base64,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) format('woff2');unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}
@font-face{font-family:'IBM Plex Mono';font-style:normal;font-display:swap;font-weight:500;src:url(data:font/woff2;base64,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) format('woff2');unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}

:root{color-scheme:dark;--bg:#0e0d0b;--surface:#161410;--raised:#1e1b15;--ink:#f3ecdd;--secondary:#bdb49e;--muted:#948c74;--line:#2b271e;--line-soft:#211e16;--orange:#ff7d24;--orange-soft:#ffa25e;--orange-dim:rgba(255,125,36,.12);--ok:#cfe3b8;--bad:#ffb59d;--radius:18px;--serif:"Fraunces Variable",Georgia,serif;--sans:"Instrument Sans Variable",system-ui,-apple-system,sans-serif;--mono:"IBM Plex Mono",ui-monospace,monospace}
*{box-sizing:border-box;margin:0;padding:0}
html{overflow-x:clip}
body{min-height:100dvh;background:var(--bg);color:var(--ink);font:400 1rem/1.65 var(--sans);-webkit-font-smoothing:antialiased;overflow-x:clip}
a{color:var(--orange-soft);text-underline-offset:4px}
a:hover{color:var(--ink)}
:focus-visible{outline:2px solid var(--orange);outline-offset:3px;border-radius:4px}
::selection{background:var(--orange);color:#1a1206}
img{display:block}
h1,h2,h3{font-family:var(--serif);font-weight:540;line-height:1.08;letter-spacing:-.01em;text-wrap:balance}
h1 em{font-style:italic;color:var(--orange)}
.mono{font-family:var(--mono);font-variant-numeric:tabular-nums}
.muted{color:var(--muted)}
.ok{color:var(--ok)}
.bad{color:var(--bad)}
.eyebrow{display:flex;align-items:center;gap:14px;color:var(--orange);font-family:var(--mono);font-size:.72rem;letter-spacing:.16em;text-transform:uppercase}
.eyebrow:before{content:"";width:34px;height:1px;background:var(--orange)}
header.site{position:sticky;top:0;z-index:40;background:rgba(14,13,11,.92);border-bottom:1px solid var(--line-soft)}
.header-in{max-width:1240px;min-height:72px;margin:0 auto;padding:12px 28px;display:flex;align-items:center;gap:16px}
.logo{display:flex;align-items:center;gap:12px;color:var(--ink);text-decoration:none}
.logo img{width:40px;height:40px;border-radius:11px;object-fit:cover}
.logo-title{font-family:var(--serif);font-size:1.15rem;font-weight:560;letter-spacing:.01em;line-height:1.1}
.logo small{display:block;color:var(--muted);font-size:.72rem;font-family:var(--mono);letter-spacing:.02em}
.header-in .spacer{flex:1}
.pill{display:inline-flex;align-items:center;gap:8px;padding:7px 14px;border:1px solid var(--line);border-radius:999px;color:var(--secondary);font-family:var(--mono);font-size:.72rem;letter-spacing:.08em;text-transform:uppercase;white-space:nowrap}
.pill.accent{border-color:rgba(255,125,36,.45);color:var(--orange-soft)}
main.app{width:min(100%,1240px);margin:0 auto;padding:56px 28px 80px}
.admin-heading h1{margin:18px 0 14px;font-size:clamp(2.4rem,5vw,4rem)}
.admin-heading .lead{color:var(--secondary);max-width:580px;font-size:1.05rem}
.admin-nav{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:14px 24px;margin:40px 0 34px;padding-bottom:18px;border-bottom:1px solid var(--line-soft)}
.admin-tabs{display:flex;gap:4px;padding:5px;border:1px solid var(--line);border-radius:999px;background:var(--surface);max-width:100%;overflow-x:auto}
.admin-tabs a{display:inline-flex;align-items:center;gap:9px;min-height:46px;padding:11px 22px;border-radius:999px;color:var(--secondary);font-weight:580;font-size:.93rem;white-space:nowrap;text-decoration:none;transition:background .2s,color .2s}
.admin-tabs a:hover{color:var(--ink)}
.admin-tabs a.active{background:var(--orange);color:#1d1204}
.admin-exit{display:inline-flex;align-items:center;gap:9px;min-height:46px;color:var(--secondary);font-weight:550;font-size:.92rem;text-decoration:none;transition:color .2s}
.admin-exit:hover{color:var(--orange-soft)}
.admin-summary{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin-bottom:34px}
.admin-stat{padding:24px 26px;border-radius:var(--radius);background:linear-gradient(165deg,rgba(255,162,94,.06),rgba(22,20,16,.94) 48%);border:1px solid rgba(255,146,68,.14);box-shadow:inset 0 1px 0 rgba(255,248,235,.07),0 14px 32px rgba(0,0,0,.3);transition:transform .3s cubic-bezier(.22,1,.36,1),border-color .3s}
.admin-stat:hover{transform:translateY(-4px);border-color:rgba(255,146,68,.38)}
.admin-stat b{display:inline-block;font-family:var(--mono);font-size:clamp(1.9rem,3.1vw,2.55rem);font-weight:500;letter-spacing:-.04em;line-height:1.08;font-variant-numeric:tabular-nums;background:linear-gradient(180deg,#fffdf8 12%,#c6bca6 100%);-webkit-background-clip:text;background-clip:text;color:transparent}
.admin-stat.hot{border-color:rgba(255,134,48,.28);background:linear-gradient(155deg,rgba(255,125,36,.12),rgba(22,20,16,.94) 55%)}
.admin-stat.hot b{background:linear-gradient(180deg,#ffd1a3 0%,#ff8229 58%,#e65808 100%);-webkit-background-clip:text;background-clip:text;color:transparent;filter:drop-shadow(0 0 18px rgba(255,125,36,.32))}
.admin-stat span{display:block;margin-top:8px;color:var(--muted);font-family:var(--mono);font-size:.68rem;letter-spacing:.13em;text-transform:uppercase}
.card{background:var(--surface);border:1px solid var(--line-soft);border-radius:var(--radius);padding:32px;margin-bottom:22px}
.card h2{font-size:1.6rem;margin-bottom:12px}
.card h3{font-size:1.15rem;margin:26px 0 12px}
.card p{color:var(--secondary)}
.card p.muted{color:var(--muted)}
button,.btn{font:inherit;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:9px;min-height:50px;padding:13px 26px;border:0;border-radius:999px;background:var(--orange);color:#1d1204;font-weight:620;text-decoration:none;transition:background .2s,transform .2s}
button:hover,.btn:hover{background:var(--orange-soft);color:#1d1204}
button:disabled{opacity:.45;cursor:not-allowed}
button.ghost,.btn.ghost{background:none;border:1px solid var(--line);color:var(--secondary);font-weight:570}
button.ghost:hover,.btn.ghost:hover{border-color:rgba(255,125,36,.5);color:var(--orange-soft);background:none}
input,select,textarea{width:100%;padding:13px 16px;background:#100f0c;color:var(--ink);border:1px solid #3a3527;border-radius:13px;font:inherit;font-size:1rem;transition:border-color .2s,box-shadow .2s}
input[type=password]{min-height:54px}
input[type=file]{padding:11px 16px;color:var(--secondary)}
textarea{line-height:1.7;resize:vertical;min-height:180px}
textarea::placeholder,input::placeholder{color:#6f6957}
input:focus,select:focus,textarea:focus{border-color:var(--orange);outline:none;box-shadow:0 0 0 3px var(--orange-dim)}
label{display:block;color:var(--secondary);font-weight:550;margin:18px 0 8px}
.err{color:var(--bad);background:rgba(255,125,36,.07);border:1px solid rgba(255,181,157,.35);border-radius:13px;padding:13px 16px;margin:14px 0}
.notice{color:var(--orange-soft);background:var(--orange-dim);border:1px solid rgba(255,125,36,.35);border-radius:13px;padding:13px 16px;margin:14px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:16px;margin:20px 0}
.kv{padding:22px 24px;border-radius:var(--radius);background:linear-gradient(165deg,rgba(255,162,94,.05),rgba(24,21,16,.94) 50%);border:1px solid rgba(255,146,68,.14);box-shadow:inset 0 1px 0 rgba(255,248,235,.06);font-family:var(--mono);font-size:1.85rem;font-weight:500;letter-spacing:-.04em;line-height:1.08;font-variant-numeric:tabular-nums}
.kv b{display:block;margin-bottom:8px;color:var(--muted);font-family:var(--mono);font-size:.68rem;font-weight:500;letter-spacing:.13em;text-transform:uppercase}
.table-scroll{overflow-x:auto;scrollbar-width:thin;scrollbar-color:var(--orange) var(--line)}
.table-card{border:1px solid var(--line-soft);border-radius:var(--radius);background:var(--surface);overflow:hidden}
table{width:100%;border-collapse:collapse;font-size:.93rem}
caption{text-align:left;padding:18px 22px 0;color:var(--muted);font-family:var(--mono);font-size:.72rem;letter-spacing:.1em;text-transform:uppercase}
th{text-align:left;padding:18px 22px;color:var(--muted);font-family:var(--mono);font-size:.68rem;font-weight:500;letter-spacing:.13em;text-transform:uppercase;border-bottom:1px solid var(--line-soft)}
td{padding:16px 22px;border-bottom:1px solid var(--line-soft);vertical-align:middle}
tbody tr{transition:background .2s}
tbody tr:hover{background:var(--raised)}
tbody tr:last-child td{border-bottom:0}
td.date{white-space:nowrap;color:var(--secondary);font-size:.86rem}
.member-id{display:flex;align-items:center;gap:12px;min-width:0}
.member-id .mono{font-size:.88rem;overflow-wrap:anywhere}
.member-id small{display:block;color:var(--muted);font-family:var(--mono);font-size:.72rem}
.member-ava{flex:none;width:36px;height:36px;border-radius:11px;display:grid;place-items:center;background:var(--raised);color:var(--secondary);border:1px solid var(--line-soft)}
.member-ava.web{color:#f0a8a8;border-color:rgba(235,115,115,.32);background:rgba(235,115,115,.08)}
.member-ava svg{width:17px;height:17px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.source-badge,.status-badge{display:inline-flex;align-items:center;gap:7px;padding:5px 12px;border-radius:999px;border:1px solid var(--line);color:var(--secondary);font-size:.8rem;font-weight:570;white-space:nowrap}
.source-badge svg{width:14px;height:14px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.source-badge.telegram{color:#bcd3e8;border-color:rgba(140,180,220,.35)}
.source-badge.web{color:#f0a8a8;border-color:rgba(235,115,115,.38)}
.status-badge .dot{width:7px;height:7px;border-radius:50%;background:var(--muted)}
.status-badge.on{color:var(--ok);border-color:rgba(207,227,184,.4)}
.status-badge.on .dot{background:#a8d47e;box-shadow:0 0 0 4px rgba(168,212,126,.14)}
.empty-state{text-align:center;color:var(--muted);padding:36px 8px}
.row{display:flex;flex-wrap:wrap;align-items:center;gap:10px}
.bcast-toolbar{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0}
.bcast-toolbar button{min-height:38px;padding:7px 13px;border-radius:10px;border:1px solid var(--line);background:rgba(255,255,255,.025);color:var(--secondary);font-family:var(--sans);font-size:.86rem;font-weight:580;transition:color .2s,border-color .2s,background .2s}
.bcast-toolbar button:hover{color:var(--orange-soft);border-color:rgba(255,125,36,.5);background:var(--orange-dim)}
.bcast-preview-wrap{margin:16px 0 6px}
.bcast-preview-label{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:8px;color:var(--muted);font-family:var(--mono);font-size:.7rem;letter-spacing:.12em;text-transform:uppercase}
.bcast-preview{background:#12151a;border:1px solid rgba(140,180,220,.2);border-radius:16px 16px 16px 6px;padding:16px 18px;min-height:64px;white-space:pre-wrap;word-break:break-word;overflow-wrap:anywhere;line-height:1.65;color:#eff3f8;font-size:.95rem}
.bcast-preview:empty:before{content:"Pratinjau tampilan pesan di Telegram akan muncul di sini.";color:var(--muted)}
.bcast-preview a{color:#7cc2ff;text-decoration:underline;text-underline-offset:3px}
.bcast-preview code{font-family:var(--mono);font-size:.86em;padding:2px 6px;border-radius:6px;background:rgba(124,194,255,.12);color:#9fd4ff}
.bcast-preview pre{font-family:var(--mono);font-size:.84em;padding:12px 14px;border-radius:10px;background:#0b0d11;border:1px solid rgba(140,180,220,.16);overflow-x:auto;margin:8px 0;white-space:pre}
.bcast-preview blockquote{margin:8px 0;padding:6px 12px;border-left:3px solid #6ab3f3;background:rgba(106,179,243,.09);border-radius:0 8px 8px 0;color:#dce6f2}
.bcast-preview tg-spoiler{background:rgba(243,236,221,.22);color:transparent;border-radius:4px;padding:0 4px;cursor:pointer;transition:color .2s,background .2s}
.bcast-preview tg-spoiler:hover,.bcast-preview tg-spoiler.revealed{color:#eff3f8;background:rgba(243,236,221,.08)}
.bcast-guide{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0 4px}
.bcast-guide span{font-family:var(--mono);font-size:.72rem;color:var(--muted);padding:3px 9px;border-radius:999px;border:1px solid var(--line-soft);background:rgba(255,255,255,.02)}
.bcast-counter{font-size:.82rem;margin:8px 2px 0;color:var(--muted);font-family:var(--mono)}
.bcast-help{font-size:.83rem;margin-top:8px;color:var(--muted)}
.bcast-submit{margin-top:22px}
.bcast-inline-err{display:none;margin-top:12px;padding:12px 15px;border-radius:12px;border:1px solid rgba(255,181,157,.38);background:rgba(255,120,90,.09);color:var(--bad);font-size:.88rem}
.bcast-inline-err.show{display:block}
.bcast-modal-bg{position:fixed;inset:0;z-index:90;display:none;place-items:center;padding:18px;background:rgba(7,6,5,.78);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px)}
.bcast-modal-bg.open{display:grid}
.bcast-modal{width:min(100%,460px);padding:26px 24px 22px;border-radius:22px;background:linear-gradient(165deg,rgba(255,162,94,.08),rgba(20,18,14,.98) 45%);border:1px solid rgba(255,146,68,.3);box-shadow:0 30px 70px rgba(0,0,0,.65),inset 0 1px 0 rgba(255,248,235,.08)}
.bcast-modal h3{font-family:var(--serif);font-size:1.45rem;font-weight:550;margin:0 0 8px}
.bcast-modal p{color:var(--secondary);font-size:.9rem;line-height:1.6;margin:0 0 14px}
.bcast-modal-actions{display:flex;gap:10px;justify-content:flex-end;margin-top:20px;flex-wrap:wrap}
.bcast-modal-actions button{min-height:44px;padding:10px 20px;font-size:.9rem}
.bcast-prog-head{display:flex;align-items:baseline;justify-content:space-between;gap:12px;margin:12px 0 10px}
.bcast-prog-count{font-family:var(--mono);font-size:1.65rem;font-weight:600;letter-spacing:-.03em;color:var(--ink)}
.bcast-prog-pct{font-family:var(--mono);font-size:.9rem;color:var(--orange-soft)}
.bcast-prog-track{height:10px;border-radius:999px;background:rgba(255,255,255,.07);overflow:hidden;border:1px solid var(--line-soft)}
.bcast-prog-fill{height:100%;width:0;border-radius:999px;background:linear-gradient(90deg,#ea5e0c,#ff7d24,#ffaa66);box-shadow:0 0 16px rgba(255,125,36,.45);transition:width .35s cubic-bezier(.22,1,.36,1)}
.bcast-prog-fill.done{background:linear-gradient(90deg,#52b788,#8be0a4);box-shadow:0 0 16px rgba(110,231,160,.4)}
.bcast-prog-chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.bcast-prog-chip{font-family:var(--mono);font-size:.76rem;padding:4px 11px;border-radius:999px;border:1px solid var(--line);color:var(--secondary);background:rgba(255,255,255,.025)}
.bcast-prog-chip.ok{color:var(--ok);border-color:rgba(191,232,176,.35)}
.bcast-prog-chip.bad{color:var(--bad);border-color:rgba(255,180,158,.35)}
.bcast-spin{display:inline-block;width:13px;height:13px;border:2px solid rgba(255,162,94,.3);border-top-color:var(--orange);border-radius:50%;animation:bcastSpin .8s linear infinite;vertical-align:-2px;margin-right:8px}
@keyframes bcastSpin{to{transform:rotate(360deg)}}
.login-wrap{width:min(100%,1240px);margin:0 auto;padding:64px 28px 80px;display:grid;place-items:center}
.login-inner{width:min(100%,460px)}
.login-inner .logo{margin-bottom:34px}
.login-inner .logo img{width:52px;height:52px;border-radius:14px}
.login-inner h1{margin:18px 0 14px;font-size:clamp(2.4rem,6vw,3.4rem)}
.login-inner .lead{color:var(--secondary);margin-bottom:30px}
.login-card{padding:30px}
.login-card h2{font-size:1.35rem}
.login-card label{margin-top:20px}
.login-card button{width:100%;margin-top:20px}
.logo{flex:none;min-width:0}.logo img{flex:none}.logo-title,.logo small{white-space:nowrap}.pill{flex:none}.header-in{flex-wrap:wrap;row-gap:8px}.admin-pager{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px 24px;padding:18px 22px;border-top:1px solid var(--line-soft);color:var(--muted);font-size:.86rem}.pager-btns{display:inline-flex;flex-wrap:wrap;align-items:center;gap:8px}.pager-btns a{display:inline-flex;align-items:center;justify-content:center;min-height:42px;min-width:42px;padding:8px 14px;border:1px solid var(--line);border-radius:999px;color:var(--secondary);font-weight:570;text-decoration:none}.pager-btns a:hover{color:var(--orange-soft);border-color:rgba(255,125,36,.5)}.pager-btns a.current{background:var(--orange);border-color:var(--orange);color:#1d1204}.pager-btns .disabled{opacity:.4;pointer-events:none}.pager-ellipsis{display:inline-flex;align-items:center;justify-content:center;min-width:24px;color:var(--muted)}.site-footer{padding:22px 16px calc(22px + env(safe-area-inset-bottom));color:var(--muted);font-family:var(--mono);font-size:.72rem;letter-spacing:.06em;text-align:center;border-top:1px solid var(--line-soft)}
@media(max-width:860px){.admin-summary{grid-template-columns:1fr 1fr;gap:12px}.admin-stat{padding:18px}.card{padding:24px 20px}}
.admin-panel{display:none}.admin-panel.active{display:block;animation:adminTabIn .18s ease}
@keyframes adminTabIn{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
.stats-subtabs{display:inline-flex;flex-wrap:wrap;gap:5px;margin:0 0 24px;padding:5px;border-radius:14px;border:1px solid rgba(255,146,68,.2);background:linear-gradient(180deg,rgba(26,23,18,.95),rgba(17,15,12,.96));box-shadow:inset 0 1px 0 rgba(255,248,235,.06)}
.stats-subtabs button{min-height:36px;padding:7px 16px;border-radius:10px;border:1px solid transparent;background:transparent;color:var(--secondary);font-size:.84rem;font-weight:580;cursor:pointer;transition:background .18s,color .18s,box-shadow .18s,border-color .18s}
.stats-subtabs button:hover{color:var(--ink);background:rgba(255,255,255,.045)}
.stats-subtabs button.active{background:linear-gradient(135deg,#ffaa66,#ff7d24 58%,#ea5e0c);color:#191005;font-weight:660;box-shadow:0 6px 18px rgba(255,125,36,.32),inset 0 1px 0 rgba(255,255,255,.35)}
.stats-block{position:relative;overflow:hidden;margin-bottom:24px;padding:28px 28px 26px;border-radius:20px;border:1px solid rgba(255,146,68,.16);background:radial-gradient(640px 260px at 92% 0%,rgba(255,125,36,.08),transparent 65%),linear-gradient(168deg,rgba(28,24,18,.94),rgba(15,13,10,.98) 65%);box-shadow:0 22px 48px rgba(0,0,0,.38),inset 0 1px 0 rgba(255,248,235,.07)}
.stats-block.hidden{display:none}
.stats-block-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:20px}
.stats-block-head h2{margin:0 0 6px;font-size:1.55rem}
.stats-block-head p{margin:0;color:var(--secondary);font-size:.9rem;max-width:58ch}
.stats-totals{display:flex;gap:10px;flex-wrap:wrap}
.stats-total-pill{padding:9px 14px;border-radius:13px;border:1px solid rgba(255,248,235,.09);background:rgba(255,255,255,.03);display:flex;flex-direction:column;gap:2px;min-width:112px}
.stats-total-pill.hot{border-color:rgba(255,146,68,.35);background:linear-gradient(160deg,rgba(255,135,54,.14),rgba(255,135,54,.03))}
.stats-total-pill small{font-family:var(--mono);font-size:.64rem;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.stats-total-pill b{font-family:var(--mono);font-size:1.2rem;font-weight:600;color:var(--ink);font-variant-numeric:tabular-nums}
.stats-total-pill.hot b{color:var(--orange-soft)}
.src-panel{padding:16px 18px;border-radius:15px;border:1px solid var(--line-soft);background:rgba(10,9,7,.55);margin-bottom:22px}
.src-panel-top{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:10px;font-family:var(--mono);font-size:.7rem;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.src-stack{height:10px;border-radius:999px;background:rgba(255,255,255,.06);overflow:hidden;display:flex;gap:2px;padding:1px;border:1px solid rgba(255,255,255,.05)}
.src-seg{height:100%;border-radius:999px;transition:width .4s ease}
.src-seg.bot{background:linear-gradient(90deg,#5aa5ef,#87c4ff)}
.src-seg.miniapp{background:linear-gradient(90deg,#ea5e0c,#ff9a4d)}
.src-seg.web{background:linear-gradient(90deg,#df6b6b,#f3a1a1)}
.src-legend{display:flex;flex-wrap:wrap;gap:10px;margin-top:12px}
.src-chip{display:inline-flex;align-items:center;gap:8px;padding:6px 12px;border-radius:999px;border:1px solid var(--line-soft);background:rgba(255,255,255,.025);font-size:.82rem;color:var(--secondary)}
.src-chip i{width:8px;height:8px;border-radius:50%;display:inline-block}
.src-chip i.bot{background:#73b7fa;box-shadow:0 0 8px rgba(115,183,250,.55)}
.src-chip i.miniapp{background:#ff8c3a;box-shadow:0 0 8px rgba(255,140,58,.55)}
.src-chip i.web{background:#ee8b8b;box-shadow:0 0 8px rgba(238,139,139,.5)}
.src-chip b{font-family:var(--mono);color:var(--ink);font-weight:600}
.src-chip span.pct{font-family:var(--mono);font-size:.74rem;color:var(--muted)}
.rank-cols{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}
.rank-box{padding:18px 18px 16px;border-radius:16px;border:1px solid var(--line-soft);background:linear-gradient(180deg,rgba(22,19,15,.84),rgba(13,12,10,.92))}
.rank-box-head{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:14px;padding-bottom:10px;border-bottom:1px solid var(--line-soft)}
.rank-box-head h3{margin:0;font-size:.98rem;font-family:var(--sans);font-weight:620;color:var(--ink)}
.rank-box-head span{font-family:var(--mono);font-size:.68rem;letter-spacing:.1em;text-transform:uppercase;color:var(--orange-soft);padding:3px 9px;border-radius:999px;background:var(--orange-dim);border:1px solid rgba(255,146,68,.26)}
.rank-list{display:flex;flex-direction:column;gap:9px}
.rank-item{padding:10px 12px;border-radius:12px;border:1px solid rgba(255,248,235,.05);background:rgba(255,255,255,.018);transition:border-color .2s,background .2s,transform .2s}
.rank-item:hover{border-color:rgba(255,146,68,.28);background:rgba(255,146,68,.045);transform:translateX(2px)}
.rank-top{display:flex;align-items:center;gap:10px;margin-bottom:7px}
.rank-badge{flex:none;min-width:28px;height:24px;padding:0 7px;border-radius:8px;display:inline-grid;place-items:center;font-family:var(--mono);font-size:.72rem;font-weight:600;color:var(--muted);background:rgba(255,255,255,.04);border:1px solid var(--line-soft)}
.rank-badge.r1{color:#1b1104;background:linear-gradient(135deg,#ffd98a,#ff9b3d);border-color:rgba(255,217,138,.6);box-shadow:0 4px 12px rgba(255,155,61,.32)}
.rank-badge.r2{color:#15181d;background:linear-gradient(135deg,#e8eef5,#b4c0ce);border-color:rgba(232,238,245,.5)}
.rank-badge.r3{color:#1b1109;background:linear-gradient(135deg,#f0b384,#c97a46);border-color:rgba(240,179,132,.45)}
.rank-name{flex:1;min-width:0;font-family:var(--mono);font-size:.84rem;color:var(--ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rank-val{flex:none;font-family:var(--mono);font-size:.84rem;font-weight:600;color:var(--orange-soft);font-variant-numeric:tabular-nums}
.rank-bar{height:5px;border-radius:999px;background:rgba(255,255,255,.06);overflow:hidden}
.rank-bar span{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,rgba(255,125,36,.55),#ff9f55)}
.rank-item.top1 .rank-bar span{background:linear-gradient(90deg,#ea5e0c,#ff9b3d,#ffd48a)}
.rank-empty{padding:26px 12px;text-align:center;color:var(--muted);font-size:.88rem}
@media(max-width:860px){.rank-cols{grid-template-columns:1fr}}
@media(max-width:720px){main.app{padding:38px 18px 56px}.header-in{padding:12px 18px}.admin-summary{grid-template-columns:1fr 1fr}.admin-tabs{width:100%}.admin-tabs a{flex:1;justify-content:center;padding:11px 12px}th,td{padding:13px 14px}.login-wrap{padding:44px 18px 56px}input,textarea{font-size:16px}.stats-block{padding:20px 16px}}
"""


_ADMIN_NAV_ITEMS = (
    ("member", "Pengguna"),
    ("broadcast", "Broadcast"),
    ("stats", "Statistik"),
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
    """Judul halaman admin + tab navigasi (berpindah halaman tanpa reload)."""
    links = []
    icons = {
        "member": "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2 M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8 M22 21v-2a4 4 0 0 0-3-3.9 M16 3a4 4 0 0 1 0 8",
        "broadcast": "M3 10v4a2 2 0 0 0 2 2h4l11 5V3L9 8H5a2 2 0 0 0-2 2 M9 8v8 M6 16l1 5h3l-1-5",
        "stats": "M3 3v18h18 M8 16v-4 M13 16V6 M18 16V9",
    }
    for page, label in _ADMIN_NAV_ITEMS:
        cls = "active" if page == active else ""
        href = f"/admin/{page}"
        links.append(
            f'<a class="{cls}" href="{href}" data-admin-tab="{page}">'
            f'<svg aria-hidden="true" viewBox="0 0 24 24"><path d="{icons[page]}"/></svg>{label}</a>'
        )
    return (
        '<main class="app"><div class="admin-heading">'
        '<p class="eyebrow">Panel Admin</p>'
        f'<h1 id="admin-page-title">{title}</h1><p class="lead" id="admin-page-lead">{lead}</p></div>'
        '<nav class="admin-nav" aria-label="Admin"><div class="admin-tabs">'
        + "".join(links)
        + ('<a class="active" aria-current="page" href="/admin/feedback">Masukan</a>'
           if active == "feedback" else '<a href="/admin/feedback">Masukan</a>')
        + '</div><a class="admin-refresh" href="" onclick="location.reload();return false">↻ Perbarui data</a></nav>'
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
            f'<td style="white-space:normal;min-width:14em;overflow-wrap:anywhere">{context}{message}</td></tr>'
        )
    if not rows:
        rows.append('<tr><td colspan="4" class="empty-state">Belum ada masukan di halaman ini.</td></tr>')
    links = []
    if older:
        links.append('<a href="/admin/feedback">Masukan terbaru</a>')
    if len(entries) > 30:
        links.append(f'<a href="/admin/feedback?before={entries[29]["id"]}">Masukan lebih lama</a>')
    pager = '<div class="admin-pager">' + " ".join(links) + '</div>' if links else ""
    return ('<section class="table-card"><div class="table-scroll"><table>'
            '<caption>Daftar masukan</caption><thead><tr><th scope="col">Waktu</th><th scope="col">Jenis</th>'
            '<th scope="col">Pengirim</th><th scope="col">Masukan</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table></div>" + pager + "</section>")


def _admin_page(title: str, content: str) -> str:
    return (
        '<!doctype html><html lang="id"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="theme-color" content="#0e0d0b">'
        '<link rel="icon" type="image/png" href="' + _ADMIN_LOGO + '">'
        f'<title>{html.escape(title)}</title><style>{_ADMIN_STYLE}</style>'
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
        '<h1>Akses <em>admin</em>.</h1>'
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
        '<label for="bcast-target">Kirim ke</label>'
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
        '<div class="bcast-guide" aria-label="Ringkasan format Telegram">'
        '<span>&lt;b&gt;tebal&lt;/b&gt;</span>'
        '<span>&lt;i&gt;miring&lt;/i&gt;</span>'
        '<span>&lt;u&gt;garis bawah&lt;/u&gt;</span>'
        '<span>&lt;s&gt;coret&lt;/s&gt;</span>'
        '<span>&lt;code&gt;salin&lt;/code&gt;</span>'
        '<span>&lt;blockquote&gt;kutipan&lt;/blockquote&gt;</span>'
        '<span>&lt;tg-spoiler&gt;spoiler&lt;/tg-spoiler&gt;</span>'
        '<span>&lt;a href="https://..."&gt;link&lt;/a&gt;</span>'
        '</div>'
        '<div class="bcast-preview-wrap">'
        '<div class="bcast-preview-label"><span>Pratinjau di Telegram</span><span>Enter &amp; link otomatis aktif</span></div>'
        '<div class="bcast-preview" id="bcast-preview" aria-label="Preview pesan"></div>'
        '</div>'
        '<label for="bcast-photo">Gambar (opsional)</label>'
        '<input id="bcast-photo" type="file" name="photo" accept="image/*">'
        '<label for="bcast-photo-url">atau URL gambar (opsional)</label>'
        '<input id="bcast-photo-url" type="url" name="photo_url" placeholder="https://...">'
        '<p class="muted bcast-help">Kalau ada gambar, pesan jadi caption foto '
        '(maks 1024 karakter). Kalau file dan URL sama-sama diisi, file yang dipakai. '
        'Ukuran file maksimal 4 MB.</p>'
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
        content = (_admin_header("feedback")
                   + _admin_heading("feedback", "Masukan", "Kritik, saran, dan laporan link rusak dari pengguna.")
                   + _admin_feedback_list(entries, cursor is not None) + "</main>")
        self._send_html(200, _admin_page("Admin | Masukan", content), {"Cache-Control": "private, no-store"})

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
