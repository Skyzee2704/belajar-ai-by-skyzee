'use client';

import { useEffect, useRef, useState } from 'react';
import data from './lib/data.json';
import dynamic from 'next/dynamic';
import { LOGO_SRC } from './lib/logo.js';
import Catalog from './Catalog';
import { catalogPath, migrateCatalogHash } from './lib/routes.mjs';
import Landing from './Landing';
import './access.css';
import { localPreview } from './lib/preview';
import { QRIS_SRC } from './lib/qris.js';
import { useWebAuth } from './providers';

const AdminView = dynamic(() => import('./admin'));
const PRIVY_CONFIGURED = Boolean((process.env.NEXT_PUBLIC_PRIVY_APP_ID || '').trim());
const STORAGE_EMAIL = 'belajarai.web.email';
const STORAGE_UNLOCK = 'belajarai.web.unlockUntil';
const STORAGE_OTP_COOLDOWNS = 'belajarai.otp.cooldowns';
const OTP_COOLDOWN_MS = 60 * 1000;
const OTP_MAX_ATTEMPTS = 5;
const LIFETIME_EMAILS = new Set(['rizianazubistra27@gmail.com']);
const isLifetimeEmail = (value) => LIFETIME_EMAILS.has(String(value || '').trim().toLowerCase());

