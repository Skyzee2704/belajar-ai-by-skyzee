"""Test webhook Vercel (api/index.py) secara lokal.

Jalankan:  venv/bin/python test_webhook.py

Menyalakan HTTP server lokal dengan handler yang sama seperti di Vercel,
lalu POST update Telegram palsu:
  - GET / -> 200 health
  - POST tanpa secret / secret salah -> 403
  - POST JSON rusak -> 400
  - POST /start palsu + secret benar -> 200 DAN baris quiz_state tercatat
    di Postgres (bukti update diproses end-to-end sampai DB)
  - POST /start kedua (user sama) -> 200 lagi (bukti instance warm +
    loop permanen bertahan antar request)

DATABASE_URL default ke Postgres lokal (127.0.0.1:5433). Token & secret
dibaca dari .env.local (tidak pernah di-print).
"""

import http.client
import importlib.util
import json
import os
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("DATABASE_URL", "postgresql://postgres@127.0.0.1:5433/postgres")

import bot  # noqa: E402

_spec = importlib.util.spec_from_file_location("webhook_index", ROOT / "api" / "index.py")
webhook = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(webhook)

FAKE_USER = 999888777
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


class WebhookTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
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
        webhook._run(bot.close_pool())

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
