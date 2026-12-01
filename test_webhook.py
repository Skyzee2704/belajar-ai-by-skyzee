"""Test webhook Vercel (api/index.py) + alur tombol inline secara lokal.

Jalankan:  venv/bin/python test_webhook.py

1) WebhookTest (6 test HTTP lokal):
   - GET / -> 200 health
   - POST tanpa secret / secret salah -> 403
   - POST JSON rusak -> 400
   - POST /start palsu + secret benar -> 200 DAN baris quiz_state tercatat
     di Postgres (bukti update diproses end-to-end sampai DB)
   - POST /start kedua (user sama) -> 200 lagi (bukti instance warm +
     loop permanen bertahan antar request)

2) ButtonFlowTest (offline dengan AsyncMock, tanpa jaringan Telegram):
   - Unlocked user klik "Cari Skill" -> EDIT pesan menu jadi prompt kata kunci + set awaiting_search
   - User kirim teks kata kunci -> HASIL di-EDIT ke pesan prompt yang sama (1 bubble); teks biasa tanpa flag diabaikan
   - Klik "Kategori" & /kategori -> 11 tombol kategori + tombol Back ke Menu Utama
   - Klik kategori -> halaman 1 (20 link GitHub + tombol Next + Back)
   - Klik Next -> halaman 2 (skill berbeda + tombol Prev)
   - Locked user klik menu / kategori -> dapat prompt kuis Shopee (di-EDIT, bukan pesan baru)
   - Navigasi 1 bubble: semua perpindahan menu memakai edit_message_text, bukan reply_text baru
   - Label kategori game "Game Development" + 5 skill Roblox di-pin teratas halaman 1
   - Pure helpers: normalize_index (path), batas 4096 char, penghapusan /tutorial & /cari

DATABASE_URL default ke Postgres lokal (127.0.0.1:5433). Token & secret
dibaca dari .env.local (tidak pernah di-print).
"""

import http.client
import html
import importlib.util
import json
import os
import sys
import threading
import asyncio
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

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
        for table in ("quiz_state", "quiz_answers", "click_logs", "users"):
            await conn.execute(f"DELETE FROM {table} WHERE user_id = $1", user_id)


