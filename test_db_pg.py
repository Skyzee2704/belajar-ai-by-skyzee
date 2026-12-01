"""Test DB Postgres (Neon via asyncpg) untuk bot BelajarAI_SkyBOT.

Jalankan:  venv/bin/python test_db_pg.py   atau   pytest test_db_pg.py -v

DATABASE_URL diambil dari env; kalau tidak diset, default ke Postgres lokal
(pgserver, 127.0.0.1:5433). Test ini memakai user_id khusus (USER) dan
membersihkan barisnya sendiri — aman dijalankan berulang.
"""

import os
import html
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
            res = await bot.answer_quiz(USER, "tester", _wrong_brand(prev_brand))
            self.assertEqual(res["status"], "wrong", f"percobaan salah ke-{i+1}")
            new_q = res["question"]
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
        res = await bot.answer_quiz(USER, "tester", _wrong_brand(q1["brand"]))
        self.assertEqual(res["status"], "wrong")
        q2 = res["question"]
        self.assertNotEqual(q2["link_url"], q1["link_url"])

        text = bot.build_quiz_text(q2, wrong=True)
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

    async def test_wrong_then_correct_unlocks_1h(self):
        current = await bot.issue_quiz_question(USER, "tester")
        res1 = await bot.answer_quiz(USER, "tester", _wrong_brand(current["brand"]))
        self.assertEqual(res1["status"], "wrong")
        current = res1["question"]

        res2 = await bot.answer_quiz(USER, "tester", _wrong_brand(current["brand"]))
        self.assertEqual(res2["status"], "wrong")
        current = res2["question"]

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
            res = await bot.answer_quiz(USER, "tester", _wrong_brand(current["brand"]))
            self.assertEqual(res["status"], "wrong", f"salah ke-{i+1}")
            new_q = res["question"]
            self.assertNotEqual(new_q["link_url"], prev_link)
            self.assertEqual(new_q["attempts"], 0)
            current = new_q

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
        text, _ = await bot.build_quiz_prompt(USER, "tester")
        self.assertIn(q1["link_url"], text)
        self.assertIn("Nama brand di link Shopee ini apa?", text)
        self.assertIn("1 jam", text)

        res = await bot.answer_quiz(USER, "tester", _wrong_brand(q1["brand"]))
        q2 = res["question"]
        self.assertNotEqual(q2["link_url"], q1["link_url"])

        text2, _ = await bot.build_quiz_prompt(USER, "tester")
        self.assertIn(q2["link_url"], text2)

    async def test_full_quiz_flow_correct_unlocks_1h(self):
        """Alur lengkap: /start (belum unlock) -> soal -> jawab benar -> unlock 1 jam."""
        status = await bot.get_unlock_status(USER)
        self.assertFalse(status["is_unlocked"])
        text, _ = await bot.build_quiz_prompt(USER, "tester")
        self.assertIn("Nama brand di link Shopee ini apa?", text)
        self.assertIn(html.escape(bot.CATALOG_TITLE), text)
        self.assertNotIn("Tutorial", text)
        state = await bot.get_quiz_state(USER)
        self.assertIsNotNone(state)
        res = await bot.answer_quiz(USER, "tester", state["brand"])
        self.assertEqual(res["status"], "correct")
        status = await bot.get_unlock_status(USER)
        self.assertTrue(status["is_unlocked"])
        self.assertEqual(status["total_clicks"], 1)
        remaining = status["remaining"]
        self.assertGreater(remaining, timedelta(minutes=55))
        self.assertLessEqual(remaining, timedelta(hours=1, minutes=1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
