"""Test DB Postgres (Neon via asyncpg) untuk bot BelajarAI_SkyBOT.

Jalankan:  venv/bin/python test_db_pg.py   atau   pytest test_db_pg.py -v

DATABASE_URL diambil dari env; kalau tidak diset, default ke Postgres lokal
(pgserver, 127.0.0.1:5433). Test ini memakai user_id khusus (USER) dan
membersihkan barisnya sendiri — aman dijalankan berulang.
"""

import os
import asyncio
import html
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ.setdefault("DATABASE_URL", "postgresql://postgres@127.0.0.1:5433/postgres")

import bot  # noqa: E402

BRANDS = ["Credifox", "Tyeso", "Raingel", "Cuculemon"]
LINKS = [
    "https://s.shopee.co.id/5fqkTUxbAQ",
    "https://s.shopee.co.id/9fMtF3lmVj",
    "https://s.shopee.co.id/8fUM3GgXVy",
    "https://s.shopee.co.id/7VIOf9aTou",
]
USER = 987654321


def _wrong_brand(correct: str) -> str:
    return next(b for b in BRANDS if b != correct)


async def _open_quiz(user_id: int) -> None:
    """Simulasi redirect tercatat + konfirmasi soal aktif."""
    state = await bot.get_quiz_state(user_id)
    await bot.record_shopee_click(user_id, state["link_url"])
    assert await bot.has_verified_shopee_click(user_id, state["link_url"], state["shown_at"])
    opened = await bot.mark_quiz_link_opened(user_id)
    assert opened, "soal aktif harus ada saat dibuka"


async def _cleanup_user(user_id: int) -> None:
    pool = await bot.get_pool()
    async with pool.acquire() as conn:
        for table in ("quiz_state", "quiz_answers", "click_logs", "shopee_clicks", "users"):
            await conn.execute(f"DELETE FROM {table} WHERE user_id = $1", user_id)


class PgRepoAnalyticsTest(unittest.IsolatedAsyncioTestCase):
    REPO = "test-click-only-analytics"

    async def asyncSetUp(self):
        await bot.init_db_pg()
        await self._cleanup_events()

    async def asyncTearDown(self):
        await self._cleanup_events()
        await bot.close_pool()

    async def _cleanup_events(self):
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM repo_events WHERE repo_name = $1", self.REPO)
            await conn.execute("DELETE FROM repo_click_dedup WHERE repo_name = $1", self.REPO)

    async def test_clicks_persist_with_server_time_and_optional_user(self):
        before = bot._utc_now()
        await bot.record_repo_event(self.REPO, "click")
        await bot.record_repo_event(self.REPO, "click", USER)
        after = bot._utc_now()
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT repo_name, event_type, user_id, created_at FROM repo_events "
                "WHERE repo_name = $1 ORDER BY id", self.REPO,
            )
        self.assertEqual(len(rows), 2)
        self.assertEqual([row["user_id"] for row in rows], [None, USER])
        for row in rows:
            self.assertEqual(row["repo_name"], self.REPO)
            self.assertEqual(row["event_type"], "click")
            self.assertLessEqual(before, row["created_at"])
            self.assertLessEqual(row["created_at"], after)

    async def test_non_click_events_rejected_before_database_access(self):
        with patch.object(bot, "init_db_pg", AsyncMock()) as init:
            for event_type in ("view", "open", "", "CLICK"):
                with self.subTest(event_type=event_type):
                    with self.assertRaisesRegex(ValueError, "hanya menerima event click"):
                        await bot.record_repo_event(self.REPO, event_type)
            init.assert_not_awaited()
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            self.assertEqual(await conn.fetchval(
                "SELECT count(*) FROM repo_events WHERE repo_name = $1", self.REPO,
            ), 0)

    async def test_database_failure_propagates_to_redirect_caller(self):
        with patch.object(bot, "get_pool", AsyncMock(side_effect=ConnectionError("fixture"))):
            with self.assertRaises(ConnectionError):
                await bot.record_repo_event(self.REPO, "click")

    async def test_v2_dedup_is_atomic_across_independent_pools(self):
        first_pool = await bot.get_pool()
        second_pool = await bot.asyncpg.create_pool(
            bot._sanitize_database_url(bot.DATABASE_URL), min_size=1, max_size=2,
        )
        try:
            # Dua pool mewakili koneksi instance serverless yang berbeda.
            with patch.object(bot, "init_db_pg", AsyncMock()), patch.object(
                bot, "get_pool", AsyncMock(side_effect=[first_pool, second_pool] * 5),
            ):
                results = await asyncio.gather(*(
                    bot.record_repo_event(self.REPO, "click", method="v2", fingerprint="a" * 64)
                    for _ in range(10)
                ))
            self.assertEqual(sum(results), 1)
            async with first_pool.acquire() as conn:
                self.assertEqual(await conn.fetchval(
                    "SELECT count(*) FROM repo_events WHERE repo_name = $1 AND method = 'v2'", self.REPO,
                ), 1)
                self.assertEqual(await conn.fetchval(
                    "SELECT count(*) FROM repo_click_dedup WHERE repo_name = $1", self.REPO,
                ), 1)
        finally:
            await second_pool.close()

    async def test_v2_sliding_window_across_bucket_boundary_then_expires(self):
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO repo_click_dedup VALUES "
                "($1, $2, floor(extract(epoch FROM clock_timestamp()))::bigint - 1, "
                "clock_timestamp() - interval '0.2 seconds')", self.REPO, "a" * 64,
            )
        self.assertFalse(await bot.record_repo_event(
            self.REPO, "click", method="v2", fingerprint="a" * 64,
        ))
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE repo_click_dedup SET claimed_at = clock_timestamp() - interval '2 seconds', "
                "second_bucket = floor(extract(epoch FROM clock_timestamp()))::bigint - 2 "
                "WHERE repo_name = $1", self.REPO,
            )
        self.assertTrue(await bot.record_repo_event(
            self.REPO, "click", method="v2", fingerprint="a" * 64,
        ))

    async def test_v2_bucket_conflict_skips_event(self):
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            # Future bucket guarantees INSERT conflict for this short test;
            # timestamp older than window bypasses the sliding-window SELECT.
            await conn.execute(
                "INSERT INTO repo_click_dedup "
                "SELECT $1, $2, floor(extract(epoch FROM clock_timestamp()))::bigint + n, "
                "clock_timestamp() - interval '2 seconds' FROM generate_series(0, 5) n",
                self.REPO, "a" * 64,
            )
        self.assertFalse(await bot.record_repo_event(
            self.REPO, "click", method="v2", fingerprint="a" * 64,
        ))
        async with pool.acquire() as conn:
            self.assertEqual(await conn.fetchval(
                "SELECT count(*) FROM repo_events WHERE repo_name = $1", self.REPO,
            ), 0)

    async def test_v2_cleanup_removes_only_dedup_older_than_60_seconds(self):
        await bot.record_repo_event(self.REPO, "click")
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO repo_click_dedup VALUES "
                "($1, 'expired', 1, clock_timestamp() - interval '61 seconds'), "
                "($1, 'recent', 2, clock_timestamp() - interval '30 seconds')", self.REPO,
            )
        await bot.record_repo_event(self.REPO, "click", method="v2", fingerprint="a" * 64)
        async with pool.acquire() as conn:
            fingerprints = await conn.fetch(
                "SELECT fingerprint FROM repo_click_dedup WHERE repo_name = $1", self.REPO,
            )
            self.assertEqual({r["fingerprint"] for r in fingerprints}, {"recent", "a" * 64})
            self.assertEqual(await conn.fetchval(
                "SELECT count(*) FROM repo_events WHERE repo_name = $1", self.REPO,
            ), 2)

    async def test_v2_event_failure_rolls_back_claim_so_retry_can_count(self):
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "ALTER TABLE repo_events ADD CONSTRAINT test_v2_insert_failure "
                "CHECK (repo_name <> 'test-click-only-analytics') NOT VALID"
            )
        try:
            with self.assertRaises(bot.asyncpg.CheckViolationError):
                await bot.record_repo_event(self.REPO, "click", method="v2", fingerprint="a" * 64)
            async with pool.acquire() as conn:
                self.assertEqual(await conn.fetchval(
                    "SELECT count(*) FROM repo_click_dedup WHERE repo_name = $1", self.REPO,
                ), 0)
        finally:
            async with pool.acquire() as conn:
                await conn.execute("ALTER TABLE repo_events DROP CONSTRAINT test_v2_insert_failure")
        self.assertTrue(await bot.record_repo_event(
            self.REPO, "click", method="v2", fingerprint="a" * 64,
        ))

    async def test_legacy_schema_migrates_idempotently_without_losing_rows(self):
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            tx = conn.transaction()
            await tx.start()
            try:
                await conn.execute(
                    "CREATE SCHEMA test_v2_legacy; SET LOCAL search_path TO test_v2_legacy; "
                    "CREATE TABLE repo_events (id SERIAL PRIMARY KEY, repo_name TEXT NOT NULL, "
                    "event_type TEXT NOT NULL, user_id BIGINT, "
                    "created_at TIMESTAMPTZ NOT NULL DEFAULT now()); "
                    "INSERT INTO repo_events (repo_name, event_type) VALUES ('legacy', 'click')"
                )
                original = await conn.fetchrow("SELECT * FROM repo_events")
                await conn.execute(bot._REPO_ANALYTICS_SCHEMA)
                await conn.execute(bot._REPO_ANALYTICS_SCHEMA)
                migrated = await conn.fetchrow("SELECT * FROM repo_events")
                self.assertEqual(migrated["method"], "v1")
                self.assertEqual({k: migrated[k] for k in original.keys()}, dict(original))
                columns = await conn.fetch(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'test_v2_legacy' AND table_name = 'repo_click_dedup'"
                )
                self.assertEqual({r["column_name"] for r in columns},
                                 {"repo_name", "fingerprint", "second_bucket", "claimed_at"})
            finally:
                await tx.rollback()


class PgQuizTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await bot.init_db_pg()
        await _cleanup_user(USER)
        # Syarat join Telegram (21 Des 2026) di-mock sudah join secara
        # default; tes khusus gate menimpanya dengan False/None.
        self._tg_patch = patch.object(
            bot, "check_telegram_membership",
            new=AsyncMock(return_value=True))
        self._tg_patch.start()

    async def asyncTearDown(self):
        self._tg_patch.stop()
        await _cleanup_user(USER)
        await bot.close_pool()

    async def test_select_1_and_tables_exist(self):
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            self.assertEqual(await conn.fetchval("SELECT 1"), 1)
            for table in ("users", "click_logs", "quiz_state", "quiz_answers", "shopee_clicks", "broadcasts", "repo_events", "repo_click_dedup"):
                exists = await conn.fetchval(
                    "SELECT count(*) FROM information_schema.tables"
                    " WHERE table_schema = 'public' AND table_name = $1",
                    table,
                )
                self.assertEqual(exists, 1, f"tabel {table} harus ada")

    async def test_init_idempotent(self):
        await bot.init_db_pg()
        await bot.init_db_pg()
        await bot.init_db()  # wrapper kompatibilitas lama
        status = await bot.get_unlock_status(USER)
        self.assertFalse(status["is_unlocked"])

    async def test_broadcasts_has_last_user_id(self):
        """Kolom last_user_id ada di tabel broadcasts (resume kirim,
        8 Des 2026), default 0 untuk baris lama, dan bisa ditulis."""
        await bot.init_db_pg()
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            col = await conn.fetchrow(
                "SELECT column_name, column_default, data_type "
                "FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'broadcasts' "
                "AND column_name = 'last_user_id'"
            )
            self.assertIsNotNone(col, "kolom last_user_id harus ada")
            self.assertEqual(col["data_type"], "bigint")
            await conn.execute(
                "INSERT INTO broadcasts (send_id) VALUES ('test-bcast-col') "
                "ON CONFLICT (send_id) DO NOTHING"
            )
            default = await conn.fetchval(
                "SELECT last_user_id FROM broadcasts WHERE send_id = 'test-bcast-col'"
            )
            self.assertEqual(default, 0)
            await conn.execute(
                "UPDATE broadcasts SET last_user_id = 123 "
                "WHERE send_id = 'test-bcast-col'"
            )
            self.assertEqual(
                await conn.fetchval(
                    "SELECT last_user_id FROM broadcasts "
                    "WHERE send_id = 'test-bcast-col'"
                ),
                123,
            )
            await conn.execute(
                "DELETE FROM broadcasts WHERE send_id = 'test-bcast-col'"
            )

    async def test_unlock_hours_is_1(self):
        self.assertEqual(bot.UNLOCK_HOURS, 1)

    async def test_parse_links_4_brand(self):
        self.assertEqual(len(bot.SHOPEE_LINKS), 4)
        self.assertEqual([l["brand"] for l in bot.SHOPEE_LINKS], BRANDS)
        self.assertEqual([l["url"] for l in bot.SHOPEE_LINKS], LINKS)

    async def test_rotation_cycles_all_4_links(self):
        seen = []
        for _ in range(5):
            q = await bot.issue_quiz_question(USER, "tester")
            await _open_quiz(USER)
            seen.append((q["brand"], q["link_url"]))
            res = await bot.answer_quiz(USER, "tester", q["brand"])
            self.assertEqual(res["status"], "correct")
        self.assertEqual(
            seen,
            [
                ("Credifox", LINKS[0]),
                ("Tyeso", LINKS[1]),
                ("Raingel", LINKS[2]),
                ("Cuculemon", LINKS[3]),
                ("Credifox", LINKS[0]),
            ],
        )

    async def test_wrong_issues_new_question_with_different_link(self):
        """3 jawaban salah berturut-turut -> 3 soal baru dengan link berbeda dari link sebelumnya."""
        current = await bot.issue_quiz_question(USER, "tester")
        for i in range(3):
            prev_link = current["link_url"]
            prev_brand = current["brand"]
            await _open_quiz(USER)
            res = await bot.answer_quiz(USER, "tester", _wrong_brand(prev_brand))
            self.assertEqual(res["status"], "wrong", f"percobaan salah ke-{i+1}")
            new_q = res["question"]
            self.assertFalse(
                new_q["link_opened"],
                "soal baru harus TERKUNCI lagi sampai link barunya dibuka",
            )
            self.assertNotEqual(
                new_q["link_url"],
                prev_link,
                f"link soal baru ke-{i+1} tidak boleh sama dengan link sebelumnya",
            )
            self.assertNotEqual(
                new_q["brand"],
                prev_brand,
                f"brand soal baru ke-{i+1} tidak boleh sama dengan brand sebelumnya",
            )
            self.assertEqual(new_q["attempts"], 0, "attempts harus di-reset ke 0 untuk soal baru")
            current = new_q

        state = await bot.get_quiz_state(USER)
        self.assertIsNotNone(state)
        self.assertEqual(state["link_url"], current["link_url"])
        self.assertEqual(state["brand"], current["brand"])
        self.assertEqual(state["attempts"], 0)
        self.assertFalse(state["link_opened"], "soal terakhir masih terkunci")
        self.assertEqual(await bot._count_quiz_answers(USER), 3)

        # Pastikan semua jawaban salah tercatat dengan correct=0 di quiz_answers
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            wrong_count = await conn.fetchval(
                "SELECT COUNT(*) FROM quiz_answers WHERE user_id = $1 AND correct = 0",
                USER,
            )
        self.assertEqual(wrong_count, 3)

    async def test_wrong_message_tells_new_question_and_different_link(self):
        q1 = await bot.issue_quiz_question(USER, "tester")
        await _open_quiz(USER)
        res = await bot.answer_quiz(USER, "tester", _wrong_brand(q1["brand"]))
        self.assertEqual(res["status"], "wrong")
        q2 = res["question"]
        self.assertNotEqual(q2["link_url"], q1["link_url"])

        # Soal baru masih TERKUNCI: teks tidak menampilkan URL & tanpa disclaimer.
        gated_text = bot.build_quiz_text(q2, wrong=True)
        self.assertIn("salah", gated_text.lower())
        self.assertIn("BARU", gated_text)
        self.assertIn("BERBEDA", gated_text)
        self.assertIn("Buka Link", gated_text)
        self.assertNotIn(q2["link_url"], gated_text, "link BARU belum boleh tampil")
        self.assertNotIn(q1["link_url"], gated_text, "link LAMA tidak boleh tampil lagi")
        self.assertNotIn("Yang dicek bot", gated_text)

        # Setelah dibuka: link BARU tampil, disclaimer tetap tidak ada.
        text = bot.build_quiz_text({**q2, "link_opened": True}, wrong=True)
        self.assertIn("salah", text.lower())
        self.assertIn("BARU", text)
        self.assertIn("BERBEDA", text)
        self.assertIn("Klik", text)
        self.assertIn("BACA", text)
        self.assertIn("nama brand", text)
        self.assertIn(q2["link_url"], text, "link BARU harus tampil di pesan")
        self.assertNotIn(q1["link_url"], text, "link LAMA tidak boleh tampil lagi")
        self.assertNotIn(q1["brand"], text)
        self.assertNotIn(q2["brand"], text)
        self.assertNotIn("Jawaban yang benar", text)
        self.assertNotIn("Yang dicek bot", text)

    async def test_wrong_then_correct_unlocks_1h(self):
        current = await bot.issue_quiz_question(USER, "tester")
        await _open_quiz(USER)
        res1 = await bot.answer_quiz(USER, "tester", _wrong_brand(current["brand"]))
        self.assertEqual(res1["status"], "wrong")
        current = res1["question"]

        await _open_quiz(USER)
        res2 = await bot.answer_quiz(USER, "tester", _wrong_brand(current["brand"]))
        self.assertEqual(res2["status"], "wrong")
        current = res2["question"]

        await _open_quiz(USER)
        res = await bot.answer_quiz(USER, "tester", current["brand"])
        self.assertEqual(res["status"], "correct")
        status = await bot.get_unlock_status(USER)
        self.assertTrue(status["is_unlocked"])
        remaining = status["remaining"]
        self.assertGreater(remaining, timedelta(minutes=55))
        self.assertLessEqual(remaining, timedelta(hours=1, minutes=1))
        self.assertIsNone(await bot.get_quiz_state(USER))
        self.assertEqual(await bot._count_quiz_answers(USER), 3)

    async def test_no_lockout_after_many_wrong(self):
        current = await bot.issue_quiz_question(USER, "tester")
        for i in range(10):
            prev_link = current["link_url"]
            await _open_quiz(USER)
            res = await bot.answer_quiz(USER, "tester", _wrong_brand(current["brand"]))
            self.assertEqual(res["status"], "wrong", f"salah ke-{i+1}")
            new_q = res["question"]
            self.assertNotEqual(new_q["link_url"], prev_link)
            self.assertEqual(new_q["attempts"], 0)
            current = new_q

        await _open_quiz(USER)
        res = await bot.answer_quiz(USER, "tester", current["brand"])
        self.assertEqual(res["status"], "correct")
        status = await bot.get_unlock_status(USER)
        self.assertTrue(status["is_unlocked"])
        self.assertGreater(status["remaining"], timedelta(minutes=55))
        self.assertLessEqual(status["remaining"], timedelta(hours=1, minutes=1))
        self.assertEqual(await bot._count_quiz_answers(USER), 11)

    async def test_answer_without_question(self):
        res = await bot.answer_quiz(USER, "tester", "Credifox")
        self.assertEqual(res["status"], "no_question")

    async def test_quiz_gated_until_link_opened(self):
        """Jawaban sebelum buka link -> not_opened, tidak dinilai/dicatat."""
        q = await bot.issue_quiz_question(USER, "tester")
        state = await bot.get_quiz_state(USER)
        self.assertIsNotNone(state)
        self.assertFalse(state["link_opened"])

        res = await bot.answer_quiz(USER, "tester", q["brand"])
        self.assertEqual(res["status"], "not_opened")
        self.assertEqual(await bot._count_quiz_answers(USER), 0)
        self.assertIsNotNone(await bot.get_quiz_state(USER))

        await _open_quiz(USER)
        res = await bot.answer_quiz(USER, "tester", q["brand"])
        self.assertEqual(res["status"], "correct")
        self.assertEqual(await bot._count_quiz_answers(USER), 1)

    async def test_reissue_without_active_question_issues_new(self):
        q = await bot.reissue_quiz_question(USER, "tester")
        self.assertIn(q["brand"], BRANDS)
        self.assertFalse(q["link_opened"])

    async def test_start_reissues_different_locked_link(self):
        """/start sebelum jawab benar -> soal baru, link BERBEDA, TERKUNCI lagi."""
        q1 = await bot.issue_quiz_question(USER, "tester")
        await _open_quiz(USER)
        q2 = await bot.reissue_quiz_question(USER, "tester")
        self.assertNotEqual(q2["link_url"], q1["link_url"])
        self.assertNotEqual(q2["brand"], q1["brand"])
        self.assertFalse(q2["link_opened"])
        state = await bot.get_quiz_state(USER)
        self.assertEqual(state["link_url"], q2["link_url"])
        self.assertFalse(state["link_opened"])
        # Jawaban benar soal lama tidak berlaku di soal baru (masih terkunci).
        res = await bot.answer_quiz(USER, "tester", q1["brand"])
        self.assertEqual(res["status"], "not_opened")

    async def test_build_quiz_prompt_force_new_rotates_and_locks(self):
        q1 = await bot.issue_quiz_question(USER, "tester")
        await _open_quiz(USER)
        text, _ = await bot.build_quiz_prompt(USER, "tester", force_new=True)
        self.assertNotIn(q1["link_url"], text)
        self.assertIn("Buka Link", text)
        self.assertNotIn("Sebutkan nama brand dari link shopee diatas?", text)
        state = await bot.get_quiz_state(USER)
        self.assertNotEqual(state["link_url"], q1["link_url"])
        self.assertFalse(state["link_opened"])

    async def test_go_code_rotates_and_old_code_unresolvable(self):
        """Kode redirect pendek: ada di soal baru, berganti tiap soal baru,
        kode lama tidak bisa dipakai lagi."""
        q1 = await bot.issue_quiz_question(USER, "tester")
        self.assertRegex(q1["go_code"], r"^[A-Za-z0-9]{8}$")
        self.assertEqual(bot.build_shopee_go_url(q1), (
            f"https://sky-belajar-ai-bot.vercel.app/"
            f"shopee-link{bot._shopee_link_index(q1['brand'])}/{q1['go_code']}"
        ))
        found = await bot.resolve_shopee_go_code(q1["go_code"])
        self.assertIsNotNone(found)
        self.assertEqual(found["user_id"], USER)
        self.assertEqual(found["link_url"], q1["link_url"])

        # Jawab salah -> soal baru, kode baru; kode lama mati.
        await _open_quiz(USER)
        res = await bot.answer_quiz(USER, "tester", _wrong_brand(q1["brand"]))
        q2 = res["question"]
        self.assertNotEqual(q2["go_code"], q1["go_code"])
        self.assertIsNone(await bot.resolve_shopee_go_code(q1["go_code"]))
        found2 = await bot.resolve_shopee_go_code(q2["go_code"])
        self.assertIsNotNone(found2)
        self.assertEqual(found2["link_url"], q2["link_url"])

        # /start (reissue) -> kode baru lagi; kode sebelumnya mati.
        await _open_quiz(USER)
        q3 = await bot.reissue_quiz_question(USER, "tester")
        self.assertNotEqual(q3["go_code"], q2["go_code"])
        self.assertIsNone(await bot.resolve_shopee_go_code(q2["go_code"]))
        self.assertIsNotNone(await bot.resolve_shopee_go_code(q3["go_code"]))
        self.assertIsNone(await bot.resolve_shopee_go_code("xxxxxxxx"))
        self.assertIsNone(await bot.resolve_shopee_go_code("short"))
        self.assertIsNone(await bot.resolve_shopee_go_code(""))

    async def test_quiz_text_and_keyboard_gated_then_opened(self):
        """Terkunci: tanpa URL & tanpa tombol jawaban; terbuka: lengkap."""
        q = await bot.issue_quiz_question(USER, "tester")

        gated_text = bot.build_quiz_text(q)
        self.assertNotIn(q["link_url"], gated_text)
        self.assertNotIn("Sebutkan nama brand dari link shopee diatas?", gated_text)
        self.assertNotIn("Yang dicek bot", gated_text)
        self.assertIn("Buka Link", gated_text)

        gated_kb = bot.build_quiz_keyboard(q)
        gated_buttons = [b for row in gated_kb.inline_keyboard for b in row]
        self.assertEqual(len(gated_buttons), 4)
        # Tombol pertama = join channel, awalnya TANPA centang.
        self.assertEqual(gated_buttons[0].text, "📢 Join Channel @SkyzeeReal")
        self.assertEqual(gated_buttons[0].url, "https://t.me/SkyzeeReal")
        # Tidak ada tombol cek join terpisah (Sky, 21 Des 2026): satu
        # tombol konfirmasi gabungan di bawah yang mengecek keduanya.
        self.assertNotIn(
            "tg:check", [b.callback_data for b in gated_buttons])
        # Sudah terbukti join = tombol pertama jadi centang.
        joined_kb = bot.build_quiz_keyboard({**q, "telegram_joined": True})
        self.assertEqual(
            joined_kb.inline_keyboard[0][0].text,
            "✅ Sudah Join Channel")
        # Tombol kedua = link redirect PENDEK /shopee-link<N>/<kode>.
        redirect = urlsplit(gated_buttons[1].url)
        self.assertEqual(redirect.netloc, "sky-belajar-ai-bot.vercel.app")
        self.assertEqual(redirect.query, "")
        parts = redirect.path.strip("/").split("/")
        self.assertEqual(len(parts), 2)
        self.assertEqual(parts[0], f"shopee-link{bot._shopee_link_index(q['brand'])}")
        self.assertRegex(parts[1], r"^[A-Za-z0-9]{8}$")
        self.assertEqual(parts[1], q["go_code"])
        self.assertIsNone(gated_buttons[1].callback_data)
        self.assertEqual(gated_buttons[1].text, "🛒 Buka Link")
        # Tombol ketiga = konfirmasi gabungan join + buka link.
        self.assertEqual(gated_buttons[2].callback_data, "quiz:open")
        self.assertEqual(
            gated_buttons[2].text, "✅ Sudah Join Channel & Buka Link")
        self.assertIsNone(gated_buttons[2].url)
        # Tombol keempat = pilihan Web App Mini App (Sky, 16 Des 2026),
        # muncul juga saat /start terkunci tanpa mengubah alur kuis.
        self.assertEqual(gated_buttons[3].text, "📱 Buka Mini App")
        self.assertIsNone(gated_buttons[3].callback_data)
        self.assertIsNone(gated_buttons[3].url)
        self.assertEqual(
            gated_buttons[3].web_app.url,
            "https://sky-belajar-ai-bot.vercel.app/?tg=1",
        )

        opened = {**q, "link_opened": True}
        text = bot.build_quiz_text(opened)
        self.assertIn("👋 Selamat datang di Belajar AI by Skyzee!", text)
        self.assertIn(
            "Untuk membuka akses Belajar AI selama", text)
        self.assertIn(q["link_url"], text)
        self.assertIn("Sebutkan nama brand dari link shopee diatas?", text)
        self.assertNotIn("Yang dicek bot", text)

        kb = bot.build_quiz_keyboard(opened)
        buttons = [b for row in kb.inline_keyboard for b in row]
        # Sudah masuk menu kuis: tombol join channel hilang.
        self.assertNotIn(
            "https://t.me/SkyzeeReal", [b.url for b in buttons])
        self.assertEqual(buttons[0].url, q["link_url"])
        self.assertEqual(buttons[0].text, "🛒 Buka Link")
        answer_buttons = [b for b in buttons if (b.callback_data or "").startswith("quiz:")]
        self.assertEqual(len(answer_buttons), 4)
        # Tombol terakhir tetap pilihan Mini App setelah soal terbuka.
        self.assertEqual(buttons[-1].text, "📱 Buka Mini App")
        self.assertEqual(
            buttons[-1].web_app.url,
            "https://sky-belajar-ai-bot.vercel.app/?tg=1",
        )
        self.assertEqual(
            sorted(b.text for b in answer_buttons), sorted(BRANDS)
        )

    async def _confirm_quiz(self):
        query = SimpleNamespace(
            data="quiz:open", message=SimpleNamespace(text=""),
            answer=AsyncMock(), edit_message_text=AsyncMock(),
        )
        update = SimpleNamespace(callback_query=query, effective_user=SimpleNamespace(id=USER))
        await bot.cb_quiz_open(update, SimpleNamespace())
        return query

    async def _assert_confirmation_rejected(self):
        before = await bot.get_quiz_state(USER)
        query = await self._confirm_quiz()
        # Sudah join Telegram (mock) tapi klik Shopee belum terverifikasi:
        # tetap terkunci, pesan di-render ulang dengan centang Telegram.
        query.answer.assert_awaited_once_with(
            "✅ Join Telegram terverifikasi. Buka link Shopee dulu ya 👆",
            show_alert=True)
        query.edit_message_text.assert_awaited_once()
        kb = query.edit_message_text.call_args.kwargs["reply_markup"]
        self.assertEqual(
            kb.inline_keyboard[0][0].text, "✅ Sudah Join Channel")
        after = await bot.get_quiz_state(USER)
        self.assertFalse(after["link_opened"])
        self.assertEqual(after["shown_at"], before["shown_at"])
        self.assertEqual(await bot._count_quiz_answers(USER), 0)
        self.assertFalse((await bot.get_unlock_status(USER))["is_unlocked"])

    async def test_confirmation_without_verified_click_stays_locked(self):
        await bot.issue_quiz_question(USER, "tester")
        await self._assert_confirmation_rejected()

    async def test_confirmation_with_current_click_opens_question(self):
        q = await bot.issue_quiz_question(USER, "tester")
        await bot.record_shopee_click(USER, q["link_url"])
        query = await self._confirm_quiz()
        self.assertTrue((await bot.get_quiz_state(USER))["link_opened"])
        query.edit_message_text.assert_awaited_once()
        self.assertIn("Sebutkan nama brand dari link shopee diatas?", query.edit_message_text.call_args.args[0])
        self.assertFalse((await bot.get_unlock_status(USER))["is_unlocked"])

    async def test_confirmation_blocked_until_telegram_joined(self):
        """Klik Shopee saja tidak cukup: belum join Telegram = tetap terkunci,
        tombol join tanpa centang. Sudah join = centang muncul dan lanjut."""
        q = await bot.issue_quiz_question(USER, "tester")
        await bot.record_shopee_click(USER, q["link_url"])
        with patch.object(bot, "check_telegram_membership",
                          new=AsyncMock(return_value=False)):
            query = await self._confirm_quiz()
        query.answer.assert_awaited_once_with(
            "Join Telegram @SkyzeeReal dulu ya 📢", show_alert=True)
        self.assertFalse((await bot.get_quiz_state(USER))["link_opened"])
        kb = query.edit_message_text.call_args.kwargs["reply_markup"]
        self.assertEqual(
            kb.inline_keyboard[0][0].text, "📢 Join Channel @SkyzeeReal")
        # Setelah join, konfirmasi yang sama membuka kuis; di menu kuis
        # tombol join channel sudah hilang.
        query = await self._confirm_quiz()
        self.assertTrue((await bot.get_quiz_state(USER))["link_opened"])
        kb = query.edit_message_text.call_args.kwargs["reply_markup"]
        self.assertEqual(kb.inline_keyboard[0][0].text, "🛒 Buka Link")
        self.assertNotIn(
            "https://t.me/SkyzeeReal",
            [b.url for row in kb.inline_keyboard for b in row])

    async def test_telegram_check_button_updates_checkmark_immediately(self):
        """Tombol Sudah Join Channel: sekali ketuk setelah join, pesan
        langsung jadi centang tanpa menunggu tombol Shopee."""
        await bot.issue_quiz_question(USER, "tester")
        query = MagicMock()
        query.data = "tg:check"
        query.message.text = ""
        query.answer = AsyncMock()
        query.edit_message_text = AsyncMock()
        update = MagicMock()
        update.callback_query = query
        update.effective_user.id = USER
        update.effective_user.username = "tester"
        with patch.object(bot, "check_telegram_membership",
                          new=AsyncMock(return_value=False)):
            await bot.cb_telegram_check(update, MagicMock())
        kb = query.edit_message_text.call_args.kwargs["reply_markup"]
        self.assertEqual(
            kb.inline_keyboard[0][0].text, "📢 Join Channel @SkyzeeReal")
        query.answer.reset_mock(); query.edit_message_text.reset_mock()
        await bot.cb_telegram_check(update, MagicMock())
        query.answer.assert_awaited_once_with(
            "✅ Kamu sudah berhasil join ke channel @SkyzeeReal.")
        kb = query.edit_message_text.call_args.kwargs["reply_markup"]
        self.assertEqual(
            kb.inline_keyboard[0][0].text, "✅ Sudah Join Channel")
        self.assertIn(
            "Kamu sudah berhasil join ke channel",
            query.edit_message_text.call_args.args[0])

    async def test_not_joined_confirmation_no_error_message(self):
        """Belum join + ketuk konfirmasi: cukup alert join dulu, edit pesan
        yang isinya sama persis ditolak Telegram dan TIDAK boleh jadi
        pesan error global "Maaf, terjadi gangguan" (Sky, 21 Des 2026)."""
        await bot.issue_quiz_question(USER, "tester")
        query = SimpleNamespace(
            data="quiz:open", message=SimpleNamespace(text=""),
            answer=AsyncMock(),
            edit_message_text=AsyncMock(side_effect=bot.BadRequest(
                "Message is not modified")),
        )
        update = SimpleNamespace(
            callback_query=query,
            effective_user=SimpleNamespace(id=USER, username="tester"))
        with patch.object(bot, "check_telegram_membership",
                          new=AsyncMock(return_value=False)):
            await bot.cb_quiz_open(update, SimpleNamespace())
        query.answer.assert_awaited_once_with(
            "Join Telegram @SkyzeeReal dulu ya 📢", show_alert=True)
        self.assertFalse((await bot.get_quiz_state(USER))["link_opened"])

    async def test_confirmation_rejects_click_for_other_link(self):
        q = await bot.issue_quiz_question(USER, "tester")
        other = next(link for link in LINKS if link != q["link_url"])
        await bot.record_shopee_click(USER, other)
        await self._assert_confirmation_rejected()

    async def test_confirmation_rejects_click_before_active_question(self):
        await bot.record_shopee_click(USER, LINKS[0])
        await bot.issue_quiz_question(USER, "tester")
        await self._assert_confirmation_rejected()

    async def test_confirmation_rejects_click_for_other_user(self):
        q = await bot.issue_quiz_question(USER, "tester")
        try:
            await bot.record_shopee_click(USER + 1, q["link_url"])
            await self._assert_confirmation_rejected()
        finally:
            await _cleanup_user(USER + 1)

    async def test_confirmation_accepts_click_exactly_at_shown_at(self):
        q = await bot.issue_quiz_question(USER, "tester")
        state = await bot.get_quiz_state(USER)
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO shopee_clicks (user_id, link_url, clicked_at) VALUES ($1, $2, $3)",
                USER, q["link_url"], bot._parse_iso_utc(state["shown_at"]),
            )
        query = await self._confirm_quiz()
        query.edit_message_text.assert_awaited_once()
        self.assertTrue((await bot.get_quiz_state(USER))["link_opened"])

    async def test_confirmation_cannot_open_replaced_question(self):
        q = await bot.issue_quiz_question(USER, "tester")
        await bot.record_shopee_click(USER, q["link_url"])
        original_check = bot.has_verified_shopee_click

        async def check_then_replace(*args):
            verified = await original_check(*args)
            await bot.reissue_quiz_question(USER, "tester")
            return verified

        with patch.object(bot, "has_verified_shopee_click", check_then_replace):
            await self._assert_confirmation_rejected_after_replacement()

    async def _assert_confirmation_rejected_after_replacement(self):
        query = await self._confirm_quiz()
        query.answer.assert_awaited_once_with("Buka link Shopee dulu ya 👆", show_alert=True)
        query.edit_message_text.assert_not_awaited()
        self.assertFalse((await bot.get_quiz_state(USER))["link_opened"])

    async def test_reissued_question_rejects_old_click_even_if_link_repeats(self):
        q = await bot.issue_quiz_question(USER, "tester")
        await bot.record_shopee_click(USER, q["link_url"])
        await bot.reissue_quiz_question(USER, "tester")
        with patch.object(bot, "_pick_random_different_link", return_value={"brand": q["brand"], "url": q["link_url"]}):
            await bot.reissue_quiz_question(USER, "tester")
        await self._assert_confirmation_rejected()

    async def test_format_wita(self):
        """Jam bot = jam user (WITA, UTC+8), bukan UTC."""
        from datetime import datetime, timezone

        self.assertEqual(
            bot._format_wita(datetime(2026, 12, 1, 19, 0, tzinfo=timezone.utc)),
            "02 Des 2026, 03:00 WITA",
        )
        # Lewat tengah malam + ganti tahun.
        self.assertEqual(
            bot._format_wita(datetime(2026, 12, 31, 20, 0, tzinfo=timezone.utc)),
            "01 Jan 2027, 04:00 WITA",
        )
        self.assertEqual(
            bot._format_wita(datetime(2026, 12, 2, 3, 13, tzinfo=timezone.utc)),
            "02 Des 2026, 11:13 WITA",
        )

    async def test_options_cover_all_4_brands(self):
        q = await bot.issue_quiz_question(USER, "tester")
        self.assertEqual(len(q["options"]), 4)
        self.assertEqual(sorted(q["options"]), sorted(BRANDS))
        kb = bot.build_quiz_keyboard(
            {**q, "link_opened": True, "telegram_joined": True})
        callbacks = [
            b.callback_data
            for row in kb.inline_keyboard[1:]
            for b in row
            if b.callback_data
        ]
        self.assertEqual(sorted(callbacks), sorted(f"quiz:{b}" for b in BRANDS))
        self.assertEqual(kb.inline_keyboard[0][0].url, q["link_url"])

    async def test_expired_unlock_gets_next_rotation_link(self):
        q1 = await bot.issue_quiz_question(USER, "tester")
        await _open_quiz(USER)
        await bot.answer_quiz(USER, "tester", q1["brand"])
        self.assertTrue((await bot.get_unlock_status(USER))["is_unlocked"])
        # Mundurkan expiry ~61 menit ke belakang (simulasi unlock 1 jam habis)
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE users SET unlocked_at = unlocked_at - INTERVAL '61 minutes',"
                " unlock_expires_at = unlock_expires_at - INTERVAL '61 minutes'"
                " WHERE user_id = $1",
                USER,
            )
        status = await bot.get_unlock_status(USER)
        self.assertFalse(status["is_unlocked"])
        self.assertTrue(status["ever_unlocked"])
        q2 = await bot.issue_quiz_question(USER, "tester")
        self.assertEqual((q2["brand"], q2["link_url"]), ("Tyeso", LINKS[1]))

    async def test_quiz_prompt_reuses_active_question_and_updates_on_wrong(self):
        q1 = await bot.issue_quiz_question(USER, "tester")
        await _open_quiz(USER)
        text, _ = await bot.build_quiz_prompt(USER, "tester")
        self.assertIn(q1["link_url"], text)
        self.assertIn("Sebutkan nama brand dari link shopee diatas?", text)
        self.assertIn("1 jam", text)

        res = await bot.answer_quiz(USER, "tester", _wrong_brand(q1["brand"]))
        q2 = res["question"]
        self.assertNotEqual(q2["link_url"], q1["link_url"])

        # Soal baru TERKUNCI: prompt belum menampilkan link barunya.
        text2, _ = await bot.build_quiz_prompt(USER, "tester")
        self.assertNotIn(q2["link_url"], text2)
        self.assertIn("Buka Link", text2)

        # Setelah dibuka, prompt menampilkan soal baru.
        await _open_quiz(USER)
        text3, _ = await bot.build_quiz_prompt(USER, "tester")
        self.assertIn(q2["link_url"], text3)

    async def test_full_quiz_flow_correct_unlocks_1h(self):
        """Alur lengkap: /start (belum unlock) -> soal -> buka link -> jawab benar -> unlock 1 jam."""
        status = await bot.get_unlock_status(USER)
        self.assertFalse(status["is_unlocked"])
        text, _ = await bot.build_quiz_prompt(USER, "tester")
        self.assertIn("Belajar AI by Skyzee", text)
        self.assertNotIn("Tutorial", text)
        # Soal masih TERKUNCI: pertanyaan & link belum tampil.
        self.assertNotIn("Sebutkan nama brand dari link shopee diatas?", text)
        self.assertIn("Buka Link", text)
        state = await bot.get_quiz_state(USER)
        self.assertIsNotNone(state)
        await _open_quiz(USER)
        text, _ = await bot.build_quiz_prompt(USER, "tester")
        self.assertIn("Sebutkan nama brand dari link shopee diatas?", text)
        res = await bot.answer_quiz(USER, "tester", state["brand"])
        self.assertEqual(res["status"], "correct")
        status = await bot.get_unlock_status(USER)
        self.assertTrue(status["is_unlocked"])
        self.assertEqual(status["total_clicks"], 1)
        remaining = status["remaining"]
        self.assertGreater(remaining, timedelta(minutes=55))
        self.assertLessEqual(remaining, timedelta(hours=1, minutes=1))


