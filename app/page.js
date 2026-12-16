'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import data from './lib/data.json';
import AdminView from './admin';
import { LOGO_SRC } from './lib/logo.js';
import { pageWindow } from './lib/pager.js';
import { QRIS_SRC } from './lib/qris.js';

const SHOPEE = [
  { brand: 'Credifox', url: 'https://s.shopee.co.id/5fqkTUxbAQ' },
  { brand: 'Tyeso', url: 'https://s.shopee.co.id/9fMtF3lmVj' },
  { brand: 'Raingel', url: 'https://s.shopee.co.id/8fUM3GgXVy' },
  { brand: 'Cuculemon', url: 'https://s.shopee.co.id/7VIOf9aTou' },
];

const COPY = {
  id: {
    pageTitle: 'Belajar AI | Skill, repo, dan tutorial',
    logoAlt: 'Logo Sky, Belajar AI', language: 'Bahasa',
    telegramMini: 'Aplikasi mini Telegram',
    accessLocked: 'Akses terkunci', accessOpen: 'Akses aktif',
    heroEyebrow: 'Pilihan repo dari Sky',
    heroLead: 'Mau bikin web, video, atau game? Cari bahan di katalog Sky, baca catatan pakainya, lalu coba langsung di agent kamu.',
    repos: 'Repo', categories: 'Kategori', tutorials: 'Tutorial', skillsTools: 'Skill & Tool',
    accountStep: '01 / Akun', loginTitle: 'Masuk pakai email',
    loginLead: 'Setelah verifikasi email, jawab kuis Shopee untuk akses katalog selama 12 jam.',
    email: 'Alamat email', emailInvalid: 'Isi alamat email yang valid dulu ya.',
    emailPlaceholder: 'nama@email.com', sendCode: 'Kirim kode',
    mockNote: 'Login Privy disimulasikan di preview ini. Tidak ada email yang dikirim.',
    accessNote: 'Akses berlaku 12 jam setelah kuis Shopee. Saat habis, jawab kuis lagi.',
    previewIndex: 'Beberapa isi katalog', previewSource: 'Dari snapshot katalog lokal',
    previewCount: 'Skill & Tool dari data katalog',
    howTitle: 'Cara masuknya', howSide: 'Tiga langkah, sebentar saja',
    step1Title: 'Verifikasi email', step1Body: 'Masukkan email, lalu isi kode enam digit yang dikirim ke sana.',
    step2Title: 'Lihat brand di Shopee', step2Body: 'Buka linknya, ingat nama brand atau tokonya, lalu jawab kuisnya.',
    step3Title: 'Pakai katalog 12 jam', step3Body: 'Katalog terbuka penuh selama 12 jam. Habis itu tinggal jawab kuis lagi.',
    indexTitle: 'Indeks kategori', indexSide: 'Sembilan kategori, satu katalog',
    footer: 'Preview lokal Belajar AI. Tautan mengarah ke sumber asli. Isi repo tetap milik masing-masing author.',
    otpTitle: 'Masukkan kode email', otpLead: 'Isi enam digit untuk lanjut ke kuis Shopee.',
    otpMeta: 'Verifikasi email via Privy', codeFor: 'Kode untuk',
    otpLabel: 'Kode email enam digit', demoCode: 'Kode demo preview:',
    verifyCode: 'Verifikasi kode', resend: 'Kirim ulang kode', changeEmail: 'Ganti email',
    otpMissing: 'Isi keenam digit kodenya dulu ya.',
    otpResent: 'Simulasi kirim ulang selesai. Pakai kode demo yang sama.',
    gateStep: '02 / Akses katalog', gateTitle: 'Buka Shopee, lihat brand-nya',
    gateLead: 'Jawab satu pertanyaan tentang brand untuk akses katalog selama 12 jam.',
    gateMeta: 'Alurnya sama dengan bot Telegram',
    signedIn: 'Email terverifikasi: {email}', telegramAccount: 'Akun Telegram: {user}',
    openShopee: 'Buka link Shopee',
    openShopeeBody: 'Link terbuka di tab baru. Perhatikan nama brand atau tokonya.',
    confirmTitle: 'Sudah lihat brand-nya?', confirmBody: 'Kalau sudah, lanjut ke pertanyaan.',
    confirm: 'Lanjut ke kuis',
    gateNote: 'Kamu tidak perlu membeli apa pun untuk menjawab kuis ini.',
    openFirst: 'Buka link Shopee di langkah 1 dulu ya, baru lanjut ke kuis.',
    linkOpened: 'Link sudah dibuka. Setelah melihat brand-nya, lanjut ke kuis.',
    newQuestion: 'Link dan soal sudah diganti. Buka link yang baru untuk coba lagi.',
    quizTitle: 'Ingat nama brand-nya?', quizLead: 'Pilih nama yang kamu lihat di link tadi.',
    quizMeta: 'Jawaban benar memberi akses 12 jam', quizBadge: 'Kuis Shopee, 1 pertanyaan',
    question: 'Apa nama brand di link tadi?',
    quizNote: 'Kalau salah, kamu dapat link dan soal baru untuk dicoba lagi.',
    wrong: 'Belum tepat. Sebentar, kami ganti link dan soalnya.',
    correct: 'Benar. Akses katalog aktif selama 12 jam.',
    catalogEyebrow: '03 / Referensi', catalogTitle: 'Katalog skill AI',
    catalogLead: '{repos} repo dalam {categories} kategori. Cari nama repo atau buka kategori untuk melihat isinya.',
    timeLeft: 'Sisa waktu',
    statusWeb: '{email}, sampai {time}', statusTelegram: '{user}, akses dari bot, sampai {time}',
    searchLabel: 'Cari repo di katalog', searchPlaceholder: 'Cari repo, misalnya remotion',
    searchTitle: 'Hasil pencarian', noResults: 'Tidak ada repo untuk "{query}". Coba kata lain.',
    categoryCount: '{n} kategori', tutorialCount: '{n} tutorial', repoCount: '{n} repo',
    backCatalog: 'Kembali ke katalog', back: 'Kembali', categoryEyebrow: 'Indeks kategori',
    prevPage: 'Sebelumnya', nextPage: 'Berikutnya', pageOf: 'Halaman {page} dari {pages}',
    by: 'oleh {author}', license: 'Lisensi {name}', examples: 'Contoh skill',
    stars: '{n} bintang', openRepo: 'Buka di {host}',
    repoCredit: 'Sumber: {author}. Isi repo tersedia di tautan aslinya.',
    tutorialBadge: 'Catatan belajar', tutorialLabel: 'Baca tutorial',
    menuCategory: 'Kategori', menuTutorial: 'Tutorial', mainMenu: 'Menu utama',
    tutorialLead: '{n} tutorial dari Sky. Pilih satu untuk dibaca, tidak perlu scroll melewati katalog.',
    backTutorials: 'Kembali ke tutorial',
    previewModes: 'Mode preview', webMode: 'Web email', tgLocked: 'TG terkunci', tgOpen: 'TG aktif', adminMode: 'Admin',
    support: 'Support Me', supportTitle: 'Support Sky',
    supportBody: 'Belajar AI gratis buat semua. Kalau katalog ini ngebantu, support lewat QRIS bikin Sky makin semangat nambah skill dan tutorial baru.',
    supportScan: 'Scan pakai aplikasi pembayaran apa pun yang mendukung QRIS.', supportSave: 'Simpan gambar QRIS',
    supportClose: 'Tutup', creator: 'Creator', footerNav: 'Navigasi',
    footerTagline: 'Katalog skill AI, repo pilihan, dan tutorial dari Sky. Tautan mengarah ke sumber asli, isi repo tetap milik masing-masing author.',
    footerRights: 'Belajar AI oleh Sky. Dibuat untuk yang mau belajar AI tanpa muter-muter.',
    checking: 'Mengecek akses kamu di server...',
    serverError: 'Server belum bisa dihubungi. Coba lagi sebentar ya.',
  },
  en: {
    pageTitle: 'Belajar AI | Skills, repos, and tutorials',
    logoAlt: 'Sky logo, Belajar AI', language: 'Language',
    telegramMini: 'Telegram Mini App',
    accessLocked: 'Access locked', accessOpen: 'Access active',
    heroEyebrow: "Sky's repo collection",
    heroLead: "Building a website, video, or game? Find a repo in Sky's catalog, read the notes, and try it with your agent.",
    repos: 'Repos', categories: 'Categories', tutorials: 'Tutorials', skillsTools: 'Skills & Tools',
    accountStep: '01 / Account', loginTitle: 'Sign in with email',
    loginLead: 'After verifying your email, answer a Shopee quiz for 12 hours of catalog access.',
    email: 'Email address', emailInvalid: 'Enter a valid email address first.',
    emailPlaceholder: 'you@email.com', sendCode: 'Send code',
    mockNote: 'Privy sign-in is simulated in this preview. No email is sent.',
    accessNote: 'Access lasts 12 hours after the Shopee quiz. Take the quiz again when it expires.',
    previewIndex: 'A few from the catalog', previewSource: 'From the local catalog snapshot',
    previewCount: 'Skills & Tools from the catalog data',
    howTitle: 'How entry works', howSide: 'Three short steps',
    step1Title: 'Verify your email', step1Body: 'Enter your email, then the six-digit code sent to it.',
    step2Title: 'Check the brand on Shopee', step2Body: 'Open the link, remember the brand or store name, then answer the quiz.',
    step3Title: 'Use the catalog for 12 hours', step3Body: 'The full catalog stays open for 12 hours. After that, just take the quiz again.',
    indexTitle: 'Category index', indexSide: 'Nine categories, one catalog',
    footer: 'A local preview of Belajar AI. Links go to the original sources. Repo content belongs to its authors.',
    otpTitle: 'Enter your email code', otpLead: 'Enter six digits to continue to the Shopee quiz.',
    otpMeta: 'Email verification via Privy', codeFor: 'Code for',
    otpLabel: 'Six-digit email code', demoCode: 'Preview demo code:',
    verifyCode: 'Verify code', resend: 'Resend code', changeEmail: 'Change email',
    otpMissing: 'Enter all six digits first.',
    otpResent: 'Resend simulated. Use the same demo code.',
    gateStep: '02 / Catalog access', gateTitle: 'Open Shopee, check the brand',
    gateLead: 'Answer one question about the brand for 12 hours of catalog access.',
    gateMeta: 'The same flow as the Telegram bot',
    signedIn: 'Email verified: {email}', telegramAccount: 'Telegram account: {user}',
    openShopee: 'Open Shopee link',
    openShopeeBody: 'The link opens in a new tab. Look at the brand or store name.',
    confirmTitle: 'Got the brand name?', confirmBody: 'Continue when you are ready.',
    confirm: 'Continue to quiz',
    gateNote: 'You do not need to buy anything to answer this quiz.',
    openFirst: 'Open the Shopee link in step 1 first, then continue to the quiz.',
    linkOpened: 'Link opened. Check the brand, then continue to the quiz.',
    newQuestion: 'The link and question have changed. Open the new link to try again.',
    quizTitle: 'Remember the brand?', quizLead: 'Choose the name you saw in the link.',
    quizMeta: 'A correct answer gives 12 hours of access', quizBadge: 'Shopee quiz, 1 question',
    question: 'Which brand was in the link?',
    quizNote: 'If you miss it, you will get a new link and question to try again.',
    wrong: 'That is not it. We are changing the link and question.',
    correct: 'Correct. Catalog access is active for 12 hours.',
    catalogEyebrow: '03 / Reference', catalogTitle: 'AI skill catalog',
    catalogLead: '{repos} repos across {categories} categories. Search by repo name or open a category to see what is inside.',
    timeLeft: 'Time remaining',
    statusWeb: '{email}, until {time}', statusTelegram: '{user}, access from the bot, until {time}',
    searchLabel: 'Search catalog repos', searchPlaceholder: 'Search repos, e.g. remotion',
    searchTitle: 'Search results', noResults: 'No repos match "{query}". Try another word.',
    categoryCount: '{n} categories', tutorialCount: '{n} tutorials', repoCount: '{n} repos',
    backCatalog: 'Back to catalog', back: 'Back', categoryEyebrow: 'Category index',
    prevPage: 'Previous', nextPage: 'Next', pageOf: 'Page {page} of {pages}',
    by: 'by {author}', license: 'License: {name}', examples: 'Skill examples',
    stars: '{n} stars', openRepo: 'Open on {host}',
    repoCredit: 'Source: {author}. Repo content is available at the original link.',
    tutorialBadge: 'Learning notes', tutorialLabel: 'Read tutorial',
    menuCategory: 'Category', menuTutorial: 'Tutorial', mainMenu: 'Main menu',
    tutorialLead: '{n} tutorials from Sky. Pick one to read, no scrolling past the catalog.',
    backTutorials: 'Back to tutorials',
    previewModes: 'Preview mode', webMode: 'Email web', tgLocked: 'TG locked', tgOpen: 'TG active', adminMode: 'Admin',
    support: 'Support Me', supportTitle: 'Support Sky',
    supportBody: 'Belajar AI is free for everyone. If this catalog helps you, supporting via QRIS keeps Sky motivated to add more skills and tutorials.',
    supportScan: 'Scan with any payment app that supports QRIS.', supportSave: 'Save QRIS image',
    supportClose: 'Close', creator: 'Creator', footerNav: 'Navigate',
    footerTagline: "Sky's AI skill catalog, curated repos, and tutorials. Links go to the original sources, repo content belongs to its authors.",
    footerRights: 'Belajar AI by Sky. Built for learning AI without the runaround.',
    checking: 'Checking your access on the server...',
    serverError: 'The server could not be reached. Please try again shortly.',
  },
};

