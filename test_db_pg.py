"""Test DB Postgres (Neon via asyncpg) untuk bot BelajarAI_SkyBOT.

Jalankan:  venv/bin/python test_db_pg.py   atau   pytest test_db_pg.py -v

DATABASE_URL diambil dari env; kalau tidak diset, default ke Postgres lokal
(pgserver, 127.0.0.1:5433). Test ini memakai user_id khusus (TEST_USER) dan
membersihkan barisnya sendiri — aman dijalankan berulang.
"""

import asyncio
import os
import sys
import unittest
from datetime import timedelta
from pathlib import Path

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


async def _cleanup_user(user_id: int) -> None:
    pool = await bot.get_pool()
    async with pool.acquire() as conn:
        for table in ("quiz_state", "quiz_answers", "click_logs", "users"):
            await conn.execute(f"DELETE FROM {table} WHERE user_id = $1", user_id)


class PgQuizTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await bot.init_db_pg()
        await _cleanup_user(USER)

    async def asyncTearDown(self):
        await _cleanup_user(USER)
        await bot.close_pool()

    async def test_select_1_and_tables_exist(self):
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            self.assertEqual(await conn.fetchval("SELECT 1"), 1)
            for table in ("users", "click_logs", "quiz_state", "quiz_answers"):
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

    async def test_parse_links_4_brand(self):
        self.assertEqual(len(bot.SHOPEE_LINKS), 4)
        self.assertEqual([l["brand"] for l in bot.SHOPEE_LINKS], BRANDS)
        self.assertEqual([l["url"] for l in bot.SHOPEE_LINKS], LINKS)

    async def test_rotation_cycles_all_4_links(self):
        seen = []
        for _ in range(5):
            q = await bot.issue_quiz_question(USER, "tester")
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

    async def test_wrong_keeps_same_question_and_link(self):
        q1 = await bot.issue_quiz_question(USER, "tester")
        wrong = _wrong_brand(q1["brand"])
        for i in range(3):
            res = await bot.answer_quiz(USER, "tester", wrong)
            self.assertEqual(res["status"], "wrong", f"percobaan salah ke-{i+1}")
            q = res["question"]
            self.assertEqual(q["link_url"], q1["link_url"], "link harus TETAP sama")
            self.assertEqual(q["brand"], q1["brand"], "brand soal harus TETAP sama")
            self.assertEqual(q["attempts"], i + 1)
        state = await bot.get_quiz_state(USER)
        self.assertEqual(state["link_url"], q1["link_url"])

    async def test_wrong_message_tells_to_click_and_read_brand(self):
        q1 = await bot.issue_quiz_question(USER, "tester")
        res = await bot.answer_quiz(USER, "tester", _wrong_brand(q1["brand"]))
        text = bot.build_quiz_text(res["question"], wrong=True)
        self.assertIn("Klik", text)
        self.assertIn("BACA", text)
        self.assertIn("nama brand", text)
        self.assertIn(q1["link_url"], text, "link yang SAMA harus tampil lagi")
        self.assertNotIn(q1["brand"], text)
        self.assertNotIn("Jawaban yang benar", text)

    async def test_wrong_then_correct_unlocks_24h(self):
        q1 = await bot.issue_quiz_question(USER, "tester")
        await bot.answer_quiz(USER, "tester", _wrong_brand(q1["brand"]))
        await bot.answer_quiz(USER, "tester", _wrong_brand(q1["brand"]))
        res = await bot.answer_quiz(USER, "tester", q1["brand"])
        self.assertEqual(res["status"], "correct")
        status = await bot.get_unlock_status(USER)
        self.assertTrue(status["is_unlocked"])
        remaining = status["remaining"]
        self.assertGreater(remaining, timedelta(hours=23, minutes=30))
        self.assertLessEqual(remaining, timedelta(hours=24, minutes=1))
        self.assertIsNone(await bot.get_quiz_state(USER))
        self.assertEqual(await bot._count_quiz_answers(USER), 3)

    async def test_no_lockout_after_many_wrong(self):
        q1 = await bot.issue_quiz_question(USER, "tester")
        for _ in range(10):
            res = await bot.answer_quiz(USER, "tester", _wrong_brand(q1["brand"]))
            self.assertEqual(res["status"], "wrong")
        res = await bot.answer_quiz(USER, "tester", q1["brand"])
        self.assertEqual(res["status"], "correct")
        self.assertTrue((await bot.get_unlock_status(USER))["is_unlocked"])

    async def test_answer_without_question(self):
        res = await bot.answer_quiz(USER, "tester", "Credifox")
        self.assertEqual(res["status"], "no_question")

    async def test_options_cover_all_4_brands(self):
        q = await bot.issue_quiz_question(USER, "tester")
        self.assertEqual(len(q["options"]), 4)
        self.assertEqual(sorted(q["options"]), sorted(BRANDS))
        kb = bot.build_quiz_keyboard(q)
        callbacks = [
            b.callback_data
            for row in kb.inline_keyboard[1:]
            for b in row
        ]
        self.assertEqual(sorted(callbacks), sorted(f"quiz:{b}" for b in BRANDS))
        self.assertEqual(kb.inline_keyboard[0][0].url, q["link_url"])

    async def test_expired_unlock_gets_next_rotation_link(self):
        q1 = await bot.issue_quiz_question(USER, "tester")
        await bot.answer_quiz(USER, "tester", q1["brand"])
        self.assertTrue((await bot.get_unlock_status(USER))["is_unlocked"])
        # Mundurkan expiry ke masa lalu (simulasi 24 jam lewat)
        pool = await bot.get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE users SET unlock_expires_at = '2000-01-01T00:00:00+00:00'"
                " WHERE user_id = $1",
                USER,
            )
        self.assertFalse((await bot.get_unlock_status(USER))["is_unlocked"])
        q2 = await bot.issue_quiz_question(USER, "tester")
        self.assertEqual((q2["brand"], q2["link_url"]), ("Tyeso", LINKS[1]))

    async def test_quiz_prompt_reuses_active_question(self):
        q1 = await bot.issue_quiz_question(USER, "tester")
        text, kb = await bot.build_quiz_prompt(USER, "tester")
        self.assertIn(q1["link_url"], text)
        self.assertIn("Nama brand di link Shopee ini apa?", text)
        res = await bot.answer_quiz(USER, "tester", _wrong_brand(q1["brand"]))
        self.assertEqual(res["question"]["link_url"], q1["link_url"])

    async def test_full_quiz_flow_correct_unlocks(self):
        """Alur lengkap: /start (belum unlock) -> soal -> jawab benar -> unlock 24 jam."""
        status = await bot.get_unlock_status(USER)
        self.assertFalse(status["is_unlocked"])
        text, kb = await bot.build_quiz_prompt(USER, "tester")
        self.assertIn("Nama brand di link Shopee ini apa?", text)
        state = await bot.get_quiz_state(USER)
        self.assertIsNotNone(state)
        res = await bot.answer_quiz(USER, "tester", state["brand"])
        self.assertEqual(res["status"], "correct")
        status = await bot.get_unlock_status(USER)
        self.assertTrue(status["is_unlocked"])
        self.assertEqual(status["total_clicks"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
