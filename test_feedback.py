"""Set FEEDBACK_TEST_PORT to run against an isolated local PostgreSQL instance."""
import asyncio
import os
import unittest
import uuid
from unittest.mock import patch

import asyncpg
import bot


@unittest.skipUnless(os.getenv("FEEDBACK_TEST_PORT"), "local PostgreSQL required")
class FeedbackQuotaTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        schema = "feedback_" + uuid.uuid4().hex
        self.pool = await asyncpg.create_pool(
            host="127.0.0.1", port=int(os.environ["FEEDBACK_TEST_PORT"]),
            user="postgres", database="postgres", min_size=6, max_size=6,
            server_settings={"search_path": schema},
        )
        self.addAsyncCleanup(self.pool.close)
        await self.pool.execute(f"CREATE SCHEMA {schema}")
        self.addAsyncCleanup(self.pool.execute, f"DROP SCHEMA {schema} CASCADE")
        await self.pool.execute("""
            CREATE TABLE catalog_feedback (
                kind text, source text, sender text, item_name text, item_url text,
                message text, created_at timestamptz DEFAULT now()
            )
        """)
        self.init = self.enterContext(patch.object(bot, "init_db_pg"))
        self.enterContext(patch.object(bot, "get_pool", return_value=self.pool))
        self.link = next(i["id"] for i in bot.CATALOG.items.values() if i.get("url"))

    async def test_shared_limit_and_expiry(self):
        save = bot.save_catalog_feedback
        self.assertEqual(await save("link", "bot", "tg:1", "", "x"), "invalid item")
        self.init.assert_not_awaited()
        self.assertEqual(await save("link", "bot", "tg:1", self.link, "x"), "")
        await self.pool.execute("UPDATE catalog_feedback SET created_at = now() - interval '167 hours'")
        self.assertEqual(await save("suggestion", "miniapp", "tg:1", "", "y"), "")
        self.assertEqual(await save("tutorial", "bot", "tg:1", "", "z"), "rate limited")
        self.assertEqual(await save("tutorial", "bot", "tg:2", "", "z"), "")
        await self.pool.execute("UPDATE catalog_feedback SET created_at = now() - interval '169 hours' WHERE message = 'x'")
        self.assertEqual(await save("tutorial", "miniapp", "tg:1", "", "z"), "")

    async def test_simultaneous_web_submissions(self):
        results = await asyncio.gather(*(
            bot.save_catalog_feedback("suggestion", "web", "web:a@example.org", "", str(i))
            for i in range(6)
        ))
        self.assertCountEqual(results, [""] * 2 + ["rate limited"] * 4)
        self.assertEqual(await self.pool.fetchval("SELECT count(*) FROM catalog_feedback"), 2)