function readOtpCooldowns() {
  try {
    const raw = localStorage.getItem(STORAGE_OTP_COOLDOWNS);
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

function getOtpState(addr) {
  const key = String(addr || '').trim().toLowerCase();
  if (!key) return { until: 0, fails: 0 };
  const map = readOtpCooldowns();
  const entry = map[key];
  if (typeof entry === 'number') {
    return { until: entry > Date.now() ? entry : 0, fails: 0 };
  }
  if (entry && typeof entry === 'object') {
    const until = Number(entry.until || 0);
    const active = until > Date.now();
    return { until: active ? until : 0, fails: active ? Number(entry.fails || 0) : 0 };
  }
  return { until: 0, fails: 0 };
}

function saveOtpState(addr, until, fails = 0) {
  const key = String(addr || '').trim().toLowerCase();
  if (!key) return;
  try {
    const nowTs = Date.now();
    const map = readOtpCooldowns();
    const cleaned = {};
    for (const [k, v] of Object.entries(map)) {
      const exp = typeof v === 'number' ? v : Number(v && v.until ? v.until : 0);
      if (exp > nowTs) cleaned[k] = typeof v === 'number' ? { until: exp, fails: 0 } : { until: exp, fails: Number(v.fails || 0) };
    }
    if (until > nowTs) cleaned[key] = { until, fails };
    localStorage.setItem(STORAGE_OTP_COOLDOWNS, JSON.stringify(cleaned));
  } catch {}
}

function setOtpCooldown(addr) {
  const until = Date.now() + OTP_COOLDOWN_MS;
  saveOtpState(addr, until, 0);
  return until;
}

function fmtCooldown(sec) {
  const s = Math.max(0, Math.ceil(sec));
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

const SHOPEE = [
  { brand: 'Credifox', url: 'https://s.shopee.co.id/5fqkTUxbAQ' },
  { brand: 'Tyeso', url: 'https://s.shopee.co.id/9fMtF3lmVj' },
  { brand: 'Raingel', url: 'https://s.shopee.co.id/8fUM3GgXVy' },
  { brand: 'Cuculemon', url: 'https://s.shopee.co.id/7VIOf9aTou' },
];

const COPY = {
  id: {
    pageTitle: 'Belajar AI | Skill, repo, dan tutorial',
    logoAlt: 'Logo Skyzee, Belajar AI', language: 'Bahasa',
    telegramMini: 'Telegram Mini App',
    telegramUser: 'Pengguna Telegram',
    accessLocked: 'Akses terkunci', accessOpen: 'Akses aktif',
    heroEyebrow: 'Belajar AI oleh Skyzee',
    heroLead: 'Mau bikin web, animasi, game, atau riset keamanan? Jelajahi kumpulan skill, repo, tutorial praktis, dan direktori Marketplace AI untuk langsung dipakai di agent AI kamu.',
    repos: 'Resource', categories: 'Kategori', tutorials: 'Tutorial', skillsTools: 'Marketplace',
    accountStep: 'Akses Katalog', loginTitle: 'Masuk dengan Email',
    loginLead: 'Verifikasi email, buka tautan afiliasi Shopee, gabung Telegram, lalu jawab satu pertanyaan. Gratis tanpa pembelian.',
    email: 'Alamat email', emailInvalid: 'Cek lagi alamat emailmu. Contohnya nama@email.com.',
    emailPlaceholder: 'nama@email.com', sendCode: 'Lanjutkan',
    accessNote: 'Akses berlaku 12 jam. Setelah habis, ulangi verifikasi untuk melanjutkan.',
    howEyebrow: 'Alur Akses', howTitle: 'Cara akses katalog', howSide: 'Tiga langkah singkat',
    step1Title: 'Masuk dengan Email', step1Body: 'Masukkan alamat email kamu, lalu konfirmasi kode verifikasi 6 digit.',
    step2Title: 'Shopee & Telegram', step2Body: 'Buka tautan Shopee yang tersedia, perhatikan nama brand, gabung Telegram, lalu jawab 1 pertanyaan.',
    step3Title: 'Akses Penuh 12 Jam', step3Body: 'Seluruh katalog, tutorial, dan direktori Marketplace AI terbuka penuh selama 12 jam, gratis tanpa perlu membeli apa pun.',
    moreEyebrow: 'Ada di Dalam', moreSide: 'Gratis setelah verifikasi',
    moreTutTitle: 'Tutorial Praktis',
    moreTutBadge: '{n} panduan',
    moreTutBody: 'Panduan langkah demi langkah yang ringkas dan siap langsung dipraktikkan, mulai dari setup akun, trik CDP, sampai workflow AI.',
    moreTutCta: 'Masuk untuk baca tutorial',
    moreMarketTitle: 'Marketplace AI',
    moreMarketBadge: '{n} platform',
    moreMarketBody: 'Sudah bikin skill AI, prompt, workflow n8n, atau template dan mau mulai jualan? Ada daftar marketplace aktif lengkap dengan info fee, payout, dan tips mulai.',
    moreMarketCta: 'Masuk untuk lihat marketplace',
    indexTitle: 'Indeks Kategori', indexSide: 'Semua bidang dalam satu katalog',
    otpStep: '01 / Verifikasi Email', otpTitle: 'Cek emailmu dulu', otpLead: 'Masukkan 6 angka yang kami kirim ke emailmu.',
    otpMeta: 'Verifikasi email', codeFor: 'Kode untuk',
    otpLabel: 'Kode verifikasi 6 digit', demoCode: 'Kode akses sementara:',
    otpInboxNote: 'Belum ketemu? Coba cek folder spam dan cari email dari Belajar AI.',
    sendingCode: 'Mengirim kode...', verifyingCode: 'Mengecek kode...',
    otpSendFailed: 'Gagal mengirim kode ke email. Coba lagi sebentar.',
    otpWrong: 'Kodenya belum cocok. Cek lagi 6 angka di emailmu. Ini percobaan ke-{n} dari 5.',
    otpExpiredMax: 'Kamu sudah mencoba 5 kali. Tunggu sampai tombol kirim ulang aktif, lalu minta kode baru.',
    fillCode: 'Isi otomatis',
    verifyCode: 'Cek kode dan lanjut', resend: 'Kirim ulang kode', changeEmail: 'Ganti email',
    otpMissing: 'Isi semua 6 angka dari emailmu dulu, ya.',
    otpResent: 'Kode baru sudah dikirim. Coba cek kotak masuk atau folder spam.',
    otpAlreadySent: 'Kodenya sudah kami kirim. Cek emailmu atau tunggu sampai tombol kirim ulang aktif.',
    gateStep: '02 / Buka Akses', gateTitle: 'Cek nama brand di Shopee',
    gateLead: 'Nanti ada satu pertanyaan tentang brand yang kamu lihat. Kalau benar, katalog bisa kamu buka selama 12 jam.',
    gateMeta: 'Aksesmu juga berlaku di bot Telegram',
    signedIn: 'Email: {email}', telegramAccount: 'Telegram: {user}',
    openShopee: 'Buka Shopee',
    openShopeeBody: 'Shopee akan terbuka di tab baru. Ingat nama brand produknya, ya.',
    confirmTitle: 'Sudah lihat nama brand-nya?', confirmBody: 'Kalau sudah, kamu siap jawab satu pertanyaan singkat.',
    confirm: 'Lanjut ke Kuis',
    gateNote: 'Tenang, kamu nggak perlu beli apa pun.',
    openFirst: 'Buka link Shopee di langkah pertama dulu, ya.',
    linkOpened: 'Sudah ingat nama brand produknya? Yuk, lanjut ke kuis.',
    joinTelegramTitle: 'Gabung ke @SkyzeeReal',
    joinTelegramBody: 'Gabung ke @SkyzeeReal di Telegram. Setelah itu, balik ke sini dan ketuk “Sudah gabung”.',
    joinTelegram: 'Gabung ke @SkyzeeReal',
    checkTelegram: 'Sudah gabung',
    joinFirst: 'Gabung dulu ke @SkyzeeReal di Telegram, lalu ketuk “Sudah gabung”.',
    telegramJoined: 'Kamu sudah gabung ke @SkyzeeReal.',
    newQuestion: 'Ada pertanyaan baru. Buka link Shopee yang baru dulu, ya.',
    quizStep: '03 / Kuis Singkat', quizTitle: 'Tadi lihat brand apa?', quizLead: 'Pilih nama brand produk yang tadi kamu lihat di Shopee.',
    quizMeta: 'Jawaban tepat langsung membuka akses 12 jam', quizBadge: 'Kuis Akses · 1 Pertanyaan',
    question: 'Apa nama brand produk yang kamu lihat di Shopee?',
    quizNote: 'Kalau belum tepat, kamu bisa coba lagi dengan link dan pertanyaan baru.',
    wrong: 'Belum tepat. Menyiapkan tautan dan soal baru...',
    correct: 'Betul! Kamu bisa buka katalog selama 12 jam.',
    catalogEyebrow: 'Katalog Belajar AI', catalogTitle: 'Katalog Skill AI',
    catalogLead: 'Kumpulan skill AI, repo pilihan, dan tool lengkap dari Skyzee. Cari langsung atau jelajahi per kategori.',
    timeLeft: 'Sisa',
    statusWeb: '{email} · hingga {time}', statusTelegram: '{user} · hingga {time}',
    searchLabel: 'Cari repo di katalog', searchPlaceholder: 'Cari repo, author, atau topik...',
    clearSearch: 'Hapus pencarian',
    searchTitle: 'Hasil pencarian', noResults: 'Tidak ada repo yang cocok untuk "{query}". Coba kata kunci lain.',
    categoryCount: '{n} kategori', tutorialCount: '{n} tutorial', repoCount: '{n} resource',
    backCatalog: 'Kembali ke katalog', back: 'Kembali', categoryEyebrow: 'Kategori',
    prevPage: 'Sebelumnya', nextPage: 'Berikutnya', pageOf: 'Hal. {page} / {pages}',
    by: 'oleh {author}', license: 'Lisensi {name}', examples: 'Contoh skill',
    stars: '{n} bintang', openRepo: 'Buka di {host}',
    repoCredit: 'Sumber: {author}. Seluruh kode dan isi repo tetap berada di tautan aslinya.',
    tutorialBadge: 'Panduan Praktis', tutorialLabel: 'Baca panduan',
    menuCategory: 'Kategori', menuTutorial: 'Tutorial', menuSell: 'Marketplace AI', mainMenu: 'Menu utama',
    tutorialLead: 'Panduan langkah demi langkah dari Skyzee, ringkas dan siap langsung kamu praktikkan.',
    sellBadge: 'Monetisasi Karya AI',
    sellLead: 'Sudah bikin agent skill, prompt, workflow automation, template, atau produk AI lainnya? Ini kumpulan marketplace aktif yang bisa langsung kamu pakai buat jualan.',
    sellOpen: 'Kunjungi Platform',
    sellPayoutLabel: 'Payout ke',
    sellFeeLabel: 'Fee',
    sellTipsTitle: 'Tips Sebelum Mulai Jualan',
    sellTipsNote: 'Market produk, skill, dan workflow AI masih baru, jadi enak buat mulai tes produk kecil dulu.',
    backTutorials: 'Kembali ke tutorial',
    previewModes: 'Mode preview', webMode: 'Web', webOpen: 'Web aktif', tgLocked: 'TG terkunci', tgOpen: 'TG aktif', adminMode: 'Admin',
    support: 'Support Me', supportTitle: 'Dukung Skyzee',
    supportBody: 'Belajar AI gratis untuk semua. Jika katalog ini membantu, dukungan via QRIS sangat berarti untuk terus menambah skill dan tutorial baru.',
    supportScan: 'Scan dengan aplikasi pembayaran apa pun yang mendukung QRIS.', supportSave: 'Simpan gambar QRIS',
    supportClose: 'Tutup', creator: 'Creator', footerNav: 'Navigasi',
    footerTagline: 'Katalog skill AI, repo pilihan, dan tutorial praktis dari Skyzee. Seluruh tautan mengarah ke sumber asli milik masing-masing author.',
    footerRights: 'Belajar AI oleh Skyzee. Belajar AI lebih terarah, tanpa muter-muter.',
    checking: 'Memeriksa status akses kamu...',
    serverError: 'Koneksi belum tersambung. Coba lagi sebentar, ya.',
    logout: 'Keluar',
  },
  en: {
    pageTitle: 'Belajar AI | Skills, repos, and tutorials',
    logoAlt: 'Skyzee logo, Belajar AI', language: 'Language',
    telegramMini: 'Telegram Mini App',
    telegramUser: 'Telegram User',
    accessLocked: 'Access locked', accessOpen: 'Access active',
    heroEyebrow: 'Belajar AI by Skyzee',
    heroLead: 'Building a website, animation, game, or security workflow? Explore curated skills, repos, practical tutorials, and an AI Marketplace directory ready for your AI agent.',
    repos: 'Resources', categories: 'Categories', tutorials: 'Tutorials', skillsTools: 'Marketplaces',
    accountStep: 'Catalog Access', loginTitle: 'Sign in with Email',
    loginLead: 'Verify your email, open the Shopee affiliate link, join Telegram, and answer a quick question. No purchase needed.',
    email: 'Email address', emailInvalid: 'Please enter a valid email address first.',
    emailPlaceholder: 'you@email.com', sendCode: 'Continue',
    accessNote: 'Access lasts 12 hours. Verify again when it expires to pick up where you left off.',
    howEyebrow: 'How It Works', howTitle: 'How Access Works', howSide: 'Three quick steps',
    step1Title: 'Sign in with Email', step1Body: 'Enter your email address and confirm the 6-digit verification code.',
    step2Title: 'Shopee & Telegram', step2Body: 'Open the Shopee link, note the product’s brand name, join Telegram, and answer 1 quick question.',
    step3Title: 'Full Access for 12 Hours', step3Body: 'Browse the full catalog, tutorials, and AI Marketplace directory freely for 12 hours, no purchase needed.',
    moreEyebrow: 'Included Inside', moreSide: 'Free after verification',
    moreTutTitle: 'Practical Tutorials',
    moreTutBadge: '{n} guides',
    moreTutBody: 'Step-by-step guides ready to put into practice, from account setup and direct CDP tricks to practical AI workflows.',
    moreTutCta: 'Sign in to read tutorials',
    moreMarketTitle: 'AI Marketplaces',
    moreMarketBadge: '{n} platforms',
    moreMarketBody: 'Built an AI skill, prompt pack, n8n workflow, or template and want to sell it? Browse active marketplaces with fee, payout, and launch tips.',
    moreMarketCta: 'Sign in to view marketplaces',
    indexTitle: 'Category Index', indexSide: 'Every domain in one catalog',
    otpStep: '01 / Email Verification', otpTitle: 'Enter Verification Code', otpLead: 'Enter the 6-digit code to proceed to the access quiz.',
    otpMeta: 'Email verification', codeFor: 'Code for',
    otpLabel: '6-digit verification code', demoCode: 'Temporary access code:',
    otpInboxNote: 'Check your inbox or spam folder for the 6-digit code from Belajar AI.',
    sendingCode: 'Sending code...', verifyingCode: 'Verifying...',
    otpSendFailed: 'Could not send code to your email. Please try again shortly.',
    otpWrong: 'Incorrect verification code (attempt {n} of 5). Please check the 6-digit code in your email.',
    otpExpiredMax: 'OTP code has expired after 5 failed attempts. Please wait for the cooldown to finish, then resend and enter a new code.',
    fillCode: 'Auto-fill',
    verifyCode: 'Verify & Continue', resend: 'Resend code', changeEmail: 'Change email',
    otpMissing: 'Please enter all six digits first.',
    otpResent: 'A fresh code has been sent. Check your inbox or spam folder.',
    otpAlreadySent: 'A code was already sent to this email. Use the code in your inbox or wait for the cooldown to resend.',
    gateStep: '02 / Unlock Access', gateTitle: 'Open Shopee, Check the Brand',
    gateLead: 'Answer one quick question about the brand to unlock 12 hours of catalog access.',
    gateMeta: 'Synced with the Telegram bot',
    signedIn: 'Email: {email}', telegramAccount: 'Telegram: {user}',
    openShopee: 'Open Shopee Link',
    openShopeeBody: 'Opens in a new tab. Take note of the product’s brand name.',
    confirmTitle: 'Got the brand name?', confirmBody: 'Continue to a quick 1-question check to unlock access.',
    confirm: 'Continue to Quiz',
    gateNote: 'Free, no purchase is required to complete this check.',
    openFirst: 'Open the Shopee link in step 1 first before continuing to the quiz.',
    linkOpened: 'Link opened. Once you see the brand name, continue to the quiz.',
    joinTelegramTitle: 'Gabung ke @SkyzeeReal',
    joinTelegramBody: 'Join the @SkyzeeReal Telegram channel, then tap the check button. The quiz cannot continue until you join.',
    joinTelegram: 'Gabung ke @SkyzeeReal',
    checkTelegram: 'I Have Joined the Channel',
    joinFirst: 'Gabung ke @SkyzeeReal first, then tap the check button.',
    telegramJoined: 'You have successfully joined the @SkyzeeReal channel.',
    newQuestion: 'A fresh link and question are ready. Open the new link to try again.',
    quizStep: '03 / Quick Quiz', quizTitle: 'Which Brand Appeared?', quizLead: 'Select the brand name you saw in the link.',
    quizMeta: 'A right answer unlocks 12 hours immediately', quizBadge: 'Access Quiz · 1 Question',
    question: 'Which brand did you see on Shopee?',
    quizNote: 'If you miss it, a new link and question will be prepared automatically.',
    wrong: 'Not quite. Preparing a new link and question...',
    correct: 'Correct! Catalog access is active for 12 hours.',
    catalogEyebrow: 'Belajar AI Catalog', catalogTitle: 'AI Skill Catalog',
    catalogLead: 'A complete collection of curated AI skills, repos, and tools from Skyzee. Search directly or browse by category.',
    timeLeft: 'Left',
    statusWeb: '{email} · until {time}', statusTelegram: '{user} · until {time}',
    searchLabel: 'Search catalog repos', searchPlaceholder: 'Search repos, authors, or topics...',
    clearSearch: 'Clear search',
    searchTitle: 'Search results', noResults: 'No repos match "{query}". Try a different keyword.',
    categoryCount: '{n} categories', tutorialCount: '{n} tutorials', repoCount: '{n} resources',
    backCatalog: 'Back to catalog', back: 'Back', categoryEyebrow: 'Category',
    prevPage: 'Previous', nextPage: 'Next', pageOf: 'Page {page} / {pages}',
    by: 'by {author}', license: 'License: {name}', examples: 'Skill examples',
    stars: '{n} stars', openRepo: 'Open on {host}',
    repoCredit: 'Source: {author}. All code and content live at the original repository.',
    tutorialBadge: 'Practical Guide', tutorialLabel: 'Read guide',
    menuCategory: 'Category', menuTutorial: 'Tutorial', menuSell: 'Marketplace AI', mainMenu: 'Main menu',
    tutorialLead: 'Step-by-step guides from Skyzee, concise and ready to put into practice.',
    sellBadge: 'Monetize AI Creations',
    sellLead: 'Built an agent skill, prompt pack, automation workflow, template, or AI digital product? Here are active marketplaces where you can start selling right away.',
    sellOpen: 'Visit Platform',
    sellPayoutLabel: 'Payout to',
    sellFeeLabel: 'Fees',
    sellTipsTitle: 'Tips Before You Launch',
    sellTipsNote: 'The AI product, skill, and workflow market is still early, making it a great time to test small products first.',
    backTutorials: 'Back to tutorials',
    previewModes: 'Preview mode', webMode: 'Web', webOpen: 'Web active', tgLocked: 'TG locked', tgOpen: 'TG active', adminMode: 'Admin',
    support: 'Support Me', supportTitle: 'Support Skyzee',
    supportBody: 'Belajar AI is free for everyone. If this catalog helps you, supporting via QRIS helps keep new skills and tutorials coming.',
    supportScan: 'Scan with any payment app that supports QRIS.', supportSave: 'Save QRIS image',
    supportClose: 'Close', creator: 'Creator', footerNav: 'Navigate',
    footerTagline: "Skyzee's curated AI skill catalog, repos, and guides. Every link points to the original author's source.",
    footerRights: 'Belajar AI by Skyzee. Structured AI learning without the runaround.',
    checking: 'Checking your access status...',
    serverError: 'Unable to reach the server. Please try again shortly.',
    logout: 'Log out',
  },
};

const PATHS = {
  mail: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="m3 7 9 6 9-6" /></>,
  inbox: <><path d="M22 12h-6l-2 3h-4l-2-3H2" /><path d="M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.7 4H7.3a2 2 0 0 0-1.8 1.1Z" /></>,
  lock: <><rect x="4" y="11" width="16" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /></>,
  unlock: <><rect x="4" y="11" width="16" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 7.7-1.5" /></>,
  external: <><path d="M15 3h6v6" /><path d="M10 14 21 3" /><path d="M21 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5" /></>,
  check: <><circle cx="12" cy="12" r="9" /><path d="m8.5 12.2 2.4 2.4 4.6-5" /></>,
  help: <><circle cx="12" cy="12" r="9" /><path d="M9.5 9.3A2.6 2.6 0 1 1 12 12.4V14" /><circle cx="12" cy="17.2" r="0.6" fill="currentColor" /></>,
  search: <><circle cx="11" cy="11" r="7" /><path d="m21 21-4.3-4.3" /></>,
  star: <path d="m12 3 2.7 5.6 6.1.8-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1L3.2 9.4l6.1-.8Z" />,
  arrowRight: <><path d="M4 12h15" /><path d="m13 6 6 6-6 6" /></>,
  arrowLeft: <><path d="M20 12H5" /><path d="m11 6-6 6 6 6" /></>,
  clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
  book: <><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V4a2 2 0 0 0-2-2H6.5A2.5 2.5 0 0 0 4 4.5Z" /><path d="M4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5" /></>,
  send: <><path d="m22 2-7 20-4-9-9-4Z" /><path d="M22 2 11 13" /></>,
  bug: <><path d="M8 2v4M16 2v4M5 8h14M4 13h16" /><path d="M7 8a5 5 0 0 1 10 0v7a5 5 0 0 1-10 0Z" /><path d="m4 17 3-2M20 17l-3-2" /></>,
  film: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4" /></>,
  palette: <><path d="M12 22a10 10 0 1 1 10-10c0 2.2-1.8 3.5-4 3.5h-2a2.5 2.5 0 0 0-2 4c.4.7-.3 2.5-2 2.5Z" /><circle cx="7.5" cy="10.5" r="1" fill="currentColor" stroke="none" /><circle cx="12" cy="7.5" r="1" fill="currentColor" stroke="none" /><circle cx="16.5" cy="10.5" r="1" fill="currentColor" stroke="none" /></>,
  file: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" /><path d="M14 2v6h6M9 13h6M9 17h6" /></>,
  megaphone: <><path d="m3 11 18-5v12L3 13v-2Z" /><path d="M11.6 16.8a3 3 0 1 1-5.8-1.6" /></>,
  code: <path d="m16 18 6-6-6-6M8 6l-6 6 6 6" />,
  wrench: <path d="M14.7 6.3a4.5 4.5 0 0 0-6 6L3 18l3 3 5.7-5.7a4.5 4.5 0 0 0 6-6L14 13l-3-3 3.7-3.7Z" />,
  gamepad: <><rect x="2" y="7" width="20" height="11" rx="5.5" /><path d="M7 11v4M5 13h4" /><circle cx="15.5" cy="11.5" r="1" fill="currentColor" stroke="none" /><circle cx="18" cy="14" r="1" fill="currentColor" stroke="none" /></>,
  shield: <><path d="M12 3l7 3v5c0 4.6-3 8.4-7 10-4-1.6-7-5.4-7-10V6Z" /><path d="m9 12 2 2 4-4" /></>,
  users: <><circle cx="9" cy="8" r="3.5" /><path d="M2.5 20c.8-3.2 3.4-5 6.5-5s5.7 1.8 6.5 5" /><path d="M16 5.2a3.5 3.5 0 0 1 0 5.9M18.5 15.4c1.6.7 2.7 2.2 3 4.6" /></>,
  chart: <><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></>,
  globe: <><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c2.5 2.6 3.8 5.7 3.8 9S14.5 18.4 12 21c-2.5-2.6-3.8-5.7-3.8-9S9.5 5.6 12 3Z" /></>,
  spark: <path d="M12 3l1.9 5.6L19.5 10l-5.6 1.9L12 17.5l-1.9-5.6L4.5 10l5.6-1.4Z" />,
  heart: <path d="M12 20.5C7 16.5 3.5 13.2 3.5 9.6 3.5 7 5.4 5 7.9 5c1.6 0 3.1.9 4.1 2.3C13 5.9 14.5 5 16.1 5c2.5 0 4.4 2 4.4 4.6 0 3.6-3.5 6.9-8.5 10.9Z" />,
  x: <path d="M5 5l14 14M19 5 5 19" />,
  logout: <><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" /><path d="m16 17 5-5-5-5" /><path d="M21 12H9" /></>,
  grid: <><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="7" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" /></>,
  store: <><path d="M3 9 5 4h14l2 5" /><path d="M3 9a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0" /><path d="M5 12v8h14v-8" /><path d="M10 20v-5h4v5" /></>,
  video: <><rect x="2.5" y="5.5" width="13.5" height="13" rx="2.2" /><path d="m16 10 5.5-3v10L16 14" /></>,
  cpu: <><rect x="6" y="6" width="12" height="12" rx="2" /><rect x="9.5" y="9.5" width="5" height="5" rx="0.8" /><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4" /></>,
  radar: <><circle cx="12" cy="12" r="9" /><circle cx="12" cy="12" r="4.5" /><path d="M12 12 18.2 5.8" /><circle cx="12" cy="12" r="1" fill="currentColor" stroke="none" /></>,
};

function Icon({ name, className = '' }) {
  return (
    <svg className={`icon ${className}`} viewBox="0 0 24 24" aria-hidden="true">
      {PATHS[name]}
    </svg>
  );
}

function Reveal({ children, delay = 0, className = '', as: Tag = 'div' }) {
  const ref = useRef(null);
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (el.getBoundingClientRect().top < window.innerHeight + 80) {
      setShown(true);
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => {
          if (e.isIntersecting) {
            setShown(true);
            io.disconnect();
          }
        });
      },
      { threshold: 0.01, rootMargin: '0px 0px 80px 0px' }
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);
  return (
    <Tag ref={ref} className={`reveal${shown ? ' in' : ''}${className ? ` ${className}` : ''}`} style={{ '--d': `${delay}ms` }}>
      {children}
    </Tag>
  );
}

export default function Page() {
  const auth = useWebAuth();
  const [lang, setLang] = useState('id');
  const [mode, setMode] = useState('web');
  const [view, setView] = useState('landing');
  const [email, setEmail] = useState('');
  const [emailAlert, setEmailAlert] = useState('');
  const [authBusy, setAuthBusy] = useState(''); // '' | 'sending' | 'verifying'
  const [otp, setOtp] = useState(['', '', '', '', '', '']);
  const [otpAlert, setOtpAlert] = useState(null);
  const [otpCooldownUntil, setOtpCooldownUntil] = useState(0);
  const [otpFails, setOtpFails] = useState(0);
  const privySyncedRef = useRef('');
  const [linkIdx, setLinkIdx] = useState(0);
  const [linkOpened, setLinkOpened] = useState(false);
  const [telegramJoined, setTelegramJoined] = useState(false);
  const [telegramJoinUrl, setTelegramJoinUrl] = useState('https://t.me/SkyzeeReal');
  const [telegramJoinClicked, setTelegramJoinClicked] = useState(false);
  const [gateAlert, setGateAlert] = useState(null);
  const [options, setOptions] = useState([]);
  const [picked, setPicked] = useState('');
  const [quizAlert, setQuizAlert] = useState(null);
  const [unlockUntil, setUnlockUntil] = useState(0);
  const [lifetime, setLifetime] = useState(false);
  const [serverMode, setServerMode] = useState(null); // 'miniapp' | 'web' | null (mock preview)
  const [goUrl, setGoUrl] = useState('');
  const [tgUser, setTgUser] = useState('');
  const initDataRef = useRef('');
  const [now, setNow] = useState(0);
  const [demoFromUrl, setDemoFromUrl] = useState(false);
  const [telegramId, setTelegramId] = useState('');
  const [scrolled, setScrolled] = useState(false);
  const [supportOpen, setSupportOpen] = useState(false);
  const [liveStars, setLiveStars] = useState({});
  // Star real-time dari API GitHub lewat /api/stars (di-cache server).
  useEffect(() => {
    if (localPreview || view !== 'catalog') return;
    let alive = true;
    fetch('/api/stars')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (alive && data && data.stars) setLiveStars(data.stars);
      })
      .catch(() => {});
    return () => { alive = false; };
  }, [view]);
  const repoStars = (repo) => {
    const m = String(repo.url || '').match(/github\.com\/([\w.-]+)\/([\w.-]+)/);
    if (m) {
      const live = liveStars[`${m[1]}/${m[2]}`.toLowerCase()];
      if (typeof live === 'number') return live;
    }
    return repo.stars;
  };
  useEffect(() => {
    if (!supportOpen) return;
    const onKey = (e) => { if (e.key === 'Escape') setSupportOpen(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [supportOpen]);
  const progressRef = useRef(null);
  const otpRefs = useRef([]);
  const timers = useRef([]);

  const t = COPY[lang];
  const tr = (key, values = {}) =>
    (t[key] || key).replace(/\{(\w+)\}/g, (_, k) => values[k] ?? '');
  const locale = lang === 'id' ? 'id-ID' : 'en-GB';
  const num = (n) => Number(n).toLocaleString(locale);
  const catLabel = (name) => data.categories.find(c => c.name === name)?.label?.[lang] || name;
  const unlocked = lifetime || (unlockUntil > 0 && unlockUntil > now);

  useEffect(() => {
    setNow(Date.now());
    try {
      const saved = localStorage.getItem('belajarai.language');
      if (saved === 'en' || saved === 'id') setLang(saved);
    } catch {}
    migrateCatalogHash();
    const params = new URLSearchParams(window.location.search);
    if (localPreview) {
      if (params.get('admin') === '1') {
        window.location.replace('/admin');
        return;
      }
      if (params.has('access')) {
        setEmail('skyzee@example.com');
        return;
      }
      if (params.get('tg') === '1') {
        setMode('telegram');
        setTelegramId('preview');
        setTgUser('@Skyzee');
      } else {
        setEmail('skyzee@example.com');
      }
      setUnlockUntil(Date.now() + 12 * 3600 * 1000);
      setView('catalog');
      return;
    }
    if (process.env.NODE_ENV === 'development' && params.get('unlocked') === '1') setDemoFromUrl(true);
    const tg = window.Telegram && window.Telegram.WebApp;
    const initData = tg && tg.initData ? tg.initData : '';
    if (initData) {
      // Mini App asli: identitas + unlock dari server (DB bot), bukan lokal.
      try { tg.ready(); tg.expand(); } catch {}
      initDataRef.current = initData;
      const u = tg.initDataUnsafe && tg.initDataUnsafe.user;
      if (u?.id) setTelegramId(String(u.id));
      if (u) setTgUser(u.username ? '@' + u.username : (u.first_name || ''));
      setMode('telegram');
      setServerMode('miniapp');
      setView('gate');
      setGateAlert({ kind: 'info', key: 'checking' });
      apiPost('/miniapp/session', { init_data: initData })
        .then((payload) => applySession(payload))
        .catch(() => setGateAlert({ kind: 'bad', key: 'serverError' }));
    } else if (params.get('admin') === '1') {
      setView('admin-login');
    } else if (params.get('tg') === '1') {
      setMode('telegram');
      if (process.env.NODE_ENV === 'development' && params.get('unlocked') === '1') {
        setUnlockUntil(Date.now() + (7 * 3600 + 42 * 60) * 1000);
        setView('catalog');
      } else {
        setView('gate');
        // Script Telegram bisa telat termuat: poll initData sebentar,
        // kalau muncul beralih ke sesi server asli (bukan mock preview).
        let tries = 0;
        const poll = setInterval(() => {
          tries += 1;
          const tgNow = window.Telegram && window.Telegram.WebApp;
          const dataNow = tgNow && tgNow.initData ? tgNow.initData : '';
          if (dataNow) {
            clearInterval(poll);
            try { tgNow.ready(); tgNow.expand(); } catch {}
            initDataRef.current = dataNow;
            const u = tgNow.initDataUnsafe && tgNow.initDataUnsafe.user;
            if (u?.id) setTelegramId(String(u.id));
            if (u) setTgUser(u.username ? '@' + u.username : (u.first_name || ''));
            setServerMode('miniapp');
            setGateAlert({ kind: 'info', key: 'checking' });
            apiPost('/miniapp/session', { init_data: dataNow })
              .then((payload) => applySession(payload))
              .catch(() => setGateAlert({ kind: 'bad', key: 'serverError' }));
          } else if (tries >= 30) {
            clearInterval(poll);
          }
        }, 100);
      }
    } else if (process.env.NODE_ENV !== 'production' && params.get('unlocked') === '1') {
      setMode('web');
      setEmail('skyzee@example.com');
      setUnlockUntil(Date.now() + (11 * 3600 + 58 * 60) * 1000);
      setView('catalog');
    } else {
      let savedEmail = '';
      try { savedEmail = (localStorage.getItem(STORAGE_EMAIL) || '').trim(); } catch {}
      if (savedEmail) {
        // Pulihkan langsung via cookie sesi first-party `web_session` supaya
        // balik dari /admin atau refresh tidak pernah logout atau flash login.
        setEmail(savedEmail);
        apiPost('/web/session', { email: savedEmail })
          .then((payload) => {
            const resolved = (payload.user && payload.user.email) || savedEmail;
            privySyncedRef.current = resolved;
            setEmail(resolved);
            try { localStorage.setItem(STORAGE_EMAIL, resolved); } catch {}
            setServerMode('web');
            applySession(payload);
          })
          .catch(() => {
            if (!PRIVY_CONFIGURED) {
              if (process.env.NODE_ENV !== 'production') {
                if (isLifetimeEmail(savedEmail)) {
                  setLifetime(true);
                  setView('catalog');
                  return;
                }
                let savedUntil = 0;
                try { savedUntil = Number(localStorage.getItem(STORAGE_UNLOCK) || 0); } catch {}
                setGateAlert(null);
                if (savedUntil > Date.now()) {
                  setUnlockUntil(savedUntil);
                  setView('catalog');
                } else {
                  setView('gate');
                }
              } else {
                setView('gate');
                setGateAlert({ kind: 'bad', key: 'serverError' });
              }
            }
            // Jika Privy aktif dan cookie belum ada/expired, biarkan useEffect
            // Privy di bawah yang memulihkan sesi lewat Bearer token Privy.
          });
      }
    }
  }, []);

  // Auto-restore sesi login Privy per device saat refresh/buka ulang.
  useEffect(() => {
    if (!auth.enabled || !auth.ready || !auth.authenticated || !auth.email) return;
    if (mode !== 'web' || view.startsWith('admin') || demoFromUrl) return;
    if (privySyncedRef.current === auth.email) return;
    privySyncedRef.current = auth.email;
    const verifiedEmail = auth.email;
    setEmail(verifiedEmail);
    try { localStorage.setItem(STORAGE_EMAIL, verifiedEmail); } catch {}
    if (view === 'landing' || view === 'otp') {
      setView('gate');
      setGateAlert({ kind: 'info', key: 'checking' });
      webApiPost('/web/session', { email: verifiedEmail })
        .then((payload) => {
          setServerMode('web');
          applySession(payload);
        })
        .catch(() => {
          if (process.env.NODE_ENV !== 'production') {
            if (isLifetimeEmail(verifiedEmail)) {
              setLifetime(true);
              setGateAlert(null);
              setView('catalog');
              return;
            }
            let savedUntil = 0;
            try { savedUntil = Number(localStorage.getItem(STORAGE_UNLOCK) || 0); } catch {}
            setGateAlert(null);
            if (savedUntil > Date.now()) {
              setUnlockUntil(savedUntil);
              setView('catalog');
            } else {
              setView('gate');
            }
          } else {
            setGateAlert({ kind: 'bad', key: 'serverError' });
          }
        });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [auth.enabled, auth.ready, auth.authenticated, auth.email, mode, view, demoFromUrl]);

  useEffect(() => {
    document.documentElement.lang = lang;
    document.title = t.pageTitle;
  }, [lang, t.pageTitle]);

  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    if (!unlocked && unlockUntil > 0 && ['catalog', 'category', 'repo', 'tutorial'].includes(view)) {
      if (serverMode) {
        refreshServerSession();
      } else {
        newQuestion((linkIdx + 1) % SHOPEE.length);
      }
      setView('gate');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [now]);

  useEffect(() => {
    let raf = 0;
    const onScroll = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const max = document.documentElement.scrollHeight - window.innerHeight;
        const p = max > 0 ? Math.min(1, window.scrollY / max) : 0;
        if (progressRef.current) progressRef.current.style.width = `${p * 100}%`;
        setScrolled(window.scrollY > 12);
      });
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      window.removeEventListener('scroll', onScroll);
      cancelAnimationFrame(raf);
    };
  }, [view]);

  useEffect(() => () => timers.current.forEach(clearTimeout), []);

  function later(fn, ms) {
    timers.current.push(setTimeout(fn, ms));
  }

  function go(next) {
    setView(next);
    window.scrollTo({ top: 0, behavior: 'instant' });
  }

  function changeLang(next) {
    setLang(next);
    try {
      localStorage.setItem('belajarai.language', next);
    } catch {}
  }

  function newQuestion(idx) {
    setLinkIdx(idx);
    setLinkOpened(false);
    setPicked('');
    setQuizAlert(null);
    setGateAlert(null);
  }

  async function apiPost(path, body, bearerToken = null) {
    const headers = { 'Content-Type': 'application/json' };
    if (bearerToken) headers.Authorization = `Bearer ${bearerToken}`;
    const res = await fetch(path, {
      method: 'POST',
      credentials: 'same-origin',
      headers,
      body: JSON.stringify(body),
    });
    const payload = await res.json().catch(() => null);
    if (!res.ok || !payload || payload.ok !== true) {
      throw new Error((payload && payload.error) || 'request failed');
    }
    return payload;
  }

  async function webApiPost(path, body) {
    let token = null;
    if (auth.enabled && typeof auth.getAccessToken === 'function') {
      try { token = await auth.getAccessToken(); } catch {}
      if (!token) {
        await new Promise((r) => setTimeout(r, 350));
        try { token = await auth.getAccessToken(); } catch {}
      }
    }
    return apiPost(path, body, token);
  }

  function applyQuiz(quiz) {
    if (!quiz) return;
    setGoUrl(quiz.go_url || '');
    setLinkOpened(!!quiz.link_opened);
    if (quiz.options) setOptions(quiz.options);
    setPicked('');
    setQuizAlert(null);
  }

  function applyTelegram(telegram) {
    if (!telegram) return;
    setTelegramJoined(!!telegram.joined);
    if (telegram.join_url) setTelegramJoinUrl(telegram.join_url);
  }

  function applySession(payload) {
    applyTelegram(payload.telegram);
    if (payload.unlocked && (payload.lifetime || payload.unlock_until)) {
      setLifetime(Boolean(payload.lifetime));
      setUnlockUntil(payload.unlock_until ? Date.parse(payload.unlock_until) : 0);
      setNow(Date.now());
      setGateAlert(null);
      go('catalog');
    } else {
      setLifetime(false);
      setUnlockUntil(0);
      applyQuiz(payload.quiz);
      setGateAlert(null);
      go('gate');
    }
  }

  function refreshServerSession() {
    if (serverMode === 'miniapp') {
      apiPost('/miniapp/session', { init_data: initDataRef.current })
        .then(applySession)
        .catch(() => setGateAlert({ kind: 'bad', key: 'serverError' }));
    } else if (serverMode === 'web') {
      webApiPost('/web/session', { email })
        .then(applySession)
        .catch(() => setGateAlert({ kind: 'bad', key: 'serverError' }));
    }
  }

  async function logout() {
    privySyncedRef.current = '';
    if (!localPreview) try {
      await fetch('/web/logout', { method: 'POST', credentials: 'same-origin' });
    } catch {}
    if (auth.enabled && typeof auth.logout === 'function') {
      try { await auth.logout(); } catch {}
    }
    try {
      localStorage.removeItem(STORAGE_EMAIL);
      localStorage.removeItem(STORAGE_UNLOCK);
    } catch {}
    setEmail('');
    setEmailAlert('');
    setAuthBusy('');
    setOtp(['', '', '', '', '', '']);
    setOtpAlert(null);
    setLifetime(false);
    setUnlockUntil(0);
    setServerMode(null);
    setGoUrl('');
    setLinkOpened(false);
    setTelegramJoined(false);
    setTelegramJoinClicked(false);
    setGateAlert(null);
    setQuizAlert(null);
    setPicked('');
    setDemoFromUrl(false);
    if (typeof window !== 'undefined') {
      window.history.replaceState({}, '', localPreview ? '/?access=1' : '/');
    }
    go('landing');
  }

  async function submitLogin(e) {
    e.preventDefault();
    if (authBusy) return;
    const value = email.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)) {
      setEmailAlert(tr('emailInvalid'));
      return;
    }
    if (!localPreview && (!auth.enabled || !auth.ready || typeof auth.sendCode !== 'function')) {
      setEmailAlert(tr('serverError'));
      return;
    }
    setEmail(value);
    setEmailAlert('');
    setOtp(['', '', '', '', '', '']);

    // Jika cooldown 1 menit untuk email ini masih aktif, JANGAN kirim kode baru.
    const saved = localPreview ? {until:0, fails:0} : getOtpState(value);
    if (saved.until > Date.now()) {
      setOtpCooldownUntil(saved.until);
      setOtpFails(saved.fails);
      setNow(Date.now());
      setOtpAlert(
        saved.fails >= OTP_MAX_ATTEMPTS
          ? { kind: 'bad', key: 'otpExpiredMax' }
          : { kind: 'info', key: 'otpAlreadySent' }
      );
      go('otp');
      later(() => otpRefs.current[0]?.focus(), 120);
      return;
    }

    setOtpAlert(null);
    setOtpFails(0);
    if (auth.enabled && typeof auth.sendCode === 'function') {
      setAuthBusy('sending');
      try {
        await auth.sendCode({ email: value });
        const nextUntil = setOtpCooldown(value);
        setOtpCooldownUntil(nextUntil);
        setNow(Date.now());
        setAuthBusy('');
        go('otp');
        later(() => otpRefs.current[0]?.focus(), 120);
      } catch {
        setAuthBusy('');
        setEmailAlert(tr('otpSendFailed'));
      }
      return;
    }
    const nextUntil = setOtpCooldown(value);
    setOtpCooldownUntil(nextUntil);
    setNow(Date.now());
    go('otp');
    later(() => otpRefs.current[0]?.focus(), 120);
  }

  async function resendOtp() {
    if (authBusy) return;
    if (!localPreview && (!auth.enabled || !auth.ready || typeof auth.sendCode !== 'function')) {
      setOtpAlert({ kind: 'bad', key: 'serverError' });
      return;
    }
    const saved = getOtpState(email);
    if (saved.until > Date.now()) {
      setOtpCooldownUntil(saved.until);
      setNow(Date.now());
      return;
    }
    setOtp(['', '', '', '', '', '']);
    setOtpFails(0);
    if (auth.enabled && typeof auth.sendCode === 'function') {
      setAuthBusy('sending');
      try {
        await auth.sendCode({ email });
        const nextUntil = setOtpCooldown(email);
        setOtpCooldownUntil(nextUntil);
        setNow(Date.now());
        setOtpAlert({ kind: 'info', key: 'otpResent' });
      } catch {
        setOtpAlert({ kind: 'bad', key: 'otpSendFailed' });
      } finally {
        setAuthBusy('');
      }
    } else {
      const nextUntil = setOtpCooldown(email);
      setOtpCooldownUntil(nextUntil);
      setNow(Date.now());
      setOtpAlert({ kind: 'info', key: 'otpResent' });
    }
    otpRefs.current[0]?.focus();
  }

  function setDigit(i, value) {
    const digit = value.replace(/\D/g, '').slice(-1);
    setOtp((prev) => {
      const next = [...prev];
      next[i] = digit;
      return next;
    });
    if (digit && i < 5) otpRefs.current[i + 1]?.focus();
  }

  function otpKey(i, e) {
    if (e.key === 'Backspace' && !otp[i] && i > 0) otpRefs.current[i - 1]?.focus();
  }

  function otpPaste(i, e) {
    const digits = (e.clipboardData.getData('text') || '').replace(/\D/g, '').slice(0, 6);
    if (digits.length > 1) {
      e.preventDefault();
      setOtp((prev) => {
        const next = [...prev];
        [...digits].forEach((d, j) => {
          if (i + j < 6) next[i + j] = d;
        });
        return next;
      });
      otpRefs.current[Math.min(i + digits.length, 5)]?.focus();
    }
  }

  async function submitOtp(e) {
    e.preventDefault();
    if (authBusy) return;
    if (otpFails >= OTP_MAX_ATTEMPTS) {
      setOtpAlert({ kind: 'bad', key: 'otpExpiredMax' });
      return;
    }
    if (otp.some((d) => !d)) {
      setOtpAlert({ kind: 'bad', key: 'otpMissing' });
      return;
    }
    setOtpAlert(null);
    if (localPreview) {
      if (otp.join('') !== '123456') {
        setOtpAlert({kind:'bad',key:'otpWrong',values:{n:1}});
        return;
      }
      newQuestion(0);
      go('gate');
      return;
    }
    if (!auth.enabled || !auth.ready || typeof auth.loginWithCode !== 'function') {
      setOtpAlert({ kind: 'bad', key: 'serverError' });
      return;
    }
    setAuthBusy('verifying');
    try {
      await auth.loginWithCode({ code: otp.join('') });
      privySyncedRef.current = email;
    } catch (err) {
      const msg = String((err && err.message) || err || '').toLowerCase();
      const exhausted = msg.includes('too many') || msg.includes('max') || msg.includes('invalidated') || msg.includes('expired');
      const nextFails = exhausted ? OTP_MAX_ATTEMPTS : otpFails + 1;
      setOtpFails(nextFails);
      if (otpCooldownUntil > Date.now()) {
        saveOtpState(email, otpCooldownUntil, nextFails);
      }
      setAuthBusy('');
      setOtp(['', '', '', '', '', '']);
      if (nextFails >= OTP_MAX_ATTEMPTS) {
        setOtpAlert({ kind: 'bad', key: 'otpExpiredMax' });
      } else {
        setOtpAlert({ kind: 'bad', key: 'otpWrong', values: { n: nextFails } });
        otpRefs.current[0]?.focus();
      }
      return;
    }
    try {
      // State web di DB (web_users): sudah unlock langsung katalog.
      const payload = await webApiPost('/web/session', { email });
      try { localStorage.setItem(STORAGE_EMAIL, email); } catch {}
      setServerMode('web');
      setAuthBusy('');
      applySession(payload);
    } catch {
      setAuthBusy('');
      if (process.env.NODE_ENV !== 'production') {
        try { localStorage.setItem(STORAGE_EMAIL, email); } catch {}
        if (isLifetimeEmail(email)) {
          setLifetime(true);
          go('catalog');
        } else {
          newQuestion(linkIdx);
          go('gate');
        }
      } else {
        setOtpAlert({ kind: 'bad', key: 'serverError' });
      }
    }
  }

  async function checkTelegram(auto = false) {
    if (!serverMode && process.env.NODE_ENV === 'production') {
      setGateAlert({ kind: 'bad', key: 'serverError' });
      return;
    }
    if (serverMode === 'web' && !telegramJoined && !telegramJoinClicked) {
      setGateAlert({ kind: 'bad', key: 'joinFirst' });
      return;
    }
    if (serverMode) {
      try {
        const payload = serverMode === 'miniapp'
          ? await apiPost('/miniapp/telegram-check', { init_data: initDataRef.current })
          : await webApiPost('/web/telegram-check', { email });
        applyTelegram(payload.telegram);
        if (payload.joined || !auto) {
          setGateAlert(payload.joined
            ? { kind: 'ok', key: 'telegramJoined' }
            : { kind: 'bad', key: 'joinFirst' });
        }
      } catch {
        setGateAlert({ kind: 'bad', key: 'serverError' });
      }
      return;
    }
    if (!telegramJoinClicked) {
      setGateAlert({ kind: 'bad', key: 'joinFirst' });
      return;
    }
    setTelegramJoined(true);
    setGateAlert({ kind: 'ok', key: 'telegramJoined' });
  }

  // Mini App: setelah klik join dan kembali ke app, cek API otomatis
  // supaya centangnya muncul sendiri tanpa ketuk tombol cek.
  useEffect(() => {
    if (serverMode !== 'miniapp' || telegramJoined || !telegramJoinClicked) return undefined;
    const onReturn = () => {
      if (document.visibilityState === 'visible') checkTelegram(true);
    };
    document.addEventListener('visibilitychange', onReturn);
    window.addEventListener('focus', onReturn);
    return () => {
      document.removeEventListener('visibilitychange', onReturn);
      window.removeEventListener('focus', onReturn);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [serverMode, telegramJoined, telegramJoinClicked]);

  async function confirmGate() {
    if (!serverMode && process.env.NODE_ENV === 'production') {
      setGateAlert({ kind: 'bad', key: 'serverError' });
      return;
    }
    if (serverMode) {
      try {
        const payload = serverMode === 'miniapp'
          ? await apiPost('/miniapp/quiz-open', { init_data: initDataRef.current })
          : await webApiPost('/web/quiz-open', { email });
        applyTelegram(payload.telegram);
        if (!payload.verified) {
          if (payload.reason === 'telegram') {
            setGateAlert({ kind: 'bad', key: 'joinFirst' });
          } else {
            setLinkOpened(false);
            setGateAlert({ kind: 'bad', key: 'openFirst' });
          }
          return;
        }
        applyQuiz(payload.quiz);
        setGateAlert(null);
        go('quiz');
      } catch {
        setGateAlert({ kind: 'bad', key: 'serverError' });
      }
      return;
    }
    if (!telegramJoined) {
      setGateAlert({ kind: 'bad', key: 'joinFirst' });
      return;
    }
    if (!linkOpened) {
      setGateAlert({ kind: 'bad', key: 'openFirst' });
      return;
    }
    const opts = SHOPEE.map((s) => s.brand);
    for (let i = opts.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [opts[i], opts[j]] = [opts[j], opts[i]];
    }
    setOptions(opts);
    setPicked('');
    setQuizAlert(null);
    go('quiz');
  }

  async function answer(brand) {
    if (!serverMode && process.env.NODE_ENV === 'production') {
      setQuizAlert({ kind: 'bad', key: 'serverError' });
      return;
    }
    if (picked) return;
    setPicked(brand);
    if (serverMode) {
      try {
        const payload = serverMode === 'miniapp'
          ? await apiPost('/miniapp/quiz-answer', { init_data: initDataRef.current, answer: brand })
          : await webApiPost('/web/quiz-answer', { email, answer: brand });
        applyTelegram(payload.telegram);
        if (payload.status === 'telegram_not_joined') {
          setPicked('');
          setGateAlert({ kind: 'bad', key: 'joinFirst' });
          go('gate');
        } else if (payload.status === 'correct') {
          setQuizAlert({ kind: 'ok', key: 'correct' });
          setUnlockUntil(Date.parse(payload.unlock_until));
          setNow(Date.now());
          later(() => go('catalog'), 750);
        } else {
          setQuizAlert({ kind: 'bad', key: 'wrong' });
          later(() => {
            applyQuiz(payload.quiz);
            setGateAlert({ kind: 'info', key: 'newQuestion' });
            go('gate');
          }, 1500);
        }
      } catch {
        setPicked('');
        setQuizAlert({ kind: 'bad', key: 'serverError' });
      }
      return;
    }
    if (brand === SHOPEE[linkIdx].brand) {
      const until = Date.now() + 12 * 3600 * 1000;
      setQuizAlert({ kind: 'ok', key: 'correct' });
      if (localPreview) {
        const target = new URL(window.location.href);
        target.searchParams.delete('access');
        window.history.replaceState({}, '', target);
      }
      setUnlockUntil(until);
      setNow(Date.now());
      if (mode === 'web' && !localPreview) {
        try { localStorage.setItem(STORAGE_UNLOCK, String(until)); } catch {}
      }
      later(() => go('catalog'), 750);
    } else {
      setQuizAlert({ kind: 'bad', key: 'wrong' });
      later(() => {
        newQuestion((linkIdx + 1) % SHOPEE.length);
        setGateAlert({ kind: 'info', key: 'newQuestion' });
        go('gate');
      }, 1500);
    }
  }

  const remain = Math.max(0, unlockUntil - now);
  const otpCooldownSec = otpCooldownUntil > now ? Math.ceil((otpCooldownUntil - now) / 1000) : 0;
  const countdown = [Math.floor(remain / 3600000), Math.floor((remain % 3600000) / 60000), Math.floor((remain % 60000) / 1000)]
    .map((x) => String(x).padStart(2, '0'))
    .join(':');

  function selectPreview(route) {
    window.history.replaceState({}, '', catalogPath(route, window.location.search));
    const field = document.getElementById('emailInput');
    field?.focus({preventScroll: true});
    field?.scrollIntoView({behavior: 'smooth', block: 'center'});
  }

  function demoGo(kind) {
    const path = window.location.pathname;
    const map = {
      web: '',
      'web-unlocked': '?unlocked=1',
      'tg-locked': '?tg=1',
      'tg-unlocked': '?tg=1&unlocked=1',
    };
    window.location.href = path + (map[kind] ?? '');
  }

  const langToggle = (
    <div className="language" role="group" aria-label={t.language}>
      <button type="button" data-lang="id" aria-pressed={lang === 'id'} aria-label="Bahasa Indonesia" onClick={() => changeLang('id')}>ID</button>
      <button type="button" data-lang="en" aria-pressed={lang === 'en'} aria-label="English" onClick={() => changeLang('en')}>EN</button>
    </div>
  );

  const alertBox = (alert) =>
    alert ? (
      <div className={`alert ${alert.kind} show`} role="status">
        {tr(alert.key, alert.values)}
      </div>
    ) : null;

  const supportButton = (
    <button type="button" className="support-btn" aria-label={t.support} onClick={() => setSupportOpen(true)}>
      <Icon name="heart" className="sm" />
      <span>{t.support}</span>
    </button>
  );

  const supportModal = supportOpen && (
    <div className="modal-backdrop" role="presentation" onClick={() => setSupportOpen(false)}>
      <div
        className="support-modal"
        role="dialog"
        aria-modal="true"
        aria-label={t.supportTitle}
        onClick={(e) => e.stopPropagation()}
      >
        <button type="button" className="modal-close" aria-label={t.supportClose} onClick={() => setSupportOpen(false)}>
          <Icon name="x" className="sm" />
        </button>
        <span className="eyebrow">{t.support}</span>
        <h2>{t.supportTitle}</h2>
        <p className="muted small">{t.supportBody}</p>
        <div className="qris-frame">
          <img src={QRIS_SRC} alt="QRIS SKYZEE - TELECOMMUNICATION" />
        </div>
        <p className="note">{t.supportScan}</p>
        <a className="text-action" href={QRIS_SRC} download="qris-skyzee.jpg">{t.supportSave}</a>
      </div>
    </div>
  );

  const footer = (
    <footer className="site">
      <div className="footer-grid">
        <div className="footer-brand">
          <a className="logo" href="./" onClick={(e) => { e.preventDefault(); go(unlocked ? 'catalog' : 'landing'); }}>
            <img src={LOGO_SRC} alt={t.logoAlt} width="40" height="40" />
            <span>
              <span className="logo-title">Belajar <b>AI</b></span>
              <small>{lang === 'id' ? 'oleh Skyzee' : 'by Skyzee'}</small>
            </span>
          </a>
          <p>{t.footerTagline}</p>
        </div>
        <nav className="footer-col" aria-label={t.footerNav}>
          <h3>{t.footerNav}</h3>
          <button type="button" onClick={()=>selectPreview({tab:'explore'})}>{t.menuCategory}</button>
          <button type="button" onClick={()=>selectPreview({tab:'tutorial'})}>{t.menuTutorial}</button>
          <button type="button" onClick={()=>selectPreview({tab:'prompts'})}>{lang === 'id' ? 'Prompt AI' : 'AI Prompts'}</button>
          <button type="button" onClick={()=>selectPreview({tab:'market'})}>{t.menuSell}</button>
          <a href={localPreview ? '/bot-preview' : 'https://t.me/BelajarAI_SkyBOT'} target="_blank" rel="noopener noreferrer">Telegram Bot</a>
        </nav>
        <div className="footer-col">
          <h3>{t.creator}</h3>
          <a className="creator-link" href="https://www.threads.net/@rizianazubistra" target="_blank" rel="noopener noreferrer">
            <svg className="brand-icon threads-icon" viewBox="0 0 640 640" aria-hidden="true"><path d="M427.5 299.7c2.2.9 4.2 1.9 6.3 2.8c29.2 14.1 50.6 35.2 61.8 61.4c15.7 36.5 17.2 95.8-30.3 143.2c-36.2 36.2-80.3 52.5-142.6 53h-.3c-70.2-.5-124.1-24.1-160.4-70.2c-32.3-41-48.9-98.1-49.5-169.6v-.5c.5-71.5 17.1-128.6 49.4-169.6c36.3-46.1 90.3-69.7 160.5-70.2h.3c70.3.5 124.9 24 162.3 69.9c18.4 22.7 32 50 40.6 81.7l-40.4 10.8c-7.1-25.8-17.8-47.8-32.2-65.4c-29.2-35.8-73-54.2-130.5-54.6c-57 .5-100.1 18.8-128.2 54.4c-26.2 33.3-39.8 81.5-40.3 143.2c.5 61.7 14.1 109.9 40.3 143.3c28 35.6 71.2 53.9 128.2 54.4c51.4-.4 85.4-12.6 113.7-40.9c32.3-32.2 31.7-71.8 21.4-95.9c-6.1-14.2-17.1-26-31.9-34.9c-3.7 26.9-11.8 48.3-24.7 64.8c-17.1 21.8-41.4 33.6-72.7 35.3c-23.6 1.3-46.3-4.4-63.9-16c-20.8-13.8-33-34.8-34.3-59.3c-2.5-48.3 35.7-83 95.2-86.4c21.1-1.2 40.9-.3 59.2 2.8c-2.4-14.8-7.3-26.6-14.6-35.2c-10-11.7-25.6-17.7-46.2-17.8h-.7c-16.6 0-39 4.6-53.3 26.3l-34.4-23.6c19.2-29.1 50.3-45.1 87.8-45.1h.8c62.6.4 99.9 39.5 103.7 107.7l-.2.2zm-156 68.8c1.3 25.1 28.4 36.8 54.6 35.3c25.6-1.4 54.6-11.4 59.5-73.2c-13.2-2.9-27.8-4.4-43.4-4.4c-4.8 0-9.6.1-14.4.4c-42.9 2.4-57.2 23.2-56.2 41.8z" /></svg>
            <span>@rizianazubistra</span>
          </a>
          <a className="creator-link" href="https://x.com/SkyzeeReal" target="_blank" rel="noopener noreferrer">
            <svg className="brand-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z" /></svg>
            <span>@SkyzeeReal</span>
          </a>
        </div>
      </div>
      <div className="footer-bottom">
        <span>© {new Date().getFullYear()} {t.footerRights}</span>
        <span className="mono">@BelajarAI_SkyBOT</span>
      </div>
    </footer>
  );

  if (localPreview && !now) return <div className="sky-loading" role="status">Memuat Belajar AI…</div>;

  if (view === 'catalog' && unlocked) {
    const identity = mode === 'telegram' ? tgUser : email;
    const accountKey = mode === 'telegram' ? telegramId || tgUser : email.toLowerCase();
    return <>
      <Catalog lang={lang} changeLang={changeLang} mode={mode} identity={identity}
        accountKey={mode + '.' + accountKey} logout={logout} stars={repoStars}
        countdown={countdown} lifetime={lifetime} support={() => setSupportOpen(true)}
        renderBody={body => renderBody(body,lang)}
        sendFeedback={body => mode === 'telegram'
          ? apiPost('/miniapp/feedback', {...body, init_data: initDataRef.current})
          : webApiPost('/web/feedback', {...body, email})} />
      {supportModal}
    </>;
  }

  const completed = Number(mode === 'web' && view !== 'otp') + Number(linkOpened) + Number(telegramJoined) + Number(quizAlert?.kind === 'ok');
  const steps = mode === 'web' ? 4 : 3;
  const progress = <div className="access-progress">
    <span>{lang === 'id' ? 'Progres akses' : 'Access progress'} · {completed}/{steps}</span>
    <progress value={completed} max={steps} />
  </div>;

  return (
    <div className="sky-access" data-view={view} data-mode={mode}>
      {localPreview && <div className="preview-access">{lang === 'id' ? 'Demo lokal' : 'Local demo'} · <a href="/">{lang === 'id' ? 'Kembali ke katalog' : 'Back to catalog'}</a></div>}
      <div className="scroll-progress"  ref={progressRef} aria-hidden="true" />
      {mode === 'telegram' ? (
        <div className="tg-bar">
          <img src={LOGO_SRC} alt={t.logoAlt} width="36" height="36" />
          <div className="tg-title">
            Belajar AI
            <small>{t.telegramMini}</small>
          </div>
          {supportButton}
          {langToggle}
        </div>
      ) : (
        <header className={`site${scrolled ? ' scrolled' : ''}`}>
          <div className="header-in">
            <a className="logo" href="./" onClick={(e) => { e.preventDefault(); go(unlocked ? 'catalog' : 'landing'); }}>
              <img src={LOGO_SRC} alt={t.logoAlt} width="40" height="40" />
              <span>
                <span className="logo-title">Belajar <b>AI</b></span>
                <small>{lang === 'id' ? 'oleh Skyzee' : 'by Skyzee'}</small>
              </span>
            </a>
            <div className="header-right">
              {supportButton}
              <span className={`pill${unlocked ? ' open' : ''}`}>
                <span className="dot" />
                {unlocked ? t.accessOpen : t.accessLocked}
              </span>
              {email && ['gate', 'quiz', 'catalog', 'category', 'repo', 'tutorial'].includes(view) && (
                <button type="button" className="logout-btn" onClick={logout} title={t.logout} aria-label={t.logout}>
                  <Icon name="logout" className="sm" />
                  <span>{t.logout}</span>
                </button>
              )}
              {langToggle}
            </div>
          </div>
        </header>
      )}

      <main className="wrap">
        <div key={view + lang} className="view-anim">
          {view === 'landing' && (
            <>
              <Landing {...{lang, t, email, setEmail, emailAlert, authBusy, submitLogin, selectPreview}} />
              {footer}
            </>
          )}

          {view === 'otp' && (
            <section className="flow-layout">
              <div className="flow-heading">
                <span className="eyebrow">{t.otpStep}</span>
                <h1>{t.otpTitle}</h1>
                <p className="lead">{t.otpLead}</p>
                {progress}
                <div className="flow-meta"><Icon name="mail" /><span>{t.otpMeta}</span></div>
              </div>
              <div className="card gate-box">
                <div className="otp-ico"><Icon name="inbox" /></div>
                <p className="small muted">{t.codeFor}</p>
                <p className="otp-email">{email}</p>
                <form onSubmit={submitOtp}>
                  <fieldset>
                    <legend>{t.otpLabel}</legend>
                    <div className="otp-row">
                      {otp.map((d, i) => (
                        <input
                          key={i}
                          ref={(el) => { otpRefs.current[i] = el; }}
                          type="text"
                          inputMode="numeric"
                          autoComplete="off"
                          data-otp-digit={i + 1}
                          aria-label={`${t.otpLabel} ${i + 1}`}
                          value={d}
                          onChange={(e) => setDigit(i, e.target.value)}
                          onKeyDown={(e) => otpKey(i, e)}
                          onPaste={(e) => otpPaste(i, e)}
                        />
                      ))}
                    </div>
                  </fieldset>
                  {!localPreview ? (
                    <p className="note" style={{ marginBottom: 18 }}>{t.otpInboxNote}</p>
                  ) : (
                    <div className="otp-note">
                      <span>{t.demoCode} <span className="demo-code">123456</span></span>
                      <button
                        type="button"
                        className="otp-fill-btn"
                        onClick={() => {
                          setOtp(['1', '2', '3', '4', '5', '6']);
                          setOtpAlert(null);
                        }}
                      >
                        {t.fillCode}
                      </button>
                    </div>
                  )}
                  <button className="btn big" type="submit" disabled={authBusy === 'verifying' || otpFails >= OTP_MAX_ATTEMPTS}>
                    {authBusy === 'verifying' ? t.verifyingCode : t.verifyCode}
                    <Icon name="arrowRight" className="arr" />
                  </button>
                </form>
                {alertBox(otpAlert)}
                <p className="note">
                  <button
                    type="button"
                    className="text-action"
                    disabled={!!authBusy || otpCooldownSec > 0}
                    onClick={resendOtp}
                  >
                    {otpCooldownSec > 0 ? `${t.resend} (${fmtCooldown(otpCooldownSec)})` : t.resend}
                  </button>
                  {' · '}
                  <button type="button" className="text-action" onClick={() => go('landing')}>{t.changeEmail}</button>
                </p>
              </div>
            </section>
          )}

          {view === 'gate' && (
            <section className="flow-layout">
              <div className="flow-heading">
                <span className="eyebrow">{t.gateStep}</span>
                <h1>{t.gateTitle}</h1>
                <p className="lead">{t.gateLead}</p>
                {progress}
                <div className="flow-meta"><Icon name="lock" /><span>{mode === 'telegram' ? t.gateMeta : t.accessNote}</span></div>
              </div>
              <div className="card gate-box">
                <div className="badge-line">
                  <Icon name={mode === 'telegram' ? 'send' : 'check'} className="sm" />
                  <span>{mode === 'telegram' ? tr('telegramAccount', { user: tgUser || t.telegramUser }) : tr('signedIn', { email })}</span>
                  {mode === 'web' && email && (
                    <button type="button" className="badge-logout" onClick={logout}>
                      {t.logout}
                    </button>
                  )}
                </div>
                <div className={`gate-step${linkOpened ? ' done' : ''}`}>
                  <div className="num">1</div>
                  <div className="body">
                    <h3>{t.openShopee}</h3>
                    <p>{localPreview ? (lang === 'id' ? 'Simulasi lokal. Nama brand ' : 'Local demo. Brand name ') + SHOPEE[linkIdx].brand : t.openShopeeBody}</p>
                    <a
                      id="shopeeBtn"
                      className="btn"
                      href={localPreview ? '#demo' : serverMode && goUrl ? goUrl : SHOPEE[linkIdx].url}
                      target="_blank"
                      rel="noopener noreferrer"
                      onClick={e => {
                        if (localPreview) e.preventDefault();
                        setLinkOpened(true);
                        setGateAlert({ kind: 'ok', key: 'linkOpened' });
                      }}
                    >
                      {t.openShopee}
                      <Icon name="external" className="arr" />
                    </a>
                  </div>
                </div>
                <div className={`gate-step${telegramJoined ? ' done' : ''}`}>
                  <div className="num">2</div>
                  <div className="body">
                    <h3>{t.joinTelegramTitle}</h3>
                    <p>{localPreview ? (lang === 'id' ? 'Simulasikan bergabung, lalu konfirmasi di bawah.' : 'Simulate joining, then confirm below.') : t.joinTelegramBody}</p>
                    <a
                      id="telegramBtn"
                      className="btn"
                      href={localPreview ? '#demo' : telegramJoinUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      onClick={e => { if (localPreview) e.preventDefault(); setTelegramJoinClicked(true); }}
                    >
                      {telegramJoined ? `✅ ${t.checkTelegram}` : t.joinTelegram}
                      <Icon name="send" className="arr" />
                    </a>
                    <button
                      id="telegramCheckBtn"
                      type="button"
                      className="btn ghost"
                      onClick={checkTelegram}
                      disabled={!telegramJoined && !telegramJoinClicked}
                    >
                      {t.checkTelegram}
                      <Icon name="check" className="arr" />
                    </button>
                  </div>
                </div>
                <div className="gate-step">
                  <div className="num">3</div>
                  <div className="body">
                    <h3>{t.confirmTitle}</h3>
                    <p>{t.confirmBody}</p>
                    <button id="confirmBtn" type="button" className={`btn${linkOpened ? '' : ' ghost'}`} onClick={confirmGate}>
                      {t.confirm}
                      <Icon name="arrowRight" className="arr" />
                    </button>
                  </div>
                </div>
                {alertBox(gateAlert)}
                <p className="note">{t.gateNote}</p>
              </div>
            </section>
          )}

          {view === 'quiz' && (
            <section className="flow-layout">
              <div className="flow-heading">
                <span className="eyebrow">{t.quizStep}</span>
                <h1>{t.quizTitle}</h1>
                <p className="lead">{t.quizLead}</p>
                {progress}
                <div className="flow-meta"><Icon name="help" /><span>{t.quizMeta}</span></div>
              </div>
              <div className="card gate-box">
                <div className="badge-line"><Icon name="help" className="sm" /><span>{t.quizBadge}</span></div>
                <p className="quiz-q">{t.question}</p>
                <div className="options">
                  {options.map((brand) => (
                    <button
                      key={brand}
                      type="button"
                      data-brand={brand}
                      className={`opt${picked === brand ? ((serverMode ? quizAlert && quizAlert.kind === 'ok' : brand === SHOPEE[linkIdx].brand) ? ' right' : ' wrong') : ''}`}
                      disabled={!!picked}
                      onClick={() => answer(brand)}
                    >
                      {brand}
                    </button>
                  ))}
                </div>
                {alertBox(quizAlert)}
                <p className="note">{t.quizNote}</p>
              </div>
            </section>
          )}

          {view.startsWith('admin') && (
            <AdminView
              lang={lang}
              view={view}
              go={go}
              onExit={() => {
                if (typeof window !== 'undefined' && window.location.search.includes('admin=1')) {
                  window.history.replaceState({}, '', window.location.pathname);
                }
                if (unlocked) {
                  go('catalog');
                } else {
                  privySyncedRef.current = '';
                  go('landing');
                }
              }}
              Icon={Icon}
              Reveal={Reveal}
              data={data}
              num={num}
              catLabel={catLabel}
            />
          )}
        </div>
      </main>

      {supportModal}

      {!localPreview && process.env.NODE_ENV !== 'production' && (
      <nav className="demo-switch" aria-label={t.previewModes}>
        <span className="demo-label">{t.previewModes}</span>
        <button type="button" data-demo="web" className={mode === 'web' && !demoFromUrl && !unlocked && !view.startsWith('admin') ? 'active' : ''} onClick={() => demoGo('web')}>
          <Icon name="mail" /> {t.webMode}
        </button>
        <button type="button" data-demo="web-unlocked" className={mode === 'web' && (demoFromUrl || unlocked) && !view.startsWith('admin') ? 'active' : ''} onClick={() => demoGo('web-unlocked')}>
          <Icon name="unlock" /> {t.webOpen}
        </button>
        <button type="button" data-demo="tg-locked" className={mode === 'telegram' && !demoFromUrl && !unlocked && !view.startsWith('admin') ? 'active' : ''} onClick={() => demoGo('tg-locked')}>
          <Icon name="send" /> {t.tgLocked}
        </button>
        <button type="button" data-demo="tg-unlocked" className={mode === 'telegram' && (demoFromUrl || unlocked) && !view.startsWith('admin') ? 'active' : ''} onClick={() => demoGo('tg-unlocked')}>
          <Icon name="send" /> {t.tgOpen}
        </button>
        <button type="button" data-demo="admin" className={view.startsWith('admin') ? 'active' : ''} onClick={() => go('admin-login')}>
          <Icon name="shield" /> {t.adminMode}
        </button>
      </nav>
      )}
    </div>
  );
}

function linkify(text, keyPrefix) {
  const parts = String(text).split(/(https?:\/\/[^\s)<]+)/g);
  return parts.map((part, i) => {
    if (!/^https?:\/\//.test(part)) {
      return <span key={`${keyPrefix}-${i}`}>{part}</span>;
    }
    const clean = part.replace(/[.,;:!?]+$/, '');
    const trail = part.slice(clean.length);
    return (
      <span key={`${keyPrefix}-${i}`}>
        <a href={clean} target="_blank" rel="noopener noreferrer">
          {clean}
        </a>
        {trail}
      </span>
    );
  });
}

function renderInline(text, keyPrefix) {
  const tokenRe = /(<a\s+href="(https?:\/\/[^"]+)">([\s\S]*?)<\/a>|<b>([\s\S]*?)<\/b>|<strong>([\s\S]*?)<\/strong>|<i>([\s\S]*?)<\/i>|<code>([\s\S]*?)<\/code>)/gi;
  const out = [];
  let last = 0;
  let idx = 0;
  let m;
  while ((m = tokenRe.exec(text)) !== null) {
    if (m.index > last) {
      out.push(<span key={`${keyPrefix}-t-${idx++}`}>{linkify(text.slice(last, m.index), `${keyPrefix}-l-${idx}`)}</span>);
    }
    if (m[2] !== undefined) {
      out.push(
        <a key={`${keyPrefix}-a-${idx++}`} href={m[2]} target="_blank" rel="noopener noreferrer">
          {m[3]}
        </a>
      );
    } else if (m[4] !== undefined || m[5] !== undefined) {
      out.push(<strong key={`${keyPrefix}-b-${idx++}`}>{linkify(m[4] ?? m[5], `${keyPrefix}-bl-${idx}`)}</strong>);
    } else if (m[6] !== undefined) {
      out.push(<em key={`${keyPrefix}-i-${idx++}`}>{linkify(m[6], `${keyPrefix}-il-${idx}`)}</em>);
    } else if (m[7] !== undefined) {
      out.push(<code key={`${keyPrefix}-c-${idx++}`} className="tut-code">{m[7]}</code>);
    }
    last = tokenRe.lastIndex;
  }
  if (last < text.length) {
    out.push(<span key={`${keyPrefix}-e-${idx++}`}>{linkify(text.slice(last), `${keyPrefix}-el-${idx}`)}</span>);
  }
  return out;
}

