"""Katalog Telegram. Fungsi tampilan ini juga dipakai simulator lokal."""
import hashlib
import html
import random
import re

from telegram import InlineKeyboardButton as Button, InlineKeyboardMarkup as Keyboard

CATEGORY_ICONS = {
    "video-animation": "🎬",
    "design": "🎨",
    "games-building": "🎮",
    "bug-bounty": "🛡️",
    "development": "💻",
    "ai-agent-mcp": "🤖",
    "dokumen": "📄",
    "marketing": "📣",
    "riset-data": "📊",
    "tool": "⚙️",
    "make-fun": "🚀",
}

THEME_ICONS = {
    "katalog": "📷", "dipakai": "🖐️", "iklan": "📣",
    "deskripsi": "📝", "live": "🎙️", "chat": "💬",
    "kamera": "🎥", "poster": "✨", "suasana": "🌿",
    "try-on": "👕", "unboxing": "📦", "solusi": "💡", "rutinitas": "🌅",
    "tanya-jawab": "💬", "asmr": "🎧", "perbandingan": "⚖️", "beauty": "💄",
}
MENU_ICONS = {
    "new": "✨", "popular": "🔥", "tutorial": "📚", "market": "🛍️",
    "saved": "❤️", "results": "🔎",
}


def theme_label(theme):
    return THEME_ICONS.get(theme["slug"], "🎬") + " " + theme["title"]["id"]


def group_label(group):
    icon = {"image": "📷", "text": "📝", "video": "🎬"}.get(group.get("kind"), "🛍️")
    return icon + " " + group["title"]["id"]


PAGE = 6
HOME = Button("🏠 Beranda", callback_data="menu:main")


def category_icon(key):
    return CATEGORY_ICONS.get(key, "📁")


def item_icon(item):
    return {"Tutorial": "📚", "Marketplace": "🛍️"}.get(item["type"]) or category_icon(item.get("group_key"))


def button(text, route):
    return Button(text, callback_data="v2:" + route)


def norm(value):
    return re.sub(r"[-_/.,\s]+", " ", value.lower()).strip()


def label(item):
    return item.get("name") or item["title"]["id"]


def rank(item, query):
    name = norm(item["theme"]["title"]["id"] if "theme" in item else label(item))
    words = [word for word in query.split()
             if word not in {"bikin", "buat", "membuat", "untuk", "cara", "mau", "cari", "jadi", "menjadi", "how", "to", "make", "a", "the"}]
    tags = [norm(tag) for tag in item.get("tags", [])]
    keys = norm(" ".join([item.get("author", ""), item.get("category", ""), *item.get("aliases", []), item["type"],
                          *tags, *item.get("examples", [])]))
    text = [value for key in ("desc", "details", "summary", "title", "focus", "whenToUse")
            for value in item.get(key, {}).values()]
    for examples in item.get("useCases", {}).values():
        text.extend(examples)
    body = norm(" ".join(text))
    phrase = len(words) > 1 and " ".join(words) in body
    score = 20 if name == query else (4 if phrase else 0)
    for word in words or [query]:
        if word in tags:
            score += 7
        elif word in name:
            score += 5
        elif word in keys:
            score += 3
        elif word in body:
            score += 1
        else:
            return 0
    return score


def video_prompt(group, theme, frame, seconds):
    intro = group["intro"]["id"].format(seconds=seconds, ratio=frame["value"])
    if "prompt" in theme:
        return intro + "\n\n" + theme["prompt"]["id"]
    scene = theme["short"] if seconds < 15 else theme["scene"]
    audio = group["sound"] if theme.get("soundOnly") or seconds < 8 else group["shortSpeech"] if seconds < 15 else group["speech"]
    sections = (group["character"], group["product"], scene, audio, group["continuity"])
    return "\n\n".join([intro, *(section["id"] for section in sections)])