def _make_sample_skills() -> list[dict[str, str]]:
    """25 skill di bug-bounty + beberapa skill di kategori lain untuk uji paginasi & pencarian."""
    items: list[dict[str, str]] = []
    for idx in range(1, 26):
        name = f"bb-skill-{idx:02d}"
        items.append(
            {
                "name": name,
                "category": "bug-bounty",
                "path": f"{name}/SKILL.md",
                "description": f"Deskripsi bug bounty nomor {idx} untuk recon dan validasi.",
            }
        )
    items.append(
        {
            "name": "blender-pro-3d",
            "category": "game-dev-3d",
            "path": "custom/blender-pro-3d/SKILL.md",
            "description": "Asset modeling 3D dengan Blender.",
        }
    )
    items.append(
        {
            "name": "interpreting-culture-index",
            "category": "culture-index",
            "path": "interpreting-culture-index/SKILL.md",
            "description": "Interpretasi survei Culture Index.",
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

    @classmethod
    def tearDownClass(cls):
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

    def test_get_health(self):
        status, data = self._req("GET", "/")
        self.assertEqual(status, 200)
        self.assertTrue(data.get("ok"))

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

    def test_second_update_warm_instance(self):
        """Request kedua di instance yang sama harus tetap 200 (loop/pool bertahan)."""
        status, data = self._req(
            "POST", "/", FAKE_UPDATE,
            {"X-Telegram-Bot-Api-Secret-Token": self.secret},
        )
        self.assertEqual(status, 200, f"respons: {data}")
        self.assertTrue(data.get("ok"))


class ButtonFlowTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await bot.init_db_pg()
        await _cleanup_user(BUTTON_USER)
        self.sample_skills = _make_sample_skills()

    async def asyncTearDown(self):
        await _cleanup_user(BUTTON_USER)
        await bot.close_pool()

    async def test_unlocked_cari_skill_button_and_keyword_search_flow(self):
        """(a) Unlocked user klik Cari Skill -> EDIT pesan jadi prompt keyword;
        (b) kirim teks -> hasil di-EDIT ke pesan prompt yang sama (1 bubble); teks biasa diabaikan."""
        await bot.record_unlock_click(BUTTON_USER, "tester")
        ctx = _make_context()

        # (a) Klik tombol "Cari Skill" (menu:cari) — EDIT, bukan pesan baru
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

        # (b) User kirim kata kunci "blender" -> hasil di-EDIT ke pesan prompt
        # yang sama (id 777), berisi link GitHub (pakai custom path!)
        upd_msg = _make_message_update(BUTTON_USER, "blender")
        with patch.object(
            bot, "load_skill_index", new=AsyncMock(return_value=(self.sample_skills, False))
        ):
            await bot.msg_search_input(upd_msg, ctx)

        self.assertFalse(ctx.user_data.get("awaiting_search"))
        upd_msg.effective_message.reply_text.assert_not_awaited()
        ctx.bot.edit_message_text.assert_awaited_once()
        edit_kwargs = ctx.bot.edit_message_text.call_args.kwargs
        self.assertEqual(edit_kwargs["chat_id"], BUTTON_USER)
        self.assertEqual(edit_kwargs["message_id"], 777)
        reply_text = edit_kwargs["text"]
        expected_url = (
            f"https://github.com/{bot.SKILLS_OWNER}/sky-game-dev-3d/"
            "blob/main/custom/blender-pro-3d/SKILL.md"
        )
        self.assertIn(expected_url, reply_text)
        self.assertIn("blender-pro-3d", reply_text)
        self.assertIn("/skill", reply_text)
        self.assertLessEqual(len(reply_text), bot.TELEGRAM_MAX_MESSAGE_LEN)
        results_kb = edit_kwargs["reply_markup"]
        self.assertIn("menu:main", _collect_callbacks(results_kb))

        # Teks biasa tanpa awaiting_search -> diabaikan diam-diam
        upd_plain = _make_message_update(BUTTON_USER, "halo ini pesan biasa")
        await bot.msg_search_input(upd_plain, ctx)
        upd_plain.effective_message.reply_text.assert_not_awaited()
        ctx.bot.edit_message_text.assert_awaited_once()  # tetap 1 panggilan dari (b)

    async def test_unlocked_kategori_button_and_command_list_all_11_categories(self):
        """(c) Klik Kategori & /kategori -> tampilkan 11 tombol kategori + tombol Menu Utama."""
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
        self.assertEqual(len(bot.CATEGORY_REPOS), 11)

        # /kategori juga menampilkan inline button yang sama
        upd_cmd = _make_message_update(BUTTON_USER, "/kategori")
        await bot.cmd_kategori(upd_cmd, ctx)
        upd_cmd.effective_message.reply_text.assert_awaited_once()
        cmd_markup = upd_cmd.effective_message.reply_text.call_args.kwargs["reply_markup"]
        self.assertEqual(_collect_callbacks(cmd_markup), callbacks)

    async def test_category_pagination_page_1_and_next_page_2(self):
        """(d) Klik kategori -> halaman 1 (20 link + Next); (e) klik Next -> halaman 2 (5 link berbeda + Prev)."""
        await bot.record_unlock_click(BUTTON_USER, "tester")
        ctx = _make_context()

        with patch.object(
            bot, "load_skill_index", new=AsyncMock(return_value=(self.sample_skills, False))
        ):
            # (d) Halaman 1 (page=0)
            upd_p1 = _make_callback_update(BUTTON_USER, "cat:bug-bounty:0")
            await bot.cb_category_skills(upd_p1, ctx)
            upd_p1.callback_query.answer.assert_awaited_once()
            upd_p1.callback_query.edit_message_text.assert_awaited_once()
            text_p1 = upd_p1.callback_query.edit_message_text.call_args.args[0]
            kb_p1 = upd_p1.callback_query.edit_message_text.call_args.kwargs["reply_markup"]
            cb_p1 = _collect_callbacks(kb_p1)

            self.assertIn("Halaman 1 dari 2", text_p1)
            self.assertIn(
                f"https://github.com/{bot.SKILLS_OWNER}/sky-bug-bounty/blob/main/bb-skill-01/SKILL.md",
                text_p1,
            )
            self.assertIn("bb-skill-20", text_p1)
            self.assertNotIn("bb-skill-21", text_p1)
            self.assertLessEqual(len(text_p1), bot.TELEGRAM_MAX_MESSAGE_LEN)
            self.assertIn("cat:bug-bounty:1", cb_p1)
            self.assertNotIn("cat:bug-bounty:-1", cb_p1)
            self.assertIn("menu:kategori", cb_p1)
            self.assertIn("menu:main", cb_p1)

            # (e) Klik Next -> Halaman 2 (page=1)
            upd_p2 = _make_callback_update(BUTTON_USER, "cat:bug-bounty:1")
            await bot.cb_category_skills(upd_p2, ctx)
            upd_p2.callback_query.edit_message_text.assert_awaited_once()
            text_p2 = upd_p2.callback_query.edit_message_text.call_args.args[0]
            kb_p2 = upd_p2.callback_query.edit_message_text.call_args.kwargs["reply_markup"]
            cb_p2 = _collect_callbacks(kb_p2)

            self.assertIn("Halaman 2 dari 2", text_p2)
            self.assertIn("bb-skill-21", text_p2)
            self.assertIn("bb-skill-25", text_p2)
            self.assertNotIn("bb-skill-01", text_p2)
            self.assertNotIn("bb-skill-20", text_p2)
            self.assertLessEqual(len(text_p2), bot.TELEGRAM_MAX_MESSAGE_LEN)
            self.assertIn("cat:bug-bounty:0", cb_p2)
            self.assertNotIn("cat:bug-bounty:2", cb_p2)
            self.assertIn("menu:kategori", cb_p2)
            self.assertIn("menu:main", cb_p2)

    async def test_locked_user_clicking_menu_and_category_gets_quiz_prompt(self):
        """(f) User terkunci yang klik menu:kategori, menu:cari, atau cat:*
        mendapat prompt kuis Shopee — di-EDIT ke pesan yang sama (1 bubble)."""
        ctx = _make_context()

        for action in ("menu:kategori", "menu:cari"):
            upd = _make_callback_update(BUTTON_USER, action)
            await bot.cb_menu_router(upd, ctx)
            upd.callback_query.message.reply_text.assert_not_awaited()
            upd.callback_query.edit_message_text.assert_awaited_once()
            sent = upd.callback_query.edit_message_text.call_args.args[0]
            self.assertIn("Nama brand di link Shopee ini apa?", sent)
            self.assertFalse(ctx.user_data.get("awaiting_search"))

        upd_cat = _make_callback_update(BUTTON_USER, "cat:bug-bounty:0")
        await bot.cb_category_skills(upd_cat, ctx)
        upd_cat.callback_query.message.reply_text.assert_not_awaited()
        upd_cat.callback_query.edit_message_text.assert_awaited_once()
        sent_cat = upd_cat.callback_query.edit_message_text.call_args.args[0]
        self.assertIn("Nama brand di link Shopee ini apa?", sent_cat)

    async def test_one_bubble_navigation_and_game_development_label(self):
        """1 bubble: status & Back pakai edit; label game 'Game Development';
        5 skill Roblox di-pin teratas halaman 1 kategori game."""
        await bot.record_unlock_click(BUTTON_USER, "tester")
        ctx = _make_context()

        # Label kategori game harus "Game Development" di daftar kategori
        text, markup = bot.build_categories_menu()
        labels = [
            btn.text
            for row in markup.inline_keyboard
            for btn in row
        ]
        self.assertTrue(
            any("Game Development" in label for label in labels),
            f"label Game Development tidak ada: {labels}",
        )
        self.assertFalse(any("Game Dev & 3D" in label for label in labels))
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

        # Halaman 1 Game Development: 5 skill Roblox ada di urutan teratas
        game_skills: list[dict[str, str]] = []
        for name in (
            "aaa-first-skill",
            "blender-game-3d",
            "roblox-data-economy",
            "roblox-production",
            "roblox-server-security",
            "roblox-toolchain",
            "roblox-world-ui",
            "zzz-last-skill",
        ):
            game_skills.append(
                {
                    "name": name,
                    "category": "game-dev-3d",
                    "path": f"{name}/SKILL.md",
                    "description": f"Deskripsi {name}.",
                }
            )
        page_text, page_kb = bot.build_category_skills_page(
            "game-dev-3d", game_skills, 0
        )
        self.assertIn("Game Development", page_text)
        self.assertIn("Roblox", page_text)
        for roblox_name in (
            "roblox-data-economy",
            "roblox-production",
            "roblox-server-security",
            "roblox-toolchain",
            "roblox-world-ui",
        ):
            self.assertIn(roblox_name, page_text)
        # Roblox muncul SEBELUM skill non-Roblox di halaman 1
        self.assertLess(
            page_text.index("roblox-data-economy"),
            page_text.index("aaa-first-skill"),
        )
        self.assertLess(
            page_text.index("roblox-world-ui"),
            page_text.index("zzz-last-skill"),
        )
        # Tombol Back di halaman skill -> daftar kategori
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

    def test_helpers_normalize_index_limit_and_removed_commands(self):
        """Pure helpers: path di normalize_index, batas 4096 char, menu & command tanpa tutorial/cari."""
        parsed = bot.normalize_index(
            {
                "category": "bug-bounty",
                "skills": [
                    {"name": "s1", "path": "nested/s1/SKILL.md", "description": "d1"},
                    {"name": "s2", "description": "d2"},
                ],
            }
        )
        self.assertEqual(parsed[0]["path"], "nested/s1/SKILL.md")
        self.assertEqual(parsed[0]["category"], "bug-bounty")
        self.assertEqual(parsed[1]["path"], "s2/SKILL.md")

        for item in bot.FALLBACK_INDEX:
            self.assertEqual(item["path"], f"{item['name']}/SKILL.md")

        # Uji proteksi batas 4096 karakter dengan deskripsi sangat panjang
        long_skills = [
            {
                "name": f"very-long-skill-name-for-testing-telegram-limit-{i:02d}",
                "category": "bug-bounty",
                "path": f"very-long-skill-name-for-testing-telegram-limit-{i:02d}/SKILL.md",
                "description": "X" * 300,
            }
            for i in range(20)
        ]
        page_text, _ = bot.build_category_skills_page("bug-bounty", long_skills, 0)
        self.assertLessEqual(len(page_text), bot.TELEGRAM_MAX_MESSAGE_LEN)

        # Menu utama: row 1 Kategori + Cari Skill, row 2 Status Akses (tanpa Tutorial)
        menu_kb = bot.build_main_menu_keyboard()
        self.assertEqual(len(menu_kb.inline_keyboard), 2)
        self.assertEqual(
            [b.callback_data for b in menu_kb.inline_keyboard[0]],
            ["menu:kategori", "menu:cari"],
        )
        self.assertEqual(
            [b.callback_data for b in menu_kb.inline_keyboard[1]],
            ["menu:repos", "menu:status"],
        )
        menu_text = bot.build_main_menu_text()
        self.assertIn(html.escape(bot.CATALOG_TITLE), menu_text)
        self.assertNotIn("Tutorial", menu_text)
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

    async def test_useful_repositories_menu_gate_and_back(self):
        ctx = _make_context({"awaiting_search": True})
        locked = _make_callback_update(BUTTON_USER, "menu:repos")
        await bot.cb_menu_router(locked, ctx)
        self.assertIn("Shopee", locked.callback_query.edit_message_text.call_args.args[0])
        await bot.record_unlock_click(BUTTON_USER, "tester")
        unlocked = _make_callback_update(BUTTON_USER, "menu:repos")
        await bot.cb_menu_router(unlocked, ctx)
        unlocked.callback_query.answer.assert_awaited_once()
        unlocked.callback_query.message.reply_text.assert_not_awaited()
        rendered = unlocked.callback_query.edit_message_text.call_args
        for value in ["Penthera", "Claude Shorts Skills", "AutoClip",
                      "https://github.com/danoszz/penthera", "https://github.com/fahniazz/claude-shorts-skills",
                      "https://github.com/zhouxiaoka/autoclip",
                      "danoszz", "fahniazz", "zhouxiaoka",
                      "karya orang lain"]:
            self.assertIn(value, rendered.args[0])
        self.assertEqual(len(bot.USEFUL_REPOSITORIES), 3)
        self.assertLessEqual(len(rendered.args[0]), bot.TELEGRAM_MAX_MESSAGE_LEN)
        self.assertIn("menu:main", _collect_callbacks(rendered.kwargs["reply_markup"]))
        self.assertFalse(ctx.user_data.get("awaiting_search"))


class LifecycleAndTimingTest(unittest.IsolatedAsyncioTestCase):
    async def test_post_init_registers_exact_commands(self):
        application = SimpleNamespace(bot=SimpleNamespace(set_my_commands=AsyncMock()), bot_data={})
        with patch.object(bot, "init_db_pg", AsyncMock()) as init:
            await bot.post_init(application)
        init.assert_awaited_once()
        application.bot.set_my_commands.assert_awaited_once_with(bot.BOT_COMMANDS)
        self.assertEqual([x.command for x in bot.BOT_COMMANDS], ["start", "kategori", "skill", "status"])
        self.assertTrue(all(1 <= len(x.description) <= 256 for x in bot.BOT_COMMANDS))
        await application.bot_data["http_session"].close()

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

    async def test_snapshot_cold_read_and_refresh_preserve_all_categories(self):
        import aiohttp
        with patch.object(bot, "_index_cache", None), patch.object(bot, "_index_cached_at", 0), patch.object(bot, "fetch_json_cached", AsyncMock(return_value=(None, "error"))) as fetch:
            first, fallback = await bot.load_skill_index(None)
            self.assertEqual(len(first), 464)
            self.assertFalse(fallback)
            fetch.assert_not_awaited()
            self.assertEqual(sum(c["count"] for c in bot.CATEGORY_REPOS.values()), len(first))
            page, _ = bot.build_category_skills_page("game-dev-3d", first, 0)
            self.assertLess(page.index("roblox-production"), page.index("aaa-open-world"))
            self.assertEqual(sum(i["name"].startswith("roblox-") for i in first), 1)
            with patch.object(bot, "_index_cached_at", -10**10):
                refreshed, _ = await bot.load_skill_index(None)
            self.assertEqual(len(refreshed), 464)
            self.assertEqual(fetch.await_count, 11)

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
        with patch.object(bot, "get_unlock_status", status), patch.object(bot, "load_skill_index", AsyncMock(side_effect=AssertionError("unexpected index fetch"))), patch.object(bot, "fetch_text_cached", AsyncMock(side_effect=AssertionError("unexpected SKILL fetch"))):
            t = time.perf_counter()
            await bot.cb_menu_router(upd, ctx)
            category_ms = (time.perf_counter() - t) * 1000
            self.assertEqual(events[:2], ["ack", "db"])
            t = time.perf_counter()
            await bot.cmd_start(_make_message_update(BUTTON_USER, "/start"), ctx)
            start_ms = (time.perf_counter() - t) * 1000
        self.assertLess(category_ms, 500)
        self.assertLess(start_ms, 500)


if __name__ == "__main__":
    unittest.main(verbosity=2)
