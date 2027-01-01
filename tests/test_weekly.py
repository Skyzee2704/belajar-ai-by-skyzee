"""Ranking mingguan di aplikasi, admin dan simulator, tanpa layanan eksternal."""
import asyncio
from contextlib import closing
from datetime import datetime, timedelta, timezone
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

    def test_prompt_menu_clicks_are_separate_from_theme_navigation(self):
        with patch.object(stats.time, "time", return_value=2_000_000):
            stats.record("prompt_menu", "prompts", "web")
            stats.record("prompt_menu", "prompts", "web")
            stats.record("prompt_menu", "prompts", "miniapp")
            menu = screen({"action": "v2:prompts"})
        with patch.object(stats.time, "time", return_value=2_000_010):
            themes = screen({"action": menu["rows"][0][0]["action"]})
            screen({"action": themes["rows"][0][0]["action"]})
            screen({"action": themes["rows"][-1][0]["action"]})
            board = stats.dashboard()
            self.assertEqual(board["total_clicks"], 0)
            self.assertEqual(board["prompts"]["total_clicks"], 3)
            self.assertEqual(board["prompts"]["clicks_7d"], 3)
            self.assertEqual(board["prompts"]["source_split"], {"bot": 1, "web": 1, "miniapp": 1})
            page = admin._admin_spa_html([], board, "stats")
            self.assertIn("<b>3</b><span>Klik Prompt AI</span>", page)
            self.assertIn("<b>3</b><span>Total 7 Hari</span>", page)
            self.assertIn('data-stats-kind="prompts"', page)
        with patch.object(stats.time, "time", return_value=2_000_001 + stats.WEEK):
            self.assertEqual(stats.dashboard()["prompts"]["clicks_7d"], 0)
            self.assertEqual(stats.dashboard()["prompts"]["total_clicks"], 3)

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
                feedback = get("/admin/feedback")[1]
                self.assertIn('aria-current="page" href="/admin/feedback"', feedback)
                self.assertNotIn('data-admin-tab="feedback"', feedback)
                self.assertIn("Belum ada masukan", feedback)
                for tab in ("member", "broadcast", "stats", "feedback"):
                    self.assertIn(f'/admin-icons.svg#{tab}', feedback)
                buttons = screen({"action": "v2:popular"})["rows"]
                self.assertIn("xlsx · 1 klik", buttons[0][0]["label"])
            finally:
                server.shutdown()
                thread.join()


