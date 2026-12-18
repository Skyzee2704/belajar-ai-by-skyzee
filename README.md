<p align="center">
  <img src="./public/og-preview.png" alt="Belajar AI oleh Skyzee" width="100%" />
</p>

<h1 align="center">Belajar AI oleh Skyzee</h1>

<p align="center">
  <strong>Bangun lebih cepat dengan skill AI pilihan.</strong><br />
  Katalog skill AI terkurasi, repositori GitHub pilihan, dan tutorial praktis dari Skyzee — tersedia serempak di Web, Telegram Mini App, dan Bot Telegram.
</p>

<p align="center">
  <a href="https://sky-belajar-ai-bot.vercel.app"><strong>🌐 Buka Web App</strong></a>
  &nbsp;·&nbsp;
  <a href="https://t.me/BelajarAI_SkyBOT"><strong>🤖 Buka @BelajarAI_SkyBOT</strong></a>
  &nbsp;·&nbsp;
  <a href="https://x.com/SkyzeeReal"><strong>𝕏 @SkyzeeReal</strong></a>
  &nbsp;·&nbsp;
  <a href="https://threads.com/@rizianazubistra"><strong>🧵 @rizianazubistra</strong></a>
</p>

---

## Tentang Aplikasi

**Belajar AI** adalah aplikasi katalog dan pembelajaran AI buatan **Skyzee** yang menghimpun **77 repositori & koleksi skill AI** ke dalam **9 kategori**, dilengkapi **tutorial langkah demi langkah** yang siap langsung dipraktikkan di coding agent maupun workflow AI harian.

Aplikasi ini berjalan di **tiga platform dengan satu backend dan satu database** yang selalu tersinkron:

