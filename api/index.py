"""Vercel serverless function: Telegram webhook untuk BelajarAI_SkyBOT.

POST /api/index.py (atau /api/telegram/webhook via rewrite di vercel.json)
menerima update Telegram, memverifikasi header
`X-Telegram-Bot-Api-Secret-Token` terhadap TELEGRAM_WEBHOOK_SECRET, lalu
memprosesnya via python-telegram-bot Application (initialize sekali per
instance warm, lalu process_update per request).

Tidak ada versi web di sini — endpoint ini HANYA webhook Telegram.
Mode polling lokal tetap jalan lewat `python bot.py`.
"""

from __future__ import annotations

import time
_import_started = time.perf_counter()

import asyncio
import hmac
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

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

    def do_GET(self) -> None:  # noqa: N802 - nama wajib BaseHTTPRequestHandler
        self._send_json(200, {
            "ok": True, "service": "belajar-ai-bot-webhook",
            "catalog_title": bot_module.CATALOG_TITLE,
            "catalog_skills": bot_module.CATALOG_SNAPSHOT["count"],
            "useful_repositories": len(bot_module.USEFUL_REPOSITORIES),
        })

    def do_POST(self) -> None:  # noqa: N802 - nama wajib BaseHTTPRequestHandler
        # Baca body DULU (wajib, supaya koneksi keep-alive tidak salah parse
        # sisa body sebagai request berikutnya), baru verifikasi secret.
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b""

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