class AdminMemberOrderTests(TestCase):
    def test_expired_visits_do_not_move_members_to_the_top(self):
        now = datetime(2026, 12, 22, 15, 0, tzinfo=timezone.utc)
        start = now - timedelta(hours=14)
        expired = start + timedelta(hours=12)
        tg = [{"user_id": 7, "username": "expired", "unlocked_at": start,
               "last_seen_at": now, "unlock_expires_at": expired}]
        web = [{"email": "expired@example.org", "created_at": start - timedelta(days=1),
                "last_seen_at": expired, "unlock_until": expired, "last_unlock": start},
               {"email": "active@example.org", "last_unlock": now - timedelta(hours=10),
                "last_seen_at": now - timedelta(minutes=5), "unlock_until": now + timedelta(hours=2)}]
        conn = AsyncMock()
        conn.fetch.side_effect = [tg, web]
        pool = MagicMock()
        pool.acquire.return_value.__aenter__.return_value = conn
        with patch.object(bot, "init_db_pg", AsyncMock()), patch.object(bot, "get_pool", AsyncMock(return_value=pool)):
            members = asyncio.run(admin._fetch_admin_members())
        self.assertEqual(members[0]["email"], "active@example.org")
        self.assertEqual([m["last_active_at"] for m in members[1:]], [start, start])
        with patch.object(admin, "datetime") as clock:
            clock.now.return_value = now
            for render in (admin._admin_member_panel_html, admin._admin_list_html):
                body = render(members)
                self.assertIn("active@example.org", body)
                self.assertLess(body.index("active@example.org"), body.index("expired@example.org"))
                self.assertLess(body.index("active@example.org"), body.index("@expired"))
                self.assertEqual(body.count(">Kedaluwarsa</span>"), 2)
                self.assertIn("<b>3</b><span>Total pengguna</span>", body)
                self.assertIn("<b>1</b><span>Akses aktif</span>", body)

    def test_member_panel_groups_active_first_before_paging(self):
        # 00.38 WITA masih aktif, tepat pukul 00.40 akses berakhir.
        end = datetime(2026, 12, 22, 16, 40, tzinfo=timezone.utc)
        web = {"source": "web", "email": "returning@example.org",
               "unlocked_at": end - timedelta(hours=12), "unlock_expires_at": end,
               "last_active_at": end - timedelta(minutes=2)}
        telegram = [{"source": "telegram", "user_id": i, "username": f"member{i:02}",
                     "unlocked_at": end - timedelta(hours=1),
                     "last_active_at": end - timedelta(minutes=i+3),
                     "unlock_expires_at": end + timedelta(hours=11)} for i in range(21)]
        users = [web, *telegram]
        with patch.object(admin, "datetime") as clock:
            clock.now.return_value = end - timedelta(minutes=1)
            before = admin._admin_member_panel_html(users)
            self.assertIn(web["email"], before)
            self.assertIn("23 Des 2026, 00:38 WITA", before)
            self.assertIn("23 Des 2026, 00:40 WITA", before)
            clock.now.return_value = end
            first = admin._admin_spa_html(users, None, "member")
            second = admin._admin_member_panel_html(users, 2)
            self.assertNotIn(web["email"], first)
            self.assertLess(second.index("member20"), second.index(web["email"]))
            self.assertIn(">Kedaluwarsa</span>", second)
            self.assertIn('data-next-expiry-ms="39600000"', first)
            self.assertIn("member19", first)
            self.assertNotIn("member20", first)
            self.assertIn("member20", second)
            self.assertIn("Menampilkan 21 sampai 22 dari 22", second)
            self.assertIn("<b>22</b><span>Total pengguna</span>", first)
            self.assertIn("<b>21</b><span>Akses aktif</span>", first)
            self.assertNotIn(">Kedaluwarsa</span>", first)
            clock.now.return_value = end + timedelta(hours=12)
            expired = admin._admin_member_panel_html(users)
            self.assertLess(expired.index(web["email"]), expired.index("member00"))
            self.assertEqual(expired.count(">Kedaluwarsa</span>"), 20)
            self.assertIn("<b>0</b><span>Akses aktif</span>", expired)
            self.assertNotIn("data-next-expiry-ms", expired)
            self.assertIn("member20", admin._admin_member_panel_html(users, 2))
            empty = admin._admin_member_panel_html([])
            self.assertIn("Belum ada pengguna yang lolos kuis.", empty)
            self.assertNotIn("admin-pager", empty)

    def test_activity_across_sources_and_pages(self):
        now = datetime(2026, 12, 22, 14, 35, tzinfo=timezone.utc)
        old = now - timedelta(days=6)
        tg = [{"user_id": i, "username": f"member{i:02}", "unlocked_at": old,
               "last_seen_at": now - timedelta(minutes=i), "unlock_expires_at": now + timedelta(hours=1)}
              for i in range(21, 0, -1)]
        tg.append(dict(tg[0], user_id=22, username="legacy", last_seen_at=None,
                       unlocked_at=now - timedelta(minutes=25)))
        web = [
            {"email": "returning@example.org", "last_unlock": old,
             "last_seen_at": now, "unlock_until": now + timedelta(hours=1)},
            {"email": "new@example.org", "last_unlock": now - timedelta(seconds=90),
             "last_seen_at": old, "unlock_until": now + timedelta(days=100)},
        ]
        conn = AsyncMock()
        conn.fetch.side_effect = [tg, web]
        pool = MagicMock()
        pool.acquire.return_value.__aenter__.return_value = conn
        with patch.object(bot, "init_db_pg", AsyncMock()), patch.object(bot, "get_pool", AsyncMock(return_value=pool)):
            members = asyncio.run(admin._fetch_admin_members())
        self.assertEqual([m["email"] or m["username"] for m in members[:4]],
                         ["returning@example.org", "member01", "new@example.org", "member02"])
        self.assertEqual(members[-1]["last_active_at"], tg[-1]["unlocked_at"])
        for render in (admin._admin_member_panel_html, admin._admin_list_html):
            with patch.object(admin, "datetime") as clock:
                clock.now.return_value = now
                first = render(members, page=1)
                second = render(members, page=2)
            self.assertIn('aria-sort="descending"', first)
            self.assertIn("Terakhir aktif", first)
            self.assertIn("22 Des 2026, 22:35 WITA", first)
            self.assertLess(first.index("22:35 WITA"), first.index("22:34 WITA"))
            self.assertIn("member18", first)
            self.assertNotIn("member19", first)
            self.assertIn("member19", second)
            self.assertIn("legacy", second)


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

    def test_prompt_menu_post_and_rewrite(self):
        handler = object.__new__(admin.handler)
        handler.client_address = ("127.0.0.1", 1234)
        handler.headers = {"User-Agent": "Safari"}
        handler.rfile = MagicMock()
        handler._send_json = MagicMock()
        with patch.object(bot, "record_content_event", AsyncMock()) as record, patch.object(admin, "_run", asyncio.run):
            for path, source in [("/api/prompt-click?src=web", "web"),
                                 ("/api/index.py?prompt_click=1&src=miniapp", "miniapp")]:
                handler.path = path
                handler.do_POST()
                handler._send_json.assert_called_with(200, {"ok": True})
                self.assertEqual(record.await_args.args, ("prompt_menu", "prompts"))
                self.assertEqual(record.await_args.kwargs["source"], source)
            handler.path = "/api/prompt-click?src=bot"
            handler.do_POST()
            self.assertEqual(handler._send_json.call_args.args[0], 400)
            handler.path = "/api/prompt-click?src=web"
            handler.headers["User-Agent"] = "crawler"
            handler.do_POST()
            self.assertEqual(record.await_count, 2)
            asyncio.run(bot.catalog_screen(42, "prompts"))
            asyncio.run(bot.catalog_screen(42, "prompt-categories"))
            self.assertEqual(record.await_count, 3)
            self.assertEqual(record.await_args.kwargs["source"], "bot")

            theme_id = "prompt:review-produk:try-on"
            theme_token = next(key for key, item in bot.CATALOG.latest_items.items() if item["id"] == theme_id)
            handler.headers["User-Agent"] = "Safari"
            handler.path = "/api/prompt-click?src=web&item=prompt%3Areview-produk%3Atry-on"
            handler.do_POST()
            handler._send_json.assert_called_with(200, {"ok": True})
            self.assertEqual(record.await_args.args, ("prompt_theme", theme_id))
            for route in ("ugc:review-produk:try-on", f"fresh:{theme_token}:1", f"found:{theme_token}:1"):
                asyncio.run(bot.catalog_screen(42, route))
                self.assertEqual(record.await_args.args, ("prompt_theme", theme_id))
            self.assertEqual(record.await_count, 7)
            asyncio.run(bot.catalog_screen(42, "ugc:review-produk:try-on:v:30"))
            handler.path = "/api/prompt-click?src=web&item=prompt%3Ainexistente"
            handler.do_POST()
            self.assertEqual(handler._send_json.call_args.args[0], 400)
            self.assertEqual(record.await_count, 7)

    def test_admin_prompt_totals(self):
        pool = MagicMock()
        conn = AsyncMock()
        pool.acquire.return_value.__aenter__.return_value = conn
        conn.fetchrow.return_value = dict(total=7, week=5, unique_clickers=2)
        conn.fetch.side_effect = [[], [dict(source="web", total=10, week=3), dict(source="bot", total=1, week=1)]]
        with patch.object(bot, "get_pool", AsyncMock(return_value=pool)), \
                patch.object(admin, "_fetch_top_repos", AsyncMock(return_value=dict(all=[], week=[]))), \
                patch.object(admin, "_fetch_content_stats", AsyncMock(return_value={})):
            result = asyncio.run(admin._fetch_admin_stats())
        self.assertIn("event_type = 'prompt_menu'", conn.fetch.await_args.args[0])
        self.assertEqual(result["total_clicks"], 7)
        self.assertEqual(result["prompts"], {"total_clicks": 11, "clicks_7d": 4,
                         "source_split": {"web": 10, "bot": 1, "miniapp": 0}})
        result["prompt_themes"] = {"week": [{"label": "Tema Contoh", "clicks": 3}]}
        page = admin._admin_spa_html([], result, "stats")
        self.assertIn("Tema Prompt AI Terpopuler", page)
        self.assertIn("Tema Contoh", page)
        self.assertIn('data-stats-kind="prompts" aria-labelledby="stats-prompt-themes-title"', page)

    def test_admin_email_gate_and_retired_login_routes(self):
        handler = object.__new__(admin.handler)
        handler.headers = {}
        handler.rfile = MagicMock()
        handler._send_html = MagicMock()
        handler._send_json = MagicMock()
        with patch.object(admin, "_is_admin_request", return_value=False), \
                patch.object(admin, "_verify_web_session_cookie", return_value=None) as email:
            for path in ("/admin", "/admin/login", "/admin/member", "/admin/broadcast",
                         "/admin/stats", "/admin/feedback", "/api/index.py?admin_page=login"):
                with self.subTest(path=path):
                    handler.path = path
                    handler.do_GET()
                    status, body = handler._send_html.call_args.args[:2]
                    self.assertEqual(status, 200)
                    self.assertIn("Login dengan Email Admin", body)
                    self.assertNotIn('type="password"', body)
            email.return_value = "reader@example.org"
            handler.path = "/admin/member"
            handler.do_GET()
            self.assertEqual(handler._send_html.call_args.args[0], 403)

        for path in ("/admin/" + "a" * 64, "/api/index.py?admin_token=" + "a" * 64):
            with self.subTest(path=path):
                handler.path = path
                handler.do_GET()
                handler._send_json.assert_called_with(404, {"ok": False, "error": "not found"})
        handler.path = "/admin/login"
        handler.do_POST()
        handler._send_json.assert_called_with(404, {"ok": False, "error": "not found"})

    def test_public_route_and_rewrite(self):
        rows = [{"repo_name": "xlsx", "clicks": 2}]
        with patch.object(bot, "fetch_weekly_ranking", AsyncMock(return_value=rows)), patch.object(admin, "_run", asyncio.run):
            for path in ("/api/popular", "/api/index.py?public_api=popular"):
                handler = object.__new__(admin.handler)
                handler.path = path
                handler._send_json = MagicMock()
                handler.do_GET()
                handler._send_json.assert_called_once_with(200, {"ok": True, "top_week": rows}, {"Cache-Control": "no-store"})
