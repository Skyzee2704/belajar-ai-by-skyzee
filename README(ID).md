# Belajar AI oleh Skyzee

[English](./README.md) | **Bahasa Indonesia**

**[www.belajar-ai.tech](https://www.belajar-ai.tech)** | [Telegram @BelajarAI_SkyBOT](https://t.me/BelajarAI_SkyBOT) | [GitHub](https://github.com/Skyzee2704/belajar-ai-by-skyzee)

Temukan alat AI untuk tugas tertentu, pelajari kapan menggunakannya, lalu buka proyek aslinya. Jelajahi lewat web atau mulai bot Telegram untuk mencari di obrolan dan membuka Mini App.

Aplikasi dibuka dalam bahasa Indonesia. Anda bisa beralih ke bahasa Inggris kapan saja. Peramban akan mengingat pilihan Anda.

## Jelajahi katalog

- **91 sumber dalam 11 kategori** - Cari repositori dan skill agen, saring berdasarkan topik, dan simpan favorit di perangkat Anda.
- **41 tema prompt dalam 7 kelompok** - Sesuaikan prompt untuk foto produk, film pendek, analisis dokumen, dan tugas lainnya.
- **3 tutorial** - Ikuti panduan pendaftaran Muse, penawaran token Muse, dan Chrome DevTools Protocol.
- **8 marketplace** - Bandingkan tempat untuk memasarkan produk digital dan buka tautan ke masing-masing platform.

Aplikasi web dan bot memakai [data katalog](./app/lib/data.json) yang sama. [Arsip katalog](./ORIGINAL-REPOS-CATALOG.md) memakai susunan kategori terdahulu.

## Pratinjau lokal

Gunakan Node.js 22, npm, dan Python 3.12. Jalankan perintah berikut dari folder utama repositori di PowerShell.

```powershell
npm ci
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
npm run preview:local
```

Buka <http://127.0.0.1:3010>. Simulator berjalan tanpa kredensial Telegram, Privy, atau PostgreSQL. Di macOS atau Linux, gunakan `.venv/bin/python` untuk pip dan jalankan `.venv/bin/python preview.py` pada langkah terakhir.

## Pengujian dan penerapan

```powershell
node --test catalog.test.mjs
.venv\Scripts\python.exe -m unittest test_catalog_v2
npm run build
```

1. Untuk penerapan yang berizin, impor folder utama repositori ke Vercel. Pertahankan [konfigurasi rute](./vercel.json) agar Next.js menyajikan antarmuka dan [fungsi Python](./api/index.py) menangani permintaan API serta pembaruan Telegram.
2. Gunakan [contoh variabel lingkungan](./.env.example) untuk mengatur Neon PostgreSQL, login email Privy, Telegram, dan akses di Vercel. Simpan rahasia hanya di server dan di luar Git. Nonaktifkan pratinjau lokal.
3. Periksa `/health`, lalu daftarkan webhook bot di `/api/telegram/webhook` pada domain HTTPS aplikasi dengan rahasia webhook yang sesuai. Uji login web dan buka Mini App dari Telegram.

## Pelaporan dan lisensi

Laporkan bug beserta langkah untuk mengulanginya melalui [GitHub Issues](https://github.com/Skyzee2704/belajar-ai-by-skyzee/issues). Kirim laporan sensitif secara pribadi kepada [Skyzee](https://x.com/SkyzeeReal).

Kode sumber proyek ini tersedia untuk ditinjau mengikuti ketentuan [PolyForm Strict License 1.0.0](./LICENSE). Setiap proyek yang ditautkan memiliki lisensi masing-masing.
