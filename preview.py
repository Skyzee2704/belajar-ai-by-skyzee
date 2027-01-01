"""Peluncur lokal. Tidak membuat koneksi Telegram, Privy, atau Postgres."""
import json
import os
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
from threading import Thread

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
import bot
from api import index as admin
import preview_stats
from urllib.parse import urlsplit, parse_qs, unquote

ROOT = Path(__file__).resolve().parent


def screen(payload):
    action = str(payload.get("action", "menu:main"))
    state = payload.get("state") or {}
    state = {key: [i for i in state.get(key, []) if i in (bot.CATALOG.latest_items if key == "results" else bot.CATALOG.items)][:120]
             for key in ("saved", "results")}
    if action == "menu:main":
        text, kb = bot.build_main_menu_text(timedelta(hours=1)), bot.build_main_menu_keyboard()
    elif action == "menu:status":
        text, kb = "⏱ <b>Akses aktif</b>\nSimulasi lokal · 1 jam", bot.build_main_menu_keyboard()
    elif action == "menu:cari":
        text, kb = bot.SEARCH_PROMPT, bot.build_search_prompt_keyboard()
    elif action == "search":
        text, kb = bot.CATALOG.render("results", state, str(payload.get("query", "")))
    elif action.startswith("v2:") and len(action.encode()) <= 64:
        route = action[3:]
        if route.split(":")[0] == "popular":
            text, kb = bot.CATALOG.render(route, {"weekly": preview_stats.summary("click")["week"]})
        else:
            text, kb = bot.CATALOG.render(route, state)
            if route == "prompts":
                preview_stats.record("prompt_menu", "prompts", "bot")
            elif theme_id := bot.CATALOG.opened_prompt(route):
                preview_stats.record("prompt_theme", theme_id, "bot")
            if route.startswith("open:"):
                item = bot.CATALOG.items.get(route.split(":")[1], {})
                if item.get("type") == "Tutorial":
                    preview_stats.record("tutorial", item["id"], "bot")
    else:
        raise ValueError("Aksi tidak dikenal")
    rows = []
    for row in kb.inline_keyboard:
        buttons = []
        for btn in row:
            if btn.web_app:
                url = "/?tg=1"
            elif btn.url:
                url = btn.url.removeprefix(bot.APP_BASE_URL)
            else:
                url = None
            buttons.append({"label": btn.text, "action": btn.callback_data, "url": url})
        rows.append(buttons)
    return {"text": text, "rows": rows, "state": state, "search": action == "menu:cari"}


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, content_type="application/json"):
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path
        params = parse_qs(url.query)
        if path in ("/api/public/stats", "/api/stats"):
            return self.reply(json.dumps({
                "ok": True, "service": "belajar-ai", **admin._catalog_public_stats(),
                "total_users": None, "updated_at": datetime.now(timezone.utc).isoformat(),
            }))
        if path == "/api/popular":
            return self.reply(json.dumps({"ok": True, "top_week": preview_stats.summary("click")["week"]}))
        if path == "/admin/login":
            return self.reply(admin._admin_login_html(), "text/html")
        if path == "/admin/feedback":
            return self.reply(admin._admin_feedback_page_html([], preview=True), "text/html")
        if path in ("/admin", "/admin/member", "/admin/broadcast", "/admin/stats"):
            tab = path.split("/")[-1] if path != "/admin" else "member"
            page = admin._admin_spa_html([], preview_stats.dashboard(), initial_tab=tab, preview=True)
            return self.reply(page, "text/html")
        if path.startswith(("/r/", "/m/")):
            name = unquote(path[3:])
            kind = "click" if path.startswith("/r/") else "marketplace"
            item = (bot.find_repo_by_name(name) if kind == "click" else bot.find_marketplace_by_id(name))
            if not item:
                return self.send_error(404)
            preview_stats.record(kind, item["name" if kind == "click" else "id"], params.get("src", ["web"])[0])
            self.send_response(302)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Location", item["url"])
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            return
        self.send_error(404)

    def do_POST(self):
        url = urlsplit(self.path)
        if url.path == "/api/prompt-click":
            params = parse_qs(url.query, keep_blank_values=True)
            source = params.get("src", [""])[0]
            item = params.get("item", [""])[0]
            if source not in ("web", "miniapp") or ("item" in params and item not in bot.CATALOG.prompt_labels):
                return self.send_error(400)
            preview_stats.record("prompt_theme" if item else "prompt_menu", item or "prompts", source)
            return self.reply('{"ok":true}')
        if url.path.startswith("/t/"):
            preview_stats.record("tutorial", unquote(url.path[3:]), parse_qs(url.query).get("src", ["web"])[0])
            return self.reply('{"ok":true}')
        length = int(self.headers.get("Content-Length", "0"))
        if self.path != "/screen" or not 0 < length <= 16384:
            return self.send_error(400)
        try:
            data = screen(json.loads(self.rfile.read(length)))
        except (ValueError, TypeError, KeyError, AttributeError, IndexError):
            return self.send_error(400)
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        env = dict(os.environ, NEXT_PUBLIC_LOCAL_PREVIEW="1", NEXT_TELEMETRY_DISABLED="1",
                   LOCAL_BOT_PORT=str(server.server_port))
        try:
            subprocess.run(["node", "node_modules/next/dist/bin/next", "dev",
                            "--hostname", "127.0.0.1", "--port", "3010"], cwd=ROOT, env=env, check=True)
        finally:
            server.shutdown()
