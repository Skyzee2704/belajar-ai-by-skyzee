<div align="center">

<a href="https://sky-belajar-ai-bot.vercel.app">
  <img src="./public/logo/BelajarAI.png" alt="Belajar AI oleh Skyzee" width="76" height="76" />
</a>

# Belajar AI oleh Skyzee

**Bangun lebih cepat dengan skill AI pilihan.**<br />
Platform kurasi skill AI, repositori GitHub pilihan, dan tutorial praktis yang tersinkron di **Web App**, **Telegram Mini App**, dan **Bot Telegram**.

<p align="center">
  <a href="https://sky-belajar-ai-bot.vercel.app"><strong>Web App</strong></a>
  &nbsp;·&nbsp;
  <a href="https://t.me/BelajarAI_SkyBOT"><strong>Bot Telegram</strong></a>
  &nbsp;·&nbsp;
  <a href="./ORIGINAL-REPOS-CATALOG.md"><strong>Katalog Lengkap</strong></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/Skyzee2704/sky-belajar-ai-bot/issues"><strong>Laporkan Bug</strong></a>
  &nbsp;·&nbsp;
  <a href="#keamanan--privasi"><strong>Audit Keamanan</strong></a>
</p>

<p align="center">
  <a href="https://sky-belajar-ai-bot.vercel.app"><img src="https://img.shields.io/badge/Web_App-Live-ff7326?style=flat-square&logo=vercel&logoColor=white" alt="Web App Live" /></a>
  <a href="https://t.me/BelajarAI_SkyBOT"><img src="https://img.shields.io/badge/Telegram-@BelajarAI__SkyBOT-26A5E4?style=flat-square&logo=telegram&logoColor=white" alt="Telegram Bot" /></a>
  <img src="https://img.shields.io/badge/Next.js-16-000000?style=flat-square&logo=nextdotjs&logoColor=white" alt="Next.js 16" />
  <img src="https://img.shields.io/badge/Python-Serverless-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python Serverless" />
  <img src="https://img.shields.io/badge/Database-Neon_Postgres-00E599?style=flat-square&logo=postgresql&logoColor=0a0908" alt="Neon Postgres" />
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-PolyForm_Strict_1.0.0-d97706?style=flat-square" alt="PolyForm Strict 1.0.0" /></a>
</p>

</div>

<br />

<div align="center">
  <a href="https://sky-belajar-ai-bot.vercel.app">
    <img src="./public/og-preview.png" alt="Pratinjau Belajar AI oleh Skyzee" width="100%" />
  </a>
</div>

<br />

## Ringkasan

**Belajar AI oleh Skyzee** mengumpulkan **91 repositori & skill AI** dalam **12 kategori**, **4 tutorial langkah demi langkah**, serta direktori **Marketplace Karya AI** ke dalam satu pengalaman yang cepat, bersih, dan langsung siap dipakai untuk coding agent maupun workflow AI harian.

> [!NOTE]
> **Source-Available (Audit & Bug Report Only):** Repositori ini dibuka ke publik agar siapa pun dapat meninjau transparansi kode, melakukan audit keamanan, dan melaporkan bug di bawah lisensi resmi **[PolyForm Strict 1.0.0](./LICENSE)**. Mendistribusikan ulang, memodifikasi untuk membuat aplikasi tiruan/turunan, atau penggunaan komersial **tidak diizinkan**.

---

## Tiga Platform, Satu Ekosistem

Seluruh platform terhubung ke backend dan database Neon Postgres yang sama sehingga status akses pengguna tetap sinkron.

