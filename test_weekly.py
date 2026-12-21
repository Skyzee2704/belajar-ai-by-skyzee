"""Ranking mingguan di aplikasi, admin dan simulator, tanpa layanan eksternal."""
import asyncio
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import AsyncMock, MagicMock, patch

from preview import Handler, ThreadingHTTPServer, admin, bot, preview_stats as stats, screen


class WeeklyPreviewTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(stats, "DB", Path(tmp.name) / "events.db"))

    def test_seven_day_window_and_other_events(self):
        now = 2_000_000
        with patch.object(stats.time, "time", return_value=now):
            with closing(stats.connect()) as db, db:
                db.executemany("INSERT INTO clicks VALUES(?,?,?,?)", [
                    ("click", "xlsx", "web", now - stats.WEEK),
                    ("click", "xlsx", "miniapp", now - 2),
                    ("click", "pptx", "bot", now - stats.WEEK - 1),
                    ("click", "pptx", "web", now + 1),
                    ("tutorial", next(iter(stats.NAMES["tutorial"])), "bot", now),
                    ("marketplace", next(iter(stats.NAMES["marketplace"])), "web", now),
                ])
            board = stats.dashboard()
            self.assertEqual(board["top_week"], [{"repo_name": "xlsx", "clicks": 2}])
            self.assertEqual(board["clicks_7d"], 2)
            self.assertEqual(board["total_clicks"], 3)
            self.assertEqual(board["tutorials"]["clicks_7d"], 1)
            self.assertEqual(board["marketplaces"]["clicks_7d"], 1)
            self.assertEqual(board["source_split"], {"web": 1, "bot": 1, "miniapp": 1})

    def test_dedup_and_top_ten(self):
        names = sorted(stats.NAMES["click"])[:14]
        with patch.object(stats.time, "time", return_value=200):
            for name in reversed(names):
                stats.record("click", name, "web")
                stats.record("click", name, "web")
            rows = stats.dashboard()["top_week"]
            self.assertEqual([r["repo_name"] for r in rows], names[:10])
            self.assertTrue(all(r["clicks"] == 1 for r in rows))
        with patch.object(stats.time, "time", return_value=201):
            stats.record("click", names[-1], "miniapp")
            self.assertEqual(stats.dashboard()["top_week"][0], {"repo_name": names[-1], "clicks": 2})

    def test_redirect_stats_admin_and_bot(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def get(path):
                    with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=5)) as client:
                        client.request("GET", path)
                        response = client.getresponse()
                        return response.status, response.read().decode()
                self.assertIn("Belum ada klik", screen({"action": "v2:popular"})["text"])
                self.assertEqual(get("/r/xlsx?src=bot")[0], 302)
                payload = json.loads(get("/api/popular")[1])
                self.assertEqual(payload["top_week"], [{"repo_name": "xlsx", "clicks": 1}])
                self.assertEqual(payload["top_week"], stats.dashboard()["top_week"])
                self.assertIn("xlsx", get("/admin/stats")[1])
                buttons = screen({"action": "v2:popular"})["rows"]
                self.assertIn("xlsx · 1 klik", buttons[0][0]["label"])
            finally:
                server.shutdown()
                thread.join()


class SharedRankingTests(TestCase):
    def test_database_projection_and_order(self):
        conn = AsyncMock()
        conn.fetch.return_value = [{"repo_name": "xlsx", "clicks": 12, "user_id": 9}]
        rows = asyncio.run(bot.weekly_repo_clicks(conn))
        self.assertEqual(rows, [{"repo_name": "xlsx", "clicks": 12}])
        query, names = conn.fetch.call_args.args
        self.assertIn("event_type = 'click'", query)
        self.assertIn("interval '7 days'", query)
        self.assertIn("ORDER BY clicks DESC, repo_name ASC LIMIT 10", query)
        self.assertEqual(set(names), set(stats.NAMES["click"]))

    def test_public_route_and_rewrite(self):
        rows = [{"repo_name": "xlsx", "clicks": 2}]
        with patch.object(bot, "fetch_weekly_ranking", AsyncMock(return_value=rows)), patch.object(admin, "_run", asyncio.run):
            for path in ("/api/popular", "/api/index.py?public_api=popular"):
                handler = object.__new__(admin.handler)
                handler.path = path
                handler._send_json = MagicMock()
                handler.do_GET()
                handler._send_json.assert_called_once_with(200, {"ok": True, "top_week": rows}, {"Cache-Control": "no-store"})
