"""Statistik preview tersimpan di perangkat ini, terpisah dari basis data produksi."""
from contextlib import closing
import sqlite3
import time
from pathlib import Path

import bot

DB = Path(__file__).with_name("preview-clicks.db")
WEEK = 7 * 24 * 3600
NAMES = {
    "prompt_menu": {"prompts": "Prompt AI"},
    "prompt_theme": bot.CATALOG.prompt_labels,
    "click": {r["name"]: r["name"] for r in bot.REPO_INDEX},
    "tutorial": {t["id"]: t["title"] for t in bot.TUTORIALS},
    "marketplace": {m["id"]: m["name"] for m in bot.SKILL_MARKETPLACES},
}


def connect():
    db = sqlite3.connect(DB)
    db.execute("""CREATE TABLE IF NOT EXISTS clicks (
        kind TEXT NOT NULL, name TEXT NOT NULL, source TEXT NOT NULL, created REAL NOT NULL
    )""")
    return db


def record(kind, name, source):
    if name not in NAMES[kind] or source not in ("bot", "miniapp", "web"):
        return
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        db.execute("""INSERT INTO clicks SELECT ?, ?, ?, ?
            WHERE NOT EXISTS (SELECT 1 FROM clicks WHERE kind=? AND name=? AND created>?
            AND (kind NOT IN ('prompt_menu', 'prompt_theme') OR source=?))""",
            (kind, name, source, now, kind, name, now - 1, source))


def summary(kind):
    now = time.time()
    split = dict(bot=0, web=0, miniapp=0)
    with closing(connect()) as db:
        rows = db.execute("""SELECT name, COUNT(*), SUM(created >= ?)
            FROM clicks WHERE kind=? AND created<=? GROUP BY name ORDER BY name""",
            (now - WEEK, kind, now)).fetchall()
        for source, count in db.execute("SELECT source, COUNT(*) FROM clicks WHERE kind=? AND created<=? GROUP BY source", (kind, now)):
            split[source] = count

    def ranking(index):
        result = []
        for row in sorted(rows, key=lambda r: -r[index]):
            name = row[0]
            if not row[index] or name not in NAMES[kind]:
                continue
            item = {"repo_name": name} if kind == "click" else {"id": name, "label": NAMES[kind][name]}
            result.append(dict(item, clicks=row[index]))
        return result[:10]

    return {"total_clicks": sum(split.values()), "clicks_7d": sum(r[2] for r in rows),
            "all": ranking(1), "week": ranking(2), "source_split": split}


def dashboard():
    stats = summary("click")
    stats["top"] = stats.pop("all")
    stats["top_week"] = stats.pop("week")
    stats["tutorials"] = summary("tutorial")
    stats["prompts"] = summary("prompt_menu")
    stats["prompt_themes"] = summary("prompt_theme")
    stats["marketplaces"] = summary("marketplace")
    return stats
