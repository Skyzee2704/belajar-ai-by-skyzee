"""Test webhook Vercel (api/index.py) + alur tombol inline secara lokal.

Jalankan:  venv/bin/python test_webhook.py

1) WebhookTest (16 test HTTP lokal):
   - GET / -> 200 health (catalog_repositories=77, catalog_categories=9)
   - POST tanpa secret / secret salah -> 403
   - POST JSON rusak -> 400
   - POST /start palsu + secret benar -> 200 DAN baris quiz_state tercatat
     di Postgres (bukti update diproses end-to-end sampai DB)
   - POST /start kedua (user sama) -> 200 lagi (bukti instance warm +
     loop permanen bertahan antar request)
   - GET /admin / /admin/login tanpa sesi -> 200 form login
   - GET /admin/<token-tes> tanpa sesi -> 200 form login (tanpa hash di body)
   - GET /api/index.py?admin_token=<token-tes> (simulasi rewrite Vercel)
     -> 200 form login
   - GET /admin/<token-tes> cookie salah -> 200 form login lagi
   - GET /admin/<token-tes> token salah / /admin/xyz -> 404
   - POST /admin/<token-tes> password salah -> 401 pesan generik
   - POST password salah saat DB rate limit down -> 500 (fail closed)
   - POST password salah 5x dari 1 IP -> percobaan ke-6 kena 429 (lockout)
   - POST /admin/login password benar (digest di-patch ke password tes)
     -> 303 /admin/member + cookie sesi Path=/admin
   - GET /admin/<token-tes> cookie sesi valid (diturunkan dari digest)
     -> 303 /admin/member + Set-Cookie (pintu masuk lama tetap jalan)
   - Halaman admin bersih (Sky, 5 Des 2026): /admin/member, /admin/broadcast,
     /admin/stats — tanpa cookie -> 303 /admin/login; dengan cookie valid ->
     200 halaman masing-masing + nav bar; tiap halaman HANYA memuat
     seksinya sendiri (member = daftar user; broadcast = form compose;
     stats = Repo Terpopuler + catatan metode v2 dan histori gabungan); rewrite
     /api/index.py?admin_page=<halaman> jalan
   - Broadcast admin (Sky, 5 Des 2026): teks follow X/Threads persis yang
     di-approve; POST /admin/<token>/broadcast token salah / GET -> 404;
     send_id sama 2x -> kirim sekali saja (hasil lama dikembalikan);
     rewrite /api/index.py?admin_token=..&broadcast=1 jalan; 1 user gagal
     -> yang lain tetap terkirim + tercatat di failures; body tidak
     valid (pesan kosong/kepanjangan, parse_mode bukan HTML, JSON rusak)
     -> 400 tanpa ada pesan terkirim; resume broadcast (8 Des 2026):
     klaim 'sending' > 35 detik dilanjutkan dari last_user_id (atau dari
     indeks sent+failed untuk klaim lama), progres per user; klaim muda
     <= 35 detik hanya kembalikan progres; klaim basi tanpa info posisi
     -> ditandai 'stale', TIDAK PERNAH kirim ulang
   - UI broadcast di /admin/broadcast (Sky, 5 Des 2026): halaman broadcast
     memuat form compose (toolbar Tebal/Miring/Garis bawah/Coret/Kode/Link +
     preview + penghitung karakter + gambar file/URL); POST form tanpa
     gambar -> send_message + halaman hasil; POST form + file gambar ->
     send_photo dengan caption; POST form + URL gambar -> send_photo
     dengan URL; caption >1024 dengan gambar / pesan kosong / file bukan
     gambar / token salah -> 400/404 tanpa ada yang terkirim; POST form
     tanpa cookie -> 303 /admin/login tanpa ada yang terkirim
   - Analitik repo (Sky, 5 Des 2026): GET /r/<nama> -> 302 ke URL asli +
     1 click tercatat (rewrite ?r= juga jalan); repo tidak dikenal -> 404;
     /skill detail, kategori, dan Cari Repo tidak mencatat event;
     semua link repo memakai redirect
     /r/<nama> dengan label tetap GitHub/Drive/Link; /admin/stats memuat
     seksi Repo Terpopuler (top 20 all-time + top 10 7 hari, agregat saja)
     + catatan metode v2, hanya menghitung klik

2) ButtonFlowTest (offline dengan AsyncMock, tanpa jaringan Telegram):
   - Unlocked user klik "Cari Repo" -> EDIT pesan menu jadi prompt kata kunci + set awaiting_search
   - User kirim teks kata kunci -> HASIL di-EDIT ke pesan prompt yang sama (1 bubble); teks biasa tanpa flag diabaikan
   - Klik "Kategori" & /kategori -> 9 tombol kategori + tombol Back ke Menu Utama
   - Klik kategori -> halaman daftar repo kategori itu (paginasi 6/halaman)
   - Locked user klik menu / kategori -> dapat prompt kuis Shopee (di-EDIT, bukan pesan baru)
   - Navigasi 1 bubble: semua perpindahan menu memakai edit_message_text, bukan reply_text baru
   - Repo Berguna lama (penthera/autoclip/claude-shorts-skills) sudah gabung
     ke katalog baru — tidak ada lagi menu:repos
   - Pure helpers: index repo lokal (77 repo / 9 kategori), batas 4096 char,
     menu utama 2 baris (termasuk tombol Tutorial) & command tanpa /tutorial & /cari
   - Menu Tutorial inline: gate kuis saat terkunci, daftar 3 tutorial,
     detail terisi (Muse) + placeholder (3B token) + Back (1 bubble)
   - /skill <kata kunci>: cari repo -> kartu detail / daftar / tidak ditemukan

DATABASE_URL default ke Postgres lokal (127.0.0.1:5433). Token & secret
dibaca dari .env.local (tidak pernah di-print).
"""

import http.client
import hashlib
import html
import importlib.util
import json
import os
import sys
import threading
import asyncio
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("DATABASE_URL", "postgresql://postgres@127.0.0.1:5433/postgres")

import bot  # noqa: E402
from telegram.ext import CommandHandler  # noqa: E402
from telegram.ext import ExtBot
from telegram import User, Message, Chat

_spec = importlib.util.spec_from_file_location("webhook_index", ROOT / "api" / "index.py")
webhook = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(webhook)

FAKE_USER = 999888777
BUTTON_USER = 999777666

# Token path admin KHUSUS tes: hash-nya di-patch ke modul webhook saat
# WebhookTest jalan (token asli TIDAK PERNAH ada di tes / repo).
TEST_ADMIN_TOKEN = "a" * 64
TEST_ADMIN_PATH = f"/admin/{TEST_ADMIN_TOKEN}"
TEST_ADMIN_IP_WRONG = "203.0.113.50"
TEST_ADMIN_IP_LOCKOUT = "203.0.113.99"

# NOTE: entities bot_command WAJIB ada — Telegram asli selalu mengirimnya
# untuk /start, dan CommandHandler PTB mengabaikan perintah tanpa entity itu.
FAKE_UPDATE = {
    "update_id": 123456789,
    "message": {
        "message_id": 1,
        "date": 1733070000,
        "chat": {"id": FAKE_USER, "type": "private"},
        "from": {"id": FAKE_USER, "is_bot": False, "first_name": "Test"},
        "text": "/start",
        "entities": [{"offset": 0, "length": 6, "type": "bot_command"}],
    },
}


async def _cleanup_user(user_id: int) -> None:
    pool = await bot.get_pool()
    async with pool.acquire() as conn:
        for table in ("quiz_state", "quiz_answers", "click_logs", "shopee_clicks", "users"):
            await conn.execute(f"DELETE FROM {table} WHERE user_id = $1", user_id)


async def _cleanup_admin_ip(ip: str) -> None:
    await bot.init_db_pg()
    pool = await bot.get_pool()
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM admin_login_attempts WHERE ip = $1", ip)


async def _seed_broadcast_users(user_ids: list[int]) -> None:
    """Sisipkan user palsu ke tabel `users` untuk uji broadcast."""
    await bot.init_db_pg()
    pool = await bot.get_pool()
    async with pool.acquire() as conn:
        for uid in user_ids:
            await conn.execute(
                "INSERT INTO users (user_id, username, unlocked_at, "
                "unlock_expires_at) VALUES ($1, $2, now(), "
                "now() + interval '1 hour') "
                "ON CONFLICT (user_id) DO UPDATE SET username = EXCLUDED.username",
                uid,
                f"bcast{uid}",
            )


async def _broadcast_user_count() -> int:
    pool = await bot.get_pool()
    async with pool.acquire() as conn:
        return await conn.fetchval("SELECT count(*) FROM users")


async def _cleanup_broadcast(send_id: str, user_ids: list[int]) -> None:
    pool = await bot.get_pool()
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM broadcasts WHERE send_id = $1", send_id)
        for uid in user_ids:
            await conn.execute("DELETE FROM users WHERE user_id = $1", uid)


async def _cleanup_broadcast_form(user_ids: list[int]) -> None:
    """Bersihkan baris broadcasts dari form UI admin (send_id admin-ui-*)
    + user palsu."""
    pool = await bot.get_pool()
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM broadcasts WHERE send_id LIKE 'admin-ui-%'")
        for uid in user_ids:
            await conn.execute("DELETE FROM users WHERE user_id = $1", uid)


def _make_sample_repos() -> list[dict[str, Any]]:
    """6 repo bug-bounty + 1 tool + 1 games-building untuk uji cari & kategori."""
    items: list[dict[str, Any]] = []
    for idx in range(1, 7):
        name = f"bb-repo-{idx:02d}"
        items.append(
            {
                "name": name,
                "repo": f"author-{idx:02d}/{name}",
                "author": f"author-{idx:02d}",
                "url": f"https://github.com/author-{idx:02d}/{name}",
                "category": "bug-bounty",
                "category_name": "Bug Bounty",
                "description": f"Deskripsi bug bounty nomor {idx} untuk recon dan validasi.",
            }
        )
    items.append(
        {
            "name": "penthera",
            "repo": "danoszz/penthera",
            "author": "danoszz",
            "url": "https://github.com/danoszz/penthera",
            "category": "tool",
            "category_name": "Tool",
            "description": "Agen keamanan cyber offline untuk aplikasi dan AI coding tools.",
        }
    )
    items.append(
        {
            "name": "img2threejs",
            "repo": "img2threejs/img2threejs",
            "author": "img2threejs",
            "url": "https://github.com/img2threejs/img2threejs",
            "category": "games-building",
            "category_name": "Games Building",
            "description": "Rebuild objek di gambar referensi sebagai model 3D prosedural Three.js.",
        }
    )
    return items


def _make_context(user_data: dict | None = None):
    return SimpleNamespace(
        user_data={} if user_data is None else user_data,
        args=[],
        bot=SimpleNamespace(edit_message_text=AsyncMock()),
        application=SimpleNamespace(bot_data={"http_session": SimpleNamespace(closed=False)}),
    )


def _make_callback_update(user_id: int, data: str, username: str = "tester"):
    user = SimpleNamespace(id=user_id, username=username, first_name="Tester")
    msg = SimpleNamespace(
        message_id=777,
        chat=SimpleNamespace(id=user_id),
        reply_text=AsyncMock(),
    )
    query = SimpleNamespace(
        data=data,
        message=msg,
        answer=AsyncMock(),
        edit_message_text=AsyncMock(),
    )
    return SimpleNamespace(
        effective_user=user,
        effective_message=msg,
        callback_query=query,
    )


def _make_message_update(user_id: int, text: str, username: str = "tester"):
    user = SimpleNamespace(id=user_id, username=username, first_name="Tester")
    msg = SimpleNamespace(text=text, reply_text=AsyncMock())
    return SimpleNamespace(
        effective_user=user,
        effective_message=msg,
        effective_chat=SimpleNamespace(id=user_id),
        callback_query=None,
    )


def _collect_callbacks(markup) -> list[str]:
    return [
        btn.callback_data
        for row in markup.inline_keyboard
        for btn in row
        if btn.callback_data
    ]


class ShopeeGoSignatureTest(unittest.TestCase):
    """Jalur HMAC lama (tombol di pesan lama) — tetap diverifikasi server."""

    def setUp(self):
        self.secret_patch = patch.object(bot, "TELEGRAM_WEBHOOK_SECRET", "test-only-shopee-secret")
        self.secret_patch.start()
        self.addCleanup(self.secret_patch.stop)
        self.brand = bot.SHOPEE_LINKS[0]["brand"]
        self.signature = bot._shopee_go_signature(FAKE_USER, self.brand)
        self.params = {"u": [str(FAKE_USER)], "b": [self.brand], "s": [self.signature]}

    def test_generated_signature_is_valid(self):
        self.assertEqual(self.params["u"], [str(FAKE_USER)])
        self.assertEqual(self.params["b"], [self.brand])
        self.assertTrue(bot.verify_shopee_go_signature(FAKE_USER, self.brand, self.signature))
        with patch.object(bot, "SHOPEE_LINKS", [{"brand": "Brand & café", "url": "https://example.com"}]):
            signature = bot._shopee_go_signature(FAKE_USER, "Brand & café")
            self.assertTrue(bot.verify_shopee_go_signature(FAKE_USER, "Brand & café", signature))

    def test_wrong_signature_rejected(self):
        wrong = ("0" if self.signature[0] != "0" else "1") + self.signature[1:]
        self.assertFalse(bot.verify_shopee_go_signature(FAKE_USER, self.brand, wrong))

    def test_signature_for_another_user_rejected(self):
        self.assertFalse(bot.verify_shopee_go_signature(FAKE_USER + 1, self.brand, self.signature))

    def test_signature_for_another_brand_rejected(self):
        self.assertFalse(bot.verify_shopee_go_signature(FAKE_USER, bot.SHOPEE_LINKS[1]["brand"], self.signature))

    def test_unknown_brand_and_invalid_user_rejected(self):
        for user_id, brand in ((FAKE_USER, "unknown"), (0, self.brand), (-1, self.brand), (2**63, self.brand)):
            with self.subTest(user_id=user_id, brand=brand):
                signature = bot._shopee_go_signature(user_id, brand)
                self.assertFalse(bot.verify_shopee_go_signature(user_id, brand, signature))

    def test_missing_secret_fails_closed(self):
        with patch.object(bot, "TELEGRAM_WEBHOOK_SECRET", ""):
            self.assertFalse(bot.verify_shopee_go_signature(FAKE_USER, self.brand, self.signature))

    def test_malformed_signature_rejected(self):
        for signature in ("", "bad", "é" * 64, "a" * 65):
            with self.subTest(length=len(signature)):
                self.assertFalse(bot.verify_shopee_go_signature(FAKE_USER, self.brand, signature))


class AdminTimeDisplayTest(unittest.TestCase):
    def test_wita_date_and_year_rollover(self):
        for utc, expected in (
            (datetime(2026, 12, 1, 19, 15, 42, tzinfo=timezone.utc), "02 Des 2026, 03:15 WITA"),
            (datetime(2026, 12, 31, 17, 5, tzinfo=timezone.utc), "01 Jan 2027, 01:05 WITA"),
            (datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc), "01 Mei 2026, 08:00 WITA"),
        ):
            with self.subTest(utc=utc):
                self.assertEqual(webhook._admin_time_wita(utc), expected)
        self.assertEqual(webhook._admin_time_wita(None), "—")

    def test_both_columns_use_wita_and_status_uses_original_time(self):
        now = datetime(2026, 12, 1, 19, 45, tzinfo=timezone.utc)
        users = [
            {"user_id": 1, "username": "active", "unlocked_at": now - timedelta(minutes=30),
             "unlock_expires_at": now + timedelta(minutes=30)},
            {"user_id": 2, "username": "expired", "unlocked_at": now - timedelta(hours=1),
             "unlock_expires_at": now},
            {"user_id": 3, "username": None, "unlocked_at": None,
             "unlock_expires_at": None},
        ]
        with patch.object(webhook, "datetime") as clock:
            clock.now.return_value = now
            body = webhook._admin_list_html(users)
        self.assertIn('<td class="mono date">02 Des 2026, 03:15 WITA</td>', body)
        self.assertIn('<td class="mono date">02 Des 2026, 04:15 WITA</td>', body)
        self.assertLess(body.index("@active"), body.index("@expired"))
        self.assertIn("ID 3<", body)
        self.assertIn('<td class="mono date">02 Des 2026, 03:45 WITA</td>', body)
        self.assertIn("<b>3</b><span>Total pengguna</span>", body)
        self.assertIn("<b>1</b><span>Akses aktif</span>", body)
        self.assertEqual(
            body.count('<span class="status-badge on"><span class="dot"></span>Aktif</span>'), 1
        )
        self.assertEqual(body.count(">Kedaluwarsa</span>"), 2)
        self.assertEqual(users[0]["unlock_expires_at"], now + timedelta(minutes=30))


class WebhookTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        async def fake_get_me(self, *args, **kwargs):
            user = User(111111, "CatalogTest", True, username="BelajarAI_SkyBOT")
            object.__setattr__(self, "_bot_user", user)
            return user
        cls.patches = [
            patch.object(ExtBot, "get_me", fake_get_me),
            patch.object(ExtBot, "send_message", AsyncMock(return_value=Message(1, bot._utc_now(), Chat(FAKE_USER, "private")))),
            patch.object(ExtBot, "send_photo", AsyncMock(return_value=Message(1, bot._utc_now(), Chat(FAKE_USER, "private")))),
            patch.object(ExtBot, "set_my_commands", AsyncMock(return_value=True)),
        ]
        for p in cls.patches:
            p.start()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), webhook.handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.secret = bot.TELEGRAM_WEBHOOK_SECRET
        assert cls.secret, "TELEGRAM_WEBHOOK_SECRET kosong di .env.local"
        # Password & token path admin khusus tes (nilai produksi tidak ada di kode/tes).
        cls._orig_admin_password = os.environ.get("ADMIN_PASSWORD")
        cls._orig_admin_token = os.environ.get("ADMIN_PATH_TOKEN")
        cls._test_admin_password = "tes-admin-password-unit-123"
        os.environ["ADMIN_PASSWORD"] = cls._test_admin_password
        os.environ["ADMIN_PATH_TOKEN"] = TEST_ADMIN_TOKEN

    @classmethod
    def tearDownClass(cls):
        if cls._orig_admin_password is None:
            os.environ.pop("ADMIN_PASSWORD", None)
        else:
            os.environ["ADMIN_PASSWORD"] = cls._orig_admin_password
        if cls._orig_admin_token is None:
            os.environ.pop("ADMIN_PATH_TOKEN", None)
        else:
            os.environ["ADMIN_PATH_TOKEN"] = cls._orig_admin_token
        cls.server.shutdown()
        cls.server.server_close()
        # Semua akses DB lewat loop permanen webhook (pool terikat ke loop itu).
        webhook._run(_cleanup_user(FAKE_USER))
        if webhook._application:
            webhook._run(webhook._application.shutdown())
            webhook._run(bot.post_shutdown(webhook._application))
        else:
            webhook._run(bot.close_pool())
        for p in reversed(cls.patches):
            p.stop()

    def _req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=90)
        hdrs = dict(headers or {})
        payload = None
        if body is not None:
            payload = body if isinstance(body, (bytes, str)) else json.dumps(body)
            hdrs.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=payload, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, json.loads(data.decode("utf-8")) if data else {}

    def _req_raw(self, method, path, body=None, headers=None):
        """Request mentah (untuk /admin yang merespons HTML, bukan JSON)."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=90)
        hdrs = dict(headers or {})
        payload = body.encode("utf-8") if isinstance(body, str) else body
        conn.request(method, path, body=payload, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        conn.close()
        return resp.status, resp_headers, data.decode("utf-8", errors="replace")

    def test_get_health(self):
        status, data = self._req("GET", "/")
        self.assertEqual(status, 200)
        self.assertTrue(data.get("ok"))
        # Katalog terbaru: 91 repo dalam 12 kategori.
        self.assertEqual(data.get("catalog_repositories"), len(bot.REPO_INDEX))
        self.assertEqual(data.get("catalog_categories"), len(bot.REPO_CATEGORIES))
        self.assertEqual(data.get("catalog_title"), bot.CATALOG_TITLE)

    def test_telegram_html_sanitizer_allows_supported_tags(self):
        """Sanitizer HTML Telegram: tag yang diizinkan lolos apa adanya."""
        self.assertEqual(
            bot._telegram_html("<b>tebal</b> dan <i>miring</i>"),
            "<b>tebal</b> dan <i>miring</i>",
        )
        self.assertEqual(
            bot._telegram_html(
                "<strong>s</strong> <em>e</em> <u>u</u> <s>s</s> "
                "<code>c</code> <blockquote>q</blockquote>"
            ),
            "<strong>s</strong> <em>e</em> <u>u</u> <s>s</s> "
            "<code>c</code> <blockquote>q</blockquote>",
        )
        self.assertEqual(bot._telegram_html("<pre>x = 1</pre>"), "<pre>x = 1</pre>")
        self.assertEqual(
            bot._telegram_html('<a href="https://x.com">tautan</a>'),
            '<a href="https://x.com">tautan</a>',
        )

    def test_telegram_html_sanitizer_escapes_disallowed_tags_and_attrs(self):
        """Sanitizer: <script>/<img>/<div> + atribut onclick di-escape/dibuang."""
        self.assertEqual(
            bot._telegram_html("<script>alert(1)</script>"),
            "&lt;script&gt;alert(1)&lt;/script&gt;",
        )
        self.assertEqual(
            bot._telegram_html("<img src=x onerror=y>"),
            "&lt;img src=x onerror=y&gt;",
        )
        self.assertEqual(
            bot._telegram_html("<div>hi</div>"),
            "&lt;div&gt;hi&lt;/div&gt;",
        )
        self.assertEqual(
            bot._telegram_html('<b onclick="evil()">x</b>'), "<b>x</b>"
        )
        self.assertEqual(
            bot._telegram_html('<a href="https://x.com" onclick="e()">x</a>'),
            '<a href="https://x.com">x</a>',
        )

    def test_telegram_html_sanitizer_rejects_dangerous_href(self):
        """Sanitizer: href javascript:/data: ditolak (tag jadi teks biasa)."""
        out = bot._telegram_html('<a href="javascript:alert(1)">klik</a>')
        self.assertNotIn("<a href", out)
        self.assertIn("klik", out)
        out = bot._telegram_html('<a href="data:text/html;base64,x">klik</a>')
        self.assertNotIn("<a href", out)
        self.assertIn("klik", out)
        out = bot._telegram_html('<a href="//evil.com/x">klik</a>')
        self.assertNotIn("<a href", out)

    def test_telegram_html_sanitizer_plain_text_and_unclosed_tags(self):
        """Sanitizer: teks polos tidak berubah; tag tak tertutup ditutup aman."""
        self.assertEqual(bot._telegram_html("halo dunia"), "halo dunia")
        self.assertEqual(bot._telegram_html(""), "")
        self.assertEqual(bot._telegram_html(None), "")
        self.assertEqual(
            bot._telegram_html("a & b < c"), "a &amp; b &lt; c"
        )
        self.assertEqual(bot._telegram_html("<b>tebal"), "<b>tebal</b>")
        self.assertEqual(bot._telegram_html("<b><i>x"), "<b><i>x</i></b>")
        self.assertEqual(bot._telegram_html("x</b>y"), "x&lt;/b&gt;y")
        self.assertEqual(
            bot._telegram_html("<b><i>x</b>y"), "<b><i>x</i></b>y"
        )
        # Di dalam <pre> tidak ada entity lain yang diteruskan.
        self.assertEqual(
            bot._telegram_html("<pre><b>x</b></pre>"),
            "<pre>&lt;b&gt;x&lt;/b&gt;</pre>",
        )
        # Isi tutorial Muse tersanitasi aman tanpa membuang tag HTML valid Telegram.
        muse_body = bot.TUTORIALS_BY_ID["muse-account"]["body"]
        self.assertIn("2LEUGW", bot._telegram_html(muse_body))

    def _go_path(self, **overrides):
        """URL HMAC lama (/go?u=..&b=..&s=..) — jalur fallback pesan lama."""
        params = {
            "u": str(FAKE_USER),
            "b": bot.SHOPEE_LINKS[0]["brand"],
            "s": bot._shopee_go_signature(FAKE_USER, bot.SHOPEE_LINKS[0]["brand"]),
        }
        params.update(overrides)
        return "/go?" + urlencode(params)

    def _go_short_path(self):
        """Terbitkan soal untuk FAKE_USER, kembalikan (path pendek, soal)."""
        question = webhook._run(bot.issue_quiz_question(FAKE_USER, "tester"))
        return bot.build_shopee_go_url(question), question

    def _shopee_clicks(self):
        async def fetch():
            await bot.init_db_pg()
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                return await conn.fetch(
                    "SELECT user_id, link_url, clicked_at FROM shopee_clicks WHERE user_id = $1",
                    FAKE_USER,
                )
        return webhook._run(fetch())

    def test_go_valid_records_click_then_redirects_302(self):
        self._shopee_clicks()  # Schema siap untuk cleanup, tanpa init Telegram.
        webhook._run(_cleanup_user(FAKE_USER))
        before = bot._utc_now()
        with patch.object(webhook, "_get_application", AsyncMock(side_effect=AssertionError("unexpected Telegram init"))):
            status, headers, body = self._req_raw("GET", self._go_path())
        self.assertEqual(status, 302)
        self.assertEqual(headers.get("location"), bot.SHOPEE_LINKS[0]["url"])
        self.assertEqual(headers.get("cache-control"), "no-store")
        self.assertEqual(headers.get("referrer-policy"), "no-referrer")
        self.assertEqual(body, "")
        clicks = self._shopee_clicks()
        self.assertEqual(len(clicks), 1)
        self.assertEqual(clicks[0]["link_url"], bot.SHOPEE_LINKS[0]["url"])
        self.assertGreaterEqual(clicks[0]["clicked_at"], before)
        self.assertLessEqual(clicks[0]["clicked_at"], bot._utc_now())

    def test_go_generated_api_url_and_repeated_clicks_are_recorded(self):
        self._shopee_clicks()
        webhook._run(_cleanup_user(FAKE_USER))
        url = "/api/index.py?" + urlencode({
            "go": "1", "u": FAKE_USER,
            "b": bot.SHOPEE_LINKS[0]["brand"],
            "s": bot._shopee_go_signature(FAKE_USER, bot.SHOPEE_LINKS[0]["brand"]),
        })
        for _ in range(2):
            status, headers, _ = self._req_raw("GET", url)
            self.assertEqual(status, 302)
            self.assertEqual(headers.get("location"), bot.SHOPEE_LINKS[0]["url"])
        self.assertEqual(len(self._shopee_clicks()), 2)

    def test_go_short_link_records_click_then_redirects_302(self):
        self._shopee_clicks()
        webhook._run(_cleanup_user(FAKE_USER))
        path, question = self._go_short_path()
        before = bot._utc_now()
        with patch.object(webhook, "_get_application", AsyncMock(side_effect=AssertionError("unexpected Telegram init"))):
            status, headers, body = self._req_raw("GET", path)
        self.assertEqual(status, 302)
        self.assertEqual(headers.get("location"), question["link_url"])
        self.assertEqual(headers.get("cache-control"), "no-store")
        self.assertEqual(body, "")
        clicks = self._shopee_clicks()
        self.assertEqual(len(clicks), 1)
        self.assertEqual(clicks[0]["link_url"], question["link_url"])
        self.assertGreaterEqual(clicks[0]["clicked_at"], before)

    def test_go_short_link_via_rewrite_query(self):
        """Rewrite vercel.json: /shopee-link<N>/<kode> -> /api/index.py?go=1&idx=N&code=..."""
        self._shopee_clicks()
        webhook._run(_cleanup_user(FAKE_USER))
        path, question = self._go_short_path()
        parts = urlsplit(path).path.strip("/").split("/")
        idx = parts[0][len("shopee-link"):]
        code = parts[1]
        rewrite_path = "/api/index.py?" + urlencode({"go": "1", "idx": idx, "code": code})
        status, headers, _ = self._req_raw("GET", rewrite_path)
        self.assertEqual(status, 302)
        self.assertEqual(headers.get("location"), question["link_url"])
        self.assertEqual(len(self._shopee_clicks()), 1)

    def test_go_short_link_invalid_never_records_or_redirects(self):
        self._shopee_clicks()
        webhook._run(_cleanup_user(FAKE_USER))
        path, question = self._go_short_path()
        parts = urlsplit(path).path.strip("/").split("/")
        idx = parts[0][len("shopee-link"):]
        code = parts[1]
        wrong_idx = "2" if idx != "2" else "1"
        paths = [
            f"/shopee-link{idx}/xxxxxxxx",
            f"/shopee-link{idx}/short",
            f"/shopee-link{wrong_idx}/{code}",
            f"/shopee-link5/{code}",
            f"/shopee-link{idx}/",
            "/api/index.py?go=1&idx=" + idx + "&code=xxxxxxxx",
            "/api/index.py?go=1&idx=" + wrong_idx + "&code=" + code,
            "/api/index.py?go=1&code=" + code,
        ]
        with patch.object(bot, "record_shopee_click", AsyncMock()) as record:
            for p in paths:
                with self.subTest(path=p):
                    status, headers, body = self._req_raw("GET", p)
                    self.assertEqual(status, 404)
                    self.assertNotIn("location", headers)
                    self.assertEqual(body, "not found")
            record.assert_not_awaited()
        self.assertEqual(len(self._shopee_clicks()), 0)

    def test_go_invalid_requests_never_record_or_redirect(self):
        self._shopee_clicks()
        webhook._run(_cleanup_user(FAKE_USER))
        paths = [
            "/go", "/go?u=1&b=x", self._go_path(s="bad"),
            self._go_path(u=FAKE_USER + 1),
            self._go_path(b=bot.SHOPEE_LINKS[1]["brand"]),
            self._go_path(u="not-a-number"), self._go_path(u=str(2**63)),
            self._go_path(s="é" * 64), self._go_path() + "&u=42",
            self._go_path() + "&b=other", self._go_path() + "&s=other",
        ]
        with patch.object(bot, "record_shopee_click", AsyncMock()) as record:
            for path in paths:
                with self.subTest(case=paths.index(path)):
                    status, headers, body = self._req_raw("GET", path)
                    self.assertEqual(status, 404)
                    self.assertNotIn("location", headers)
                    self.assertEqual(body, "not found")
            record.assert_not_awaited()
        self.assertEqual(len(self._shopee_clicks()), 0)

    def test_go_record_failure_returns_retry_without_redirect(self):
        self._shopee_clicks()
        webhook._run(_cleanup_user(FAKE_USER))
        with patch.object(bot, "record_shopee_click", AsyncMock(side_effect=RuntimeError("fixture"))):
            status, headers, body = self._req_raw("GET", self._go_path())
        self.assertEqual(status, 500)
        self.assertEqual(body, "coba lagi")
        self.assertNotIn("location", headers)
        self.assertEqual(len(self._shopee_clicks()), 0)

    def test_go_schema_failure_returns_retry_without_redirect(self):
        with patch.object(bot, "init_db_pg", AsyncMock(side_effect=RuntimeError("fixture"))):
            status, headers, body = self._req_raw("GET", self._go_path())
        self.assertEqual(status, 500)
        self.assertEqual(body, "coba lagi")
        self.assertNotIn("location", headers)

    def test_go_click_unlocks_confirmation_for_active_question_end_to_end(self):
        self._shopee_clicks()
        webhook._run(_cleanup_user(FAKE_USER))
        webhook._run(bot.issue_quiz_question(FAKE_USER, "tester"))
        status, _, _ = self._req_raw("GET", self._go_path())
        self.assertEqual(status, 302)
        update = _make_callback_update(FAKE_USER, "quiz:open")
        update.callback_query.message.text = ""
        with patch.object(bot, "check_telegram_membership",
                          new=AsyncMock(return_value=True)):
            webhook._run(bot.cb_quiz_open(update, _make_context()))
        self.assertTrue(webhook._run(bot.get_quiz_state(FAKE_USER))["link_opened"])
        update.callback_query.edit_message_text.assert_awaited_once()

    def test_post_no_secret_forbidden(self):
        status, _ = self._req("POST", "/", FAKE_UPDATE)
        self.assertEqual(status, 403)

    def test_post_noop_diagnostics_requires_secret_and_sends_no_message(self):
        status, _ = self._req("POST", "/", {"update_id": 90000003})
        self.assertEqual(status, 403)
        before = ExtBot.send_message.await_count
        status, data = self._req("POST", "/", {"update_id": 90000003},
            {"X-Telegram-Bot-Api-Secret-Token": self.secret})
        self.assertEqual(status, 200)
        self.assertIn("pool_init_ms", data["startup_timings"])
        self.assertIn("set_my_commands_ms", data["startup_timings"])
        self.assertEqual(ExtBot.send_message.await_count, before)

    def test_post_wrong_secret_forbidden(self):
        status, _ = self._req(
            "POST", "/", FAKE_UPDATE,
            {"X-Telegram-Bot-Api-Secret-Token": "salah"},
        )
        self.assertEqual(status, 403)

    def test_post_invalid_json(self):
        status, _ = self._req(
            "POST", "/", "{bukan json",
            {"X-Telegram-Bot-Api-Secret-Token": self.secret},
        )
        self.assertEqual(status, 400)

    def test_post_start_update_processed_to_db(self):
        """POST /start palsu -> 200, dan soal kuis tercatat di Postgres."""
        webhook._run(_cleanup_user(FAKE_USER))
        status, data = self._req(
            "POST", "/", FAKE_UPDATE,
            {"X-Telegram-Bot-Api-Secret-Token": self.secret},
        )
        self.assertEqual(status, 200, f"respons: {data}")
        self.assertTrue(data.get("ok"))
        state = webhook._run(bot.get_quiz_state(FAKE_USER))
        self.assertIsNotNone(state, "soal kuis harus tercatat di DB setelah /start")
        self.assertIn(state["brand"], ["Credifox", "Tyeso", "Raingel", "Cuculemon"])
        self.assertEqual(state["attempts"], 0)
        self.assertFalse(state["link_opened"], "soal baru harus TERKUNCI")

    def test_second_update_warm_instance(self):
        """Request kedua di instance yang sama harus tetap 200 (loop/pool bertahan)."""
        status, data = self._req(
            "POST", "/", FAKE_UPDATE,
            {"X-Telegram-Bot-Api-Secret-Token": self.secret},
        )
        self.assertEqual(status, 200, f"respons: {data}")
        self.assertTrue(data.get("ok"))

    # --- /admin: secret path + login form + rate limit + daftar user ---
    # (hash-only, tanpa password/token plaintext; token tes di-patch di atas)

    def test_admin_get_clean_login_form(self):
        """GET /admin dan /admin/login (tanpa sesi) -> 200 form login."""
        for path in ("/admin", "/admin/login"):
            with self.subTest(path=path):
                status, _, body = self._req_raw("GET", path)
                self.assertEqual(status, 200)
                self.assertIn("<form", body)
                self.assertIn('type="password"', body)
                self.assertIn('<form method="post">', body)
                self.assertNotIn(self._test_admin_password, body)
                self.assertNotIn(TEST_ADMIN_TOKEN, body)
                self.assertNotIn("admin_session=", body)
                self.assertNotIn("Daftar User", body)

    def test_admin_get_clean_login_via_rewrite_query(self):
        """Simulasi rewrite Vercel: /api/index.py?admin_page=login."""
        status, _, body = self._req_raw("GET", "/api/index.py?admin_page=login")
        self.assertEqual(status, 200)
        self.assertIn("<form", body)
        self.assertIn('type="password"', body)

    def test_admin_get_unknown_subpath_404(self):
        """Path /admin yang bukan halaman bersih & bukan token -> 404."""
        for path in ("/admin/xyz", "/admin/member/extra", "/admin/" + "b" * 63):
            with self.subTest(path=path):
                status, _, body = self._req_raw("GET", path)
                self.assertEqual(status, 404)
                self.assertNotIn("<form", body)

    def test_admin_get_malformed_query_token_404(self):
        """Simulasi rewrite /admin/:token dengan segmen bukan 64-hex
        (mis. /admin/xyz live): /api/index.py?admin_token=xyz -> 404,
        bukan health JSON."""
        status, data = self._req("GET", "/api/index.py?admin_token=xyz")
        self.assertEqual(status, 404)
        self.assertFalse(data.get("ok"))

    def test_admin_post_malformed_query_token_404(self):
        """POST lewat rewrite token bukan 64-hex -> 404, bukan webhook."""
        status, _ = self._req(
            "POST", "/api/index.py?admin_token=xyz", FAKE_UPDATE,
            {"X-Telegram-Bot-Api-Secret-Token": self.secret},
        )
        self.assertEqual(status, 404)

    def test_admin_get_wrong_token_404(self):
        status, _, body = self._req_raw("GET", "/admin/" + "b" * 64)
        self.assertEqual(status, 404)
        self.assertNotIn("<form", body)

    def test_admin_get_via_rewrite_query_token_shows_login_form(self):
        """Simulasi rewrite Vercel /admin/:token -> /api/index.py?admin_token=:token."""
        status, _, body = self._req_raw(
            "GET", f"/api/index.py?admin_token={TEST_ADMIN_TOKEN}"
        )
        self.assertEqual(status, 200)
        self.assertIn("<form", body)
        self.assertNotIn(TEST_ADMIN_TOKEN, body)
        self.assertIn('<form method="post">', body)
        self.assertNotIn(self._test_admin_password, body)

    def test_admin_get_via_rewrite_wrong_query_token_404(self):
        status, _, body = self._req_raw(
            "GET", "/api/index.py?admin_token=" + "b" * 64
        )
        self.assertEqual(status, 404)
        self.assertNotIn("<form", body)

    def test_admin_get_without_session_shows_login_form(self):
        status, headers, body = self._req_raw("GET", TEST_ADMIN_PATH)
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("content-type", ""))
        self.assertIn("<form", body)
        self.assertIn('type="password"', body)
        self.assertNotIn(TEST_ADMIN_TOKEN, body)
        self.assertIn('<form method="post">', body)
        # Tidak ada hash/digest di respons mana pun.
        self.assertNotIn(self._test_admin_password, body)
        self.assertNotIn(TEST_ADMIN_TOKEN, body)
        self.assertNotIn("admin_session=", body)
        self.assertNotIn("Daftar User", body)

    def test_admin_get_with_invalid_session_shows_login_form(self):
        status, _, body = self._req_raw(
            "GET", TEST_ADMIN_PATH, headers={"Cookie": "admin_session=ngawur"},
        )
        self.assertEqual(status, 200)
        self.assertIn("<form", body)
        self.assertNotIn("Daftar User", body)

    def test_admin_post_wrong_password_401(self):
        try:
            status, _, body = self._req_raw(
                "POST", TEST_ADMIN_PATH, "password=salah123",
                {
                    "Content-Type": "application/x-www-form-urlencoded",
                    "X-Forwarded-For": TEST_ADMIN_IP_WRONG,
                },
            )
            self.assertEqual(status, 401)
            self.assertIn("Password salah", body)
            self.assertNotIn(self._test_admin_password, body)
            self.assertNotIn("Daftar User", body)
        finally:
            webhook._run(_cleanup_admin_ip(TEST_ADMIN_IP_WRONG))

    def test_admin_post_record_failure_500(self):
        """DB rate limit down -> 500 (fail closed), bukan 401 diam-diam."""
        async def _raise(*args, **kwargs):
            raise RuntimeError("db down (simulasi)")

        try:
            with patch.object(webhook, "_admin_record_failure", _raise):
                status, _, body = self._req_raw(
                    "POST", TEST_ADMIN_PATH, "password=salah123",
                    {
                        "Content-Type": "application/x-www-form-urlencoded",
                        "X-Forwarded-For": TEST_ADMIN_IP_WRONG,
                    },
                )
            self.assertEqual(status, 500)
            self.assertNotIn("Daftar User", body)
        finally:
            webhook._run(_cleanup_admin_ip(TEST_ADMIN_IP_WRONG))

    def test_admin_post_wrong_password_5x_locks_out_429(self):
        """5x gagal dari 1 IP -> percobaan ke-6 kena 429 (lockout 15 menit)."""
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Forwarded-For": TEST_ADMIN_IP_LOCKOUT,
        }
        try:
            for i in range(5):
                status, _, _ = self._req_raw(
                    "POST", TEST_ADMIN_PATH, "password=salah123", headers,
                )
                self.assertEqual(status, 401, f"percobaan ke-{i + 1}")
            status, _, body = self._req_raw(
                "POST", TEST_ADMIN_PATH, "password=salah123", headers,
            )
            self.assertEqual(status, 429)
            self.assertIn("Terlalu banyak", body)
        finally:
            webhook._run(_cleanup_admin_ip(TEST_ADMIN_IP_LOCKOUT))

    def test_admin_legacy_get_with_valid_session_redirects_to_member(self):
        """GET /admin/<token> lama + cookie valid -> 303 /admin/member
        + Set-Cookie sesi (Path=/admin). Pintu masuk lama tetap jalan."""
        cookie = webhook._admin_session_value()
        status, headers, body = self._req_raw(
            "GET", TEST_ADMIN_PATH, headers={"Cookie": f"admin_session={cookie}"},
        )
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("location"), "/admin/member")
        set_cookie = headers.get("set-cookie", "")
        self.assertIn("admin_session=", set_cookie)
        self.assertIn("Path=/admin", set_cookie)
        self.assertNotIn(TEST_ADMIN_TOKEN, body)

    def test_admin_clean_pages_without_session_redirect_to_login(self):
        """Halaman bersih tanpa cookie -> 303 /admin/login."""
        for path in ("/admin/member", "/admin/broadcast", "/admin/stats"):
            with self.subTest(path=path):
                status, headers, body = self._req_raw("GET", path)
                self.assertEqual(status, 303)
                self.assertEqual(headers.get("location"), "/admin/login")
                self.assertNotIn("Daftar User", body)

    def test_admin_clean_pages_with_invalid_session_redirect_to_login(self):
        status, headers, _ = self._req_raw(
            "GET", "/admin/member", headers={"Cookie": "admin_session=ngawur"},
        )
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("location"), "/admin/login")

    def test_admin_clean_pages_via_rewrite_query(self):
        """Simulasi rewrite Vercel: /api/index.py?admin_page=<halaman>."""
        cookie = webhook._admin_session_value()
        headers = {"Cookie": f"admin_session={cookie}"}
        for page, marker in (
            ("member", "Daftar User"),
            ("broadcast", "Kirim Pesan ke Semua User"),
            ("stats", "Repo Terpopuler"),
        ):
            with self.subTest(page=page):
                status, _, body = self._req_raw(
                    "GET", f"/api/index.py?admin_page={page}", headers=headers,
                )
                self.assertEqual(status, 200, body[:200])
                self.assertIn(marker, body)

    def test_admin_login_get_with_valid_session_redirects_to_member(self):
        """GET /admin/login saat sudah login -> 303 /admin/member."""
        cookie = webhook._admin_session_value()
        status, headers, _ = self._req_raw(
            "GET", "/admin/login", headers={"Cookie": f"admin_session={cookie}"},
        )
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("location"), "/admin/member")

    def test_admin_get_with_valid_session_shows_users(self):
        """GET /admin/member + cookie sesi valid -> 200 daftar user
        (hanya member — tanpa form broadcast / stats)."""
        async def _insert():
            await bot.init_db_pg()
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                return await conn.fetchrow(
                    "INSERT INTO users (user_id, username, unlocked_at, "
                    "unlock_expires_at) VALUES ($1, $2, now(), "
                    "now() + interval '1 hour') "
                    "ON CONFLICT (user_id) DO UPDATE SET username = EXCLUDED.username, "
                    "unlocked_at = EXCLUDED.unlocked_at, "
                    "unlock_expires_at = EXCLUDED.unlock_expires_at "
                    "RETURNING unlocked_at, unlock_expires_at",
                    555444333, "admintest",
                )
        inserted = webhook._run(_insert())
        try:
            cookie = webhook._admin_session_value()
            status, _, body = self._req_raw(
                "GET", "/admin/member", headers={"Cookie": f"admin_session={cookie}"},
            )
            self.assertEqual(status, 200, f"respons: {body[:200]}")
            self.assertIn("Daftar User", body)
            self.assertIn("555444333", body)
            self.assertIn("admintest", body)
            for column in ("unlocked_at", "unlock_expires_at"):
                local = inserted[column].astimezone(timezone(timedelta(hours=8)))
                months = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
                          "Jul", "Agu", "Sep", "Okt", "Nov", "Des")
                expected = f"{local:%d} {months[local.month - 1]} {local:%Y, %H:%M} WITA"
                self.assertIn(f'<td class="mono date">{expected}</td>', body)
            self.assertIn("Aktif", body)
            self.assertIn("Total:", body)
            # Nav bar ke 3 halaman bersih, tapi bukan isi halaman lain.
            self.assertIn('href="/admin/member"', body)
            self.assertIn('href="/admin/broadcast"', body)
            self.assertIn('href="/admin/stats"', body)
            self.assertNotIn("Kirim Pesan ke Semua User", body)
            self.assertNotIn("Repo Terpopuler", body)
            self.assertNotIn(self._test_admin_password, body)
            self.assertNotIn(TEST_ADMIN_TOKEN, body)
            self.assertNotIn(TEST_ADMIN_TOKEN, body)
        finally:
            webhook._run(_cleanup_user(555444333))

    def test_admin_login_post_correct_password_redirects_to_member(self):
        """POST /admin/login password benar -> 303 /admin/member + cookie
        sesi Path=/admin (menggunakan env ADMIN_PASSWORD khusus tes)."""
        orig_password = os.environ.get("ADMIN_PASSWORD")
        test_password = "tes-login-ok-123"
        os.environ["ADMIN_PASSWORD"] = test_password
        try:
            status, headers, _ = self._req_raw(
                "POST", "/admin/login",
                f"password={test_password}",
                {
                    "Content-Type": "application/x-www-form-urlencoded",
                    "X-Forwarded-For": "203.0.113.77",
                },
            )
            self.assertEqual(status, 303)
            self.assertEqual(headers.get("location"), "/admin/member")
            set_cookie = headers.get("set-cookie", "")
            self.assertIn("admin_session=", set_cookie)
            self.assertIn("Path=/admin", set_cookie)
            self.assertIn("HttpOnly", set_cookie)
        finally:
            if orig_password is None:
                os.environ.pop("ADMIN_PASSWORD", None)
            else:
                os.environ["ADMIN_PASSWORD"] = orig_password
            webhook._run(_cleanup_admin_ip("203.0.113.77"))

    def test_admin_login_post_wrong_password_401(self):
        """POST /admin/login password salah -> 401 (lockout tetap berlaku)."""
        try:
            status, _, body = self._req_raw(
                "POST", "/admin/login", "password=salah123",
                {
                    "Content-Type": "application/x-www-form-urlencoded",
                    "X-Forwarded-For": TEST_ADMIN_IP_WRONG,
                },
            )
            self.assertEqual(status, 401)
            self.assertIn("Password salah", body)
            self.assertNotIn("Daftar User", body)
        finally:
            webhook._run(_cleanup_admin_ip(TEST_ADMIN_IP_WRONG))

    # --- Broadcast sekali-kirim (Sky, 5 Des 2026) ---
    _BROADCAST_USERS = [111222333, 222333444, 333444555]

    def _broadcast_body(self, send_id, **overrides):
        body = {
            "send_id": send_id,
            "message": bot.build_broadcast_social_message(),
            "parse_mode": "HTML",
        }
        body.update(overrides)
        return body

    def _send_count(self):
        """Jumlah pesan Telegram terkirim (mock ExtBot.send_message)."""
        return ExtBot.send_message.await_count

    def _photo_count(self):
        """Jumlah foto Telegram terkirim (mock ExtBot.send_photo)."""
        return ExtBot.send_photo.await_count

    _MULTIPART_BOUNDARY = "----testboundary7d8f"

    def _multipart_body(self, fields, files=None):
        """Body multipart/form-data (bytes) untuk uji form broadcast UI."""
        boundary = self._MULTIPART_BOUNDARY
        parts: list[bytes] = []
        for name, value in fields.items():
            parts.append(
                f'--{boundary}\r\n'
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                f'{value}\r\n'.encode("utf-8")
            )
        for name, (filename, ctype, data) in (files or {}).items():
            parts.append(
                f'--{boundary}\r\n'
                f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                f'Content-Type: {ctype}\r\n\r\n'.encode("utf-8")
                + data + b'\r\n'
            )
        parts.append(f'--{boundary}--\r\n'.encode("utf-8"))
        return b"".join(parts)

    def _multipart_headers(self):
        return {"Content-Type": f"multipart/form-data; boundary={self._MULTIPART_BOUNDARY}"}

    def _multipart_headers_authed(self):
        """Header form broadcast: multipart + cookie sesi admin valid."""
        return {
            **self._multipart_headers(),
            "Cookie": f"admin_session={webhook._admin_session_value()}",
        }

    def test_broadcast_social_message_matches_approved_text(self):
        """Teks broadcast = persis yang di-approve Sky, username berupa link."""
        self.assertEqual(
            bot.build_broadcast_social_message(),
            "Hai! \U0001f44b Makasih udah pakai bot Belajar AI \U0001f64f\n\n"
            "Kalau berkenan, bantu support aku dengan follow akun X dan Threads "
            "aku yaa, biar nggak ketinggalan update terbaru:\n\n"
            "\U0001d54f X: <a href=\"https://x.com/SkyzeeReal\">@SkyzeeReal</a>\n"
            "\U0001f9f5 Threads: <a href=\"https://www.threads.net/"
            "@rizianazubistra\">@rizianazubistra</a>\n\n"
            "Makasih banyak! \u2728",
        )
        self.assertLessEqual(
            len(bot.build_broadcast_social_message()),
            bot.TELEGRAM_MAX_MESSAGE_LEN,
        )

    def test_broadcast_wrong_token_404(self):
        before = self._send_count()
        status, data = self._req(
            "POST",
            "/admin/" + "b" * 64 + "/broadcast",
            self._broadcast_body("test-bcast-wrong-token"),
        )
        self.assertEqual(status, 404)
        self.assertEqual(self._send_count(), before)

    def test_broadcast_get_404(self):
        before = self._send_count()
        status, _, _ = self._req_raw("GET", TEST_ADMIN_PATH + "/broadcast")
        self.assertEqual(status, 404)
        self.assertEqual(self._send_count(), before)

    def test_broadcast_same_send_id_twice_sends_once(self):
        """send_id sama -> kirim sekali saja, kedua kalinya kembalikan hasil lama."""
        send_id = "test-bcast-once-20261205"
        users = self._BROADCAST_USERS[:2]
        try:
            webhook._run(_seed_broadcast_users(users))
            base = webhook._run(_broadcast_user_count())
            before = self._send_count()
            status, data = self._req(
                "POST", TEST_ADMIN_PATH + "/broadcast",
                self._broadcast_body(send_id),
            )
            self.assertEqual(status, 200, data)
            self.assertTrue(data.get("ok"))
            self.assertEqual(data.get("send_id"), send_id)
            self.assertEqual(data.get("total"), base)
            self.assertEqual(data.get("sent"), base)
            self.assertEqual(data.get("failed"), 0)
            self.assertFalse(data.get("duplicate"))
            self.assertEqual(self._send_count() - before, base)
            for call in ExtBot.send_message.await_args_list[before:]:
                self.assertTrue(call.kwargs["disable_web_page_preview"])
            # Kirim ulang send_id sama: tidak ada pesan baru.
            status, data = self._req(
                "POST", TEST_ADMIN_PATH + "/broadcast",
                self._broadcast_body(send_id),
            )
            self.assertEqual(status, 200, data)
            self.assertTrue(data.get("duplicate"))
            self.assertEqual(data.get("total"), base)
            self.assertEqual(data.get("sent"), base)
            self.assertEqual(self._send_count() - before, base)
        finally:
            webhook._run(_cleanup_broadcast(send_id, users))

    def test_broadcast_via_rewrite_query(self):
        """Simulasi rewrite Vercel /admin/:token/broadcast ->
        /api/index.py?admin_token=:token&broadcast=1."""
        send_id = "test-bcast-rewrite-20261205"
        users = self._BROADCAST_USERS[:1]
        try:
            webhook._run(_seed_broadcast_users(users))
            base = webhook._run(_broadcast_user_count())
            before = self._send_count()
            status, data = self._req(
                "POST",
                f"/api/index.py?admin_token={TEST_ADMIN_TOKEN}&broadcast=1",
                self._broadcast_body(send_id),
            )
            self.assertEqual(status, 200, data)
            self.assertTrue(data.get("ok"))
            self.assertEqual(data.get("sent"), base)
            self.assertEqual(self._send_count() - before, base)
        finally:
            webhook._run(_cleanup_broadcast(send_id, users))

    def test_broadcast_failed_user_continues_and_recorded(self):
        """Satu user gagal (bot di-block) -> yang lain tetap terkirim + tercatat."""
        send_id = "test-bcast-fail-20261205"
        users = self._BROADCAST_USERS
        fail_user = users[1]
        outer_send = ExtBot.send_message

        async def _flaky(*args, **kwargs):
            chat_id = kwargs.get("chat_id") or (args[0] if args else None)
            if chat_id == fail_user:
                raise Exception("Forbidden: bot was blocked by the user")
            return await outer_send(*args, **kwargs)

        try:
            webhook._run(_seed_broadcast_users(users))
            base = webhook._run(_broadcast_user_count())
            before = self._send_count()
            with patch.object(ExtBot, "send_message", _flaky):
                status, data = self._req(
                    "POST", TEST_ADMIN_PATH + "/broadcast",
                    self._broadcast_body(send_id),
                )
            self.assertEqual(status, 200, data)
            self.assertTrue(data.get("ok"))
            self.assertEqual(data.get("total"), base)
            self.assertEqual(data.get("sent"), base - 1)
            self.assertEqual(data.get("failed"), 1)
            self.assertEqual(len(data.get("failures", [])), 1)
            self.assertEqual(data["failures"][0]["user_id"], fail_user)
            self.assertIn("blocked", data["failures"][0]["error"])
            self.assertEqual(self._send_count() - before, base - 1)
        finally:
            webhook._run(_cleanup_broadcast(send_id, users))

    def test_broadcast_invalid_body_400(self):
        """Body tidak valid -> 400 dan TIDAK ada pesan terkirim."""
        before = self._send_count()
        cases = [
            self._broadcast_body("test-bcast-bad-1", message=""),
            self._broadcast_body("test-bcast-bad-2", message="x" * 4097),
            self._broadcast_body("test-bcast-bad-3", parse_mode="Markdown"),
            {"message": bot.build_broadcast_social_message()},
            {"send_id": "test-bcast-bad-5"},
        ]
        for body in cases:
            status, _ = self._req("POST", TEST_ADMIN_PATH + "/broadcast", body)
            self.assertEqual(status, 400, body)
        self.assertEqual(self._send_count(), before)

    def test_broadcast_invalid_json_400(self):
        status, _, _ = self._req_raw(
            "POST", TEST_ADMIN_PATH + "/broadcast", "{bukan json",
            {"Content-Type": "application/json"},
        )
        self.assertEqual(status, 400)

    # --- UI broadcast di /admin/broadcast (Sky, 5 Des 2026) ---
    def test_admin_page_shows_broadcast_compose(self):
        """Halaman /admin/broadcast (sesi valid) memuat form compose broadcast
        (hanya broadcast — tanpa daftar user / stats)."""
        cookie = webhook._admin_session_value()
        status, _, body = self._req_raw(
            "GET", "/admin/broadcast", headers={"Cookie": f"admin_session={cookie}"},
        )
        self.assertEqual(status, 200, body[:200])
        for marker in (
            "Kirim Pesan ke Semua User",
            'id="bcast-form"',
            'enctype="multipart/form-data"',
            'name="message"',
            'data-fmt="b"',
            'data-fmt="i"',
            'data-fmt="u"',
            'data-fmt="s"',
            'data-fmt="code"',
            'data-fmt="link"',
            'id="bcast-preview"',
            'name="photo"',
            'name="photo_url"',
            "&lt;tg-spoiler&gt;",
            "&lt;blockquote&gt;",
            "Kirim ke Semua User</button>",
        ):
            self.assertIn(marker, body, marker)
        self.assertNotIn(TEST_ADMIN_TOKEN, body)
        self.assertIn('href="/admin/member"', body)
        self.assertIn('href="/admin/stats"', body)
        self.assertNotIn("Daftar User", body)
        self.assertNotIn("Repo Terpopuler", body)

    def test_broadcast_form_without_session_redirects_to_login(self):
        """POST form ke /admin/broadcast tanpa cookie -> 303 /admin/login,
        tidak ada pesan terkirim."""
        before_msg = self._send_count()
        body = self._multipart_body({"message": "halo"})
        status, headers, _ = self._req_raw(
            "POST", "/admin/broadcast", body, self._multipart_headers(),
        )
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("location"), "/admin/login")
        self.assertEqual(self._send_count(), before_msg)

    def test_broadcast_form_text_only_sends(self):
        """POST form tanpa gambar -> send_message ke semua user + halaman hasil."""
        users = self._BROADCAST_USERS[:2]
        try:
            webhook._run(_seed_broadcast_users(users))
            base = webhook._run(_broadcast_user_count())
            before_msg = self._send_count()
            before_photo = self._photo_count()
            body = self._multipart_body({"message": "Halo <b>semua</b>!"})
            status, _, html_body = self._req_raw(
                "POST", "/admin/broadcast", body, self._multipart_headers_authed(),
            )
            self.assertEqual(status, 200, html_body[:300])
            self.assertIn("Hasil Broadcast", html_body)
            self.assertIn("Terkirim", html_body)
            self.assertEqual(self._send_count() - before_msg, base)
            self.assertEqual(self._photo_count(), before_photo)
            for call in ExtBot.send_message.await_args_list[before_msg:]:
                self.assertTrue(call.kwargs["disable_web_page_preview"])
        finally:
            webhook._run(_cleanup_broadcast_form(users))

    def test_broadcast_form_with_photo_sends_photo(self):
        """POST form + file gambar -> send_photo dengan caption, bukan send_message."""
        users = self._BROADCAST_USERS[:1]
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
        try:
            webhook._run(_seed_broadcast_users(users))
            base = webhook._run(_broadcast_user_count())
            before_msg = self._send_count()
            before_photo = self._photo_count()
            body = self._multipart_body(
                {"message": "Lihat <b>ini</b>!"},
                {"photo": ("foto.png", "image/png", png)},
            )
            status, _, html_body = self._req_raw(
                "POST", "/admin/broadcast", body, self._multipart_headers_authed(),
            )
            self.assertEqual(status, 200, html_body[:300])
            self.assertEqual(self._photo_count() - before_photo, base)
            self.assertEqual(self._send_count(), before_msg)
            call = ExtBot.send_photo.await_args
            self.assertEqual(call.kwargs.get("caption"), "Lihat <b>ini</b>!")
            self.assertEqual(call.kwargs.get("parse_mode"), "HTML")
            self.assertEqual(call.kwargs.get("photo"), png)
        finally:
            webhook._run(_cleanup_broadcast_form(users))

    def test_broadcast_form_with_photo_url_sends_photo(self):
        """POST form + URL gambar -> send_photo dengan URL, bukan send_message."""
        users = self._BROADCAST_USERS[:1]
        try:
            webhook._run(_seed_broadcast_users(users))
            base = webhook._run(_broadcast_user_count())
            before_msg = self._send_count()
            before_photo = self._photo_count()
            body = self._multipart_body({
                "message": "Foto dari URL",
                "photo_url": "https://example.com/foto.jpg",
            })
            status, _, _ = self._req_raw(
                "POST", "/admin/broadcast", body, self._multipart_headers_authed(),
            )
            self.assertEqual(status, 200)
            self.assertEqual(self._photo_count() - before_photo, base)
            self.assertEqual(self._send_count(), before_msg)
            call = ExtBot.send_photo.await_args
            self.assertEqual(call.kwargs.get("photo"), "https://example.com/foto.jpg")
            self.assertEqual(call.kwargs.get("caption"), "Foto dari URL")
        finally:
            webhook._run(_cleanup_broadcast_form(users))

    def test_broadcast_form_caption_too_long_400(self):
        """Gambar + caption >1024 -> 400, tidak ada yang terkirim."""
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
        before_msg = self._send_count()
        before_photo = self._photo_count()
        body = self._multipart_body(
            {"message": "x" * 1025},
            {"photo": ("foto.png", "image/png", png)},
        )
        status, _, html_body = self._req_raw(
            "POST", "/admin/broadcast", body, self._multipart_headers_authed(),
        )
        self.assertEqual(status, 400)
        self.assertIn("1024", html_body)
        self.assertEqual(self._send_count(), before_msg)
        self.assertEqual(self._photo_count(), before_photo)

    def test_broadcast_form_empty_message_400(self):
        before_msg = self._send_count()
        body = self._multipart_body({"message": "   "})
        status, _, _ = self._req_raw(
            "POST", "/admin/broadcast", body, self._multipart_headers_authed(),
        )
        self.assertEqual(status, 400)
        self.assertEqual(self._send_count(), before_msg)

    def test_broadcast_form_non_image_400(self):
        """File bukan gambar -> 400, tidak ada yang terkirim."""
        before_msg = self._send_count()
        before_photo = self._photo_count()
        body = self._multipart_body(
            {"message": "halo"},
            {"photo": ("evil.txt", "text/plain", b"not an image")},
        )
        status, _, _ = self._req_raw(
            "POST", "/admin/broadcast", body, self._multipart_headers_authed(),
        )
        self.assertEqual(status, 400)
        self.assertEqual(self._send_count(), before_msg)
        self.assertEqual(self._photo_count(), before_photo)

    def test_broadcast_form_wrong_token_404(self):
        before_msg = self._send_count()
        body = self._multipart_body({"message": "halo"})
        status, _, _ = self._req_raw(
            "POST", "/admin/" + "b" * 64, body, self._multipart_headers(),
        )
        self.assertEqual(status, 404)
        self.assertEqual(self._send_count(), before_msg)

    def test_broadcast_stale_claim_never_resends(self):
        """Klaim 'sending' basi TANPA info posisi (last_user_id = 0 dan
        sent+failed = 0) -> ditandai stale, hasil lama kembali, TIDAK
        kirim ulang ke siapa pun. (Klaim dengan sent+failed > 0 kini
        di-resume lewat jalur legacy, bukan stale — lihat tes resume.)"""
        send_id = "test-bcast-stale-20261205"
        users = self._BROADCAST_USERS[:2]

        async def _seed_stale():
            await bot.init_db_pg()
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                await conn.execute(
                    "INSERT INTO broadcasts (send_id, total, sent, failed, "
                    "status, failures, sent_at) VALUES ($1, 3, 0, 0, 'sending', "
                    "'[]'::jsonb, now() - interval '11 minutes') "
                    "ON CONFLICT (send_id) DO NOTHING",
                    send_id,
                )

        try:
            webhook._run(_seed_broadcast_users(users))
            webhook._run(_seed_stale())
            before = self._send_count()
            status, data = self._req(
                "POST", TEST_ADMIN_PATH + "/broadcast",
                self._broadcast_body(send_id),
            )
            self.assertEqual(status, 200, data)
            self.assertTrue(data.get("duplicate"))
            self.assertEqual(data.get("status"), "stale")
            self.assertEqual(data.get("sent"), 0)
            self.assertEqual(self._send_count(), before)

            async def _status():
                pool = await bot.get_pool()
                async with pool.acquire() as conn:
                    return await conn.fetchval(
                        "SELECT status FROM broadcasts WHERE send_id = $1", send_id
                    )

            self.assertEqual(webhook._run(_status()), "stale")
        finally:
            webhook._run(_cleanup_broadcast(send_id, users))

    def test_broadcast_resume_from_last_user_id(self):
        """Klaim 'sending' > 35 detik dengan last_user_id > 0 -> POST
        duplikat melanjutkan dari user berikutnya, tanpa duplikat, dan
        berakhir 'done' dengan sent+failed = total user."""
        send_id = "test-bcast-resume-id-20261208"
        users = self._BROADCAST_USERS  # 3 user
        last_uid = users[1]

        async def _seed_claim():
            await bot.init_db_pg()
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                await conn.execute(
                    "INSERT INTO broadcasts (send_id, total, sent, failed, "
                    "last_user_id, status, failures, sent_at) VALUES "
                    "($1, 3, 2, 0, $2, 'sending', '[]'::jsonb, "
                    "now() - interval '40 seconds') "
                    "ON CONFLICT (send_id) DO NOTHING",
                    send_id, last_uid,
                )

        try:
            webhook._run(_seed_broadcast_users(users))
            webhook._run(_seed_claim())
            before = self._send_count()
            status, data = self._req(
                "POST", TEST_ADMIN_PATH + "/broadcast",
                self._broadcast_body(send_id),
            )
            self.assertEqual(status, 200, data)
            self.assertTrue(data.get("ok"))
            self.assertFalse(data.get("duplicate"))
            self.assertEqual(data.get("total"), 3)
            self.assertEqual(data.get("sent"), 3)
            self.assertEqual(data.get("failed"), 0)
            # Hanya user ke-3 yang menerima pesan baru.
            self.assertEqual(self._send_count() - before, 1)
            call = ExtBot.send_message.await_args_list[before]
            self.assertEqual(call.kwargs.get("chat_id"), users[2])

            async def _row():
                pool = await bot.get_pool()
                async with pool.acquire() as conn:
                    return await conn.fetchrow(
                        "SELECT status, sent, failed, last_user_id "
                        "FROM broadcasts WHERE send_id = $1", send_id
                    )

            row = webhook._run(_row())
            self.assertEqual(row["status"], "done")
            self.assertEqual(row["sent"], 3)
            self.assertEqual(row["failed"], 0)
            self.assertEqual(row["last_user_id"], users[2])
        finally:
            webhook._run(_cleanup_broadcast(send_id, users))

    def test_broadcast_legacy_resume_skips_sent_failed(self):
        """Klaim lama (last_user_id = 0, sent+failed > 0, total > 0) berumur
        > 35 detik -> POST duplikat melanjutkan dari indeks sent+failed:
        30 user pertama TIDAK menerima duplikat, kirim lanjut dari
        user ke-31, berakhir 'done'."""
        send_id = "test-bcast-resume-legacy-20261208"
        users = [900000001 + i for i in range(35)]

        async def _seed_claim():
            await bot.init_db_pg()
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                await conn.execute(
                    "INSERT INTO broadcasts (send_id, total, sent, failed, "
                    "status, failures, sent_at) VALUES ($1, 100, 30, 0, "
                    "'sending', '[]'::jsonb, now() - interval '40 seconds') "
                    "ON CONFLICT (send_id) DO NOTHING",
                    send_id,
                )

        try:
            webhook._run(_seed_broadcast_users(users))
            webhook._run(_seed_claim())
            before = self._send_count()
            status, data = self._req(
                "POST", TEST_ADMIN_PATH + "/broadcast",
                self._broadcast_body(send_id),
            )
            self.assertEqual(status, 200, data)
            self.assertTrue(data.get("ok"))
            self.assertFalse(data.get("duplicate"))
            self.assertEqual(data.get("sent"), 35)
            self.assertEqual(data.get("failed"), 0)
            # Tepat 5 pesan baru, semuanya ke user 31-35.
            new_calls = ExtBot.send_message.await_args_list[before:]
            self.assertEqual(len(new_calls), 5)
            recipients = [c.kwargs.get("chat_id") for c in new_calls]
            self.assertEqual(recipients, users[30:])
            for uid in users[:30]:
                self.assertNotIn(uid, recipients)

            async def _row():
                pool = await bot.get_pool()
                async with pool.acquire() as conn:
                    return await conn.fetchrow(
                        "SELECT status, sent, failed, last_user_id "
                        "FROM broadcasts WHERE send_id = $1", send_id
                    )

            row = webhook._run(_row())
            self.assertEqual(row["status"], "done")
            self.assertEqual(row["sent"], 35)
            self.assertEqual(row["last_user_id"], users[-1])
        finally:
            webhook._run(_cleanup_broadcast(send_id, users))

    def test_broadcast_young_claim_returns_progress_only(self):
        """Klaim 'sending' muda (< 35 detik) -> POST duplikat hanya
        mengembalikan progres, TIDAK ada pesan baru (pemilik mungkin
        masih hidup)."""
        send_id = "test-bcast-young-20261208"
        users = self._BROADCAST_USERS[:2]

        async def _seed_claim():
            await bot.init_db_pg()
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                await conn.execute(
                    "INSERT INTO broadcasts (send_id, total, sent, failed, "
                    "last_user_id, status, failures, sent_at) VALUES "
                    "($1, 2, 1, 0, $2, 'sending', '[]'::jsonb, "
                    "now() - interval '10 seconds') "
                    "ON CONFLICT (send_id) DO NOTHING",
                    send_id, users[0],
                )

        try:
            webhook._run(_seed_broadcast_users(users))
            webhook._run(_seed_claim())
            before = self._send_count()
            status, data = self._req(
                "POST", TEST_ADMIN_PATH + "/broadcast",
                self._broadcast_body(send_id),
            )
            self.assertEqual(status, 200, data)
            self.assertTrue(data.get("duplicate"))
            self.assertEqual(data.get("status"), "sending")
            self.assertEqual(data.get("sent"), 1)
            self.assertEqual(self._send_count(), before)
        finally:
            webhook._run(_cleanup_broadcast(send_id, users))

    # --- Resume broadcast dari UI form (Sky, 8 Des 2026) ---
    async def _seed_form_claim(self, send_id, total, sent, failed,
                               last_uid, age_sql):
        """Klaim 'sending' tiruan untuk uji resume form."""
        await bot.init_db_pg()
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO broadcasts (send_id, total, sent, failed, "
                "last_user_id, status, failures, sent_at) VALUES "
                f"($1, $2, $3, $4, $5, 'sending', '[]'::jsonb, {age_sql}) "
                "ON CONFLICT (send_id) DO NOTHING",
                send_id, total, sent, failed, last_uid,
            )

    def test_broadcast_form_timeout_shows_progress_page(self):
        """Form POST yang timeout di tengah -> halaman progres (bukan
        error 500), send_id yang sama dipakai ulang di form Lanjutkan,
        dan TIDAK ada pesan baru terkirim."""
        send_id = "admin-ui-form-timeout-20261208"
        users = self._BROADCAST_USERS[:2]
        try:
            webhook._run(_seed_broadcast_users(users))
            webhook._run(self._seed_form_claim(
                send_id, 3, 1, 0, users[0], "now() - interval '5 seconds'"))
            before = self._send_count()
            real_run = webhook._run_cancellable
            calls = {"n": 0}

            def _flaky(coro):
                calls["n"] += 1
                if calls["n"] == 1:
                    coro.close()
                    raise TimeoutError("simulasi timeout 30 detik")
                return real_run(coro)

            body = self._multipart_body({
                "message": "Halo <b>semua</b>!",
                "send_id": send_id,
            })
            with patch.object(webhook, "_run_cancellable", side_effect=_flaky):
                status, _, html_body = self._req_raw(
                    "POST", "/admin/broadcast", body,
                    self._multipart_headers_authed(),
                )
            self.assertEqual(calls["n"], 1)
            self.assertEqual(status, 200, html_body[:300])
            self.assertIn("Masih Mengirim", html_body)
            self.assertIn("Lanjutkan Pengiriman", html_body)
            self.assertIn(f'value="{send_id}"', html_body)
            self.assertEqual(self._send_count(), before)
        finally:
            webhook._run(_cleanup_broadcast(send_id, users))

    def test_broadcast_form_continue_resumes_without_duplicates(self):
        """POST lanjutan dari halaman progres (send_id sama, klaim > 35
        detik) -> melanjutkan kirim ke user berikutnya tanpa duplikat ke
        penerima awal, berakhir ringkasan akhir (bukan progres lagi)."""
        send_id = "admin-ui-form-resume-20261208"
        users = self._BROADCAST_USERS  # 3 user
        try:
            webhook._run(_seed_broadcast_users(users))
            webhook._run(self._seed_form_claim(
                send_id, 3, 2, 0, users[1], "now() - interval '40 seconds'"))
            before = self._send_count()
            body = self._multipart_body({
                "message": "Halo!",
                "send_id": send_id,
            })
            status, _, html_body = self._req_raw(
                "POST", "/admin/broadcast", body,
                self._multipart_headers_authed(),
            )
            self.assertEqual(status, 200, html_body[:300])
            self.assertIn("Hasil Broadcast", html_body)
            self.assertNotIn("Lanjutkan Pengiriman", html_body)
            self.assertEqual(self._send_count() - before, 1)
            call = ExtBot.send_message.await_args_list[before]
            self.assertEqual(call.kwargs.get("chat_id"), users[2])
        finally:
            webhook._run(_cleanup_broadcast(send_id, users))

    def test_broadcast_form_resume_photo_upload_requires_reattach(self):
        """Resume kirim berfoto (had_photo_upload=1) tanpa file baru ->
        ditolak 400 dengan pesan jelas, TIDAK ada yang terkirim."""
        send_id = "admin-ui-form-photo-20261208"
        users = self._BROADCAST_USERS[:1]
        try:
            webhook._run(_seed_broadcast_users(users))
            before_msg = self._send_count()
            before_photo = self._photo_count()
            body = self._multipart_body({
                "message": "Lihat ini!",
                "send_id": send_id,
                "had_photo_upload": "1",
            })
            status, _, html_body = self._req_raw(
                "POST", "/admin/broadcast", body,
                self._multipart_headers_authed(),
            )
            self.assertEqual(status, 400, html_body[:300])
            self.assertIn("Lampirkan ulang gambarnya", html_body)
            self.assertEqual(self._send_count(), before_msg)
            self.assertEqual(self._photo_count(), before_photo)
        finally:
            webhook._run(_cleanup_broadcast(send_id, users))

    def test_broadcast_form_continue_with_reattached_photo(self):
        """Resume kirim berfoto dengan file dilampirkan ulang -> foto
        terkirim ke user berikutnya saja (bukan pesan teks)."""
        send_id = "admin-ui-form-photo2-20261208"
        users = self._BROADCAST_USERS  # 3 user
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
        try:
            webhook._run(_seed_broadcast_users(users))
            webhook._run(self._seed_form_claim(
                send_id, 3, 2, 0, users[1], "now() - interval '40 seconds'"))
            before_msg = self._send_count()
            before_photo = self._photo_count()
            body = self._multipart_body(
                {
                    "message": "Lihat <b>ini</b>!",
                    "send_id": send_id,
                    "had_photo_upload": "1",
                },
                {"photo": ("foto.png", "image/png", png)},
            )
            status, _, html_body = self._req_raw(
                "POST", "/admin/broadcast", body,
                self._multipart_headers_authed(),
            )
            self.assertEqual(status, 200, html_body[:300])
            self.assertIn("Hasil Broadcast", html_body)
            self.assertEqual(self._photo_count() - before_photo, 1)
            self.assertEqual(self._send_count(), before_msg)
            call = ExtBot.send_photo.await_args
            self.assertEqual(call.kwargs.get("chat_id"), users[2])
            self.assertEqual(call.kwargs.get("photo"), png)
            self.assertEqual(call.kwargs.get("caption"), "Lihat <b>ini</b>!")
        finally:
            webhook._run(_cleanup_broadcast(send_id, users))

    # --- Analitik repo: hanya klik (keputusan Sky, 5 Des 2026) ---
    def _repo_events(self, repo_name=None):
        async def fetch():
            await bot.init_db_pg()
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                if repo_name is None:
                    return await conn.fetch(
                        "SELECT repo_name, event_type, user_id, created_at, method "
                        "FROM repo_events"
                    )
                return await conn.fetch(
                    "SELECT repo_name, event_type, user_id, created_at, method "
                    "FROM repo_events WHERE repo_name = $1",
                    repo_name,
                )

        return webhook._run(fetch())

    def _cleanup_repo_events(self, *repo_names):
        async def cleanup():
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                await conn.execute(
                    "DELETE FROM repo_events WHERE repo_name = ANY($1)",
                    list(repo_names),
                )
                await conn.execute(
                    "DELETE FROM repo_click_dedup WHERE repo_name = ANY($1)",
                    list(repo_names),
                )

        webhook._run(cleanup())

    def test_repo_redirect_known_records_click_then_302(self):
        """GET /r/<nama> -> 302 ke URL asli + 1 click tercatat (user_id kosong);
        rewrite /api/index.py?r=<nama> juga jalan."""
        self._repo_events()
        try:
            self._cleanup_repo_events("penthera")
            with patch.object(webhook, "_get_application", AsyncMock(side_effect=AssertionError("unexpected Telegram init"))):
                status, headers, body = self._req_raw("GET", "/r/penthera")
            self.assertEqual(status, 302)
            self.assertEqual(headers.get("location"), "https://github.com/danoszz/penthera")
            self.assertEqual(headers.get("cache-control"), "no-store")
            self.assertEqual(headers.get("referrer-policy"), "no-referrer")
            self.assertEqual(body, "")
            events = self._repo_events("penthera")
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["event_type"], "click")
            self.assertIsNone(events[0]["user_id"])
            self.assertEqual(events[0]["method"], "v2")
            # Rewrite Vercel: /r/:name -> /api/index.py?r=:name
            status, headers, _ = self._req_raw(
                "GET", "/api/index.py?r=penthera",
                headers={"X-Forwarded-For": "203.0.113.2"},
            )
            self.assertEqual(status, 302)
            self.assertEqual(headers.get("location"), "https://github.com/danoszz/penthera")
            self.assertEqual(len(self._repo_events("penthera")), 2)
        finally:
            self._cleanup_repo_events("penthera")

    def test_repo_redirect_unknown_404(self):
        """Repo tidak dikenal -> 404 tanpa redirect, tanpa event tercatat."""
        self._repo_events()
        with patch.object(bot, "record_repo_event", AsyncMock()) as record:
            for path in (
                "/r/tidak-ada-repo-xyz",
                "/r/",
                "/api/index.py?r=tidak-ada-repo-xyz",
                "/api/index.py?r=",
            ):
                with self.subTest(path=path):
                    status, headers, body = self._req_raw("GET", path)
                    self.assertEqual(status, 404)
                    self.assertNotIn("location", headers)
                    self.assertEqual(body, "not found")
            record.assert_not_awaited()
        self.assertEqual(len(self._repo_events("tidak-ada-repo-xyz")), 0)

    def test_repo_bot_preview_crawler_redirect_without_click_or_raw_ua_log(self):
        self._repo_events()
        self._cleanup_repo_events("penthera")
        try:
            with patch.object(bot, "record_repo_event", AsyncMock()) as record:
                for ua in (
                    "TelegramBot", "TelegramBot (like TwitterBot)",
                    "Slackbot-LinkExpanding 1.0", "facebookexternalhit/1.1",
                    "Twitterbot/1.0", "Discordbot/2.0", "Googlebot/2.1",
                    "CustomBOT/1.0", "ExampleCrawler/1", "ExampleSpider/1",
                    "LinkPreview/1",
                ):
                    for path in ("/r/penthera", "/api/index.py?r=penthera"):
                        with self.subTest(ua=ua, path=path):
                            private_ua = ua + " private-marker"
                            with self.assertLogs(bot.logger, level="INFO") as logs:
                                status, headers, _ = self._req_raw(
                                    "GET", path, headers={"User-Agent": private_ua},
                                )
                            self.assertEqual(status, 302)
                            self.assertEqual(headers["location"], bot.find_repo_by_name("penthera")["url"])
                            self.assertTrue(any("disaring" in r.getMessage() for r in logs.records))
                            self.assertNotIn("private-marker", " ".join(logs.output))
                record.assert_not_awaited()
            self.assertEqual(len(self._repo_events("penthera")), 0)
        finally:
            self._cleanup_repo_events("penthera")

    def test_repo_human_browsers_telegram_and_empty_ua_count(self):
        self._repo_events()
        try:
            for ua in (
                "Mozilla/5.0 Chrome/130.0 Safari/537.36",
                "Mozilla/5.0 Version/18.0 Safari/605.1 Telegram-iOS/11.0",
                "Telegram-Android/11.0", "", None,
            ):
                with self.subTest(ua=ua):
                    self._cleanup_repo_events("penthera")
                    headers = {} if ua is None else {"User-Agent": ua}
                    status, _, _ = self._req_raw("GET", "/r/penthera", headers=headers)
                    self.assertEqual(status, 302)
                    events = self._repo_events("penthera")
                    self.assertEqual(len(events), 1)
                    self.assertEqual(events[0]["method"], "v2")
        finally:
            self._cleanup_repo_events("penthera")

    def test_repo_double_get_same_fingerprint_across_routes_deduplicated(self):
        self._repo_events()
        self._cleanup_repo_events("penthera")
        try:
            # Browser version and proxy tail differ; first XFF + family agree.
            requests = (
                ("/r/penthera", "203.0.113.8, 10.0.0.1", "Chrome/130.0"),
                ("/api/index.py?r=PENTHERA", "203.0.113.8, 10.0.0.2", "Chrome/131.0"),
            )
            with patch.object(bot, "init_db_pg", AsyncMock()):
                for path, xff, ua in requests:
                    status, _, _ = self._req_raw(
                        "GET", path, headers={"X-Forwarded-For": xff, "User-Agent": ua},
                    )
                    self.assertEqual(status, 302)
            self.assertEqual(len(self._repo_events("penthera")), 1)
        finally:
            self._cleanup_repo_events("penthera")

    def test_repo_distinct_fingerprints_or_repos_count_separately(self):
        self._repo_events()
        self._cleanup_repo_events("penthera", "hack-skills")
        try:
            for repo, ip, ua in (
                ("penthera", "203.0.113.8", "Chrome/130.0"),
                ("penthera", "203.0.113.9", "Chrome/130.0"),
                ("penthera", "203.0.113.9", "Firefox/130.0"),
                ("hack-skills", "203.0.113.9", "Firefox/130.0"),
            ):
                status, _, _ = self._req_raw(
                    "GET", "/r/" + repo,
                    headers={"X-Forwarded-For": ip, "User-Agent": ua},
                )
                self.assertEqual(status, 302)
            self.assertEqual(len(self._repo_events("penthera")), 3)
            self.assertEqual(len(self._repo_events("hack-skills")), 1)
        finally:
            self._cleanup_repo_events("penthera", "hack-skills")

    def test_repo_fingerprint_uses_family_and_client_ip_fallback(self):
        self.assertEqual(webhook._repo_ua_family("Telegram-iOS Safari/605.1"), "safari")
        self.assertEqual(webhook._repo_ua_family("Telegram-Android/11.0"), "telegram")
        fake = SimpleNamespace(headers={}, client_address=("203.0.113.1", 12345))
        self.assertEqual(webhook.handler._client_ip(fake), "203.0.113.1")
        fake.headers = {"X-Forwarded-For": " 203.0.113.2, 10.0.0.1"}
        self.assertEqual(webhook.handler._client_ip(fake), "203.0.113.2")
        self.assertEqual(
            webhook._repo_click_fingerprint("203.0.113.1", "Chrome/130.0"),
            webhook._repo_click_fingerprint("203.0.113.1", "Chrome/131.0"),
        )

    def test_category_and_search_links_record_click_only_when_followed(self):
        """Link dari handler kategori/Cari Repo benar-benar mencapai redirect."""
        self._repo_events()
        self._cleanup_repo_events("penthera")
        item = bot.find_repo_by_name("penthera")
        category = item["category"]
        names = sorted(
            [repo["name"] for repo in bot.REPO_INDEX if repo["category"] == category],
            key=str.lower,
        )
        page = names.index("penthera") // bot.CATEGORY_PAGE_SIZE
        link = bot.skill_redirect_url("penthera")

        async def render_category():
            update = _make_callback_update(FAKE_USER, f"cat:{category}:{page}")
            await bot.cb_category_skills(update, _make_context())
            return update.callback_query.edit_message_text.call_args.args[0]

        async def render_search():
            context = _make_context()
            await bot.cb_menu_router(_make_callback_update(FAKE_USER, "menu:cari"), context)
            await bot.msg_search_input(_make_message_update(FAKE_USER, "penthera"), context)
            return context.bot.edit_message_text.call_args.kwargs["text"]

        try:
            for expected_before, render in enumerate((render_category, render_search)):
                with self.subTest(source=render.__name__):
                    with patch.object(bot, "get_unlock_status", AsyncMock(return_value={"is_unlocked": True})):
                        text = webhook._run(render())
                    self.assertIn(f'href="{link}"', text)
                    self.assertNotIn(item["url"], text)
                    self.assertEqual(len(self._repo_events("penthera")), expected_before)
                    status, headers, _ = self._req_raw(
                        "GET", urlsplit(link).path,
                        headers={"X-Forwarded-For": f"203.0.113.{expected_before + 10}"},
                    )
                    self.assertEqual(status, 302)
                    self.assertEqual(headers.get("location"), item["url"])
                    events = self._repo_events("penthera")
                    self.assertEqual(len(events), expected_before + 1)
                    self.assertTrue(all(event["event_type"] == "click" for event in events))
        finally:
            self._cleanup_repo_events("penthera")

    def test_repo_redirect_insert_failure_logs_error_then_302(self):
        """Insert gagal tetap membuka repo, dengan ERROR dan traceback."""
        for path in ("/r/penthera", "/api/index.py?r=penthera"):
            with self.subTest(path=path):
                error = ConnectionError("fixture: database unavailable")
                with patch.object(bot, "record_repo_event", AsyncMock(side_effect=error)) as record:
                    with self.assertLogs(bot.logger, level="ERROR") as logs:
                        status, headers, body = self._req_raw("GET", path)
                record.assert_awaited_once_with(
                    "penthera", "click", method="v2",
                    fingerprint=webhook._repo_click_fingerprint("127.0.0.1", ""), source=None,
                )
                self.assertEqual(status, 302)
                self.assertEqual(headers.get("location"), "https://github.com/danoszz/penthera")
                self.assertEqual(headers.get("cache-control"), "no-store")
                self.assertEqual(body, "")
                self.assertEqual(len(logs.records), 1)
                self.assertIn("Gagal mencatat klik repo penthera", logs.records[0].getMessage())
                self.assertIs(logs.records[0].exc_info[1], error)

    def test_admin_page_shows_top_repos(self):
        """Halaman /admin/stats memuat seksi Repo Terpopuler: top 20 sepanjang
        waktu + top 10 dalam 7 hari terakhir, agregat saja, + catatan data
        metode v2 + histori gabungan (hanya stats — tanpa daftar user / form broadcast)."""
        self._repo_events()
        self._cleanup_repo_events("penthera", "hack-skills", "old-repo", "view-only")
        try:
            for _ in range(3):
                webhook._run(bot.record_repo_event("penthera", "click"))
            webhook._run(bot.record_repo_event(
                "penthera", "click", method="v2", fingerprint="a" * 64,
            ))
            webhook._run(bot.record_repo_event("hack-skills", "click"))

            async def _seed_old():
                pool = await bot.get_pool()
                async with pool.acquire() as conn:
                    # NULL juga histori lama; total penthera = 3 v1 + 1 NULL + 1 v2.
                    await conn.execute(
                        "INSERT INTO repo_events (repo_name, event_type, method) "
                        "VALUES ('penthera', 'click', NULL)"
                    )
                    await conn.execute(
                        "INSERT INTO repo_events (repo_name, event_type, user_id, created_at) "
                        "SELECT 'old-repo', 'click', NULL, now() - interval '10 days' "
                        "FROM generate_series(1, 9)"
                    )
                    # Histori view sebelum metrik dihapus tidak boleh dihitung.
                    await conn.execute(
                        "INSERT INTO repo_events (repo_name, event_type) "
                        "VALUES ('penthera', 'view'), ('penthera', 'view'), "
                        "('view-only', 'view')"
                    )

            webhook._run(_seed_old())
            cookie = webhook._admin_session_value()
            status, _, body = self._req_raw(
                "GET", "/admin/stats", headers={"Cookie": f"admin_session={cookie}"},
            )
            self.assertEqual(status, 200, body[:200])
            self.assertIn("Repo Terpopuler", body)
            self.assertIn("Sepanjang waktu (top 20)", body)
            self.assertIn("7 hari terakhir (top 10)", body)
            self.assertIn(
                "Metode v2 sejak 6 Des 2026: klik setelah filter bot/preview "
                "dan dedup 1 detik.",
                body,
            )
            # All-time: old-repo (9 klik) di atas penthera (5 klik).
            self.assertLess(body.index("old-repo"), body.index("penthera"))
            self.assertIn('<td class="mono">penthera</td><td>5</td></tr>', body)
            self.assertIn('<td class="mono">hack-skills</td><td>1</td></tr>', body)
            self.assertNotIn("Dibuka", body)
            self.assertNotIn("dibuka", body)
            self.assertNotIn("view-only", body)
            self.assertEqual(body.count('<th scope="col">Klik</th>'), 2)
            # old-repo hanya di tabel all-time, bukan di tabel 7 hari;
            # penthera ada di kedua tabel.
            self.assertEqual(body.count("old-repo"), 1)
            self.assertEqual(body.count("penthera"), 2)
            self.assertNotIn(TEST_ADMIN_TOKEN, body)
            self.assertIn('href="/admin/member"', body)
            self.assertIn('href="/admin/broadcast"', body)
            self.assertNotIn("Daftar User", body)
            self.assertNotIn("Kirim Pesan ke Semua User", body)
        finally:
            self._cleanup_repo_events("penthera", "hack-skills", "old-repo", "view-only")


class ButtonFlowTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await bot.init_db_pg()
        await _cleanup_user(BUTTON_USER)
        self.sample_repos = _make_sample_repos()

    async def asyncTearDown(self):
        await _cleanup_user(BUTTON_USER)
        await bot.close_pool()

    async def test_unlocked_cari_skill_button_and_keyword_search_flow(self):
        """(a) Unlocked user klik Cari Repo -> EDIT pesan jadi prompt keyword;
        (b) kirim teks -> hasil di-EDIT ke pesan prompt yang sama (1 bubble); teks biasa diabaikan."""
        await bot.record_unlock_click(BUTTON_USER, "tester")
        ctx = _make_context()

        # (a) Klik tombol "Cari Repo" (menu:cari) — EDIT, bukan pesan baru
        upd_click = _make_callback_update(BUTTON_USER, "menu:cari")
        await bot.cb_menu_router(upd_click, ctx)
        upd_click.callback_query.answer.assert_awaited_once()
        self.assertTrue(ctx.user_data.get("awaiting_search"))
        self.assertEqual(ctx.user_data.get("search_prompt_message_id"), 777)
        self.assertEqual(ctx.user_data.get("search_prompt_chat_id"), BUTTON_USER)
        upd_click.callback_query.message.reply_text.assert_not_awaited()
        upd_click.callback_query.edit_message_text.assert_awaited_once()
        prompt_text = upd_click.callback_query.edit_message_text.call_args.args[0]
        self.assertIn("kata kunci", prompt_text.lower())
        prompt_kb = upd_click.callback_query.edit_message_text.call_args.kwargs["reply_markup"]
        self.assertIn("menu:main", _collect_callbacks(prompt_kb))

        # (b) User kirim kata kunci "penthera" -> hasil di-EDIT ke pesan prompt
        # yang sama (id 777), berisi link GitHub repo langsung
        upd_msg = _make_message_update(BUTTON_USER, "penthera")
        with patch.object(
            bot, "load_skill_index", new=AsyncMock(return_value=(self.sample_repos, False))
        ):
            await bot.msg_search_input(upd_msg, ctx)

        self.assertFalse(ctx.user_data.get("awaiting_search"))
        upd_msg.effective_message.reply_text.assert_not_awaited()
        ctx.bot.edit_message_text.assert_awaited_once()
        edit_kwargs = ctx.bot.edit_message_text.call_args.kwargs
        self.assertEqual(edit_kwargs["chat_id"], BUTTON_USER)
        self.assertEqual(edit_kwargs["message_id"], 777)
        reply_text = edit_kwargs["text"]
        self.assertIn(bot.skill_redirect_url("penthera"), reply_text)
        self.assertIn("🔗 GitHub", reply_text)
        self.assertIn("penthera", reply_text)
        self.assertIn("/skill", reply_text)
        self.assertLessEqual(len(reply_text), bot.TELEGRAM_MAX_MESSAGE_LEN)
        results_kb = edit_kwargs["reply_markup"]
        self.assertIn("menu:main", _collect_callbacks(results_kb))

        # Teks biasa tanpa awaiting_search -> diabaikan diam-diam
        upd_plain = _make_message_update(BUTTON_USER, "halo ini pesan biasa")
        await bot.msg_search_input(upd_plain, ctx)
        upd_plain.effective_message.reply_text.assert_not_awaited()
        ctx.bot.edit_message_text.assert_awaited_once()  # tetap 1 panggilan dari (b)

    async def test_unlocked_kategori_button_and_command_list_all_9_categories(self):
        """(c) Klik Kategori & /kategori -> tampilkan 9 tombol kategori + tombol Menu Utama."""
        await bot.record_unlock_click(BUTTON_USER, "tester")
        ctx = _make_context()

        upd_cb = _make_callback_update(BUTTON_USER, "menu:kategori")
        await bot.cb_menu_router(upd_cb, ctx)
        upd_cb.callback_query.answer.assert_awaited_once()
        upd_cb.callback_query.edit_message_text.assert_awaited_once()
        markup = upd_cb.callback_query.edit_message_text.call_args.kwargs["reply_markup"]
        callbacks = _collect_callbacks(markup)
        for cat_id in bot.CATEGORY_REPOS:
            self.assertIn(f"cat:{cat_id}:0", callbacks)
        self.assertIn("menu:main", callbacks)
        self.assertEqual(len(bot.CATEGORY_REPOS), 9)

        # /kategori juga menampilkan inline button yang sama
        upd_cmd = _make_message_update(BUTTON_USER, "/kategori")
        await bot.cmd_kategori(upd_cmd, ctx)
        upd_cmd.effective_message.reply_text.assert_awaited_once()
        cmd_markup = upd_cmd.effective_message.reply_text.call_args.kwargs["reply_markup"]
        self.assertEqual(_collect_callbacks(cmd_markup), callbacks)

    async def test_category_page_bug_bounty_two_pages_nav_buttons(self):
        """(d) Klik kategori -> halaman daftar repo kategori itu (Bug Bounty
        9 repo = 2 halaman, halaman 1 ada tombol Next tanpa Prev);
        (e) kategori tak dikenal -> kembali ke daftar kategori."""
        await bot.record_unlock_click(BUTTON_USER, "tester")
        ctx = _make_context()

        # (d) Bug Bounty: 9 repo dari katalog asli (tanpa patch) = 2 halaman;
        # halaman 1 berisi 6 repo pertama urut alfabetis + tombol Next
        upd = _make_callback_update(BUTTON_USER, "cat:bug-bounty:0")
        await bot.cb_category_skills(upd, ctx)
        upd.callback_query.answer.assert_awaited_once()
        upd.callback_query.edit_message_text.assert_awaited_once()
        text = upd.callback_query.edit_message_text.call_args.args[0]
        kb = upd.callback_query.edit_message_text.call_args.kwargs["reply_markup"]
        cb = _collect_callbacks(kb)
        self.assertIn("Halaman 1 dari 2", text)
        for name in (
            "Agentic-Bug-Hunter",
            "bugbountyrules",
            "Claude-BugHunter",
            "cybersecurity-skills",
            "hack-skills",
            "lufox-security-audit-skill",
        ):
            self.assertIn(name, text)
        self.assertNotIn("security-review", text)
        self.assertIn(bot.skill_redirect_url("Claude-BugHunter"), text)
        self.assertIn("🔗 GitHub", text)
        self.assertLessEqual(len(text), bot.TELEGRAM_MAX_MESSAGE_LEN)
        self.assertIn("cat:bug-bounty:1", cb)
        self.assertNotIn("cat:bug-bounty:-1", cb)
        self.assertIn("menu:kategori", cb)
        self.assertIn("menu:main", cb)

        # (e) Kategori tak dikenal -> daftar kategori lagi
        upd_unknown = _make_callback_update(BUTTON_USER, "cat:tidak-ada:0")
        await bot.cb_category_skills(upd_unknown, ctx)
        unknown_text = upd_unknown.callback_query.edit_message_text.call_args.args[0]
        self.assertIn("Daftar Kategori", unknown_text)

    async def test_locked_user_clicking_menu_and_category_gets_quiz_prompt(self):
        """(f) User terkunci yang klik menu:kategori, menu:cari, atau cat:*
        mendapat prompt kuis Shopee — di-EDIT ke pesan yang sama (1 bubble).
        Prompt masih TERKUNCI: pertanyaan & link belum tampil, hanya tombol
        'Buka Link Shopee'."""
        ctx = _make_context()

        for action in ("menu:kategori", "menu:cari"):
            upd = _make_callback_update(BUTTON_USER, action)
            await bot.cb_menu_router(upd, ctx)
            upd.callback_query.message.reply_text.assert_not_awaited()
            upd.callback_query.edit_message_text.assert_awaited_once()
            sent = upd.callback_query.edit_message_text.call_args.args[0]
            self.assertIn("Buka Link", sent)
            self.assertNotIn("Sebutkan nama brand dari link shopee diatas?", sent)
            self.assertFalse(ctx.user_data.get("awaiting_search"))

        upd_cat = _make_callback_update(BUTTON_USER, "cat:bug-bounty:0")
        await bot.cb_category_skills(upd_cat, ctx)
        upd_cat.callback_query.message.reply_text.assert_not_awaited()
        upd_cat.callback_query.edit_message_text.assert_awaited_once()
        sent_cat = upd_cat.callback_query.edit_message_text.call_args.args[0]
        self.assertIn("Buka Link", sent_cat)
        self.assertNotIn("Sebutkan nama brand dari link shopee diatas?", sent_cat)

    async def test_one_bubble_navigation_and_category_labels(self):
        """1 bubble: status & Back pakai edit; daftar kategori berisi 9 kategori
        (lama + Design/Dokumen/Marketing/Development); halaman Games Building urut alfabetis."""
        await bot.record_unlock_click(BUTTON_USER, "tester")
        ctx = _make_context()

        # Daftar kategori: 9 kategori, tanpa label lama "Game Development"
        text, markup = bot.build_categories_menu()
        labels = [
            btn.text
            for row in markup.inline_keyboard
            for btn in row
        ]
        for expected in ("Bug Bounty", "Animation", "Design", "Dokumen", "Marketing",
                         "Development", "Tool", "Games Building", "Make Fun"):
            self.assertTrue(
                any(expected in label for label in labels),
                f"label {expected} tidak ada: {labels}",
            )
        self.assertFalse(any("Game Development" in label for label in labels))
        self.assertIn("⬅️ Back", labels)
        self.assertIn("menu:main", _collect_callbacks(markup))

        # Status via tombol: EDIT (bukan pesan baru), teks UNLOCKED
        upd_status = _make_callback_update(BUTTON_USER, "menu:status")
        await bot.cb_menu_router(upd_status, ctx)
        upd_status.callback_query.message.reply_text.assert_not_awaited()
        upd_status.callback_query.edit_message_text.assert_awaited_once()
        status_text = upd_status.callback_query.edit_message_text.call_args.args[0]
        self.assertIn("UNLOCKED", status_text)

        # Back dari daftar kategori ke menu utama: EDIT jadi teks menu utama
        upd_main = _make_callback_update(BUTTON_USER, "menu:main")
        await bot.cb_menu_router(upd_main, ctx)
        upd_main.callback_query.edit_message_text.assert_awaited_once()
        main_text = upd_main.callback_query.edit_message_text.call_args.args[0]
        self.assertIn("Menu Utama", main_text)

        # Halaman Games Building: 7 repo, urut alfabetis
        page_text, page_kb = bot.build_category_skills_page(
            "games-building", bot.REPO_INDEX, 0
        )
        self.assertIn("Games Building", page_text)
        self.assertIn("awesome-gamedev-agent-skills", page_text)
        self.assertIn("img2threejs", page_text)
        self.assertLess(
            page_text.index("awesome-gamedev-agent-skills"),
            page_text.index("img2threejs"),
        )
        # Tombol Back di halaman repo -> daftar kategori
        page_callbacks = _collect_callbacks(page_kb)
        self.assertIn("menu:kategori", page_callbacks)
        self.assertIn("menu:main", page_callbacks)
        back_labels = [
            btn.text for row in page_kb.inline_keyboard for btn in row
        ]
        self.assertIn("⬅️ Back", back_labels)

        # Keyboard hasil cari: tombol Back ke menu utama
        results_kb = bot.build_search_results_keyboard()
        self.assertIn("menu:main", _collect_callbacks(results_kb))
        self.assertIn(
            "⬅️ Back",
            [btn.text for row in results_kb.inline_keyboard for btn in row],
        )

    async def test_category_pagination_animation_development_and_clamping(self):
        """Paginasi kategori (6/halaman): Animation 20 repo = 4 halaman,
        Development 11 repo = 2 halaman, Design 12 repo = 2 halaman,
        Bug Bounty 9 repo = 2 halaman; page di luar jangkauan dijepit ke
        halaman valid."""
        # Animation halaman 1 dari 4: 6 repo pertama (urut alfabetis)
        text0, kb0 = bot.build_category_skills_page("animation", bot.REPO_INDEX, 0)
        self.assertIn("Halaman 1 dari 4", text0)
        for name in ("anime", "bang-motion", "claude-animated-shorts", "claude-shorts-skills", "gifenc", "gsap-skills"):
            self.assertIn(name, text0)
        self.assertNotIn("two.js", text0)
        self.assertEqual(
            [b.text for b in kb0.inline_keyboard[0]], ["➡️"]
        )
        self.assertIn("cat:animation:1", _collect_callbacks(kb0))
        self.assertIn("menu:kategori", _collect_callbacks(kb0))

        # Animation halaman 2 dari 4: ada prev + next
        text1, kb1 = bot.build_category_skills_page("animation", bot.REPO_INDEX, 1)
        self.assertIn("Halaman 2 dari 4", text1)
        for name in ("konva", "lottie-web", "lume", "manim", "motion", "motion-canvas"):
            self.assertIn(name, text1)
        self.assertNotIn("anime", text1)
        self.assertEqual(
            [b.text for b in kb1.inline_keyboard[0]], ["⬅️", "➡️"]
        )
        self.assertIn("cat:animation:0", _collect_callbacks(kb1))
        self.assertIn("cat:animation:2", _collect_callbacks(kb1))

        # Animation halaman 3 dari 4: ada prev + next
        text2, kb2 = bot.build_category_skills_page("animation", bot.REPO_INDEX, 2)
        self.assertIn("Halaman 3 dari 4", text2)
        for name in ("motion-design-skill", "ola", "Proton", "remotion-create", "remotion-skills", "shifty"):
            self.assertIn(name, text2)
        self.assertEqual(
            [b.text for b in kb2.inline_keyboard[0]], ["⬅️", "➡️"]
        )
        self.assertIn("cat:animation:1", _collect_callbacks(kb2))
        self.assertIn("cat:animation:3", _collect_callbacks(kb2))

        # Animation halaman 4 dari 4: hanya prev, 2 repo terakhir
        text3, kb3 = bot.build_category_skills_page("animation", bot.REPO_INDEX, 3)
        self.assertIn("Halaman 4 dari 4", text3)
        for name in ("TweenJS", "two.js"):
            self.assertIn(name, text3)
        self.assertEqual(
            [b.text for b in kb3.inline_keyboard[0]], ["⬅️"]
        )
        self.assertIn("cat:animation:2", _collect_callbacks(kb3))
        self.assertNotIn("cat:animation:4", _collect_callbacks(kb3))

        # Page di luar jangkauan dijepit: 99 -> halaman terakhir, -5 -> pertama
        text99, _ = bot.build_category_skills_page("animation", bot.REPO_INDEX, 99)
        self.assertIn("Halaman 4 dari 4", text99)
        self.assertIn("two.js", text99)
        text_neg, _ = bot.build_category_skills_page("animation", bot.REPO_INDEX, -5)
        self.assertIn("Halaman 1 dari 4", text_neg)
        self.assertIn("anime", text_neg)

        # Development 11 repo = 2 halaman (agent-sync urut pertama)
        dev0, _ = bot.build_category_skills_page("development", bot.REPO_INDEX, 0)
        self.assertIn("Halaman 1 dari 2", dev0)
        self.assertIn("agent-sync", dev0)
        self.assertIn("mcp-builder", dev0)
        self.assertNotIn("writing-plans", dev0)
        dev1, _ = bot.build_category_skills_page("development", bot.REPO_INDEX, 1)
        self.assertIn("Halaman 2 dari 2", dev1)
        self.assertIn("writing-plans", dev1)

        # Design 12 repo = 2 halaman (urut alfabetis, 6 per halaman)
        des0, des_kb0 = bot.build_category_skills_page("design", bot.REPO_INDEX, 0)
        self.assertIn("Halaman 1 dari 2", des0)
        for name in ("algorithmic-art", "anatomy", "canvas-design", "emilkowalski-skills", "frontend-design", "impeccable"):
            self.assertIn(name, des0)
        self.assertNotIn("ui-ux-pro-max-skill", des0)
        self.assertEqual([b.text for b in des_kb0.inline_keyboard[0]], ["➡️"])
        self.assertIn("cat:design:1", _collect_callbacks(des_kb0))
        des1, des_kb1 = bot.build_category_skills_page("design", bot.REPO_INDEX, 1)
        self.assertIn("Halaman 2 dari 2", des1)
        for name in ("interface-design", "stitch-skills", "taste-skill", "theme-factory", "ui-skills", "ui-ux-pro-max-skill"):
            self.assertIn(name, des1)
        self.assertNotIn("impeccable", des1)
        self.assertEqual([b.text for b in des_kb1.inline_keyboard[0]], ["⬅️"])
        self.assertIn("cat:design:0", _collect_callbacks(des_kb1))

        # Bug Bounty 9 repo = 2 halaman (urut alfabetis, 6 per halaman)
        bb0, bb_kb0 = bot.build_category_skills_page("bug-bounty", bot.REPO_INDEX, 0)
        self.assertIn("Halaman 1 dari 2", bb0)
        for name in ("Agentic-Bug-Hunter", "bugbountyrules", "Claude-BugHunter", "cybersecurity-skills", "hack-skills", "lufox-security-audit-skill"):
            self.assertIn(name, bb0)
        self.assertNotIn("security-review", bb0)
        self.assertEqual([b.text for b in bb_kb0.inline_keyboard[0]], ["➡️"])
        self.assertIn("cat:bug-bounty:1", _collect_callbacks(bb_kb0))
        bb1, bb_kb1 = bot.build_category_skills_page("bug-bounty", bot.REPO_INDEX, 1)
        self.assertIn("Halaman 2 dari 2", bb1)
        for name in ("security-audit-skill", "security-review"):
            self.assertIn(name, bb1)
        self.assertIn(bot.skill_redirect_url("skills"), bb1)
        self.assertNotIn("Claude-BugHunter", bb1)
        self.assertEqual([b.text for b in bb_kb1.inline_keyboard[0]], ["⬅️"])
        self.assertIn("cat:bug-bounty:0", _collect_callbacks(bb_kb1))
        self.assertNotIn("cat:bug-bounty:2", _collect_callbacks(bb_kb1))

        # Routing callback: klik ➡️ (cat:animation:1) mengedit ke halaman 2
        await bot.record_unlock_click(BUTTON_USER, "tester")
        ctx = _make_context()
        upd = _make_callback_update(BUTTON_USER, "cat:animation:1")
        await bot.cb_category_skills(upd, ctx)
        upd.callback_query.edit_message_text.assert_awaited_once()
        sent = upd.callback_query.edit_message_text.call_args.args[0]
        self.assertIn("Halaman 2 dari 4", sent)
        self.assertIn("manim", sent)

    def test_helpers_repo_index_limit_and_removed_commands(self):
        """Pure helpers: index repo lokal 77/9, tiap repo tepat 1x (gabung,
        jangan dobel), batas 4096 char, menu utama 2 baris (termasuk tombol
        Tutorial) & command tanpa /tutorial & /cari."""
        # Index repo: 77 repo, 9 kategori, jumlah per kategori cocok
        self.assertEqual(len(bot.REPO_INDEX), 77)
        self.assertEqual(len(bot.REPO_CATEGORIES), 9)
        self.assertEqual(sum(c["count"] for c in bot.CATEGORY_REPOS.values()), 77)
        names = [r["name"] for r in bot.REPO_INDEX]
        self.assertEqual(len(names), len(set(names)))
        # Repo Berguna lama sudah gabung ke katalog — tepat 1x, bukan dobel
        for merged in ("penthera", "autoclip", "claude-shorts-skills"):
            self.assertEqual(names.count(merged), 1, f"{merged} harus tepat 1x")

        # Uji proteksi batas 4096 karakter dengan deskripsi sangat panjang
        long_repos = [
            {
                "name": f"very-long-repo-name-for-testing-telegram-limit-{i:02d}",
                "repo": f"author/very-long-repo-name-for-testing-telegram-limit-{i:02d}",
                "author": "author",
                "url": f"https://github.com/author/very-long-repo-name-for-testing-telegram-limit-{i:02d}",
                "category": "bug-bounty",
                "category_name": "Bug Bounty",
                "description": "X" * 300,
            }
            for i in range(6)
        ]
        page_text, _ = bot.build_category_skills_page("bug-bounty", long_repos, 0)
        self.assertLessEqual(len(page_text), bot.TELEGRAM_MAX_MESSAGE_LEN)

        # Menu utama: row 1 Kategori + Cari Repo, row 2 Tutorial + Status
        # (tombol menu, BUKAN command /tutorial), row 3 tombol Web App
        # Mini App (Sky, 16 Des 2026). Tanpa tombol Repo Berguna.
        menu_kb = bot.build_main_menu_keyboard()
        self.assertEqual(len(menu_kb.inline_keyboard), 3)
        self.assertEqual(
            [b.callback_data for b in menu_kb.inline_keyboard[0]],
            ["menu:kategori", "menu:cari"],
        )
        self.assertEqual(
            [b.callback_data for b in menu_kb.inline_keyboard[1]],
            ["menu:tutorial", "menu:status"],
        )
        mini_app_btn = menu_kb.inline_keyboard[2][0]
        self.assertEqual(mini_app_btn.text, "📱 Buka Mini App")
        self.assertIsNone(mini_app_btn.callback_data)
        self.assertIsNone(mini_app_btn.url)
        self.assertEqual(
            mini_app_btn.web_app.url,
            "https://sky-belajar-ai-bot.vercel.app/?tg=1",
        )
        self.assertNotIn(
            "menu:repos",
            [b.callback_data for row in menu_kb.inline_keyboard for b in row],
        )
        menu_text = bot.build_main_menu_text()
        self.assertIn(html.escape(bot.CATALOG_TITLE), menu_text)
        self.assertIn("Tutorial", menu_text)
        self.assertNotIn("Repo Berguna", menu_text)
        self.assertNotIn("/tutorial", menu_text)
        self.assertNotIn("/cari", menu_text)

        # CommandHandler di build_application: tanpa /tutorial dan /cari
        app = bot.build_application()
        registered_cmds: set[str] = set()
        for handlers in app.handlers.values():
            for h in handlers:
                if isinstance(h, CommandHandler):
                    registered_cmds.update(h.commands)
        self.assertEqual(registered_cmds, {"start", "kategori", "skill", "status"})
        self.assertNotIn("tutorial", registered_cmds)
        self.assertNotIn("cari", registered_cmds)

    async def test_useful_repos_merged_into_categories_no_repos_menu(self):
        """Repo Berguna lama (penthera/autoclip/claude-shorts-skills) sudah
        gabung ke katalog baru — tidak ada lagi menu:repos; ketiganya tampil
        lewat Kategori (Tool / Animation)."""
        await bot.record_unlock_click(BUTTON_USER, "tester")
        ctx = _make_context()
        menu_kb = bot.build_main_menu_keyboard()
        self.assertNotIn(
            "menu:repos",
            [b.callback_data for row in menu_kb.inline_keyboard for b in row],
        )
        tool_text, _ = bot.build_category_skills_page("tool", bot.REPO_INDEX, 0)
        self.assertIn("penthera", tool_text)
        self.assertIn(bot.skill_redirect_url("penthera"), tool_text)
        self.assertIn("autoclip", tool_text)
        self.assertIn(bot.skill_redirect_url("autoclip"), tool_text)
        self.assertIn("google-one-multiline", tool_text)
        self.assertIn(bot.skill_redirect_url("google-one-multiline"), tool_text)
        self.assertIn("google-ai-pro", tool_text)
        self.assertIn(bot.skill_redirect_url("google-ai-pro"), tool_text)
        self.assertIn("chrome-devtools-mcp", tool_text)
        self.assertIn(bot.skill_redirect_url("chrome-devtools-mcp"), tool_text)
        # Label tautan mengikuti host: file Drive -> Google Drive,
        # entri GitHub (penthera) tetap berlabel GitHub.
        self.assertIn("🔗 Google Drive", tool_text)
        self.assertIn("🔗 GitHub", tool_text)
        anim_text, _ = bot.build_category_skills_page("animation", bot.REPO_INDEX, 0)
        self.assertIn("claude-shorts-skills", anim_text)
        self.assertIn(bot.skill_redirect_url("claude-shorts-skills"), anim_text)

    async def test_tutorials_menu_gate_list_detail_and_back(self):
        """Menu Tutorial: user terkunci -> kuis; unlock -> daftar 3 tutorial
        inline (placeholder, tanpa langkah karangan) + Back; klik tutorial ->
        detail inline + Back ke daftar; id tak dikenal -> daftar lagi."""
        ctx = _make_context({"awaiting_search": True})
        locked = _make_callback_update(BUTTON_USER, "menu:tutorial")
        await bot.cb_menu_router(locked, ctx)
        self.assertIn("Shopee", locked.callback_query.edit_message_text.call_args.args[0])
        await bot.record_unlock_click(BUTTON_USER, "tester")
        unlocked = _make_callback_update(BUTTON_USER, "menu:tutorial")
        await bot.cb_menu_router(unlocked, ctx)
        unlocked.callback_query.answer.assert_awaited_once()
        unlocked.callback_query.message.reply_text.assert_not_awaited()
        rendered = unlocked.callback_query.edit_message_text.call_args
        self.assertIn("Tutorial", rendered.args[0])
        button_texts = " ".join(
            btn.text
            for row in rendered.kwargs["reply_markup"].inline_keyboard
            for btn in row
        )
        for value in ["Cara Membuat Akun Muse",
                      "Cara Mendapatkan 3B Token Muse Gratis",
                      "Chrome DevTools Protocol Tanpa MCP"]:
            self.assertIn(value, button_texts)
        callbacks = _collect_callbacks(rendered.kwargs["reply_markup"])
        self.assertIn("tut:muse-account", callbacks)
        self.assertIn("tut:muse-free-3b-tokens", callbacks)
        self.assertIn("tut:cdp-tanpa-mcp", callbacks)
        self.assertIn("menu:main", callbacks)
        self.assertFalse(ctx.user_data.get("awaiting_search"))

        detail = _make_callback_update(BUTTON_USER, "tut:muse-account")
        await bot.cb_tutorial(detail, _make_context())
        detail.callback_query.answer.assert_awaited_once()
        detail.callback_query.message.reply_text.assert_not_awaited()
        rendered_d = detail.callback_query.edit_message_text.call_args
        self.assertIn("Cara Membuat Akun Muse", rendered_d.args[0])
        # Isi asli tutorial Muse (bukan placeholder): kode referral + server + link download.
        for value in ["2LEUGW", "Los Angeles", "windscribe.com/download", "muse.ai"]:
            self.assertIn(value, rendered_d.args[0])
        self.assertNotIn("Segera hadir", rendered_d.args[0])
        # Tutorial Muse tetap teks polos tanpa tag baru dari sanitizer.
        self.assertNotIn("<pre>", rendered_d.args[0])
        self.assertNotIn("<a href", rendered_d.args[0])
        self.assertLessEqual(len(rendered_d.args[0]), bot.TELEGRAM_MAX_MESSAGE_LEN)
        self.assertIn(
            "menu:tutorial", _collect_callbacks(rendered_d.kwargs["reply_markup"])
        )

        detail2 = _make_callback_update(BUTTON_USER, "tut:muse-free-3b-tokens")
        await bot.cb_tutorial(detail2, _make_context())
        self.assertIn(
            "Cara Mendapatkan 3B Token Muse Gratis",
            detail2.callback_query.edit_message_text.call_args.args[0],
        )
        # Tutorial kedua sudah berisi panduan klaim 3B token Muse gratis.
        self.assertIn(
            "sondevstorebot",
            detail2.callback_query.edit_message_text.call_args.args[0],
        )
        self.assertIn(
            "Claim Your 3B Bonus Muse Tokens",
            detail2.callback_query.edit_message_text.call_args.args[0],
        )

        # Tutorial ketiga (CDP tanpa MCP): isi asli, bukan placeholder.
        # Struktur Telegram HTML: judul bagian tebal, blok kode, link klik.
        detail3 = _make_callback_update(BUTTON_USER, "tut:cdp-tanpa-mcp")
        await bot.cb_tutorial(detail3, _make_context())
        detail3.callback_query.answer.assert_awaited_once()
        detail3.callback_query.message.reply_text.assert_not_awaited()
        rendered3 = detail3.callback_query.edit_message_text.call_args
        self.assertIn("Chrome DevTools Protocol Tanpa MCP", rendered3.args[0])
        for value in ["9222", "Runtime.evaluate", "websocket",
                      "github.com/Skyzee2704/chrome-devtools-protocol-tanpa-mcp"]:
            self.assertIn(value, rendered3.args[0])
        self.assertIn("<b>1. Jalankan Chrome</b>", rendered3.args[0])
        self.assertIn("<b>Apa itu CDP?</b>", rendered3.args[0])
        self.assertIn("<pre>", rendered3.args[0])
        self.assertIn("<code>Runtime.evaluate</code>", rendered3.args[0])
        self.assertIn(
            '<a href="https://github.com/Skyzee2704/chrome-devtools-protocol-tanpa-mcp">',
            rendered3.args[0],
        )
        self.assertNotIn("Segera hadir", rendered3.args[0])
        self.assertLessEqual(len(rendered3.args[0]), bot.TELEGRAM_MAX_MESSAGE_LEN)
        self.assertIn(
            "menu:tutorial", _collect_callbacks(rendered3.kwargs["reply_markup"])
        )

        unknown = _make_callback_update(BUTTON_USER, "tut:tidak-ada")
        await bot.cb_tutorial(unknown, _make_context())
        self.assertIn(
            "Tutorial", unknown.callback_query.edit_message_text.call_args.args[0]
        )

    async def test_skill_command_searches_repos(self):
        """/skill <kata kunci>: tanpa argumen -> format; cocok persis 1 nama
        repo -> kartu detail; beberapa cocok -> daftar; tidak cocok -> pesan
        tidak ditemukan."""
        await bot.record_unlock_click(BUTTON_USER, "tester")

        # Tanpa argumen -> format pemakaian
        ctx0 = _make_context()
        upd0 = _make_message_update(BUTTON_USER, "/skill")
        await bot.cmd_skill(upd0, ctx0)
        upd0.effective_message.reply_text.assert_awaited_once()
        self.assertIn("/skill", upd0.effective_message.reply_text.call_args.args[0])

        # Cocok persis 1 -> kartu detail repo
        ctx1 = _make_context()
        ctx1.args = ["penthera"]
        upd1 = _make_message_update(BUTTON_USER, "/skill penthera")
        await bot.cmd_skill(upd1, ctx1)
        upd1.effective_message.reply_text.assert_awaited_once()
        detail = upd1.effective_message.reply_text.call_args.args[0]
        for value in ("penthera", "danoszz", "Tool", bot.skill_redirect_url("penthera"), "🔗 GitHub"):
            self.assertIn(value, detail)

        # Beberapa cocok -> daftar hasil sebagai link
        ctx2 = _make_context()
        ctx2.args = ["bounty"]
        upd2 = _make_message_update(BUTTON_USER, "/skill bounty")
        await bot.cmd_skill(upd2, ctx2)
        multi = upd2.effective_message.reply_text.call_args.args[0]
        self.assertIn("Claude-BugHunter", multi)
        self.assertIn(bot.skill_redirect_url("Claude-BugHunter"), multi)
        self.assertIn("🔗 GitHub", multi)
        self.assertLessEqual(len(multi), bot.TELEGRAM_MAX_MESSAGE_LEN)

        # Tidak cocok -> pesan tidak ditemukan
        ctx3 = _make_context()
        ctx3.args = ["tidak-ada-repo-xyz"]
        upd3 = _make_message_update(BUTTON_USER, "/skill tidak-ada-repo-xyz")
        await bot.cmd_skill(upd3, ctx3)
        self.assertIn(
            "Tidak ditemukan",
            upd3.effective_message.reply_text.call_args.args[0],
        )

    async def test_skill_google_ai_pro_drive_link_label(self):
        """Entri file Drive (google-ai-pro): label tautan '🔗 Google Drive'
        di halaman kategori, hasil pencarian, dan kartu detail /skill;
        helper _link_label: Drive -> Google Drive, GitHub -> GitHub,
        host lain -> Link."""
        self.assertEqual(
            bot._link_label("https://drive.google.com/file/d/xyz/view"),
            "🔗 Google Drive",
        )
        self.assertEqual(
            bot._link_label("https://github.com/danoszz/penthera"), "🔗 GitHub"
        )
        self.assertEqual(bot._link_label("https://example.com/x"), "🔗 Link")

        # /skill google-ai-pro -> kartu detail exact match, label Drive
        await bot.record_unlock_click(BUTTON_USER, "tester")
        ctx = _make_context()
        ctx.args = ["google-ai-pro"]
        upd = _make_message_update(BUTTON_USER, "/skill google-ai-pro")
        await bot.cmd_skill(upd, ctx)
        upd.effective_message.reply_text.assert_awaited_once()
        detail = upd.effective_message.reply_text.call_args.args[0]
        for value in (
            "google-ai-pro",
            "Tool",
            bot.skill_redirect_url("google-ai-pro"),
            "🔗 Google Drive",
        ):
            self.assertIn(value, detail)
        self.assertNotIn("GitHub", detail)
        self.assertNotIn("drive.google.com", detail)

        # Hasil pencarian multi juga memakai label Drive
        results = bot.build_search_results_text(
            "google-ai", bot.search_skills(bot.REPO_INDEX, "google-ai")
        )
        self.assertIn("google-ai-pro", results)
        self.assertIn("🔗 Google Drive", results)

    async def test_repo_links_use_redirect_with_same_labels(self):
        """Semua link repo di pesan bot memakai redirect /r/<nama>, label
        tetap mengikuti host URL asli (GitHub / Google Drive / Link)."""
        repos = {item["name"]: item for item in bot.REPO_INDEX}
        penthera = bot._format_skill_link_line(repos["penthera"])
        self.assertIn(bot.skill_redirect_url("penthera"), penthera)
        self.assertIn("🔗 GitHub", penthera)
        self.assertNotIn("https://github.com/danoszz/penthera", penthera)
        drive = bot._format_skill_link_line(repos["google-ai-pro"])
        self.assertIn(bot.skill_redirect_url("google-ai-pro"), drive)
        self.assertIn("🔗 Google Drive", drive)
        self.assertNotIn("drive.google.com", drive)
        self.assertEqual(
            bot.skill_redirect_url("Claude-BugHunter"),
            "https://sky-belajar-ai-bot.vercel.app/r/Claude-BugHunter?src=bot",
        )
        self.assertIsNotNone(bot.find_repo_by_name("penthera"))
        self.assertIsNotNone(bot.find_repo_by_name("PENTHERA"))
        self.assertIsNone(bot.find_repo_by_name("tidak-ada-repo-xyz"))

    async def test_skill_detail_does_not_record_view(self):
        """/skill exact match tetap membalas detail tanpa event analitik."""
        await bot.record_unlock_click(BUTTON_USER, "tester")

        async def _clean():
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                await conn.execute(
                    "DELETE FROM repo_events WHERE repo_name = 'penthera'"
                )

        async def _fetch():
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                return await conn.fetch(
                    "SELECT event_type, user_id FROM repo_events "
                    "WHERE repo_name = 'penthera'"
                )

        await _clean()
        try:
            ctx = _make_context()
            ctx.args = ["penthera"]
            upd = _make_message_update(BUTTON_USER, "/skill penthera")
            with patch.object(bot, "record_repo_event", wraps=bot.record_repo_event) as record:
                await bot.cmd_skill(upd, ctx)
            record.assert_not_called()
            upd.effective_message.reply_text.assert_awaited_once()
            detail = upd.effective_message.reply_text.call_args.args[0]
            self.assertIn(bot.skill_redirect_url("penthera"), detail)
            self.assertIn("🔗 GitHub", detail)
            rows = await _fetch()
            self.assertEqual(len(rows), 0)
            # Analitik tidak dipanggil meskipun pencatat event sedang gagal.
            with patch.object(bot, "record_repo_event", AsyncMock(side_effect=RuntimeError("fixture"))) as record:
                ctx2 = _make_context()
                ctx2.args = ["penthera"]
                upd2 = _make_message_update(BUTTON_USER, "/skill penthera")
                await bot.cmd_skill(upd2, ctx2)
            record.assert_not_called()
            upd2.effective_message.reply_text.assert_awaited_once()
            self.assertEqual(len(await _fetch()), 0)
        finally:
            await _clean()

    async def test_category_and_search_do_not_record_repo_events(self):
        """Buka kategori/paginasi dan Cari Repo hanya menampilkan link."""
        await bot.record_unlock_click(BUTTON_USER, "tester")
        with patch.object(bot, "record_repo_event", wraps=bot.record_repo_event) as record:
            for category in bot.CATEGORY_REPOS:
                count = sum(repo["category"] == category for repo in bot.REPO_INDEX)
                pages = (count + bot.CATEGORY_PAGE_SIZE - 1) // bot.CATEGORY_PAGE_SIZE
                for page in range(max(1, pages)):
                    upd = _make_callback_update(BUTTON_USER, f"cat:{category}:{page}")
                    await bot.cb_category_skills(upd, _make_context())
                    upd.callback_query.edit_message_text.assert_awaited_once()
            for keyword in ("penthera", "bounty", "tidak-ada-repo-xyz"):
                ctx = _make_context()
                upd = _make_callback_update(BUTTON_USER, "menu:cari")
                await bot.cb_menu_router(upd, ctx)
                await bot.msg_search_input(_make_message_update(BUTTON_USER, keyword), ctx)
                ctx.bot.edit_message_text.assert_awaited_once()
            record.assert_not_called()


class LifecycleAndTimingTest(unittest.IsolatedAsyncioTestCase):
    async def test_post_init_registers_exact_commands(self):
        application = SimpleNamespace(bot=SimpleNamespace(set_my_commands=AsyncMock()), bot_data={})
        with patch.object(bot, "init_db_pg", AsyncMock()) as init:
            await bot.post_init(application)
        init.assert_awaited_once()
        application.bot.set_my_commands.assert_awaited_once_with(bot.BOT_COMMANDS)
        self.assertEqual([x.command for x in bot.BOT_COMMANDS], ["start", "kategori", "skill", "status"])
        self.assertTrue(all(1 <= len(x.description) <= 256 for x in bot.BOT_COMMANDS))
        skill_cmd = next(x for x in bot.BOT_COMMANDS if x.command == "skill")
        self.assertIn("penthera", skill_cmd.description)

    async def test_concurrent_cold_start_calls_post_init_once(self):
        app = SimpleNamespace(initialize=AsyncMock(), post_init=AsyncMock(), shutdown=AsyncMock(), bot_data={})
        with patch.object(webhook, "_application", None), patch.object(webhook, "_application_lock", None), patch.object(bot, "build_application", return_value=app) as build:
            applications = await asyncio.gather(*(webhook._get_application() for _ in range(8)))
        self.assertTrue(all(a is app for a in applications))
        build.assert_called_once()
        app.initialize.assert_awaited_once()
        app.post_init.assert_awaited_once_with(app)

    async def test_cold_start_failure_does_not_publish_partial_application(self):
        app = SimpleNamespace(initialize=AsyncMock(), post_init=AsyncMock(side_effect=RuntimeError("fixture")), shutdown=AsyncMock())
        with patch.object(webhook, "_application", None), patch.object(webhook, "_application_lock", None), patch.object(bot, "build_application", return_value=app), patch.object(bot, "post_shutdown", AsyncMock()):
            with self.assertRaises(RuntimeError):
                await webhook._get_application()
            self.assertIsNone(webhook._application)
        app.shutdown.assert_awaited_once()

    async def test_catalog_loads_77_repos_9_categories_locally(self):
        """Katalog baru dimuat lokal (tanpa fetch): 77 repo, 9 kategori, jumlah cocok."""
        repos, is_fallback = await bot.load_skill_index()
        self.assertEqual(len(repos), 77)
        self.assertFalse(is_fallback)
        categories, _ = await bot.load_categories()
        self.assertEqual(len(categories), 9)
        self.assertEqual(sum(c["count"] for c in categories), 77)
        page, _ = bot.build_category_skills_page("bug-bounty", repos, 0)
        for name in (
            "Agentic-Bug-Hunter",
            "bugbountyrules",
            "Claude-BugHunter",
            "cybersecurity-skills",
            "hack-skills",
            "lufox-security-audit-skill",
        ):
            self.assertIn(name, page)
        page2, _ = bot.build_category_skills_page("bug-bounty", repos, 1)
        for name in ("security-audit-skill", "security-review"):
            self.assertIn(name, page2)
        self.assertIn(bot.skill_redirect_url("skills"), page2)

    async def test_callback_ack_precedes_db_and_start_categories_never_fetch_index(self):
        events = []
        async def status(*args):
            events.append("db")
            await asyncio.sleep(.02)
            return {"is_unlocked": True, "remaining": bot.timedelta(minutes=30)}
        ctx = _make_context()
        upd = _make_callback_update(BUTTON_USER, "menu:kategori")
        async def ack(): events.append("ack")
        upd.callback_query.answer.side_effect = ack
        with patch.object(bot, "get_unlock_status", status), patch.object(bot, "load_skill_index", AsyncMock(side_effect=AssertionError("unexpected index fetch"))):
            t = time.perf_counter()
            await bot.cb_menu_router(upd, ctx)
            category_ms = (time.perf_counter() - t) * 1000
            self.assertEqual(events[:2], ["ack", "db"])
            t = time.perf_counter()
            await bot.cmd_start(_make_message_update(BUTTON_USER, "/start"), ctx)
            start_ms = (time.perf_counter() - t) * 1000
        self.assertLess(category_ms, 500)
        self.assertLess(start_ms, 500)


def _make_init_data(user_id: int, auth_date: int, token: str,
                    username: str = "miniappuser") -> str:
    """Bangun initData bertanda tangan benar untuk tes (token dari env)."""
    import hmac as _hmac
    fields = {
        "auth_date": str(auth_date),
        "query_id": "test-query-id",
        "user": json.dumps(
            {"id": user_id, "first_name": "Mini", "username": username},
            separators=(",", ":")),
    }
    check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = _hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = _hmac.new(
        secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


class InitDataValidationTest(unittest.TestCase):
    TOKEN = "123456:test-token-for-init-data"

    def test_valid_init_data_accepted(self):
        now = int(time.time())
        data = _make_init_data(424242, now, self.TOKEN)
        user = bot.validate_telegram_init_data(data, self.TOKEN)
        self.assertIsNotNone(user)
        self.assertEqual(user["user_id"], 424242)
        self.assertEqual(user["username"], "miniappuser")

    def test_tampered_init_data_rejected(self):
        now = int(time.time())
        data = _make_init_data(424242, now, self.TOKEN)
        tampered = data.replace("424242", "999999")
        self.assertIsNone(bot.validate_telegram_init_data(tampered, self.TOKEN))
        self.assertIsNone(bot.validate_telegram_init_data(data, "wrong-token"))
        self.assertIsNone(bot.validate_telegram_init_data("", self.TOKEN))
        self.assertIsNone(bot.validate_telegram_init_data("hash=abc", self.TOKEN))

    def test_stale_init_data_rejected(self):
        stale = int(time.time()) - bot.INIT_DATA_MAX_AGE_SECONDS - 60
        data = _make_init_data(424242, stale, self.TOKEN)
        self.assertIsNone(bot.validate_telegram_init_data(data, self.TOKEN))


class MiniAppWebEndpointTest(unittest.TestCase):
    MUSER = 987654323
    EMAIL = "endpoint-web-test@example.com"

    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), webhook.handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        webhook._run(_cleanup_user(cls.MUSER))

        async def cleanup_web():
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                for table in ("web_quiz_state", "web_quiz_answers",
                              "web_shopee_clicks", "web_users"):
                    await conn.execute(
                        f"DELETE FROM {table} WHERE email = ANY($1)",
                        [cls.EMAIL, "endpoint-gate-test@example.com"])
        webhook._run(cleanup_web())

    def _post(self, path, body):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=90)
        conn.request("POST", path, body=json.dumps(body),
                     headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, json.loads(data.decode("utf-8")) if data else {}

    def _get(self, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=90)
        conn.request("GET", path)
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, json.loads(data.decode("utf-8")) if data else {}

    def test_miniapp_session_rejects_invalid_init_data(self):
        status, data = self._post("/miniapp/session", {"init_data": "hash=abc"})
        self.assertEqual(status, 401)
        self.assertFalse(data["ok"])
        status, _ = self._post("/miniapp/session", {})
        self.assertEqual(status, 401)

    def test_miniapp_session_locked_then_unlocked_from_db(self):
        token = bot.TELEGRAM_BOT_TOKEN
        self.assertTrue(token, "TELEGRAM_BOT_TOKEN kosong di .env.local")
        init_data = _make_init_data(self.MUSER, int(time.time()), token)
        status, data = self._post("/miniapp/session", {"init_data": init_data})
        self.assertEqual(status, 200)
        self.assertFalse(data["unlocked"])
        self.assertIn("go_url", data["quiz"])
        self.assertNotIn("brand", data["quiz"])
        # Unlock ditulis ke DB (seperti jawaban benar), session berikutnya
        # harus langsung terbuka tanpa kuis lagi.
        webhook._run(bot.record_unlock_click(
            self.MUSER, "miniappuser", hours=bot.MINI_APP_UNLOCK_HOURS))
        status, data = self._post("/miniapp/session", {"init_data": init_data})
        self.assertEqual(status, 200)
        self.assertTrue(data["unlocked"])
        self.assertGreater(data["remaining_seconds"], 11 * 3600)

    def test_web_session_locked_creates_web_user(self):
        status, data = self._post("/web/session", {"email": self.EMAIL})
        self.assertEqual(status, 200)
        self.assertFalse(data["unlocked"])
        self.assertIn("go_url", data["quiz"])
        # Syarat join Telegram: awalnya belum join (tanpa centang).
        # Web tanpa cek API Telegram, jadi tidak ada link verifikasi bot.
        self.assertFalse(data["telegram"]["joined"])
        self.assertEqual(data["telegram"]["join_url"],
                         "https://t.me/SkyzeeReal")
        self.assertNotIn("verify_url", data["telegram"])
        status, _ = self._post("/web/session", {"email": "bukan-email"})
        self.assertEqual(status, 400)

    def test_telegram_join_gate_miniapp_and_web(self):
        """Belum join Telegram: quiz-open ditolak reason=telegram di
        Mini App dan web; telegram-check melaporkan joined False, lalu
        True setelah API menyatakan member."""
        token = bot.TELEGRAM_BOT_TOKEN
        self.assertTrue(token, "TELEGRAM_BOT_TOKEN kosong di .env.local")
        init_data = _make_init_data(self.MUSER, int(time.time()), token)
        with patch.object(bot, "check_telegram_membership",
                          new=AsyncMock(return_value=False)):
            status, data = self._post(
                "/miniapp/session", {"init_data": init_data})
            self.assertEqual(status, 200)
            if not data["unlocked"]:
                self.assertFalse(data["telegram"]["joined"])
                status, data = self._post(
                    "/miniapp/telegram-check", {"init_data": init_data})
                self.assertEqual(status, 200)
                self.assertFalse(data["joined"])
                status, data = self._post(
                    "/miniapp/quiz-open", {"init_data": init_data})
                self.assertEqual(status, 200)
                self.assertFalse(data["verified"])
                self.assertEqual(data["reason"], "telegram")
            # Web: belum konfirmasi join = quiz-open ditolak; konfirmasi
            # join dicatat tanpa cek API Telegram (Sky, 21 Des 2026).
            # Email khusus tes ini supaya tidak mengotori tes session.
            gate_email = "endpoint-gate-test@example.com"
            status, data = self._post(
                "/web/session", {"email": gate_email})
            self.assertEqual(status, 200)
            self.assertFalse(data["telegram"]["joined"])
            status, data = self._post(
                "/web/quiz-open", {"email": gate_email})
            self.assertFalse(data.get("verified"))
            self.assertEqual(data.get("reason"), "telegram")
            status, data = self._post(
                "/web/telegram-check", {"email": gate_email})
            self.assertEqual(status, 200)
            self.assertTrue(data["joined"])
        with patch.object(bot, "check_telegram_membership",
                          new=AsyncMock(return_value=True)):
            status, data = self._post(
                "/miniapp/telegram-check", {"init_data": init_data})
            self.assertEqual(status, 200)
            self.assertTrue(data["joined"])

    def test_admin_user_counting_only_ever_unlocked(self):
        """Hanya peserta yang mendapat akses lewat kuis masuk daftar, meski akses sudah habis."""
        tg_never, tg_expired, tg_active = 987654331, 987654332, 987654333
        web_never = "count-never@example.com"
        web_expired = "count-expired@example.com"

        async def seed():
            await bot.init_db_pg()
            # Cuma buka Mini App: baris placeholder, belum pernah unlock.
            await bot.ensure_telegram_user(tg_never, "countnever")
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                # Pernah unlock, sudah kadaluarsa.
                await conn.execute(
                    "INSERT INTO users (user_id, username, unlocked_at, "
                    "unlock_expires_at) VALUES ($1, $2, "
                    "now() - interval '2 days', now() - interval '1 day') "
                    "ON CONFLICT (user_id) DO UPDATE SET "
                    "unlocked_at = EXCLUDED.unlocked_at, "
                    "unlock_expires_at = EXCLUDED.unlock_expires_at",
                    tg_expired, "countexpired")
                # Sedang aktif.
                await conn.execute(
                    "INSERT INTO users (user_id, username, unlocked_at, "
                    "unlock_expires_at) VALUES ($1, $2, now(), "
                    "now() + interval '1 hour') "
                    "ON CONFLICT (user_id) DO UPDATE SET "
                    "unlocked_at = EXCLUDED.unlocked_at, "
                    "unlock_expires_at = EXCLUDED.unlock_expires_at",
                    tg_active, "countactive")
                await conn.execute(
                    "INSERT INTO quiz_answers (user_id, link_url, brand_shown, answer, correct, answered_at) "
                    "SELECT user_id, 'fixture', 'A', 'A', 1, unlocked_at FROM users "
                    "WHERE user_id IN ($1, $2)", tg_expired, tg_active)
            # Cuma login web, belum pernah unlock.
            await bot.ensure_web_user(web_never)
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                await conn.execute(
                    "INSERT INTO web_users (email, unlock_until) "
                    "VALUES ($1, now() - interval '1 day') "
                    "ON CONFLICT (email) DO UPDATE SET "
                    "unlock_until = EXCLUDED.unlock_until", web_expired)
                await conn.execute(
                    "INSERT INTO web_quiz_answers (email, link_url, brand_shown, answer, correct, answered_at) "
                    "VALUES ($1, 'fixture', 'A', 'A', 1, now() - interval '36 hours')", web_expired)

        async def cleanup():
            pool = await bot.get_pool()
            async with pool.acquire() as conn:
                for uid in (tg_never, tg_expired, tg_active):
                    for table in ("quiz_state", "quiz_answers", "click_logs",
                                  "shopee_clicks", "users"):
                        await conn.execute(
                            f"DELETE FROM {table} WHERE user_id = $1", uid)
                for email in (web_never, web_expired):
                    for table in ("web_quiz_state", "web_quiz_answers",
                                  "web_shopee_clicks", "web_users"):
                        await conn.execute(
                            f"DELETE FROM {table} WHERE email = $1", email)

        webhook._run(seed())
        try:
            members = webhook._run(webhook._fetch_admin_members())
            ours = [m for m in members
                    if m["user_id"] in (tg_never, tg_expired, tg_active)
                    or m["email"] in (web_never, web_expired)]
            ids = {m["user_id"] for m in ours if m["user_id"]}
            emails = {m["email"] for m in ours if m["email"]}
            self.assertNotIn(tg_never, ids)
            self.assertIn(tg_expired, ids)
            self.assertIn(tg_active, ids)
            self.assertNotIn(web_never, emails)
            self.assertIn(web_expired, emails)
            summary = webhook._members_summary(ours)
            self.assertEqual(summary["total"], 3)
            self.assertEqual(summary["telegram"], 2)
            self.assertEqual(summary["web"], 1)
            self.assertEqual(summary["active"], 1)
            # Pagination admin Python 20/halaman + istilah User + logo.
            many = [{
                "source": "telegram", "user_id": 1000 + i,
                "username": f"user{i}", "email": None,
                "unlocked_at": datetime.now(timezone.utc),
                "unlock_expires_at": datetime.now(timezone.utc) + timedelta(hours=1),
                "last_active_at": datetime.now(timezone.utc),
            } for i in range(45)]
            page1 = webhook._admin_list_html(many, page=1)
            page2 = webhook._admin_list_html(many, page=2)
            page3 = webhook._admin_list_html(many, page=3)
            self.assertIn("user0", page1)
            self.assertIn("user19", page1)
            self.assertNotIn("@user20<", page1)
            self.assertIn("user20", page2)
            self.assertIn("user39", page2)
            self.assertIn("user44", page3)
            self.assertIn("Halaman 2 dari 3", page2)
            self.assertIn('href="/admin/member?page=3"', page2)
            self.assertIn("<b>45</b><span>Total pengguna</span>", page1)
            self.assertNotIn("Total Member", page1)
            # Pagination ringkas: 72 halaman, aktif di tengah jendela kecil.
            huge = [dict(many[0], user_id=5000 + i, username=f"huge{i}")
                    for i in range(72 * 20)]
            page6 = webhook._admin_list_html(huge, page=6)
            self.assertIn("Halaman 6 dari 72", page6)
            self.assertIn("pager-ellipsis", page6)
            for n in (1, 2, 6, 71, 72):
                self.assertIn(f'href="/admin/member?page={n}"', page6)
            self.assertNotIn('href="/admin/member?page=40"', page6)
            self.assertEqual(webhook._page_window(6, 72),
                             [1, 2, "…", 6, "…", 71, 72])
            self.assertEqual(webhook._page_window(40, 72),
                             [1, 2, "…", 40, "…", 71, 72])
            self.assertEqual(webhook._page_window(1, 3), [1, 2, 3])
            self.assertEqual(webhook._page_window(72, 72),
                             [1, 2, "…", 71, 72])
            self.assertIn('rel="icon"', page1)
            self.assertIn("data:image/png;base64,", page1)
        finally:
            webhook._run(cleanup())

    def test_admin_api_requires_session(self):
        status, data = self._get("/admin/api/members")
        self.assertEqual(status, 401)
        self.assertFalse(data["ok"])
        status, _ = self._get("/admin/api/stats")
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
