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

Tidak ada versi web di sini — endpoint ini HANYA webhook Telegram.
Mode polling lokal tetap jalan lewat `python bot.py`.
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
import sys
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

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


async def _fetch_admin_users() -> list[dict[str, Any]]:
    """Daftar user dari tabel Neon `users` (read-only)."""
    pool = await bot_module.get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT user_id, username, unlocked_at, unlock_expires_at "
            "FROM users ORDER BY unlocked_at DESC"
        )
    return [dict(r) for r in rows]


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


def _admin_login_html(admin_path: str, error: bool = False) -> str:
    msg = '<p>Password salah.</p>' if error else ""
    return (
        "<!doctype html><html lang=\"id\"><head><meta charset=\"utf-8\">"
        "<title>Admin — Belajar AI</title></head><body>"
        "<h1>Admin</h1>" + msg +
        f"<form method=\"post\" action=\"{html.escape(admin_path)}\">"
        "<label>Password <input type=\"password\" name=\"password\" required></label> "
        "<button type=\"submit\">Masuk</button></form></body></html>"
    )


def _admin_list_html(users: list[dict[str, Any]]) -> str:
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    rows = []
    for u in users:
        expires = u["unlock_expires_at"]
        status = "Aktif" if expires is not None and expires > now else "Kadaluarsa"
        rows.append(
            "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
                html.escape(str(u["user_id"])),
                html.escape(str(u["username"] or "—")),
                html.escape(str(u["unlocked_at"])),
                html.escape(str(u["unlock_expires_at"])),
                status,
            )
        )
    return (
        "<!doctype html><html lang=\"id\"><head><meta charset=\"utf-8\">"
        "<title>Admin — Daftar User</title></head><body>"
        "<h1>Daftar User</h1>"
        f"<p>Total: {len(users)} user</p>"
        "<table border=\"1\"><thead><tr><th>User ID</th><th>Username</th>"
        "<th>Unlock</th><th>Berakhir</th><th>Status</th></tr></thead><tbody>"
        + "".join(rows) +
        "</tbody></table></body></html>"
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

    def _handle_admin_get(self, token: str) -> None:
        admin_path = f"/admin/{token}"
        if _admin_session_valid(_admin_cookie_value(self.headers)):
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
        else:
            self._send_html(200, _admin_login_html(admin_path))

    def _handle_admin_post(self, raw: bytes, token: str) -> None:
        admin_path = f"/admin/{token}"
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
            cookie = (
                f"{_ADMIN_COOKIE}={_admin_session_value()}; HttpOnly; Secure; "
                f"SameSite=Lax; Path={admin_path}; Max-Age={_ADMIN_COOKIE_MAX_AGE}"
            )
            self._send_redirect(admin_path, {"Set-Cookie": cookie})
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
            self._send_html(401, _admin_login_html(admin_path, error=True))

    def do_GET(self) -> None:  # noqa: N802 - nama wajib BaseHTTPRequestHandler
        split = urlsplit(self.path)
        path = self._route_path(self.path)
        # /admin HANYA di path rahasia; tanpa token / token salah -> 404.
        token = _admin_request_token(path, split.query)
        if token is not None:
            if _admin_path_token_valid(token):
                self._handle_admin_get(token)
            else:
                self._send_json(404, {"ok": False, "error": "not found"})
            return
        if path in ("/", "/api/index.py"):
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

        # Login admin: hanya di path rahasia, hanya lewat POST body form.
        token = _admin_request_token(path, split.query)
        if token is not None:
            if _admin_path_token_valid(token):
                self._handle_admin_post(raw, token)
            else:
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