// Nama kategori persis seperti bot Belajar AI, tidak diterjemahkan di ID maupun EN.
// Hanya deskripsinya yang mengikuti bahasa tampilan.
const CATEGORY = {
  'Bug Bounty': { icon: 'bug', id: 'Riset keamanan, audit kode, dan penulisan laporan.', en: 'Security research, code audits, and report writing.' },
  Animation: { icon: 'film', id: 'Animasi 3D, video pendek, dan produksi video.', en: '3D animation, short videos, and video production.' },
  Design: { icon: 'palette', id: 'Antarmuka, tema visual, dan seni generatif.', en: 'Interfaces, visual themes, and generative art.' },
  Dokumen: { icon: 'file', id: 'Word, presentasi, spreadsheet, dan PDF.', en: 'Word documents, presentations, spreadsheets, and PDFs.' },
  Marketing: { icon: 'megaphone', id: 'Copywriting, SEO, email, dan konten sosial.', en: 'Copywriting, SEO, email, and social content.' },
  Development: { icon: 'code', id: 'Coding, pengujian, debugging, dan MCP.', en: 'Coding, testing, debugging, and MCP.' },
  Tool: { icon: 'wrench', id: 'Aplikasi untuk video, teks, dan kerja agent.', en: 'Apps for video, text, and agent workflows.' },
  'Games Building': { icon: 'gamepad', id: 'Pengembangan game dan pembuatan aset 3D.', en: 'Game development and 3D assets.' },
  'Make Fun': { icon: 'spark', id: 'Proyek make.fun dari Sky.', en: 'Projects from Sky on make.fun.' },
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
  grid: <><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="7" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" /></>,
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
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => {
          if (e.isIntersecting) {
            el.classList.add('in');
            io.disconnect();
          }
        });
      },
      { threshold: 0.1, rootMargin: '0px 0px -6% 0px' }
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);
  return (
    <Tag ref={ref} className={`reveal ${className}`} style={{ '--d': `${delay}ms` }}>
      {children}
    </Tag>
  );
}