class PgMiniAppWebTest(unittest.IsolatedAsyncioTestCase):
    """Mini App + web email: unlock/kuis di DB yang sama (16 Des 2026)."""

    EMAIL = "miniapp-web-test@example.com"
    MUSER = 987654322

    async def asyncSetUp(self):
        await bot.init_db_pg()
        await self._cleanup()

    async def asyncTearDown(self):
        await self._cleanup()
        await bot.close_pool()

    async def _cleanup(self):
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            for table in ("quiz_state", "quiz_answers", "click_logs",
                          "shopee_clicks", "users"):
                await conn.execute(
                    f"DELETE FROM {table} WHERE user_id = $1", self.MUSER)
            for table in ("web_quiz_state", "web_quiz_answers",
                          "web_shopee_clicks", "web_users"):
                await conn.execute(
                    f"DELETE FROM {table} WHERE email = $1", self.EMAIL)
            await conn.execute(
                "DELETE FROM repo_events WHERE repo_name = $1",
                "test-source-click")

    async def test_locked_visits_never_enter_admin_activity(self):
        from api import index as admin
        await bot.ensure_telegram_user(self.MUSER, "pending")
        await bot.ensure_web_user(self.EMAIL)
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            original = await conn.fetchval("SELECT last_seen_at FROM web_users WHERE email=$1", self.EMAIL)
        await bot.get_unlock_status(self.MUSER)
        await bot.ensure_web_user(self.EMAIL)
        async with pool.acquire() as conn:
            self.assertIsNone(await conn.fetchval(
                "SELECT last_seen_at FROM users WHERE user_id=$1", self.MUSER))
            self.assertEqual(await conn.fetchval(
                "SELECT last_seen_at FROM web_users WHERE email=$1", self.EMAIL), original)
        members = await admin._fetch_admin_members()
        self.assertFalse(any(m["email"] == self.EMAIL or m["user_id"] == self.MUSER for m in members))

    async def test_members_need_both_a_correct_answer_and_access(self):
        from api import index as admin
        pool = await bot.get_pool()
        baseline = await admin._fetch_public_total_users()

        async def check(expected):
            members = await admin._fetch_admin_members()
            ours = [m for m in members if m["user_id"] == self.MUSER or m["email"] == self.EMAIL]
            self.assertEqual(len(ours), expected)
            self.assertEqual(await admin._fetch_public_total_users(), baseline + expected)
            return ours

        # Lifetime/manual grants and a click alone do not establish a quiz pass.
        await bot.record_unlock_click(self.MUSER, "fixture", hours=12)
        async with pool.acquire() as conn:
            await conn.execute("INSERT INTO web_users(email, unlock_until) VALUES ($1, $2)",
                               self.EMAIL, bot.LIFETIME_EXPIRES_AT)
        await check(0)
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO quiz_answers(user_id, link_url, brand_shown, answer, correct, answered_at) "
                "VALUES ($1, 'example', 'A', 'B', 0, now())", self.MUSER)
            await conn.execute(
                "INSERT INTO web_quiz_answers(email, link_url, brand_shown, answer, correct, answered_at) "
                "VALUES ($1, 'example', 'A', 'B', 0, now())", self.EMAIL)
        await check(0)
        # A recorded answer without an access grant must not add a member.
        async with pool.acquire() as conn:
            await conn.execute("UPDATE users SET unlock_expires_at=unlocked_at WHERE user_id=$1", self.MUSER)
            await conn.execute("UPDATE web_users SET unlock_until=NULL WHERE email=$1", self.EMAIL)
            for _ in range(2):
                await conn.execute(
                    "INSERT INTO quiz_answers(user_id, link_url, brand_shown, answer, correct, answered_at) "
                    "VALUES ($1, 'example', 'A', 'A', 1, now() - interval '1 day')", self.MUSER)
                await conn.execute(
                    "INSERT INTO web_quiz_answers(email, link_url, brand_shown, answer, correct, answered_at) "
                    "VALUES ($1, 'example', 'A', 'A', 1, now() - interval '1 day')", self.EMAIL)
        await check(0)
        # Repeat wins count once. Expired members retain their last valid activity.
        async with pool.acquire() as conn:
            await conn.execute("UPDATE users SET unlocked_at=now()-interval '1 day', "
                               "unlock_expires_at=now()-interval '12 hours', last_seen_at=now() "
                               "WHERE user_id=$1", self.MUSER)
            await conn.execute("UPDATE web_users SET unlock_until=now()-interval '12 hours', "
                               "last_seen_at=now() WHERE email=$1", self.EMAIL)
        ours = await check(2)
        self.assertEqual(admin._members_summary(ours)["active"], 0)
        for m in ours:
            self.assertLess(m["last_active_at"], m["unlock_expires_at"])

    async def test_last_seen_only_changes_during_access(self):
        pool = await bot.get_pool()
        now = bot._utc_now()
        start = now - timedelta(hours=14)
        seen = start + timedelta(minutes=5)
        expired = start + timedelta(hours=12)
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO users(user_id, unlocked_at, unlock_expires_at, last_seen_at) "
                "VALUES ($1, $2, $3, $4)", self.MUSER, start, expired, seen)
            await conn.execute(
                "INSERT INTO web_users(email, created_at, unlock_until, last_seen_at) "
                "VALUES ($1, $2, $3, $4)", self.EMAIL, start, expired, seen)

        async def check(active, expires):
            self.assertEqual((await bot.get_unlock_status(self.MUSER))["is_unlocked"], active)
            self.assertEqual((await bot.ensure_web_user(self.EMAIL))["is_unlocked"], active)
            async with pool.acquire() as conn:
                telegram = await conn.fetchrow(
                    "SELECT last_seen_at, unlock_expires_at FROM users WHERE user_id=$1", self.MUSER)
                web = await conn.fetchrow(
                    "SELECT last_seen_at, unlock_until FROM web_users WHERE email=$1", self.EMAIL)
            for timestamp, deadline in (telegram, web):
                self.assertEqual(deadline, expires)
                if active:
                    self.assertGreater(timestamp, seen)
                else:
                    self.assertEqual(timestamp, seen)

        await check(False, expired)
        renewed = now + timedelta(hours=12)
        async with pool.acquire() as conn:
            await conn.execute("UPDATE users SET unlocked_at=$2, unlock_expires_at=$3 WHERE user_id=$1",
                               self.MUSER, now, renewed)
            await conn.execute("UPDATE web_users SET unlock_until=$2 WHERE email=$1", self.EMAIL, renewed)
        await check(True, renewed)

    async def test_miniapp_correct_unlocks_12h_in_users(self):
        await bot.ensure_telegram_user(self.MUSER, "miniappuser")
        status = await bot.get_unlock_status(self.MUSER)
        self.assertFalse(status["is_unlocked"])
        question = await bot.issue_quiz_question(self.MUSER, "miniappuser")
        await _open_quiz(self.MUSER)
        res = await bot.answer_quiz(
            self.MUSER, "miniappuser", question["brand"],
            unlock_hours=bot.MINI_APP_UNLOCK_HOURS)
        self.assertEqual(res["status"], "correct")
        status = await bot.get_unlock_status(self.MUSER)
        self.assertTrue(status["is_unlocked"])
        self.assertGreater(status["remaining"], timedelta(hours=11))
        self.assertLessEqual(status["remaining"], timedelta(hours=12, minutes=1))

        from api import index as admin
        members = await admin._fetch_admin_members()
        self.assertEqual(sum(m["user_id"] == self.MUSER for m in members), 1)

    async def test_miniapp_wrong_rotates_to_different_link(self):
        question = await bot.issue_quiz_question(self.MUSER, "miniappuser")
        await _open_quiz(self.MUSER)
        res = await bot.answer_quiz(
            self.MUSER, "miniappuser", _wrong_brand(question["brand"]),
            unlock_hours=bot.MINI_APP_UNLOCK_HOURS)
        self.assertEqual(res["status"], "wrong")
        self.assertNotEqual(res["question"]["link_url"], question["link_url"])
        self.assertFalse(res["question"]["link_opened"])
        status = await bot.get_unlock_status(self.MUSER)
        self.assertFalse(status["is_unlocked"])

    async def test_web_quiz_correct_unlocks_12h_in_web_users(self):
        status = await bot.ensure_web_user(self.EMAIL)
        self.assertFalse(status["is_unlocked"])
        question = await bot.issue_web_quiz_question(self.EMAIL)
        # Belum klik terverifikasi: jawaban tidak dinilai.
        res = await bot.answer_web_quiz(self.EMAIL, question["brand"])
        self.assertEqual(res["status"], "not_opened")
        await bot.record_web_shopee_click(self.EMAIL, question["link_url"])
        self.assertTrue(await bot.has_verified_web_shopee_click(
            self.EMAIL, question["link_url"], question["shown_at"]))
        self.assertTrue(await bot.mark_web_quiz_link_opened(self.EMAIL))
        res = await bot.answer_web_quiz(self.EMAIL, question["brand"])
        self.assertEqual(res["status"], "correct")
        status = await bot.get_web_unlock_status(self.EMAIL)
        self.assertTrue(status["is_unlocked"])
        self.assertGreater(status["remaining"], timedelta(hours=11))
        self.assertLessEqual(status["remaining"], timedelta(hours=12, minutes=1))

        from api import index as admin
        members = await admin._fetch_admin_members()
        self.assertEqual(sum(m["email"] == self.EMAIL for m in members), 1)

    async def test_web_wrong_rotates_and_stays_locked(self):
        await bot.ensure_web_user(self.EMAIL)
        question = await bot.issue_web_quiz_question(self.EMAIL)
        await bot.record_web_shopee_click(self.EMAIL, question["link_url"])
        await bot.mark_web_quiz_link_opened(self.EMAIL)
        res = await bot.answer_web_quiz(
            self.EMAIL, _wrong_brand(question["brand"]))
        self.assertEqual(res["status"], "wrong")
        self.assertNotEqual(res["question"]["link_url"], question["link_url"])
        status = await bot.get_web_unlock_status(self.EMAIL)
        self.assertFalse(status["is_unlocked"])

    async def test_web_telegram_join_confirmation_flow(self):
        """Web tidak login Telegram: status join dari konfirmasi user di
        halaman web (tanpa cek API Telegram), tersimpan per email."""
        await bot.ensure_web_user(self.EMAIL)
        status = await bot.get_web_telegram_status(self.EMAIL)
        self.assertFalse(status["joined"])
        self.assertEqual(status["join_url"], "https://t.me/SkyzeeReal")
        status = await bot.mark_web_telegram_joined(self.EMAIL)
        self.assertTrue(status["joined"])
        status = await bot.get_web_telegram_status(self.EMAIL)
        self.assertTrue(status["joined"])

    async def test_repo_event_source_recorded(self):
        await bot.record_repo_event(
            "test-source-click", "click", method="v2",
            fingerprint="test-fingerprint-source", source="miniapp")
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            source = await conn.fetchval(
                "SELECT source FROM repo_events WHERE repo_name = $1",
                "test-source-click")
            await conn.execute(
                "DELETE FROM repo_click_dedup WHERE repo_name = $1",
                "test-source-click")
        self.assertEqual(source, "miniapp")


if __name__ == "__main__":
    unittest.main(verbosity=2)