| Platform | Akses | Pengalaman Utama |
| :--- | :--- | :--- |
| **Web App** | [sky-belajar-ai-bot.vercel.app](https://sky-belajar-ai-bot.vercel.app) | Antarmuka modern dwibahasa (**ID / EN**), pencarian instan, paginasi rapi, pembaca tutorial rich-text, dan login **Email OTP (Privy)** yang persisten per perangkat. |
| **Telegram Mini App** | Buka via [@BelajarAI_SkyBOT](https://t.me/BelajarAI_SkyBOT) | Katalog visual lengkap langsung di dalam Telegram dengan verifikasi identitas `initData` HMAC-SHA256 resmi Telegram. |
| **Bot Telegram** | [@BelajarAI_SkyBOT](https://t.me/BelajarAI_SkyBOT) | Navigasi cepat **1-bubble** (edit pesan di tempat tanpa spam chat) dengan menu `/start`, `/kategori`, `/skill`, `/status`, dan tutorial inline. |

---

## Fitur Utama

- **Katalog Link-Only Terkurasi:** Menghimpun 91 repositori dalam 12 kategori lengkap dengan deskripsi ringkas dan kredit pembuat asli. Isi repositori pihak ketiga tidak disalin; setiap tautan mengarah langsung ke repositori sumbernya.
- **Tutorial Langkah demi Langkah:** Panduan terstruktur yang mudah diikuti dengan format kode, tautan otomatis, dan dukungan bahasa Indonesia & Inggris di Web maupun Mini App.
- **Marketplace Karya AI:** Direktori 7+ marketplace aktif (Agensi, Skillsync, Sigrix, n8n Creator Hub, Gumroad, Whop, Lemon Squeezy, dan PromptBase) untuk menjual agent skill, prompt, workflow, template, hingga produk digital AI lengkap dengan info fee/share serta tips mulai.
- **Akses Gratis Berbasis Kuis Singkat:** Pengguna membuka seluruh katalog gratis lewat satu pertanyaan brand singkat (4 pilihan acak). Durasi akses tercatat di database dan tersinkron lintas platform.
- **Autentikasi Modern Tanpa Password:** Login Web memakai Email OTP via **Privy** (cooldown 1 menit per email, verifikasi JWT ES256 di backend, dan cookie sesi `HttpOnly; Secure; SameSite=Lax` bertanda tangan HMAC).
- **Panel Admin Terintegrasi:** Manajemen member gabungan (Telegram & Web), analitik klik agregat per repositori & sumber, serta sistem broadcast Telegram berformat HTML resmi dengan pengiriman *chunked batching* (`30 pesan / 2 detik`, `120 user / batch`) dan progres real-time anti-timeout.

---

## Katalog & Tutorial

| Kategori | Repo | Ringkasan Cakupan |
| :--- | :---: | :--- |
| **Bug Bounty** | 9 | Skill hunting, audit keamanan, triage, dan pelaporan |
| **Animation** | 18 | Motion graphics, animasi 2D/3D web, GSAP, dan animasi pendek |
| **Video & Audio** | 9 | Remotion, HyperFrames, ComfyUI, FFmpeg, AutoClip, AudioCraft, dan Librosa |
| **Design** | 13 | UI/UX, desain visual, media terbuka, dan styling antarmuka |
| **Dokumen** | 5 | Pengolahan Word, PowerPoint, spreadsheet, dan PDF |
| **Marketing** | 5 | Copywriting, SEO, CRO, email, dan konten sosial |
| **Development** | 8 | Perencanaan, TDD, debugging, testing, dan code review |
| **AI Agent & MCP** | 6 | Server MCP (Chrome DevTools, Blender), sinkronisasi & pembuatan skill, Nuwa |
| **Riset & Data** | 4 | Riset tren 30 hari, web scraping (Scrapling), dan data pasar prediksi |
| **Tool** | 4 | Utilitas keamanan offline, humanizer teks, dan otomatisasi harian |
| **Games Building** | 8 | Pengembangan game, Three.js, React Three Fiber, Godot, dan Blender |
| **Make Fun** | 2 | Repositori eksperimen dan utilitas dari Skyzee |

Lihat daftar lengkap seluruh repositori beserta kredit dan lisensi pembuat aslinya di [ORIGINAL-REPOS-CATALOG.md](./ORIGINAL-REPOS-CATALOG.md).

<details>
<summary><strong>Lihat daftar tutorial di dalam aplikasi (4 panduan)</strong></summary>

1. **Cara Membuat Akun Muse:** Panduan langkah demi langkah pendaftaran akun Muse dengan VPN & referral.
2. **Cara Mendapatkan 3B Token Muse Gratis:** Rangkuman panduan klaim token Muse gratis.
3. **Chrome DevTools Protocol Tanpa MCP:** Mengendalikan Chrome langsung lewat WebSocket CDP dengan contoh Python.
4. **Metode Legal Google AI Ultra:** Panduan lengkap aktivasi Google Fi eSIM untuk klaim benefit Google AI Ultra.

</details>

---

## Arsitektur Sistem

```mermaid
flowchart LR
    subgraph Clients["Client Surfaces"]
        WEB["Web App<br/>(Browser)"]
        MINI["Telegram Mini App<br/>(?tg=1)"]
        TG["Telegram Bot<br/>(@BelajarAI_SkyBOT)"]
    end

    subgraph Edge["Vercel Platform (sin1)"]
        NEXT["Next.js 16 App Router<br/>React 19 + Privy SDK"]
        API["Python Serverless<br/>api/index.py + bot.py"]
    end

    subgraph Services["Data & Identity"]
        DB[("Neon Postgres<br/>(asyncpg)")]
        PRIVY["Privy Auth<br/>(Email OTP / ES256)"]
        TGAPI["Telegram Bot API"]
    end

    WEB --> NEXT
    MINI --> NEXT
    NEXT -->|"HMAC Cookie / initData"| API
    WEB -.->|"OTP Login"| PRIVY
    TG -->|"Webhook + Secret Header"| API
    API -->|"Verify JWT"| PRIVY
    API --> DB
    API --> TGAPI
```

### Tech Stack

| Lapisan | Teknologi |
| :--- | :--- |
| **Frontend (Web & Mini App)** | ![Next.js](https://img.shields.io/badge/Next.js_16-000000?style=flat-square&logo=nextdotjs&logoColor=white) ![React](https://img.shields.io/badge/React_19-20232A?style=flat-square&logo=react&logoColor=61DAFB) |
| **Backend & Bot** | ![Python](https://img.shields.io/badge/Python_3-3776AB?style=flat-square&logo=python&logoColor=white) ![Telegram](https://img.shields.io/badge/python--telegram--bot-26A5E4?style=flat-square&logo=telegram&logoColor=white) |
| **Database** | ![PostgreSQL](https://img.shields.io/badge/Neon_Postgres-4169E1?style=flat-square&logo=postgresql&logoColor=white) ![asyncpg](https://img.shields.io/badge/asyncpg-1f2937?style=flat-square) |
| **Autentikasi & Hosting** | ![Privy](https://img.shields.io/badge/Privy_OTP-6366F1?style=flat-square) ![Vercel](https://img.shields.io/badge/Vercel_Serverless-000000?style=flat-square&logo=vercel&logoColor=white) |

<details>
<summary><strong>Lihat struktur repositori (untuk peninjauan & audit)</strong></summary>

| Path | Deskripsi |
| :--- | :--- |
| `app/` | Frontend Next.js 16: katalog Web/Mini App (`page.js`), Privy provider (`providers.js`), antarmuka admin (`admin.js`), styling (`globals.css`), metadata & OG (`layout.js`), serta sumber data tunggal katalog, tutorial, dan Marketplace AI (`lib/data.json`). |
| `api/index.py` | Entrypoint serverless Vercel: webhook Telegram, endpoint `/web/*`, `/miniapp/*`, `/admin/*`, `/admin/api/*`, redirect analitik `/r/<repo>`, dan pengiriman broadcast batch. |
| `bot.py` | Logika inti Bot Telegram: handler menu inline 1-bubble, sistem kuis acak 4 pilihan, pencarian, tutorial, Marketplace AI, dan seluruh query database Neon Postgres (membaca langsung dari `app/lib/data.json`). |
| `ORIGINAL-REPOS-CATALOG.md` | Daftar katalog yang mudah dibaca beserta tautan & kredit author asli. |
| `public/` | Aset publik (logo aplikasi dan gambar Open Graph preview `og-preview.png`). |
| `vercel.json` | Konfigurasi routing rewrite dan durasi fungsi serverless Vercel (`sin1`). |
| `test_db_pg.py`, `test_webhook.py` | Suite pengujian unit dan integrasi untuk database, webhook, dan endpoint backend. |

</details>

---

## Keamanan & Privasi

Repositori ini dipublikasikan agar arsitektur keamanan dan penanganan datanya dapat diaudit secara terbuka:

| Area | Mekanisme Implementasi |
| :--- | :--- |
| **Manajemen Secret** | Seluruh kredensial (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `DATABASE_URL`, `PRIVY_APP_SECRET`) hanya dibaca dari Environment Variables server (*fail-closed* bila kosong). Tidak ada secret yang disimpan di repositori. |
| **Autentikasi Web** | Token akses Privy diverifikasi dengan kunci publik **ES256**, lalu ditukar menjadi cookie sesi `web_session` (`HttpOnly; Secure; SameSite=Lax`) bertanda tangan **HMAC-SHA256**. |
| **Autentikasi Mini App** | Identitas pengguna Telegram diverifikasi di server menggunakan validasi tanda tangan HMAC-SHA256 `initData` resmi Telegram. |
| **Webhook Telegram** | Setiap request webhook wajib cocok dengan header `X-Telegram-Bot-Api-Secret-Token` menggunakan `hmac.compare_digest`. |
| **Proteksi Panel Admin** | `/admin` dan `/admin/api/*` tidak memakai password statis maupun token URL; akses dibatasi ketat hanya untuk sesi email admin terverifikasi (cookie `web_session` HMAC atau Bearer JWT ES256 Privy). |
| **Privasi Analitik** | Endpoint `/r/<repo>` hanya mencatat hitungan klik agregat per repositori dan sumber (dengan filter bot/preview & deduplikasi), tanpa menyimpan riwayat klik per individu. |

---

## Melaporkan Bug & Kerentanan

Kontribusi berupa laporan bug, saran peningkatan, dan pengungkapan kerentanan keamanan sangat dihargai:

- **Bug Fungsional / UI:** Buka [GitHub Issues](https://github.com/Skyzee2704/sky-belajar-ai-bot/issues) dengan deskripsi singkat, perangkat/browser yang dipakai, dan langkah reproduksi.
- **Kerentanan Keamanan:** Mohon **tidak** mempublikasikan celah keamanan di Issue terbuka. Laporkan secara privat ke Skyzee melalui [X (@SkyzeeReal)](https://x.com/SkyzeeReal) atau [Threads (@rizianazubistra)](https://threads.com/@rizianazubistra) agar dapat segera ditindaklanjuti.

---

## Lisensi

Proyek ini dirilis di bawah **[PolyForm Strict License 1.0.0](./LICENSE)** (`https://polyformproject.org/licenses/strict/1.0.0`).

- **Diizinkan:** melihat, mempelajari, mengaudit kode sumber, dan menguji untuk keperluan pribadi atau riset non-komersial (termasuk melaporkan bug dan kerentanan keamanan).
- **Tidak diizinkan:** mendistribusikan ulang, mengubah atau membuat aplikasi turunan/klon dari kode sumber ini, maupun penggunaan komersial tanpa izin tertulis dari pemegang hak cipta.
- **Karya Pihak Ketiga:** seluruh repositori eksternal yang tercantum dalam katalog tetap tunduk pada hak cipta dan lisensi masing-masing pemilik aslinya.

---

<div align="center">
  Dibuat oleh <strong>Skyzee</strong><br />
  <a href="https://sky-belajar-ai-bot.vercel.app">Web App</a> ·
  <a href="https://t.me/BelajarAI_SkyBOT">Telegram Bot</a> ·
  <a href="https://x.com/SkyzeeReal">X (@SkyzeeReal)</a> ·
  <a href="https://threads.com/@rizianazubistra">Threads (@rizianazubistra)</a>
</div>
