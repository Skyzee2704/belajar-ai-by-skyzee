<div align="center">

<a href="https://www.belajar-ai.tech">
  <img src="./public/logo/BelajarAI.png" alt="Belajar AI oleh Skyzee" width="76" height="76" />
</a>

# Belajar AI oleh Skyzee

**Katalog AI terkurasi untuk belajar dan berkarya.**<br />
Temukan alat, skill agen, tutorial praktis, dan prompt siap salin di **Web App**, **Telegram Mini App**, dan **Bot Telegram**.

[English](./README.md) · **Bahasa Indonesia**

<p align="center">
  <a href="https://www.belajar-ai.tech"><strong>Web App</strong></a>
  &nbsp;·&nbsp;
  <a href="https://t.me/BelajarAI_SkyBOT"><strong>Bot Telegram</strong></a>
  &nbsp;·&nbsp;
  <a href="https://www.belajar-ai.tech/prompt-ai"><strong>Prompt AI</strong></a>
  &nbsp;·&nbsp;
  <a href="https://www.belajar-ai.tech/masukan"><strong>Masukan</strong></a>
</p>

<p align="center">
  <a href="https://www.belajar-ai.tech"><img src="https://img.shields.io/badge/Web_App-Live-ff7326?style=flat-square&logo=vercel&logoColor=white" alt="Web App Live" /></a>
  <a href="https://t.me/BelajarAI_SkyBOT"><img src="https://img.shields.io/badge/Telegram-@BelajarAI__SkyBOT-26A5E4?style=flat-square&logo=telegram&logoColor=white" alt="Telegram Bot" /></a>
  <img src="https://img.shields.io/badge/Next.js-16-000000?style=flat-square&logo=nextdotjs&logoColor=white" alt="Next.js 16" />
  <img src="https://img.shields.io/badge/Python-Serverless-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python Serverless" />
  <img src="https://img.shields.io/badge/Database-Neon_Postgres-00E599?style=flat-square&logo=postgresql&logoColor=0a0908" alt="Neon Postgres" />
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-PolyForm_Strict_1.0.0-d97706?style=flat-square" alt="PolyForm Strict 1.0.0" /></a>
</p>

</div>

<br />

<div align="center">
  <a href="https://www.belajar-ai.tech">
    <img src="./public/og-preview.png" alt="Pratinjau Belajar AI oleh Skyzee" width="100%" />
  </a>
</div>

<br />

## Ringkasan

**Belajar AI oleh Skyzee** menghubungkan **91 sumber dalam 11 kategori**, **41 tema prompt dalam 7 kategori**, **3 tutorial**, dan **8 marketplace** dalam satu katalog. Web dan Mini App dibuka dalam bahasa Indonesia dan mengingat pilihan jika kamu beralih ke bahasa Inggris.

> [!NOTE]
> Kode sumber tersedia untuk ditinjau sesuai ketentuan [PolyForm Strict License 1.0.0](./LICENSE).

---

## Tiga Platform, Satu Katalog

Ketiga platform memakai sumber data katalog yang sama. Web menggunakan login email, sedangkan Mini App dan bot menggunakan akun Telegram.

