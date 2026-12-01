# Skill AI & Repo GitHub Bermanfaat — @BelajarAI_SkyBOT

Bot Telegram (**Skill AI & Repo GitHub Bermanfaat**) untuk katalog **14 repo
GitHub dalam 5 kategori** (link + deskripsi saja, bukan isi repo), dengan
gating kuis 1 soal (tebak brand dari 4 link affiliate Shopee, rotasi) untuk
unlock **1 jam** (`UNLOCK_HOURS`, default `1`).

**Arsitektur produksi: Vercel serverless (webhook) + Neon Postgres** — sama
seperti SkyBOT Mint. Tidak ada versi web / Mini App di repo ini (baru nanti
kalau sudah rame).

```text
Telegram --webhook--> Vercel api/index.py --asyncpg--> Neon Postgres
   (POST /api/telegram/webhook,        (pool per instance,
    secret header)                      statement_cache_size=0)
```

Katalog repo dimuat lokal dari `original-repos-catalog.json` (ikut di-push ke
repo ini). Bot **tidak mengambil konten repo dari GitHub** — 11 repo skill
lama sudah dihapus dari GitHub, jadi tidak ada lagi `index.json` / `SKILL.md`
yang di-fetch.

Mode **polling lokal** tetap didukung (`python bot.py`) untuk development —
DB-nya tetap Neon Postgres yang sama (bukan SQLite lagi).

## Katalog — 5 kategori, 14 repo (link-only)

| Kategori | Repo | Isi |
|---|---|---|
| Bug Bounty (6) | Claude-BugHunter, hack-skills, skills (Trail of Bits), cybersecurity-skills, Agentic-Bug-Hunter, bugbountyrules | Repo original skill bug bounty & security orang lain |
| Animation (1) | claude-shorts-skills | Repo original skill animasi orang lain |
| Tool (3) | penthera, autoclip, humanizer | Tool bermanfaat orang lain |
| Games Building (2) | awesome-gamedev-agent-skills, img2threejs | Repo original skill game & aset 3D orang lain |
| Make Fun (2) | token-radar-01, makefun-getting-started | Repo make.fun milik Sky sendiri yang masih ada |

Semua repo di 4 kategori pertama adalah **karya orang lain — hanya tautan +
deskripsi, isinya tidak disalin**. Daftar lengkap + deskripsi ada di
`original-repos-catalog.json` (mesin) dan `ORIGINAL-REPOS-CATALOG.md`
(manusia). Repo baru ditambahkan Sky dengan mengedit file katalog itu lalu
push — bot langsung memakainya tanpa fetch.

## Fitur & Menu

- **Menu Utama (inline button)** setelah unlock. **Semua menu dalam 1 bubble
  (1 pesan)**: navigasi dilakukan dengan EDIT pesan yang sama
  (`edit_message_text`), bukan kirim pesan baru tiap pindah menu. Tiap sub-menu
  punya tombol **⬅️ Back**: dari daftar repo balik ke daftar kategori, dari
  daftar kategori / hasil cari balik ke menu utama.
  - **Kategori** (`menu:kategori`, juga bisa via `/kategori`): menampilkan 5
    tombol kategori (`cat:<id>:0`). Klik kategori -> daftar repo sebagai link
    GitHub (nama + author + deskripsi singkat) + tombol **⬅️ Back** /
    **Menu Utama**. Tidak ada paginasi (maks. 6 repo per kategori).
  - **Cari Repo** (`menu:cari`): klik tombol -> pesan menu yang sama di-edit
    jadi prompt kata kunci. Ketik kata kunci (pesan teks biasa) -> hasil
    pencarian di-edit ke pesan prompt yang sama (tetap 1 bubble) sebagai link
    GitHub (maks. 25 hasil) + tombol **⬅️ Back** ke menu utama. Pesan teks
    biasa tanpa mengklik tombol **Cari Repo** diabaikan diam-diam.
  - **Status Akses** (`menu:status`, juga via `/status`): cek status unlock dan
    sisa waktu (di-edit ke pesan yang sama).
  - **Tutorial** (`menu:tutorial`): daftar tutorial inline di bot (bukan link
    repo). Saat ini 2 tutorial: "Cara Membuat Akun Muse" (sudah terisi penuh
    — langkah Windscribe VPN + kode referral) dan "Cara Mendapatkan 3B Token
    Muse Gratis" (masih placeholder, rangkumannya belum dikirim Sky). Klik
    tutorial -> isi tampil inline di pesan yang sama + tombol **⬅️ Back** ke
    daftar tutorial. Versi file-nya ada di `tutorials/cara-membuat-akun-muse.md`.
