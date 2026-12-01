# Skill AI & Repo GitHub Bermanfaat — @BelajarAI_SkyBOT

Bot Telegram (**Skill AI & Repo GitHub Bermanfaat**) untuk katalog **464 skill AI + 3 repo GitHub bermanfaat** (11 repo GitHub per
kategori, masing-masing dilengkapi `index.json`), dengan gating kuis 1 soal
(tebak brand dari 4 link affiliate Shopee, rotasi) untuk unlock **1 jam**
(`UNLOCK_HOURS`, default `1`).

**Arsitektur produksi: Vercel serverless (webhook) + Neon Postgres** — sama
seperti SkyBOT Mint. Tidak ada versi web / Mini App di repo ini (baru nanti
kalau sudah rame).

```text
Telegram --webhook--> Vercel api/index.py --asyncpg--> Neon Postgres
   (POST /api/telegram/webhook,        (pool per instance,
    secret header)                      statement_cache_size=0)
                                       |
                                  GitHub raw (SKILL.md,
                                   index.json per repo)
```

Mode **polling lokal** tetap didukung (`python bot.py`) untuk development —
DB-nya tetap Neon Postgres yang sama (bukan SQLite lagi).

## Fitur & Menu

- **Menu Utama (inline button)** setelah unlock. **Semua menu dalam 1 bubble
  (1 pesan)**: navigasi dilakukan dengan EDIT pesan yang sama
  (`edit_message_text`), bukan kirim pesan baru tiap pindah menu. Tiap sub-menu
  punya tombol **⬅️ Back**: dari daftar skill balik ke daftar kategori, dari
  daftar kategori / hasil cari balik ke menu utama.
  - **Kategori** (`menu:kategori`, juga bisa via `/kategori`): menampilkan 11
    tombol kategori (`cat:<id>:0`). Klik kategori -> daftar skill sebagai link
    GitHub (`https://github.com/<owner>/<repo>/blob/main/<path>`), dipaginasi
    20 skill per halaman (`Prev` / `Next` / `⬅️ Back` / `Menu Utama`).
    Label kategori game adalah **🎮 Game Development** (repo tetap
    `sky-game-dev-3d`); Skill Roblox terpadu (`roblox-production`) di-pin ke urutan teratas
    halaman 1 kategori ini supaya kelihatan.
  - **Cari Skill** (`menu:cari`): klik tombol -> pesan menu yang sama di-edit
    jadi prompt kata kunci. Ketik kata kunci (pesan teks biasa) -> hasil
    pencarian di-edit ke pesan prompt yang sama (tetap 1 bubble) sebagai link
    GitHub (maks. 25 hasil) + tombol **⬅️ Back** ke menu utama. Pesan teks
    biasa tanpa mengklik tombol **Cari Skill** diabaikan diam-diam.
  - **Status Akses** (`menu:status`, juga via `/status`): cek status unlock dan
    sisa waktu (di-edit ke pesan yang sama).
- `/start`: sambutan + menu utama (jika aktif) atau soal kuis Shopee (jika terkunci/expired).
- `/skill <nama>`: tampilkan ringkasan `SKILL.md` (hingga 4000 karakter) + link GitHub.
- Tidak ada `/tutorial` maupun `/cari` (tutorial akan ditambahkan nanti langsung inline di bot).

## File

| File | Isi |
|---|---|
| `bot.py` | Semua logika bot: handler, kuis Shopee, tombol Kategori (paginasi) & Cari Skill, fetch `index.json` & `SKILL.md` GitHub, DB layer Postgres (`init_db_pg`, `get_pool`) |
| `api/index.py` | Vercel serverless function: verifikasi secret webhook + proses update via PTB (loop permanen per instance) |
| `vercel.json` | `maxDuration: 30`, rewrite `/api/telegram/webhook` -> `/api/index.py` |
| `requirements.txt` | `python-telegram-bot==21.11.1`, `aiohttp==3.14.5`, `asyncpg==0.30.0`, `python-dotenv==1.2.4` |
| `test_db_pg.py` | Test DB Postgres: rotasi kuis, jawaban salah -> soal baru + link acak berbeda, unlock 1 jam, expired (~61 menit), tanpa lockout |
| `test_webhook.py` | Test webhook lokal + alur tombol inline (Cari Skill, Kategori + paginasi Prev/Next, gate user terkunci, navigasi 1 bubble via edit, label Game Development + pin Roblox, helper `normalize_index` & batas 4096 char) |
| `neon.ts` / `package.json` / `.neon` | Scaffolding Neon CLI (`neon init`) |
| `.env.example` | Template env var (tanpa nilai rahasia) |

## Env var

| Var | Keterangan |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Token BotFather |
| `TELEGRAM_WEBHOOK_SECRET` | Secret header `X-Telegram-Bot-Api-Secret-Token` (`openssl rand -hex 24`) |
| `DATABASE_URL` | Neon pooled connection string (`sslmode=require`) |
| `SHOPEE_LINKS` | `Brand\|https://...,Brand\|https://...` (4 brand) |
| `SKILLS_OWNER` | Owner repo skill GitHub (default `Skyzee2704`) |
| `UNLOCK_HOURS` | Lama unlock per jawaban benar (default `1`) |
| `CACHE_TTL_SECONDS` | TTL cache skill GitHub (default `3600`) |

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
- Cache skill di Vercel memakai `/tmp/bot-cache` (filesystem hanya `/tmp`
  yang bisa ditulis); kalau cache gagal ditulis, fetch tetap jalan.

### Repo Berguna

Menu **📦 Repo Berguna** (`menu:repos`) menampilkan Penthera, Claude Shorts Skills, dan AutoClip, lengkap dengan deskripsi Indonesia, nama author, dan tautan GitHub. Semua repo bermanfaat adalah karya orang lain (bukan karya Sky) — hanya tautan + deskripsi, tidak ada isinya yang disalin. Rencana copy 4 skill video ke repo `sky-video-shorts` DIBATALKAN 1 Des 2026 atas perintah Sky. Gate kuis dan navigasi satu bubble dengan **⬅️ Back** tetap berlaku.

### Lifecycle dan performa katalog

Webhook menjalankan `post_init` sekali setelah `initialize`, dengan lock untuk request cold start bersamaan. `post_init` mendaftarkan tepat empat command (`start`, `kategori`, `skill`, `status`) melalui `setMyCommands`. Pool asyncpg tetap satu per instance; cek akses menggunakan satu query untuk data user dan jumlah unlock. Snapshot `catalog.json` dibangun dari mapping dan 11 indeks yang sama: cold load langsung lokal, cache memori satu jam, lalu refresh remote paralel dengan fallback per kategori. `/start` dan tombol Kategori tidak mengambil indeks atau SKILL.md. `maxDuration` tetap 30 detik.

Diagnostik deploy: GET health menyertakan jumlah skill dan repo. POST autentik ke webhook dengan hanya `update_id` menjalankan no-op dan mengembalikan timing import Python, pembuatan Application, init Telegram, pool Neon, schema, dan `setMyCommands`. No-op ini tidak mengirim pesan Telegram dan tidak mengubah kuis atau akses user. Waktu boot infrastruktur Vercel di luar import Python tidak dapat dipisahkan dari jaringan hanya dengan pengukuran HTTP.