| Platform | Akses | Pengalaman utama |
| :--- | :--- | :--- |
| **Web App** | [www.belajar-ai.tech](https://www.belajar-ai.tech) | Katalog dwibahasa, pencarian, favorit, dan login email. |
| **Telegram Mini App** | [@BelajarAI_SkyBOT](https://t.me/BelajarAI_SkyBOT) | Katalog visual di dalam Telegram. Buka dari menu bot. |
| **Bot Telegram** | [@BelajarAI_SkyBOT](https://t.me/BelajarAI_SkyBOT) | Pencarian dan navigasi katalog lewat chat. Mulai dengan `/start`. |

---

## Fitur Utama

- **Katalog terkurasi** — Cari, saring, dan simpan sumber favorit. Tautan membuka sumber asli.
- **Prompt siap salin** — Gunakan prompt untuk produksi video, visual, riset, dan presentasi. UGC dan Film Pendek mendukung pilihan durasi dan rasio.
- **Tutorial dan marketplace** — Baca panduan di aplikasi dan bandingkan platform untuk menjual karya digital AI.
- **Akses katalog** — Jawab kuis singkat untuk membuka akses gratis. Aplikasi menampilkan status dan waktu akses.
- **Panel admin** — Lihat daftar pengguna, baca masukan, cek statistik klik per tema, dan siapkan broadcast Telegram.

---

## Katalog, Prompt & Tutorial

| Kategori katalog | Sumber |
| :--- | :--- |
| Keamanan Siber & Bug Bounty | 9 |
| Video, Animasi & Audio | 28 |
| Desain Grafis & UI/UX | 13 |
| Dokumen & Office | 5 |
| Pemasaran & SEO | 5 |
| Coding & Pengujian | 8 |
| Agen AI & MCP | 6 |
| Riset Tren & Data | 4 |
| Alat & Otomasi | 3 |
| Game & Grafis 3D | 8 |
| Proyek make.fun | 2 |

Data aktif ada di [`app/lib/data.json`](./app/lib/data.json). [Arsip katalog](./ORIGINAL-REPOS-CATALOG.md) mendokumentasikan susunan sebelumnya.

| Kategori Prompt AI | Tema |
| :--- | :--- |
| Video UGC Affiliate | 8 |
| Foto Produk | 3 |
| Naskah Jualan | 2 |
| Foto Jadi Video | 3 |
| Film Pendek AI | 7 |
| Riset & Analisis Dokumen | 9 |
| Presentasi & Infografik | 9 |

<details>
<summary><strong>Lihat daftar tutorial di aplikasi</strong></summary>

1. Cara Membuat Akun Muse
2. Cara Mendapatkan 3B Token Muse Gratis
3. Chrome DevTools Protocol Tanpa MCP

</details>

---

## Arsitektur Sistem

```mermaid
flowchart LR
    WEB["Web App"] --> NEXT["Next.js 16 · React 19"]
    MINI["Telegram Mini App"] --> NEXT
    TG["Telegram Bot"] -->|Webhook| API["Python · Vercel Functions"]
    NEXT --> API
    WEB -.-> PRIVY["Privy"]
    API --> DB[("Neon PostgreSQL")]
    API --> TGAPI["Telegram Bot API"]
```

### Teknologi

| Lapisan | Teknologi |
| :--- | :--- |
| Web / Mini App | Next.js 16, React 19, Privy |
| Backend / bot | Python, python-telegram-bot, Vercel Functions |
| Database | Neon PostgreSQL, asyncpg |

<details>
<summary><strong>Lihat struktur repositori</strong></summary>

| Path | Deskripsi |
| :--- | :--- |
| `app/` | Antarmuka Next.js dan data katalog bersama. |
| `api/index.py` | Endpoint web, Mini App, panel admin, dan webhook Telegram. |
| `bot.py`, `catalog_bot.py` | Logika bot, navigasi katalog, dan operasi database. |
| `public/`, `vercel.json` | Aset publik dan konfigurasi rute produksi. |
| `test_*.py`, `catalog.test.mjs` | Tes katalog, statistik, kuota masukan, Postgres, dan webhook. |

</details>

---

## Pratinjau Lokal & Pengujian

Gunakan Node.js 22, npm, dan Python 3.11 atau 3.12. Jalankan dari folder repositori di PowerShell.

```powershell
npm ci
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
npm run preview:local
```

Buka <http://127.0.0.1:3010>. Pratinjau dapat berjalan tanpa kredensial layanan produksi. Di macOS atau Linux, gunakan `.venv/bin/python` untuk pip dan menjalankan `preview.py`.

```powershell
node --test catalog.test.mjs
.venv\Scripts\python.exe -m unittest test_catalog_v2 test_public_stats test_weekly
npm run build
```

Jalankan tes Postgres dan webhook yang menulis data hanya pada database lokal terisolasi. `test_feedback.py` menggunakan `FEEDBACK_TEST_PORT` untuk Postgres lokal.

### Penerapan

1. Untuk penerapan berizin, impor repo ke Vercel dengan konfigurasi rute di [`vercel.json`](./vercel.json).
2. Siapkan PostgreSQL, Privy, dan Telegram mengikuti [contoh konfigurasi](./.env.example). Simpan kredensial di pengaturan lingkungan server.
3. Cek `/health`, lalu arahkan webhook Telegram ke `/api/telegram/webhook` pada domain HTTPS penerapan.

---

## Keamanan & Privasi

| Area | Implementasi |
| :--- | :--- |
| Login web | Login email melalui Privy dan cookie sesi pada penerapan HTTPS. |
| Telegram | Backend memvalidasi data autentikasi Mini App dan rahasia webhook bot. |
| Admin | Panel dan API admin memerlukan akun email yang berwenang. |
| Analitik dan masukan | Admin melihat statistik klik agregat. Masukan menyimpan pesan dan identitas akun pengirim, dengan batas dua kiriman per tujuh hari berjalan. |

---

## Masukan & Pelaporan

- Untuk saran umum atau laporan link rusak, buka [Masukan](https://www.belajar-ai.tech/masukan) di aplikasi.
- Untuk bug pada kode, buka [GitHub Issues](https://github.com/Skyzee2704/belajar-ai-by-skyzee/issues) dan jelaskan perilaku yang diharapkan serta yang terjadi.
- Laporkan masalah keamanan secara privat kepada Skyzee melalui [X](https://x.com/SkyzeeReal) atau [Threads](https://www.threads.net/@rizianazubistra).

---

## Lisensi

Kode sumber tersedia dengan ketentuan [PolyForm Strict License 1.0.0](./LICENSE). Proyek pihak ketiga yang ditautkan dari katalog mengikuti lisensi masing-masing.

---

<div align="center">
  Dibuat oleh <strong>Skyzee</strong><br />
  <a href="https://www.belajar-ai.tech">Web App</a> ·
  <a href="https://t.me/BelajarAI_SkyBOT">Bot Telegram</a> ·
  <a href="https://x.com/SkyzeeReal">X</a> ·
  <a href="https://www.threads.net/@rizianazubistra">Threads</a>
</div>