- `/start`: sambutan + menu utama (jika aktif) atau soal kuis Shopee (jika terkunci/expired).
- `/skill <kata kunci>`: cari repo di katalog. Kalau cocok persis 1 nama repo,
  tampilkan kartu detail (author, kategori, lisensi, stars, deskripsi, jumlah
  skill Sky yang berasal dari repo itu + link GitHub). Kalau cocok beberapa,
  tampilkan daftar hasil sebagai link. Contoh: `/skill penthera`.
- Tidak ada command `/tutorial` maupun `/cari` (tutorial diakses lewat tombol di menu utama).

## File

| File | Isi |
|---|---|
| `bot.py` | Semua logika bot: handler, kuis Shopee, tombol Kategori & Cari Repo, menu Tutorial, DB layer Postgres (`init_db_pg`, `get_pool`) |
| `api/index.py` | Vercel serverless function: verifikasi secret webhook + proses update via PTB (loop permanen per instance); GET `/` = health (jumlah repo & kategori); GET/POST `/admin/<token-64-hex>` = halaman admin read-only (daftar user Neon) di balik path rahasia 256-bit + login password (hash PBKDF2 di kode, tanpa password plaintext) + rate limit 5x gagal -> kunci IP 15 menit |
| `original-repos-catalog.json` | Katalog repo (mesin): 5 kategori, 14 repo — nama, author, URL, deskripsi, lisensi, stars |
| `ORIGINAL-REPOS-CATALOG.md` | Katalog repo (manusia): daftar yang sama + deskripsi asli repo + skill Sky per repo |
| `tutorials/cara-membuat-akun-muse.md` | Tutorial "Cara Membuat Akun Muse" (versi file; isi yang sama tampil inline di bot) |
| `vercel.json` | `maxDuration: 30`, rewrite `/api/telegram/webhook` -> `/api/index.py`, rewrite `/admin/:token` -> `/api/index.py?admin_token=:token` (rewrite mengubah path yang dilihat fungsi menjadi path tujuan, jadi token diteruskan lewat query internal; URL browser tetap `/admin/<token>`) |
| `requirements.txt` | `python-telegram-bot==21.11.1`, `asyncpg==0.30.0`, `python-dotenv==1.2.4` |
| `test_db_pg.py` | Test DB Postgres: rotasi kuis, jawaban salah -> soal baru + link acak berbeda, unlock 1 jam, expired (~61 menit), tanpa lockout |
| `test_webhook.py` | Test webhook lokal + alur tombol inline (Cari Repo, Kategori 5 kategori, gate user terkunci, navigasi 1 bubble via edit, menu Tutorial, `/skill` cari repo, batas 4096 char) |
| `neon.ts` / `package.json` / `.neon` | Scaffolding Neon CLI (`neon init`) |
| `.env.example` | Template env var (tanpa nilai rahasia) |

## Env var

| Var | Keterangan |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Token BotFather |
| `TELEGRAM_WEBHOOK_SECRET` | Secret header `X-Telegram-Bot-Api-Secret-Token` (`openssl rand -hex 24`) |
| `DATABASE_URL` | Neon pooled connection string (`sslmode=require`) |
| `SHOPEE_LINKS` | `Brand\|https://...,Brand\|https://...` (4 brand) |
| `UNLOCK_HOURS` | Lama unlock per jawaban benar (default `1`) |

