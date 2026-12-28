"""Uji lokal tanpa akun, webhook, atau database."""
import html
from types import SimpleNamespace
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse

from catalog_bot import PAGE
from preview import bot, screen

catalog = bot.CATALOG


def callbacks(kb):
    return [btn.callback_data for row in kb.inline_keyboard for btn in row if btn.callback_data]


class BotCatalogTests(TestCase):
    def test_quiz_prompt_asks_for_product_brand(self):
        question = {"link_opened": False, "link_url": "https://example.com/product"}
        instructions = bot.build_quiz_text(question)
        self.assertIn("nama brand produk", instructions)
        question["link_opened"] = True
        self.assertIn("nama brand", bot.build_quiz_text(question))

    def test_search(self):
        for query, expected in [
            ("ffprobe", "FFmpeg"), ("ScrollTrigger", "gsap-skills"),
            ("Excel", "xlsx"), ("PowerPoint", "pptx"), ("CDP", "cdp-tanpa-mcp"),
            ("Muse", "muse-account"), ("n8n", "n8n-creators"), ("bikin web", "frontend-design"),
        ]:
            self.assertEqual(catalog.items[catalog.search(query)[0]]["id"], expected)
        self.assertEqual(catalog.search("xxxx_no_hits_xxxx"), [])

    def test_search_by_task(self):
        for query, target in [
            ("hapus baris duplikat", "xlsx"), ("merge invoices", "pdf"),
            ("ubah video panjang jadi pendek", "autoclip"), ("edit video", "hyperframes"),
            ("poster acara", "canvas-design"), ("a long recording", "autoclip"),
        ]:
            self.assertEqual(catalog.items[catalog.search(query)[0]]["id"], target, query)

    def test_resource_guidance(self):
        for item in catalog.items.values():
            if "category" not in item:
                continue
            with self.subTest(item=item["name"]):
                text, kb = catalog.detail(item, {}, "new")
                for field in ("desc", "details", "whenToUse"):
                    self.assertIn(html.escape(item[field]["id"]), text)
                for example in item["useCases"]["id"]:
                    self.assertNotIn(html.escape(example), text)
                self.assertIn("Buka Repository", kb.inline_keyboard[0][0].text)
                report = next(btn for row in kb.inline_keyboard for btn in row
                              if btn.text.startswith("Lapor link rusak"))
                fields = parse_qs(urlparse(report.url).query)
                self.assertTrue(fields["title"][0].startswith("[Link rusak] "))
                self.assertIn(item["url"], fields["body"][0])
                self.assertNotIn("Baca README", text)
                if item.get("author"):
                    author = html.escape(item["author"].lstrip("@"))
                    self.assertIn(author, text)
                    self.assertNotIn("@" + author, text)
                if (item.get("documentation") or "").endswith("/SKILL.md"):
                    self.assertIn(html.escape(item["documentation"], quote=True), text)
                self.assertIn("<b>Kapan dipakai?</b>\n" + html.escape(item["whenToUse"]["id"]), text)
                self.assertNotIn("Contoh penggunaan", text)
                self.assertNotIn("Contohnya begini", text)
                self.assertLessEqual(len(text.encode("utf-16-le")) // 2, 4096)

    def test_all_pages_and_message_limits(self):
        for collection in [*catalog.groups, "tutorial", "market", "popular", "new"]:
            route = collection
            ids = []
            while route:
                text, kb = catalog.render(route, {})
                self.assertLessEqual(len(text), 4096)
                route = None
                for row in kb.inline_keyboard:
                    for btn in row:
                        action = btn.callback_data
                        if action is None:
                            self.assertEqual(collection, "tutorial")
                            self.assertTrue(btn.text.startswith("Minta tutorial"))
                            destination = urlparse(btn.url)
                            self.assertEqual(destination.netloc, "github.com")
                            self.assertTrue(destination.path.endswith("/issues/new"))
                            self.assertEqual(parse_qs(destination.query)["title"], ["[Permintaan Tutorial]"])
                            continue
                        self.assertLessEqual(len(action.encode()), 64)
                        if btn.text.startswith("Selanjutnya"):
                            route = action[3:]
                        if action.startswith(("v2:open:", "v2:fresh:")):
                            ids.append(action.split(":")[2])
                            detail, buttons = catalog.render(action[3:], {})
                            self.assertLessEqual(len(detail.encode("utf-16-le")) // 2, 4096)
                            for cb in callbacks(buttons):
                                self.assertLessEqual(len(cb.encode()), 64)
            self.assertEqual(ids, catalog.collection(collection, {})[1])
            self.assertEqual(len(ids), len(set(ids)))

    def test_simulator_saves_favorites_only(self):
        result = screen({"action": "search", "query": "Excel"})
        detail = screen({"action": result["rows"][0][0]["action"], "state": result["state"]})
        self.assertIn("xlsx", detail["text"])
        save = next(b["action"] for row in detail["rows"] for b in row if "Simpan" in b["label"])
        state = screen({"action": save, "state": detail["state"]})["state"]
        self.assertTrue(state["saved"])
        self.assertEqual(set(state), {"saved", "results"})
        self.assertEqual(screen({"action": "v2:saved"})["state"]["saved"], [])
        self.assertEqual("/r/xlsx?src=bot", detail["rows"][0][0]["url"])

    def test_prompt_menu(self):
        actions = callbacks(bot.build_main_menu_keyboard())
        self.assertIn("v2:prompts", actions)
        self.assertNotIn("v2:recent", actions)
        self.assertNotIn("v2:picks", actions)
        with patch("preview.preview_stats.record"):
            view = screen({"action": "v2:prompts"})
        self.assertEqual("🛍️ Video UGC Affiliate", view["rows"][0][0]["label"])
        root = view["rows"][0][0]["action"]
        menu = screen({"action": root})
        group = catalog.data["promptGroups"][0]
        for theme, row in zip(group["themes"], menu["rows"]):
            icon, title = row[0]["label"].split(" ", 1)
            self.assertFalse(icon.isascii())
            self.assertEqual(title, theme["title"]["id"])
            path = row[0]["action"]
            for mode, ratio in [("h", "16:9"), ("v", "9:16")]:
                for seconds in [1, 7, 8, 14, 15, 29, 30, 59, 60, 120]:
                    detail = screen({"action": f"{path}:{mode}:{seconds}"})
                    self.assertIn(f"tepat {seconds} detik", detail["text"])
                    self.assertIn(ratio, detail["text"])
                    self.assertEqual(detail["text"].count("<pre>"), 1)
                    prompt = html.unescape(detail["text"].split("<pre>")[1].split("</pre>")[0])
                    self.assertIn(group["character"]["id"], prompt)
                    self.assertIn(group["product"]["id"], prompt)
                    self.assertIn(theme["short" if seconds < 15 else "scene"]["id"], prompt)
                    self.assertIn(group["continuity"]["id"], prompt)
                    self.assertEqual("Pengen juga? Cek di keranjang ya." in prompt, seconds >= 8 and theme["slug"] != "asmr")
                    if theme["slug"] == "asmr":
                        self.assertIn(group["sound"]["id"], prompt)
                    self.assertNotIn("contoh produk", detail["text"])
                    self.assertNotIn("{demo}", detail["text"])
                    self.assertLessEqual(len(detail["text"].encode("utf-16-le")) // 2, 4096)
                    for buttons in detail["rows"]:
                        for btn in buttons:
                            self.assertLessEqual(len(btn["action"].encode()),64)
                    self.assertEqual(detail["rows"][-1][0]["action"],root)

    def test_latest_items_and_prompt_back(self):
        data = catalog.data
        keys = catalog.collection("new", {})[1]
        expected = len(catalog.resources) + len(data["tutorials"]) + len(data["marketplaces"])
        expected += sum(len(group["themes"]) for group in data["promptGroups"])
        self.assertEqual(len(keys), expected)
        dates = [catalog.latest_items[k]["added"] for k in keys]
        self.assertEqual(dates, sorted(dates, reverse=True))
        for key in keys:
            item = catalog.latest_items[key]
            if item["type"] != "Prompt AI":
                continue
            page = 1 + keys.index(key) // PAGE
            _, kb = catalog.render(f"new:{page}", {})
            action = next(a for a in callbacks(kb) if key in a)
            text, kb = catalog.render(action[3:], {})
            self.assertIn(html.escape(item["name"]), text)
            self.assertIn("<pre>", text)
            if "ratios" not in item["group"]:
                self.assertIn(f"v2:new:{page}", callbacks(kb))
                self.assertIn(html.escape(item["theme"]["prompt"]["id"]), text)
                continue
            for label in ["16:9", "Atur durasi sendiri", "4", "7", "Pakai 47 detik"]:
                action = next(b.callback_data for row in kb.inline_keyboard for b in row if label in b.text)
                self.assertLessEqual(len(action.encode()), 64)
                text, kb = catalog.render(action[3:], {})
            self.assertIn("16:9 · 47 detik", text)
            self.assertIn(f"v2:new:{page}", callbacks(kb))

    def test_ready_prompts(self):
        for group in catalog.data["promptGroups"][1:]:
            if "ratios" in group:
                continue
            root = "ugc:" + group["slug"]
            _, menu = catalog.render(root, {})
            for theme in group["themes"]:
                path = root + ":" + theme["slug"]
                self.assertIn("v2:" + path, callbacks(menu))
                self.assertLessEqual(len(("v2:" + path).encode()), 64)
                text, kb = catalog.render(path, {})
                self.assertIn("v2:" + root, callbacks(kb))
                self.assertEqual(html.unescape(text.split("<pre>")[1].split("</pre>")[0]),
                                 group["intro"]["id"] + "\n\n" + theme["prompt"]["id"])
                self.assertNotIn("9:16", text)

    def test_new_prompt_search_and_film_settings(self):
        for slug in ("film", "riset", "visual"):
            group = next(g for g in catalog.data["promptGroups"] if g["slug"] == slug)
            self.assertEqual(len(group["themes"]), 7 if slug == "film" else 9)
            hits = catalog.search(group["title"]["id"])
            for theme in group["themes"]:
                state = {}
                _, menu = catalog.render("results", state, theme["title"]["id"])
                key = state["results"][0]
                self.assertIn(key, hits)
                self.assertEqual(catalog.latest_items[key]["theme"], theme)
                route = f"found:{key}:1"
                self.assertIn("v2:" + route, callbacks(menu))
                text, kb = catalog.render(route, state)
                self.assertIn("v2:results:1", callbacks(kb))
                self.assertIn(html.escape(theme["prompt"]["id"]), text)
                if slug != "film":
                    continue
                self.assertIn("9:16 · 120 detik", text)
                self.assertNotIn("foto produk", text)
                for path in (route, f"fresh:{key}:123456", "ugc:film:" + theme["slug"]):
                    for seconds in (1, 47, 999999999):
                        current = f"{path}:h:{seconds}"
                        text, kb = catalog.render(current, state)
                        intro = group["intro"]["id"].format(seconds=seconds, ratio="16:9")
                        self.assertIn(html.escape(intro), text)
                        self.assertIn("v2:" + current + ":k", callbacks(kb))
                        _, keypad = catalog.render(current + ":k123456789", state)
                        for action in callbacks(kb) + callbacks(keypad):
                            self.assertLessEqual(len(action.encode()), 64)

    def test_prompt_duration_keypad(self):
        view = screen({"action":"v2:ugc:review-produk:unboxing:h:30"})
        for label in ["Atur durasi sendiri", "4", "9", "⌫", "7", "Pakai 47 detik"]:
            choices = {b["label"]:b["action"] for row in view["rows"] for b in row}
            self.assertTrue(all(len(v.encode()) <= 64 for v in choices.values()))
            view = screen({"action":choices[label]})
        self.assertIn("16:9 · 47 detik",view["text"])
        self.assertIn("tepat 47 detik",view["text"])
        self.assertNotIn("tepat 30 detik",view["text"])

    def test_category_labels_and_legacy_keys(self):
        _, kb = catalog.categories()
        labels = {row[0].callback_data: row[0].text for row in kb.inline_keyboard}
        for c in bot.APP_DATA["categories"]:
            slug = bot._category_slug(c["name"])
            icon = bot.category_icon(slug)
            self.assertNotEqual(icon, "📁")
            self.assertEqual(labels["v2:" + slug], f"{icon} {c['label']['id']} · {len(c['repos'])}")
            text, _ = catalog.render(slug, {})
            self.assertIn(f"{icon} {html.escape(c['label']['id'])}", text)
            self.assertEqual(bot.CATEGORY_REPOS[slug]["name"], c["label"]["id"])
            for term in [c["name"], *c["label"].values()]:
                self.assertTrue(catalog.search(term))
        state = {}
        catalog.render("random", state)
        self.assertEqual(state, {})

    def test_navigation(self):
        state = {}
        _, kb = catalog.render("video-animation:2", state)
        action = callbacks(kb)[0]
        _, detail = catalog.render(action[3:], state)
        self.assertIn("v2:video-animation:2", callbacks(detail))
        _, detail = catalog.render(callbacks(detail)[0][3:], state)
        self.assertTrue(state["saved"])
        catalog.render(callbacks(detail)[0][3:], state)
        self.assertFalse(state["saved"])


class BotCallbackTests(IsolatedAsyncioTestCase):
    async def test_gate_and_menu_edit(self):
        user = SimpleNamespace(id=99, username="demo")
        query = SimpleNamespace(message=True, data="v2:tutorial", answer=AsyncMock(),
                                edit_message_text=AsyncMock())
        update = SimpleNamespace(effective_user=user, callback_query=query)
        ctx = SimpleNamespace(user_data={})
        with patch.object(bot, "get_unlock_status", new=AsyncMock(return_value={"is_unlocked":True})):
            await bot.cb_menu_router(update, ctx)
        self.assertIn("Tutorial", query.edit_message_text.call_args.args[0])
        query.data = "v2:saved"
        with patch.object(bot, "get_unlock_status", new=AsyncMock(return_value={
            "is_unlocked":False, "ever_unlocked":False,
        })), patch.object(bot, "build_quiz_prompt", new=AsyncMock(return_value=("gate", None))), \
                patch.object(bot, "catalog_screen", new=AsyncMock()) as render:
            await bot.cb_menu_router(update, ctx)
            render.assert_not_awaited()
        self.assertEqual(query.edit_message_text.call_args.args[0], "gate")
