# Belajar AI — Telegram Bot (@BelajarAI_SkyBOT)

Bot Telegram untuk katalog **482 skill AI** (11 repo GitHub per kategori) +
daftar tutorial AI, dengan gating kuis 1 soal (tebak brand dari 4 link
affiliate Shopee, rotasi) untuk unlock 24 jam.

**Arsitektur produksi: Vercel serverless (webhook) + Neon Postgres** — sama
seperti SkyBOT Mint. Tidak ada versi web / Mini App di repo ini (baru nanti
kalau sudah rame).

```text
Telegram --webhook--> Vercel api/index.py --asyncpg--> Neon Postgres
   (POST /api/telegram/webhook,        (pool per instance,
    secret header)                      statement_cache_size=0)
                                       |
                                  GitHub raw (SKILL.md,
                                  index.json, tutorials.json)
```

Mode **polling lokal** tetap didukung (`python bot.py`) untuk development —
DB-nya tetap Neon Postgres yang sama (bukan SQLite lagi).

## File

| File | Isi |
|---|---|
| `bot.py` | Semua logika bot: handler, kuis Shopee, fetch skill GitHub, DB layer Postgres (`init_db_pg`, `get_pool`) |
| `api/index.py` | Vercel serverless function: verifikasi secret webhook + proses update via PTB (loop permanen per instance) |
| `vercel.json` | `maxDuration: 30`, rewrite `/api/telegram/webhook` -> `/api/index.py` |
| `requirements.txt` | `python-telegram-bot==21.11.1`, `aiohttp==3.14.5`, `asyncpg==0.30.0`, `python-dotenv==1.2.4` |
| `test_db_pg.py` | 13 test DB Postgres: rotasi kuis, salah-pertahankan-soal, unlock 24 jam, expired, tanpa lockout |
| `test_webhook.py` | 6 test webhook lokal: health, secret 403, JSON 400, /start end-to-end sampai DB, warm instance |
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
| `UNLOCK_HOURS` | Lama unlock per jawaban benar (default `24`) |
| `CACHE_TTL_SECONDS` | TTL cache skill GitHub (default `3600`) |

Lokal: salin `.env.example` ke `.env.local` dan isi. Di Vercel: isi di
Project → Settings → Environment Variables. **Jangan pernah commit
`.env.local` / `.env`.**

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

## Deploy ke Vercel (langkah berikutnya, belum dilakukan)

1. Import repo ini sebagai proyek Vercel (Python).
2. Isi env var di atas (Production).
3. Deploy, catat URL (`https://<project>.vercel.app`).
4. Set webhook Telegram: `POST /api/admin/...` atau via Bot API
   `setWebhook` ke `https://<project>.vercel.app/api/telegram/webhook`
   dengan `secret_token` = `TELEGRAM_WEBHOOK_SECRET`.

## Catatan jujur — gating Shopee

Klik link affiliate Shopee **TIDAK BISA** diverifikasi server-side tanpa
integrasi API / webhook resmi Shopee Affiliate. Bot ini **tidak
memverifikasi klik** — yang diverifikasi adalah **jawaban kuis brand-nya**.
Jawaban benar = unlock 24 jam; jawaban salah = soal & link yang sama
diulang (disuruh klik link dan baca nama brandnya). User tidak pernah
dikunci permanen.

## Batasan yang diketahui

- TCP 5432 ke Neon **diblokir egress proxy VM ini** (semua TCP dialihkan
  ke proxy HTTP 198.19.0.1:3128) — karena itu koneksi asyncpg langsung ke
  Neon tidak bisa dites dari VM ini; verifikasi Neon dilakukan lewat
  SQL-over-HTTP API (`/sql`) + Postgres lokal untuk jalur asyncpg.
  Di Vercel, TCP langsung ke Neon jalan normal.
- Cache skill di Vercel memakai `/tmp/bot-cache` (filesystem hanya `/tmp`
  yang bisa ditulis); kalau cache gagal ditulis, fetch tetap jalan.