Lokal: salin `.env.example` ke `.env.local` dan isi. Di Vercel: isi di
Project → Settings → Environment Variables. **Jangan pernah commit
`.env.local` / `.env`.**

> **Catatan Vercel:** Environment variable produksi di Vercel sebelumnya
> diset `UNLOCK_HOURS=24`. Owner perlu mengubah `UNLOCK_HOURS` menjadi `1` di
> dashboard Vercel (Project → Settings → Environment Variables) lalu redeploy
> agar produksi memakai durasi unlock 1 jam.

## Jalankan lokal (polling)

```bash
python3 -m venv venv && venv/bin/pip install -r requirements.txt
venv/bin/python bot.py
```

## Test

```bash
# Butuh Postgres (lokal atau Neon). DATABASE_URL default test = Postgres lokal 127.0.0.1:5433
venv/bin/python test_db_pg.py
venv/bin/python test_webhook.py
```

## Deploy ke Vercel

1. Import repo ini sebagai proyek Vercel (Python).
2. Isi env var di atas (Production), pastikan `UNLOCK_HOURS=1`.
3. Deploy, catat URL (`https://<project>.vercel.app`).
4. Set webhook Telegram via Bot API `setWebhook` ke
   `https://<project>.vercel.app/api/telegram/webhook` dengan
   `secret_token` = `TELEGRAM_WEBHOOK_SECRET`.

## Catatan jujur — gating Shopee

Klik link affiliate Shopee **TIDAK BISA** diverifikasi server-side tanpa
integrasi API / webhook resmi Shopee Affiliate. Bot ini **tidak
memverifikasi klik** — yang diverifikasi adalah **jawaban kuis brand-nya**.
- **Jawaban benar** = unlock **1 jam** (default `UNLOCK_HOURS=1`). Soal baru
  berikutnya (setelah expired) memakai rotasi round-robin 4 link affiliate.
- **Jawaban salah** = soal lama dihapus dan bot langsung menerbitkan **soal
  baru dengan link Shopee acak yang BERBEDA** (tidak pernah link yang sama
  berturut-turut, mencegah tebak-tebakan eliminasi pada 1 link). Jawaban benar
  tidak pernah diungkap, dan user tidak pernah dikunci permanen.

## Batasan yang diketahui

- TCP 5432 ke Neon **diblokir egress proxy VM ini** (semua TCP dialihkan
  ke proxy HTTP 198.19.0.1:3128) — karena itu koneksi asyncpg langsung ke
  Neon tidak bisa dites dari VM ini; verifikasi Neon dilakukan lewat
  SQL-over-HTTP API (`/sql`) + Postgres lokal untuk jalur asyncpg.
  Di Vercel, TCP langsung ke Neon jalan normal.

### Lifecycle dan performa katalog

Webhook menjalankan `post_init` sekali setelah `initialize`, dengan lock untuk request cold start bersamaan. `post_init` mendaftarkan tepat empat command (`start`, `kategori`, `skill`, `status`) melalui `setMyCommands`. Pool asyncpg tetap satu per instance; cek akses menggunakan satu query untuk data user dan jumlah unlock. Katalog dimuat lokal dari `original-repos-catalog.json` saat import — cold start langsung melayani tanpa fetch jaringan. `/start` dan tombol Kategori tidak mengambil apa pun dari jaringan. `maxDuration` tetap 30 detik.

Diagnostik deploy: GET health menyertakan jumlah repo dan kategori katalog. POST autentik ke webhook dengan hanya `update_id` menjalankan no-op dan mengembalikan timing import Python, pembuatan Application, init Telegram, pool Neon, schema, dan `setMyCommands`. No-op ini tidak mengirim pesan Telegram dan tidak mengubah kuis atau akses user. Waktu boot infrastruktur Vercel di luar import Python tidak dapat dipisahkan dari jaringan hanya dengan pengukuran HTTP.