class Catalog:
    def __init__(self, data, tutorial_html, repo_url, shop_url):
        self.data = data
        self.tutorial_html = tutorial_html
        self.repo_url = repo_url
        self.shop_url = shop_url
        self.groups = {}
        self.resources = []
        self.items = {}
        for cat in data["categories"]:
            key = re.sub("[^a-z0-9]+", "-", cat["name"].lower()).strip("-")
            self.groups[key] = dict(cat, name=cat["label"]["id"])
            self.resources.extend(dict(r, id=r["name"], category=cat["label"]["id"], group_key=key,
                                       aliases=[cat["name"], cat["label"]["en"]])
                                  for r in cat["repos"])
        for item in self.resources + data["tutorials"] + data["marketplaces"]:
            # Identitas tombol stabil saat katalog diurutkan ulang.
            token = hashlib.sha256(item["id"].encode()).hexdigest()[:12]
            if token in self.items:
                raise ValueError("ID katalog duplikat")
            self.items[token] = dict(item, token=token)

        # Tema di Terbaru dibuka langsung di editor prompt, tanpa mengubah Acak dan Favorit.
        self.latest_items = self.items.copy()
        self.prompt_labels = {}
        for group in data.get("promptGroups", []):
            for theme in group["themes"]:
                item_id = f"prompt:{group['slug']}:{theme['slug']}"
                token = hashlib.sha256(item_id.encode()).hexdigest()[:12]
                if token in self.latest_items:
                    raise ValueError("ID katalog duplikat")
                self.prompt_labels[item_id] = group["title"]["id"] + " · " + theme["title"]["id"]
                self.latest_items[token] = dict(id=item_id, type="Prompt AI", token=token,
                    name=theme_label(theme), title=theme["title"], summary=theme["summary"],
                    aliases=list(group["title"].values()), tags=group.get("tags", []) + theme.get("tags", []),
                    added=theme.get("added", ""), group=group, theme=theme)
        self.newest = sorted(self.latest_items, key=lambda key: self.latest_items[key].get("added", ""), reverse=True)

    def search(self, text):
        query = norm(text[:120])
        if not query:
            return []
        hits = [(rank(item, query), key) for key, item in self.latest_items.items()]
        return [key for score, key in sorted(hits, key=lambda h: -h[0]) if score]

    def categories(self):
        rows = []
        for group in self.data["groups"]:
            for key, cat in self.groups.items():
                if cat["group"] == group:
                    rows.append([button(f"{category_icon(key)} {cat['name']} · {len(cat['repos'])}", key)])
        rows.append([HOME])
        return "🧰 <b>Skill &amp; Tool</b>\n\nPilih bidang untuk melihat isinya.", Keyboard(rows)

    def detail(self, item, state, origin):
        token = item["token"]
        title = html.escape(label(item))
        icon = item_icon(item)
        text = f"{icon} <b>{title}</b>\n"
        rows = []
        if item["type"] == "Tutorial":
            text += "\n" + self.tutorial_html(item["body"]["id"])
        else:
            if item["type"] == "Marketplace":
                text += html.escape(item["focus"]["id"]) + "\n\n" + html.escape(item["desc"]["id"])
                for key, name in (("fee", "Biaya"), ("payout", "Pencairan")):
                    text += f"\n\n<b>{name}</b>\n" + html.escape(item[key]["id"])
                url = self.shop_url(item["id"])
            else:
                text += html.escape(item["category"] + " · " + item["type"]) + "\n\n"
                text += html.escape(item["desc"]["id"])
                if item.get("details"):
                    text += "\n\n" + html.escape(item["details"]["id"])
                if item.get("creatorX"):
                    creator_url = html.escape(item["creatorX"], quote=True)
                    text += f'\n<a href="{creator_url}">Follow kreator di X</a>'
                if (item.get("documentation") or "").endswith("/SKILL.md"):
                    url = html.escape(item["documentation"], quote=True)
                    text += f'\n<a href="{url}">Baca SKILL.md</a>'
                if item.get("whenToUse"):
                    text += "\n\n<b>Kapan dipakai?</b>\n" + html.escape(item["whenToUse"]["id"])
                meta = []
                if item.get("author"):
                    meta.append(item["author"].lstrip("@"))
                if item.get("stars"):
                    meta.append(f"⭐ {item['stars']:,}")
                if item.get("license"):
                    meta.append("Cek lisensi di sumber" if item["license"] == "NOASSERTION" else item["license"])
                text += "\n\n" + html.escape(" · ".join(meta))
                skills = [skill for skill in item.get("examples", []) if skill != item["name"]]
                if skills:
                    text += "\nSkill di dalamnya · " + html.escape(", ".join(skills[:5]))
                url = self.repo_url(item["id"])
            action = "Buka Marketplace" if item["type"] == "Marketplace" else "Buka Repository"
            rows.append([Button(action + " ↗", url=url)])
        saved = token in state.get("saved", [])
        rows.append([button("♥ Hapus dari favorit" if saved else "♡ Simpan ke favorit",
                            f"{'remove' if saved else 'save'}:{token}:{origin}")])
        if item.get("url") and item["type"] != "Tutorial":
            rows.append([button("Lapor link rusak", f"feedback:link:{token}")])
        if origin == "random":
            rows.append([button("🎲 Acak lagi", "random")])
            rows.append([HOME])
        else:
            rows.append([button("‹ Kembali", origin), HOME])
        return text, Keyboard(rows)

    def collection(self, name, state):
        items = list(self.items.values())
        if name in self.groups:
            return self.groups[name]["name"], [x["token"] for x in items if x.get("group_key") == name]
        if name in ("saved", "results"):
            titles = {"saved": "Favorit", "results": "Hasil pencarian"}
            index = self.latest_items if name == "results" else self.items
            return titles[name], [k for k in state.get(name, []) if k in index]
        if name in ("tutorial", "market"):
            kind = "Tutorial" if name == "tutorial" else "Marketplace"
            return ("Market AI" if name == "market" else kind), [x["token"] for x in items if x["type"] == kind]
        if name == "popular":
            tokens = {x["id"]: x["token"] for x in items if "category" in x}
            return "Terpopuler 7 Hari", [tokens[r["repo_name"]] for r in (state.get("weekly") or [])
                                          if r["repo_name"] in tokens]
        return "Baru ditambahkan", self.newest

    def prompts(self, route):
        groups = self.data["promptGroups"]
        if route == "prompts":
            rows = [[button(group_label(group), "ugc:" + group["slug"])] for group in groups]
            return ("💬 <b>Prompt AI</b>\n\nPilih kategori untuk melihat tema prompt yang tersedia.",
                    Keyboard(rows + [[HOME]]))

        _, slug, *options = route.split(":")
        group = next((g for g in groups if g["slug"] == slug), None)
        if not group:
            return self.prompts("prompts")
        root = "ugc:" + slug
        themes = group["themes"]
        theme = next((t for t in themes if options and t["slug"] == options[0]), None)
        if not theme:
            rows = [[button(theme_label(t), root + ":" + t["slug"])] for t in themes]
            rows.append([button("‹ Kategori", "prompt-categories"), HOME])
            return (f'<b>{html.escape(group_label(group))}</b> · {len(themes)} tema\n\n'
                    + (group["hint"]["id"] if "hint" in group else "Pilih tema, lalu atur rasio dan durasi videomu."), Keyboard(rows))

        path = root + ":" + theme["slug"]
        return self.prompt_detail(group, theme, options[1:], path, button("‹ Pilih tema", root))

    def opened_prompt(self, route):
        """Resolve initial theme opens. Settings and keypad callbacks do not count."""
        parts = route.split(":")
        if len(parts) != 3:
            return None
        kind, first, second = parts
        if kind == "ugc":
            item_id = f"prompt:{first}:{second}"
            return item_id if item_id in self.prompt_labels else None
        if kind in ("fresh", "found") and re.fullmatch(r"[1-9][0-9]{0,5}", second):
            item_id = self.latest_items.get(first, {}).get("id")
            return item_id if item_id in self.prompt_labels else None
        return None

    def prompt_detail(self, group, theme, options, path, back):
        if "ratios" not in group:
            prompt = group["intro"]["id"] + "\n\n" + theme["prompt"]["id"]
            text = (f'<b>{html.escape(theme_label(theme))}</b>\n\n{html.escape(group["hint"]["id"])}\n\n'
                    f'<pre>{html.escape(prompt)}</pre>')
            return text, Keyboard([[back, HOME]])

        ratio = 1 if options[:1] == ["h"] else 0
        fmt = "h" if ratio else "v"
        digits = options[1] if len(options)>1 else str(group["duration"])
        if not re.fullmatch(r"[1-9][0-9]{0,8}", digits):
            digits = str(group["duration"])
        seconds = int(digits)
        title = html.escape(theme_label(theme))
        current = f"{path}:{fmt}:{seconds}"
        if len(options)==3 and options[2].startswith("k"):
            number = options[2][1:]
            if not re.fullmatch(r"[1-9][0-9]{0,8}", number):
                number = ""

            def digit(n):
                value = (number + str(n)).lstrip("0")[:9]
                return button(str(n), current + ":k" + value)

            rows = [[digit(n), digit(n+1), digit(n+2)] for n in (1,4,7)]
            rows.append([button("Hapus", current + ":k"), digit(0), button("⌫", current + ":k" + number[:-1])])
            if number:
                rows.append([button(f"Pakai {number} detik", f"{path}:{fmt}:{number}")])
            rows.append([button("‹ Batal", current)])
            return (f"<b>{title}</b>\n\nPilih angka untuk memasukkan durasi.\n"
                    f"Durasi video · <b>{number or '–'} detik</b>", Keyboard(rows))

        frame = group["ratios"][ratio]
        instructions = (group["hint"]["id"] if "hint" in group else
                        "Salin prompt ini ke AI pembuat video, lalu lampirkan foto karakter dan foto produk.")
        prompt = video_prompt(group, theme, frame, seconds)
        text = (f'<b>{title}</b> · {frame["value"]} · {seconds} detik\n\n'
                f'{html.escape(instructions)}\n\n'
                f'<pre>{html.escape(prompt)}</pre>')
        rows = [[button(("✓ " if i==ratio else "") + r["label"]["id"] + " " + r["value"],
                        f"{path}:{code}:{seconds}") for i,(code,r) in enumerate(zip(("v","h"),group["ratios"]))],
                [button(("✓ " if n==seconds else "") + str(n) + " dtk", f"{path}:{fmt}:{n}")
                 for n in group["presets"]],
                [button("Atur durasi sendiri", current + ":k")],
                [back, HOME]]
        return text, Keyboard(rows)

    def render(self, route, state, search=None):
        """Kembalikan isi pesan dan keyboard, simpan hanya ID dalam status pengguna."""
        if search is not None:
            state["results"] = self.search(search)
            route = "results"
        if route == "feedback":
            return (
                "💬 <b>Masukan</b>\n\n"
                "Sampaikan kritik atau saran tentang Belajar AI. Untuk link rusak, laporkan dari detail item.",
                Keyboard([
                    [Button("🔎 Cari di katalog", callback_data="menu:cari"), button("🛍️ Market AI", "market")],
                    [button("Tulis kritik atau saran", "feedback:suggestion")],
                    [HOME],
                ]),
            )
        if route == "categories":
            return self.categories()
        if route == "prompt-categories":
            return self.prompts("prompts")
        if route == "prompts" or route.startswith("ugc:"):
            return self.prompts(route)
        if route.startswith(("fresh:", "found:")) and route.count(":") >= 2:
            source, token, page, *options = route.split(":")
            item = self.latest_items.get(token)
            if not item or "theme" not in item or not re.fullmatch(r"[1-9][0-9]{0,5}", page):
                return self.render("new", state)
            back = button("‹ Hasil pencarian", f"results:{page}") if source == "found" else button("‹ Terbaru", f"new:{page}")
            return self.prompt_detail(item["group"], item["theme"], options,
                                      f"{source}:{token}:{page}", back)
        if route == "random":
            route = f"open:{random.choice(list(self.items))}:random"
        parts = route.split(":", 2)
        name = parts[0]
        if name in ("open", "save", "remove") and len(parts) == 3:
            _, token, origin = parts
            if token not in self.items:
                return self.categories()
            if name in ("save", "remove"):
                saved = [k for k in state.get("saved", []) if k != token and k in self.items]
                if name == "save":
                    saved.insert(0, token)
                state["saved"] = saved
            return self.detail(self.items[token], state, origin)
        if name not in self.groups and name not in {"saved", "results", "tutorial", "market", "popular", "new"}:
            return self.categories()
        title, keys = self.collection(name, state)
        pages = max(1, (len(keys) + PAGE - 1) // PAGE)
        page = min(pages, int(parts[1])) if len(parts) > 1 and parts[1].isdecimal() else 1
        page = max(1, page)
        if name in self.groups:
            title = f"{category_icon(name)} {title}"
        elif name in MENU_ICONS:
            title = f"{MENU_ICONS[name]} {title}"
        text = f"<b>{html.escape(title)}</b> · {len(keys)}"
        if pages > 1:
            text += f"\nHalaman {page} dari {pages}"
        rows = []
        if name == "popular" and not keys:
            text += ("\n\nPeringkat belum bisa dimuat." if state.get("weekly") is None
                     else "\n\nBelum ada klik sumber dalam 7 hari terakhir.")
        elif not keys:
            text += ("\n\nKetuk ♡ pada detail untuk menyimpan favorit." if name == "saved"
                     else "\n\nCoba kata lain, misalnya Excel atau Muse.")
        for key in keys[(page-1)*PAGE:page*PAGE]:
            item = self.latest_items[key]
            if "theme" in item:
                source = "found" if name == "results" else "fresh"
                rows.append([button(label(item) + " · Prompt AI", f"{source}:{key}:{page}")])
                continue
            suffix = " · " + item["type"] if name in ("results", "saved", "new") else ""
            if name == "popular":
                count = next(r["clicks"] for r in state["weekly"] if r["repo_name"] == item["id"])
                suffix = f" · {count:,} klik".replace(",", ".")
            icon = item_icon(item)
            rows.append([button(f"{icon} {label(item)}{suffix}", f"open:{key}:{name}:{page}")])
        nav = []
        if page > 1:
            nav.append(button("‹ Sebelumnya", f"{name}:{page-1}"))
        if page < pages:
            nav.append(button("Selanjutnya ›", f"{name}:{page+1}"))
        if nav:
            rows.append(nav)
        if name == "results":
            rows.append([Button("🔎 Cari lagi", callback_data="menu:cari"), HOME])
        elif name in self.groups:
            rows.append([button("‹ Kategori", "categories"), HOME])
        else:
            rows.append([HOME])
        return text, Keyboard(rows)