const totalRepos = data.categories.reduce((n, c) => n + c.repos.length, 0);
const skillsTools = Number(data.stats.total_skills_attributed) + totalRepos;

export default function Page() {
  const [lang, setLang] = useState('id');
  const [mode, setMode] = useState('web');
  const [view, setView] = useState('landing');
  const [menu, setMenu] = useState('kategori'); // 'kategori' | 'tutorial'
  const [email, setEmail] = useState('');
  const [emailAlert, setEmailAlert] = useState('');
  const [otp, setOtp] = useState(['', '', '', '', '', '']);
  const [otpAlert, setOtpAlert] = useState(null);
  const [linkIdx, setLinkIdx] = useState(0);
  const [linkOpened, setLinkOpened] = useState(false);
  const [gateAlert, setGateAlert] = useState(null);
  const [options, setOptions] = useState([]);
  const [picked, setPicked] = useState('');
  const [quizAlert, setQuizAlert] = useState(null);
  const [unlockUntil, setUnlockUntil] = useState(0);
  const [serverMode, setServerMode] = useState(null); // 'miniapp' | 'web' | null (mock preview)
  const [goUrl, setGoUrl] = useState('');
  const [tgUser, setTgUser] = useState('');
  const initDataRef = useRef('');
  const [now, setNow] = useState(() => Date.now());
  const [query, setQuery] = useState('');
  const [catName, setCatName] = useState('');
  const [catPage, setCatPage] = useState(1);
  const [repoSel, setRepoSel] = useState(null);
  const [tutId, setTutId] = useState('');
  const [backTo, setBackTo] = useState('catalog');
  const [scrolled, setScrolled] = useState(false);
  const [supportOpen, setSupportOpen] = useState(false);
  useEffect(() => {
    if (!supportOpen) return;
    const onKey = (e) => { if (e.key === 'Escape') setSupportOpen(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [supportOpen]);
  const progressRef = useRef(null);
  const heroRef = useRef(null);
  const otpRefs = useRef([]);
  const timers = useRef([]);

  const t = COPY[lang];
  const tr = (key, values = {}) =>
    (t[key] || key).replace(/\{(\w+)\}/g, (_, k) => values[k] ?? '');
  const locale = lang === 'id' ? 'id-ID' : 'en-GB';
  const num = (n) => Number(n).toLocaleString(locale);
  const fmtStars = (n) =>
    new Intl.NumberFormat(locale, { notation: 'compact', maximumFractionDigits: 1 }).format(n);
  const catLabel = (name) => name;
  const catDesc = (name) => CATEGORY[name][lang];
  const unlocked = unlockUntil > now;

  useEffect(() => {
    try {
      const saved = localStorage.getItem('belajarai.language');
      if (saved === 'en' || saved === 'id') setLang(saved);
    } catch {}
    const params = new URLSearchParams(window.location.search);
    const tg = window.Telegram && window.Telegram.WebApp;
    const initData = tg && tg.initData ? tg.initData : '';
    if (initData) {
      // Mini App asli: identitas + unlock dari server (DB bot), bukan lokal.
      try { tg.ready(); tg.expand(); } catch {}
      initDataRef.current = initData;
      const u = tg.initDataUnsafe && tg.initDataUnsafe.user;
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
      if (params.get('unlocked') === '1') {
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
    }
  }, []);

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
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const onScroll = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const max = document.documentElement.scrollHeight - window.innerHeight;
        const p = max > 0 ? Math.min(1, window.scrollY / max) : 0;
        if (progressRef.current) progressRef.current.style.width = `${p * 100}%`;
        setScrolled(window.scrollY > 12);
        if (!reduced && heroRef.current) {
          heroRef.current.style.transform = `translateY(${Math.min(window.scrollY * 0.06, 42)}px)`;
        }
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

  async function apiPost(path, body) {
    const res = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const payload = await res.json().catch(() => null);
    if (!res.ok || !payload || payload.ok !== true) {
      throw new Error((payload && payload.error) || 'request failed');
    }
    return payload;
  }

  function applyQuiz(quiz) {
    if (!quiz) return;
    setGoUrl(quiz.go_url || '');
    setLinkOpened(!!quiz.link_opened);
    if (quiz.options) setOptions(quiz.options);
    setPicked('');
    setQuizAlert(null);
  }

  function applySession(payload) {
    if (payload.unlocked && payload.unlock_until) {
      setUnlockUntil(Date.parse(payload.unlock_until));
      setNow(Date.now());
      setGateAlert(null);
      go('catalog');
    } else {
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
      apiPost('/web/session', { email })
        .then(applySession)
        .catch(() => setGateAlert({ kind: 'bad', key: 'serverError' }));
    }
  }

  function submitLogin(e) {
    e.preventDefault();
    const value = email.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)) {
      setEmailAlert(tr('emailInvalid'));
      return;
    }
    setEmail(value);
    setEmailAlert('');
    setOtp(['', '', '', '', '', '']);
    setOtpAlert(null);
    go('otp');
    later(() => otpRefs.current[0]?.focus(), 120);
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
    if (otp.some((d) => !d)) {
      setOtpAlert({ kind: 'bad', key: 'otpMissing' });
      return;
    }
    setOtpAlert(null);
    try {
      // State web di DB (web_users): sudah unlock langsung katalog.
      const payload = await apiPost('/web/session', { email });
      setServerMode('web');
      applySession(payload);
    } catch {
      setOtpAlert({ kind: 'bad', key: 'serverError' });
    }
  }

  async function confirmGate() {
    if (serverMode) {
      try {
        const payload = serverMode === 'miniapp'
          ? await apiPost('/miniapp/quiz-open', { init_data: initDataRef.current })
          : await apiPost('/web/quiz-open', { email });
        if (!payload.verified) {
          setLinkOpened(false);
          setGateAlert({ kind: 'bad', key: 'openFirst' });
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
    if (picked) return;
    setPicked(brand);
    if (serverMode) {
      try {
        const payload = serverMode === 'miniapp'
          ? await apiPost('/miniapp/quiz-answer', { init_data: initDataRef.current, answer: brand })
          : await apiPost('/web/quiz-answer', { email, answer: brand });
        if (payload.status === 'correct') {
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
      setQuizAlert({ kind: 'ok', key: 'correct' });
      setUnlockUntil(Date.now() + 12 * 3600 * 1000);
      setNow(Date.now());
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

  function goMenu(next) {
    setMenu(next);
    go('catalog');
  }

  function openCategory(name, keepPage = false) {
    setMenu('kategori');
    setCatName(name);
    if (!keepPage) setCatPage(1);
    go('category');
  }

  function openRepo(cat, repo, from) {
    setRepoSel({ cat, repo });
    setBackTo(from);
    go('repo');
  }

  function openTutorial(id) {
    setMenu('tutorial');
    setTutId(id);
    go('tutorial');
  }

  const searchHits = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (q.length < 2) return null;
    const hits = [];
    for (const c of data.categories) {
      for (const r of c.repos) {
        const hay = `${r.name} ${r.author} ${r.desc[lang]} ${catLabel(c.name)}`.toLowerCase();
        if (hay.includes(q)) hits.push({ cat: c.name, repo: r });
      }
    }
    return hits;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, lang]);

  function fmtWITA(ts) {
    return (
      new Intl.DateTimeFormat(locale, {
        timeZone: 'Asia/Makassar',
        day: '2-digit',
        month: 'short',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
      }).format(new Date(ts)) + ' WITA'
    );
  }

  const remain = Math.max(0, unlockUntil - now);
  const countdown = [Math.floor(remain / 3600000), Math.floor((remain % 3600000) / 60000), Math.floor((remain % 60000) / 1000)]
    .map((x) => String(x).padStart(2, '0'))
    .join(':');

  const featured = ['Design', 'Animation', 'Development']
    .map((name) => {
      const c = data.categories.find((x) => x.name === name);
      return c && c.repos[0] ? { cat: name, repo: c.repos[0] } : null;
    })
    .filter(Boolean);

  const currentCat = data.categories.find((c) => c.name === catName);
  const currentTut = data.tutorials.find((x) => x.id === tutId);
  const demoActive = mode === 'web' ? 'web' : unlocked || view === 'catalog' || view === 'category' || view === 'repo' || view === 'tutorial' ? 'tg-unlocked' : 'tg-locked';
  const demoFromUrl = typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('unlocked') === '1';

  function demoGo(kind) {
    const path = window.location.pathname;
    window.location.href = path + (kind === 'web' ? '' : kind === 'tg-locked' ? '?tg=1' : '?tg=1&unlocked=1');
  }

  const langToggle = (
    <div className="language" role="group" aria-label={t.language}>
      <button type="button" data-lang="id" aria-pressed={lang === 'id'} aria-label="Bahasa Indonesia" onClick={() => changeLang('id')}>ID</button>
      <button type="button" data-lang="en" aria-pressed={lang === 'en'} aria-label="English" onClick={() => changeLang('en')}>EN</button>
    </div>
  );

  const activeMenu = view === 'tutorial' ? 'tutorial' : view === 'category' || view === 'repo' ? 'kategori' : menu;
  const showMenu = unlocked && ['catalog', 'category', 'repo', 'tutorial'].includes(view);
  const menuButtons = (
    <>
      <button
        type="button"
        data-menu="kategori"
        className={activeMenu === 'kategori' ? 'active' : ''}
        aria-current={activeMenu === 'kategori' ? 'page' : undefined}
        onClick={() => goMenu('kategori')}
      >
        <Icon name="grid" className="sm" /> {t.menuCategory}
      </button>
      <button
        type="button"
        data-menu="tutorial"
        className={activeMenu === 'tutorial' ? 'active' : ''}
        aria-current={activeMenu === 'tutorial' ? 'page' : undefined}
        onClick={() => goMenu('tutorial')}
      >
        <Icon name="book" className="sm" /> {t.menuTutorial}
      </button>
    </>
  );

  const alertBox = (alert) =>
    alert ? (
      <div className={`alert ${alert.kind} show`} role="status">
        {tr(alert.key)}
      </div>
    ) : null;

  const repoCard = (cat, repo, from, i) => (
    <Reveal key={`${cat}-${repo.name}`} delay={(i % 4) * 70}>
      <button type="button" className="repo-card" style={{ width: '100%', height: '100%' }} onClick={() => openRepo(cat, repo, from)}>
        <h3>{repo.name}</h3>
        <div className="author">{tr('by', { author: repo.author })}</div>
        <p>{repo.desc[lang]}</p>
        <div className="chips">
          {repo.stars > 0 && (
            <span className="chip">
              <Icon name="star" /> {fmtStars(repo.stars)}
            </span>
          )}
          {repo.license && <span className="chip">{repo.license}</span>}
        </div>
      </button>
    </Reveal>
  );

  const supportButton = (
    <button type="button" className="support-btn" onClick={() => setSupportOpen(true)}>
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
              <span className="logo-title">Belajar AI</span>
              <small>@BelajarAI_SkyBOT</small>
            </span>
          </a>
          <p>{t.footerTagline}</p>
        </div>
        <nav className="footer-col" aria-label={t.footerNav}>
          <h3>{t.footerNav}</h3>
          <button type="button" onClick={() => (unlocked ? goMenu('kategori') : go('landing'))}>{t.menuCategory}</button>
          <button type="button" onClick={() => (unlocked ? goMenu('tutorial') : go('landing'))}>{t.menuTutorial}</button>
          <a href="https://t.me/BelajarAI_SkyBOT" target="_blank" rel="noopener noreferrer">Telegram Bot</a>
        </nav>
        <div className="footer-col">
          <h3>{t.creator}</h3>
          <a className="creator-link" href="https://www.threads.net/@rizianazubistra" target="_blank" rel="noopener noreferrer">
            <svg className="brand-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12.186 24h-.007c-3.581-.024-6.334-1.205-8.184-3.509C2.35 18.44 1.5 15.586 1.472 12.01v-.017c.03-3.579.879-6.43 2.525-8.482C5.845 1.205 8.6.024 12.18 0h.014c2.746.02 5.043.725 6.826 2.098 1.677 1.29 2.858 3.13 3.509 5.467l-2.04.569c-1.104-3.96-3.898-5.984-8.304-6.015-2.91.022-5.11.936-6.54 2.717C4.307 6.504 3.616 8.914 3.589 12c.027 3.086.718 5.496 2.057 7.164 1.43 1.783 3.63 2.698 6.54 2.717 2.623-.02 4.358-.631 5.8-2.045 1.647-1.613 1.618-3.593 1.09-4.798-.31-.71-.873-1.3-1.634-1.75-.192 1.352-.622 2.446-1.284 3.272-.886 1.102-2.14 1.66-3.73 1.66-1.087 0-2.043-.33-2.694-.933-1.023-.95-1.244-2.446-.537-3.72.647-1.17 1.91-1.96 3.39-2.118.4-.042.805-.049 1.2-.02.874.064 1.7.35 2.383.827.114-.292.2-.6.256-.92.078-.45.11-.926.095-1.42-.01-.36-.054-.72-.13-1.07-.19-.85-.62-1.61-1.24-2.2-.75-.7-1.77-1.08-2.93-1.09-.35 0-.7.04-1.04.12l-.49-2.06c.53-.13 1.08-.2 1.63-.2 1.72.01 3.24.62 4.4 1.75 1.02.98 1.7 2.28 1.96 3.76.09.53.14 1.07.15 1.6.01.72-.04 1.42-.16 2.08 1.36.62 2.4 1.55 3.02 2.7.98 1.82.82 4.36-.42 6.55-.65 1.15-1.62 2.1-2.9 2.84-1.35.78-3.05 1.18-5.05 1.2Zm.24-7.68c-.21 0-.43.01-.64.04-.83.11-1.56.55-1.86 1.13-.24.47-.15 1 .23 1.35.3.28.78.42 1.35.4.87-.03 1.57-.4 2.02-1.07.34-.5.56-1.18.66-2.02-.53-.5-1.17-.79-1.76-.83Z" /></svg>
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

  return (
    <div data-view={view} data-mode={mode}>
      <div className="scroll-progress" ref={progressRef} aria-hidden="true" />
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
                <span className="logo-title">Belajar AI</span>
                <small>@BelajarAI_SkyBOT</small>
              </span>
            </a>
            {showMenu && (
              <nav className="main-nav" aria-label={t.mainMenu}>
                {menuButtons}
              </nav>
            )}
            <div className="header-right">
              {supportButton}
              <span className={`pill${unlocked ? ' open' : ''}`}>
                <span className="dot" />
                {unlocked ? t.accessOpen : t.accessLocked}
              </span>
              {langToggle}
            </div>
          </div>
        </header>
      )}

      <main className="wrap">
        <div key={view + lang + (view === 'catalog' ? menu : '')} className="view-anim">
          {view === 'landing' && (
            <>
              <section className="hero">
                <div className="landing-layout">
                  <div ref={heroRef}>
                    <Reveal>
                      <div className="hero-signature">
                        <img src={LOGO_SRC} alt={t.logoAlt} width="76" height="76" />
                        <span className="eyebrow">{t.heroEyebrow}</span>
                      </div>
                    </Reveal>
                    <Reveal delay={90}>
                      <h1>
                        {lang === 'id' ? (
                          <>Skill AI yang <span className="accent-word">tepat</span>, tanpa muter-muter.</>
                        ) : (
                          <>The <span className="accent-word">right</span> AI skill, without the runaround.</>
                        )}
                      </h1>
                    </Reveal>
                    <Reveal delay={180}>
                      <p className="lead">{t.heroLead}</p>
                    </Reveal>
                    <Reveal delay={270}>
                      <div className="stats">
                        <div className="stat"><b>{num(totalRepos)}</b><span>{t.repos}</span></div>
                        <div className="stat"><b>{num(data.categories.length)}</b><span>{t.categories}</span></div>
                        <div className="stat"><b>{num(data.tutorials.length)}</b><span>{t.tutorials}</span></div>
                        <div className="stat hot"><b>{num(skillsTools)}</b><span>{t.skillsTools}</span></div>
                      </div>
                    </Reveal>
                  </div>
                  <Reveal delay={200}>
                    <div className="card auth-box">
                      <span className="eyebrow">{t.accountStep}</span>
                      <h2>{t.loginTitle}</h2>
                      <p className="muted small">{t.loginLead}</p>
                      <form onSubmit={submitLogin} noValidate>
                        <div>
                          <label htmlFor="emailInput">{t.email}</label>
                          <input
                            id="emailInput"
                            type="email"
                            autoComplete="email"
                            placeholder={t.emailPlaceholder}
                            value={email}
                            onChange={(e) => setEmail(e.target.value)}
                            aria-invalid={emailAlert ? 'true' : 'false'}
                          />
                        </div>
                        <button className="btn big" type="submit">
                          <Icon name="mail" />
                          {t.sendCode}
                          <Icon name="arrowRight" className="arr" />
                        </button>
                      </form>
                      {emailAlert && <div className="alert bad show" role="status">{emailAlert}</div>}
                      <p className="note">{t.mockNote}</p>
                      <p className="access-note">
                        <Icon name="clock" className="sm" />
                        <span>{t.accessNote}</span>
                      </p>
                    </div>
                  </Reveal>
                </div>
              </section>

              <section className="section">
                <Reveal>
                  <div className="section-head">
                    <div>
                      <span className="eyebrow">{t.previewIndex}</span>
                      <h2>{lang === 'id' ? <>Intip dulu <span className="accent-word">isinya</span></> : <>A peek <span className="accent-word">inside</span></>}</h2>
                    </div>
                    <span className="side">{t.previewSource}</span>
                  </div>
                </Reveal>
                <div className="index-rows">
                  {featured.map((f, i) => (
                    <Reveal key={f.repo.name} delay={i * 90}>
                      <div className="index-row" style={{ cursor: 'default' }}>
                        <span className="index-num">0{i + 1}</span>
                        <div>
                          <h3>{f.repo.name}</h3>
                          <p>{catLabel(f.cat)} · {f.repo.author}</p>
                        </div>
                        <Icon name="arrowRight" />
                      </div>
                    </Reveal>
                  ))}
                </div>
                <Reveal delay={120}>
                  <p className="note" style={{ marginTop: 20 }}>
                    <b className="mono" style={{ color: 'var(--orange-soft)', fontSize: '1rem' }}>{num(skillsTools)}</b>{' '}
                    {t.previewCount}
                  </p>
                </Reveal>
              </section>

              <section className="section">
                <Reveal>
                  <div className="section-head">
                    <div>
                      <span className="eyebrow">{t.gateStep}</span>
                      <h2>{t.howTitle}</h2>
                    </div>
                    <span className="side">{t.howSide}</span>
                  </div>
                </Reveal>
                <div className="steps">
                  {[
                    ['1', t.step1Title, t.step1Body],
                    ['2', t.step2Title, t.step2Body],
                    ['3', t.step3Title, t.step3Body],
                  ].map(([n, title, body], i) => (
                    <Reveal key={n} delay={i * 110}>
                      <div className="card step-card" style={{ height: '100%' }}>
                        <div className="step-num">{n}</div>
                        <h3>{title}</h3>
                        <p>{body}</p>
                      </div>
                    </Reveal>
                  ))}
                </div>
              </section>

              <section className="section">
                <Reveal>
                  <div className="section-head">
                    <div>
                      <span className="eyebrow">{t.categories}</span>
                      <h2>{t.indexTitle}</h2>
                    </div>
                    <span className="side">{t.indexSide}</span>
                  </div>
                </Reveal>
                <div className="index-rows">
                  {data.categories.map((c, i) => (
                    <Reveal key={c.name} delay={(i % 3) * 70}>
                      <div className="index-row" style={{ cursor: 'default' }}>
                        <span className="index-num">{String(i + 1).padStart(2, '0')}</span>
                        <div>
                          <h3>{catLabel(c.name)}</h3>
                          <p>{catDesc(c.name)}</p>
                        </div>
                        <span className="mono muted small">{tr('repoCount', { n: num(c.repos.length) })}</span>
                      </div>
                    </Reveal>
                  ))}
                </div>
              </section>
              {footer}
            </>
          )}

          {view === 'otp' && (
            <section className="flow-layout">
              <div className="flow-heading">
                <span className="eyebrow">{t.accountStep}</span>
                <h1>{t.otpTitle}</h1>
                <p className="lead">{t.otpLead}</p>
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
                  <p className="otp-note">{t.demoCode} <span className="demo-code">123456</span></p>
                  <button className="btn big" type="submit">{t.verifyCode}<Icon name="arrowRight" className="arr" /></button>
                </form>
                {alertBox(otpAlert)}
                <p className="note">
                  <button type="button" className="text-action" onClick={() => { setOtp(['', '', '', '', '', '']); setOtpAlert({ kind: 'info', key: 'otpResent' }); otpRefs.current[0]?.focus(); }}>{t.resend}</button>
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
                <div className="flow-meta"><Icon name="lock" /><span>{t.gateMeta}</span></div>
              </div>
              <div className="card gate-box">
                <div className="badge-line">
                  <Icon name={mode === 'telegram' ? 'send' : 'check'} className="sm" />
                  <span>{mode === 'telegram' ? tr('telegramAccount', { user: tgUser || '@SkyzeeReal' }) : tr('signedIn', { email })}</span>
                </div>
                <div className={`gate-step${linkOpened ? ' done' : ''}`}>
                  <div className="num">1</div>
                  <div className="body">
                    <h3>{t.openShopee}</h3>
                    <p>{t.openShopeeBody}</p>
                    <a
                      id="shopeeBtn"
                      className="btn"
                      href={serverMode && goUrl ? goUrl : SHOPEE[linkIdx].url}
                      target="_blank"
                      rel="noopener noreferrer"
                      onClick={() => {
                        setLinkOpened(true);
                        setGateAlert({ kind: 'ok', key: 'linkOpened' });
                      }}
                    >
                      {t.openShopee}
                      <Icon name="external" className="arr" />
                    </a>
                  </div>
                </div>
                <div className="gate-step">
                  <div className="num">2</div>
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
                <span className="eyebrow">{t.gateStep}</span>
                <h1>{t.quizTitle}</h1>
                <p className="lead">{t.quizLead}</p>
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

          {view === 'catalog' && (
            <>
              <section className="cat-head">
                <Reveal>
                  {menu === 'tutorial' ? (
                    <>
                      <span className="eyebrow">{t.tutorialBadge}</span>
                      <h1>{lang === 'id' ? <>Menu <span className="accent-word">Tutorial</span></> : <>Tutorial <span className="accent-word">menu</span></>}</h1>
                      <p className="lead">{tr('tutorialLead', { n: num(data.tutorials.length) })}</p>
                    </>
                  ) : (
                    <>
                      <span className="eyebrow">{t.catalogEyebrow}</span>
                      <h1>{lang === 'id' ? <>Katalog <span className="accent-word">skill AI</span></> : <>AI skill <span className="accent-word">catalog</span></>}</h1>
                      <p className="lead">{tr('catalogLead', { repos: num(totalRepos), categories: num(data.categories.length) })}</p>
                    </>
                  )}
                </Reveal>
                <Reveal delay={120}>
                  <div className="status-card">
                    <div className="big-ico"><Icon name="unlock" /></div>
                    <div>
                      <h3>{t.accessOpen}</h3>
                      <p>
                        {mode === 'telegram'
                          ? tr('statusTelegram', { user: tgUser || '@SkyzeeReal', time: fmtWITA(unlockUntil) })
                          : tr('statusWeb', { email, time: fmtWITA(unlockUntil) })}
                      </p>
                    </div>
                    <div className="countdown">
                      <b>{countdown}</b>
                      <span>{t.timeLeft}</span>
                    </div>
                  </div>
                </Reveal>
                {menu === 'kategori' && (
                <>
                <Reveal delay={200}>
                  <div className="searchbar">
                    <label htmlFor="searchInput">{t.searchLabel}</label>
                    <span className="ico"><Icon name="search" /></span>
                    <input
                      id="searchInput"
                      type="search"
                      placeholder={t.searchPlaceholder}
                      aria-label={t.searchLabel}
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                    />
                  </div>
                </Reveal>
                {searchHits && (
                  <>
                    <div className="section-title">
                      <h2>{t.searchTitle}</h2>
                      <span>{tr('repoCount', { n: num(searchHits.length) })}</span>
                    </div>
                    {searchHits.length ? (
                      <div className="repo-list">{searchHits.map((h, i) => repoCard(h.cat, h.repo, 'catalog', i))}</div>
                    ) : (
                      <div className="empty">{tr('noResults', { query: query.trim() })}</div>
                    )}
                  </>
                )}
                </>
                )}
              </section>

              {menu === 'kategori' && (
              <>
              <div className="section-title">
                <h2>{t.categories}</h2>
                <span>{tr('categoryCount', { n: num(data.categories.length) })}</span>
              </div>
              <div className="cat-grid">
                {data.categories.map((c, i) => (
                  <Reveal key={c.name} delay={(i % 3) * 90}>
                    <button type="button" className="cat-card" style={{ width: '100%', height: '100%' }} onClick={() => openCategory(c.name)}>
                      <span className="ico"><Icon name={CATEGORY[c.name].icon} /></span>
                      <h3>{catLabel(c.name)}</h3>
                      <p>{catDesc(c.name)}</p>
                      <span className="meta">
                        {tr('repoCount', { n: num(c.repos.length) })}
                        <Icon name="arrowRight" />
                      </span>
                    </button>
                  </Reveal>
                ))}
              </div>

              </>
              )}

              {menu === 'tutorial' && (
              <div className="repo-list tut-list">
                {data.tutorials.map((tut, i) => (
                  <Reveal key={tut.id} delay={i * 90}>
                    <button type="button" className="repo-card" style={{ width: '100%', height: '100%' }} onClick={() => openTutorial(tut.id)}>
                      <h3>{tut.title[lang]}</h3>
                      <p>{tut.summary[lang]}</p>
                      <div className="chips"><span className="chip"><Icon name="book" /> {t.tutorialLabel}</span></div>
                    </button>
                  </Reveal>
                ))}
              </div>
              )}
              {footer}
            </>
          )}

          {view === 'category' && currentCat && (
            <>
              <button type="button" className="back-btn" onClick={() => go('catalog')}>
                <Icon name="arrowLeft" /> {t.backCatalog}
              </button>
              <section className="cat-head" style={{ paddingTop: 18 }}>
                <span className="eyebrow">{t.categoryEyebrow}</span>
                <h1>{catLabel(currentCat.name)}</h1>
                <p className="lead">{catDesc(currentCat.name)} {tr('repoCount', { n: num(currentCat.repos.length) })}.</p>
              </section>
              {(() => {
                const perPage = 5;
                const pages = Math.max(1, Math.ceil(currentCat.repos.length / perPage));
                const safePage = Math.min(catPage, pages);
                const pageRepos = currentCat.repos.slice((safePage - 1) * perPage, safePage * perPage);
                return (
                  <>
                    <div className="repo-list" style={{ marginTop: 44 }}>
                      {pageRepos.map((r, i) => repoCard(currentCat.name, r, 'category', i))}
                    </div>
                    {pages > 1 && (
                      <nav className="cat-pager" aria-label={tr('pageOf', { page: num(safePage), pages: num(pages) })}>
                        <span className="mono">{tr('pageOf', { page: num(safePage), pages: num(pages) })}</span>
                        <span className="pager-btns">
                          <button type="button" disabled={safePage <= 1} onClick={() => setCatPage(safePage - 1)}>
                            <Icon name="arrowLeft" className="sm" /> {t.prevPage}
                          </button>
                          {pageWindow(safePage, pages).map((n, i) =>
                            n === '…' ? (
                              <span key={`gap-${i}`} className="pager-ellipsis" aria-hidden="true">…</span>
                            ) : (
                              <button
                                key={n}
                                type="button"
                                data-cat-page={n}
                                aria-current={n === safePage ? 'page' : undefined}
                                className={n === safePage ? 'current' : ''}
                                onClick={() => setCatPage(n)}
                              >
                                {num(n)}
                              </button>
                            )
                          )}
                          <button type="button" data-cat-next disabled={safePage >= pages} onClick={() => setCatPage(safePage + 1)}>
                            {t.nextPage} <Icon name="arrowRight" className="sm" />
                          </button>
                        </span>
                      </nav>
                    )}
                  </>
                );
              })()}
              {footer}
            </>
          )}

          {view === 'repo' && repoSel && (
            <>
              <button type="button" className="back-btn" onClick={() => (backTo === 'category' ? openCategory(repoSel.cat, true) : go('catalog'))}>
                <Icon name="arrowLeft" /> {t.back}
              </button>
              <article className="card detail-box">
                <div className="badge-line" style={{ borderBottom: 0, paddingBottom: 0 }}>
                  <Icon name={CATEGORY[repoSel.cat].icon} className="sm" />
                  <span>{catLabel(repoSel.cat)}</span>
                </div>
                <h1>{repoSel.repo.name}</h1>
                <p className="author">{tr('by', { author: repoSel.repo.author })}</p>
                <p className="desc">{repoSel.repo.desc[lang]}</p>
                <div className="chips">
                  {repoSel.repo.stars > 0 && (
                    <span className="chip"><Icon name="star" /> {tr('stars', { n: num(repoSel.repo.stars) })}</span>
                  )}
                  {repoSel.repo.license && <span className="chip">{tr('license', { name: repoSel.repo.license })}</span>}
                </div>
                {repoSel.repo.examples.length > 0 && (
                  <>
                    <p className="examples-label">{t.examples}</p>
                    <div className="chips" style={{ marginTop: 12 }}>
                      {repoSel.repo.examples.map((x) => (
                        <span className="chip" key={x}>{x}</span>
                      ))}
                    </div>
                  </>
                )}
                <a className="btn" href={`/r/${encodeURIComponent(repoSel.repo.name)}?src=${mode === 'telegram' ? 'miniapp' : 'web'}`} target="_blank" rel="noopener noreferrer">
                  {tr('openRepo', { host: repoSel.repo.url.includes('drive.google') ? 'Google Drive' : repoSel.repo.url.includes('github.com') ? 'GitHub' : lang === 'id' ? 'sumber asli' : 'original source' })}
                  <Icon name="external" className="arr" />
                </a>
                <p className="note">{tr('repoCredit', { author: repoSel.repo.author })}</p>
              </article>
            </>
          )}

          {view === 'tutorial' && currentTut && (
            <>
              <button type="button" className="back-btn" onClick={() => goMenu('tutorial')}>
                <Icon name="arrowLeft" /> {t.backTutorials}
              </button>
              <article className="card detail-box">
                <div className="badge-line" style={{ borderBottom: 0, paddingBottom: 0 }}>
                  <Icon name="book" className="sm" />
                  <span>{t.tutorialBadge}</span>
                </div>
                <h1>{currentTut.title[lang]}</h1>
                <div className="tut-body">{renderBody(currentTut.body[lang])}</div>
              </article>
            </>
          )}

          {view.startsWith('admin') && (
            <AdminView
              lang={lang}
              view={view}
              go={go}
              onExit={() => go(unlocked ? 'catalog' : 'landing')}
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

      {showMenu && (
        <nav className="bottom-nav" aria-label={t.mainMenu}>
          {menuButtons}
        </nav>
      )}

      {process.env.NODE_ENV !== 'production' && (
      <nav className="demo-switch" aria-label={t.previewModes}>
        <span className="demo-label">{t.previewModes}</span>
        <button type="button" data-demo="web" className={mode === 'web' && !view.startsWith('admin') ? 'active' : ''} onClick={() => demoGo('web')}>
          <Icon name="mail" /> {t.webMode}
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
  const parts = String(text).split(/(https?:\/\/[^\s)]+)/g);
  return parts.map((part, i) =>
    /^https?:\/\//.test(part) ? (
      <a key={`${keyPrefix}-${i}`} href={part} target="_blank" rel="noopener noreferrer">
        {part}
      </a>
    ) : (
      <span key={`${keyPrefix}-${i}`}>{part}</span>
    )
  );
}

function renderBody(body) {
  const blocks = String(body).split(/\n{2,}/);
  return blocks.map((block, bi) => {
    const lines = block.split('\n').filter((l) => l.trim().length > 0);
    if (lines.length > 1 && lines.every((l) => /^\s*[•\-]\s+/.test(l))) {
      return (
        <ul key={bi}>
          {lines.map((l, li) => (
            <li key={li}>{linkify(l.replace(/^\s*[•\-]\s+/, ''), `${bi}-${li}`)}</li>
          ))}
        </ul>
      );
    }
    return lines.map((line, li) => {
      const step = line.match(/^\s*(\d+)\.\s+(.*)$/);
      if (step) {
        return (
          <div className="step-line" key={`${bi}-${li}`}>
            <span className="n">{step[1]}</span>
            <span>{linkify(step[2], `${bi}-${li}`)}</span>
          </div>
        );
      }
      const bullet = line.match(/^\s*[•\-]\s+(.*)$/);
      if (bullet) {
        return (
          <ul key={`${bi}-${li}`}>
            <li>{linkify(bullet[1], `${bi}-${li}`)}</li>
          </ul>
        );
      }
      return <p key={`${bi}-${li}`}>{linkify(line, `${bi}-${li}`)}</p>;
    });
  });
}