- **Web App** — antarmuka modern (ID/EN) di [sky-belajar-ai-bot.vercel.app](https://sky-belajar-ai-bot.vercel.app) dengan login Email OTP (Privy) dan sesi persisten per perangkat.
- **Telegram Mini App** — katalog visual dan pembaca tutorial langsung di dalam aplikasi Telegram dengan autentikasi `initData` resmi Telegram.
- **Bot Telegram (`@BelajarAI_SkyBOT`)** — navigasi cepat 1-bubble (edit pesan di tempat) untuk menjelajahi kategori, mencari repo (`/skill`), cek status akses (`/status`), dan membaca tutorial inline.

> **Status Repositori (Source-Available):** Repositori ini dibuka ke publik untuk keperluan transparansi, audit kode/keamanan, dan pelaporan bug — **bukan** untuk di-clone, di-deploy ulang, atau dijadikan aplikasi tiruan. Lihat bagian [Lisensi & Hak Cipta](#lisensi--hak-cipta).

---

## Fitur Utama

- **Katalog Terkurasi (Link-Only)**
  - Menampilkan 77 repositori dalam 9 kategori dengan deskripsi ringkas, nama pembuat asli, tautan langsung ke GitHub, paginasi rapi, dan pencarian instan.
  - Isi repositori pihak ketiga **tidak disalin** — semua kredit dan lisensi tetap menjadi milik masing-masing pembuat aslinya.
- **Tutorial Praktis Langkah demi Langkah**
  - Panduan tertulis yang langsung bisa dipraktikkan (mendukung format kode, tautan, serta dwibahasa ID/EN di Web & Mini App).
- **Akses Gratis Tersinkron Lintas Platform**
  - Pengguna membuka akses katalog secara gratis lewat 1 pertanyaan singkat (4 pilihan acak). Status akses tersimpan di Neon Postgres dan tersinkron otomatis antara Bot Telegram dan Mini App.
- **Keamanan Login Web (Privy Email OTP)**
  - Verifikasi OTP email dengan cooldown 1 menit per alamat email, batas salah percobaan yang informatif, verifikasi token JWT ES256 di backend, serta cookie sesi `HttpOnly; Secure; SameSite=Lax` bertanda tangan HMAC-SHA256.
- **Panel Admin Terproteksi**
  - Daftar member gabungan (Telegram & Web), statistik klik agregat per repositori & sumber (tanpa melacak riwayat klik per pengguna), dan fitur broadcast Telegram berformat HTML resmi dengan pengiriman bertahap (*chunked batching* 30 pesan/2 detik) anti-timeout.

---

## Ringkasan Katalog

| Kategori | Jumlah Repo | Fokus |
|---|---:|---|
| **Bug Bounty** | 9 | Skill hunting, audit keamanan, triage, dan pelaporan |
| **Animation** | 20 | Animasi 2D/3D, Remotion, Shorts, dan workflow video |
| **Design** | 12 | UI/UX, desain visual, motion, dan styling antarmuka |
| **Dokumen** | 5 | Pengolahan Word, PowerPoint, spreadsheet, dan PDF |
| **Marketing** | 5 | Copywriting, SEO, CRO, email, dan konten sosial |
| **Development** | 11 | Perencanaan, TDD, debugging, review kode, dan MCP |
| **Tool** | 6 | Utilitas produktivitas, clipping video, dan otomasi |
| **Games Building** | 7 | Pengembangan game dan aset 3D untuk AI agent |
| **Make Fun** | 2 | Repositori eksperimen dan utilitas dari Skyzee |

Daftar lengkap beserta kredit pembuat asli tersedia di [ORIGINAL-REPOS-CATALOG.md](./ORIGINAL-REPOS-CATALOG.md).

### Tutorial di Dalam Aplikasi

1. **Cara Membuat Akun Muse**
2. **Cara Mendapatkan 3B Token Muse Gratis**
3. **Chrome DevTools Protocol Tanpa MCP**
4. **Metode Legal Google AI Ultra**

---

## Arsitektur & Tech Stack

```text
  Web Browser / Telegram Mini App             Telegram Bot (@BelajarAI_SkyBOT)
                 │                                           │
                 ▼                                           ▼
     Next.js 16 (App Router)                 Vercel Python Serverless (api/index.py)
     React 19 + Privy Email OTP              python-telegram-bot + Webhook + Admin API
                 │                                           │
                 └───────────────────┬───────────────────────┘
                                     ▼
                          Neon Postgres (asyncpg)
```

### Struktur Repositori

| Path | Peran |
|---|---|
| `app/` | Frontend Next.js 16 (Web App, Mini App, Privy provider, panel admin web, styling, dan data katalog) |
| `api/index.py` | Backend serverless Vercel (webhook Telegram, endpoint Mini App & Web, verifikasi Privy ES256, redirect analitik `/r/<repo>`, dan panel `/admin`) |
| `bot.py` | Logika inti Bot Telegram (handler menu, kuis, pencarian, tutorial, dan layer database Neon Postgres) |
| `original-repos-catalog.json` | Sumber data katalog repositori (dipakai backend & bot) |
| `ORIGINAL-REPOS-CATALOG.md` | Daftar katalog lengkap yang mudah dibaca beserta kredit author |
| `public/` | Aset publik (logo dan gambar Open Graph preview) |
| `vercel.json` | Konfigurasi rewrite routing & durasi fungsi serverless Vercel |
| `test_db_pg.py`, `test_webhook.py` | Suite pengujian unit/integrasi untuk database, webhook, dan endpoint backend |

---

## Transparansi Keamanan & Privasi

Repositori ini dibuka agar siapa saja bisa memeriksa sendiri cara aplikasi bekerja dan melindungi data pengguna:

- **Tidak ada secret di source code:** seluruh kredensial (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `DATABASE_URL`, `ADMIN_PASSWORD`, `PRIVY_APP_SECRET`) hanya dibaca dari Environment Variables server (*fail-closed* bila kosong).
- **Validasi identitas di sisi server:** identitas Telegram Mini App diverifikasi lewat tanda tangan HMAC-SHA256 `initData` resmi Telegram; identitas Web diverifikasi lewat JWT ES256 Privy yang ditukar ke cookie sesi bertanda tangan HMAC.
- **Proteksi panel admin:** autentikasi `/admin` memakai `hmac.compare_digest`, cookie `HttpOnly; Secure; SameSite=Lax`, serta lockout IP persisten di Postgres (5× percobaan salah → kunci 15 menit).
- **Analitik klik agregat:** endpoint redirect `/r/<repo>` hanya mencatat hitungan agregat per repositori dan sumber platform (dengan filter bot/preview), bukan riwayat klik per pengguna.

---

## Melaporkan Bug & Keamanan

Masukan, laporan bug, dan temuan keamanan sangat diapresiasi:

- **Bug fungsional / saran perbaikan:** silakan buka [GitHub Issues](https://github.com/Skyzee2704/sky-belajar-ai-bot/issues) dengan langkah reproduksi yang jelas.
- **Kerentanan keamanan:** mohon **jangan** mempublikasikan detail eksploit di Issue terbuka — hubungi Skyzee secara langsung melalui [X (@SkyzeeReal)](https://x.com/SkyzeeReal) atau [Threads (@rizianazubistra)](https://threads.com/@rizianazubistra) agar dapat segera ditangani.

---

## Lisensi & Hak Cipta

**Copyright © 2026 Skyzee (`@Skyzee2704`). All rights reserved.**

Kode dalam repositori ini dipublikasikan di bawah **Source-Available License (All Rights Reserved)** — lihat berkas [LICENSE](./LICENSE) untuk ketentuan lengkap:

- ✅ **Diizinkan:** melihat, membaca, dan mengaudit kode sumber, melaporkan bug/kerentanan keamanan, serta mengirimkan perbaikan (PR) ke repositori ini.
- ❌ **Dilarang tanpa izin tertulis dari Skyzee:** menyalin, men-deploy ulang, mendistribusikan ulang, atau membuat aplikasi/bot/website tiruan dari kode, desain, maupun aset aplikasi ini.