function renderBody(body,lang) {
  const segments = String(body).split(/(<pre>[\s\S]*?<\/pre>)/gi);
  return segments.flatMap((seg, si) => {
    const preMatch = seg.match(/^<pre>([\s\S]*?)<\/pre>$/i);
    if (preMatch) {
      return (
        <pre key={`pre-${si}`} className="tut-pre">
          <button type="button" data-copy>{lang === 'id' ? 'Salin kode' : 'Copy code'}</button>
          <code>{preMatch[1].trim()}</code>
        </pre>
      );
    }
    const blocks = seg.split(/\n{2,}/);
    return blocks.flatMap((block, bi) => {
      const lines = block.split('\n').filter((l) => l.trim().length > 0);
      if (!lines.length) return [];
      const nodes = [];
      let bulletBuf = [];
      const flushBullets = (keySuffix) => {
        if (!bulletBuf.length) return;
        nodes.push(
          <ul key={`ul-${si}-${bi}-${keySuffix}`}>
            {bulletBuf.map((item, j) => (
              <li key={j}>{renderInline(item, `${si}-${bi}-${keySuffix}-${j}`)}</li>
            ))}
          </ul>
        );
        bulletBuf = [];
      };
      lines.forEach((line, li) => {
        const trimmed = line.trim();
        const bullet = trimmed.match(/^[•\-]\s+(.*)$/);
        if (bullet) {
          bulletBuf.push(bullet[1]);
          return;
        }
        flushBullets(li);
        const pureHeading = trimmed.match(/^<b>([^<]+)<\/b>$/i);
        if (pureHeading) {
          nodes.push(
            <h3 className="tut-heading" key={`h-${si}-${bi}-${li}`}>
              {pureHeading[1]}
            </h3>
          );
          return;
        }
        const step = trimmed.match(/^(\d+)\.\s+(.*)$/);
        if (step) {
          nodes.push(
            <div className="step-line" key={`s-${si}-${bi}-${li}`}>
              <span className="n">{step[1]}</span>
              <span>{renderInline(step[2], `${si}-${bi}-${li}`)}</span>
            </div>
          );
          return;
        }
        nodes.push(<p key={`p-${si}-${bi}-${li}`}>{renderInline(trimmed, `${si}-${bi}-${li}`)}</p>);
      });
      flushBullets('end');
      return nodes;
    });
  });
}
