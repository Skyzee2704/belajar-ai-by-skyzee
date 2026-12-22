'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { LOGO_SRC } from './lib/logo.js';
import { pageWindow } from './lib/pager.js';

const ACOPY = {
  id: {
    eyebrow: 'Panel Admin',
    loginTitle: 'Akses Khusus Admin',
    loginLead: 'Panel admin hanya bisa dibuka dengan akun email admin yang sudah terverifikasi.',
    loginButton: 'Masuk dengan Email',
    loginNote: 'Masuk lewat halaman utama menggunakan email admin, lalu buka /admin lagi.',
    loginChecking: 'Memeriksa sesi email admin...',
    loginError: 'Sesi email admin belum aktif atau email kamu tidak memiliki izin admin.',
    loading: 'Memuat data dari database...',
    loadError: 'Data belum bisa dimuat. Silakan masuk ulang atau coba sebentar lagi.',
    backUser: 'Kembali ke tampilan user',
    memberTitle: 'Daftar User',
    memberLead: 'Pengguna Telegram dan web yang pernah menjawab kuis dengan benar dan mendapat akses.',
    broadcastTitle: 'Broadcast',
    broadcastLead: 'Tulis pesan sekali, pilih target penerima, lalu cek pratinjaunya sebelum dikirim.',
    statsTitle: 'Statistik',
    statsLead: 'Klik repo, tutorial, marketplace, dan menu Prompt AI dari bot Telegram, Mini App, dan web.',
    tabMember: 'User',
    tabBroadcast: 'Broadcast',
    tabStats: 'Statistik',
    totalMembers: 'Total User',
    fromTelegram: 'Dari Telegram',
    fromWeb: 'Dari Web',
    activeNow: 'Akses Aktif',
    searchMember: 'Cari username atau email...',
    allSources: 'Semua sumber',
    telegram: 'Telegram',
    webEmail: 'Web',
    allStatus: 'Semua status',
    active: 'Aktif',
    locked: 'Kedaluwarsa',
    colMember: 'User',
    colSource: 'Sumber',
    colStatus: 'Status akses',
    colUntil: 'Berlaku sampai',
    colLast: 'Terakhir aktif',
    noMembers: 'Tidak ada user yang cocok. Coba ubah kata kunci atau filternya.',
    showing: 'Menampilkan {from}–{to} dari {total} user',
    page: 'Halaman {page} dari {pages}',
    prev: 'Sebelumnya',
    next: 'Berikutnya',
    hoursAgo: '{n} jam lalu',
    daysAgo: '{n} hari lalu',
    justNow: 'Baru saja',
    messageLabel: 'Isi pesan',
    messagePlaceholder: 'Tulis pesan broadcast untuk user di sini...',
    targetLabel: 'Target penerima',
    targetAll: 'Semua user',
    targetTelegram: 'Telegram saja',
    targetWeb: 'Web saja',
    recipients: '{n} penerima',
    chars: '{n} / {max} karakter',
    previewLabel: 'Pratinjau pesan',
    previewEmpty: 'Pratinjau pesan kamu akan tampil di sini.',
    previewFrom: 'Belajar AI',
    sendBroadcast: 'Kirim Broadcast',
    sending: 'Mengirim...',
    sentReal: 'Broadcast selesai. Terkirim ke {sent} user Telegram ({failed} gagal). {web} user web tercatat di database (pengiriman email belum aktif).',
    broadcastNote: 'Pesan ke user Telegram dikirim langsung. Penerima web dicatat di database karena pengiriman email belum tersedia.',
    bold: 'Tebal',
    italic: 'Miring',
    underline: 'Garis bawah',
    strike: 'Coret',
    code: 'Kode',
    quote: 'Kutipan',
    spoiler: 'Spoiler',
    link: 'Tautan',
    totalClicks: 'Total Klik Repo',
    clicks7: 'Klik 7 Hari Terakhir',
    uniqueClickers: 'User Unik',
    topRepos: 'Terpopuler 7 Hari',
    topTutorials: 'Tutorial Terpopuler',
    topMarketplaces: 'Marketplace AI Terpopuler',
    tutorialClicks: 'Klik Tutorial',
    marketplaceClicks: 'Klik Marketplace',
    promptClicks: 'Klik Prompt AI',
    noStatsData: 'Belum ada data klik tercatat.',
    clicks: '{n} klik',
    sourceSplit: 'Distribusi Sumber Klik',
    viaBot: 'Bot Telegram',
    viaMini: 'Mini App',
    viaWeb: 'Web',
    statsNote: 'Data klik diambil langsung dari database bot, Mini App, dan web.',
    mockBadge: 'Terhubung ke Database',
  },
  en: {
    eyebrow: 'Admin Panel',
    loginTitle: 'Admin Access Only',
    loginLead: 'The admin panel is restricted to the verified admin email account.',
    loginButton: 'Sign In with Email',
    loginNote: 'Sign in on the main page with the admin email, then return to /admin.',
    loginChecking: 'Checking admin email session...',
    loginError: 'Admin email session is not active, or your account does not have admin permission.',
    loading: 'Loading data from the database...',
    loadError: 'Could not load data. Please sign in again or try shortly.',
    backUser: 'Back to user view',
    memberTitle: 'Users',
    memberLead: 'Telegram and web users who earned access by answering the quiz correctly.',
    broadcastTitle: 'Broadcast',
    broadcastLead: 'Write your message once, choose the audience, and preview how it looks before sending.',
    statsTitle: 'Statistics',
    statsLead: 'Clicks on repos, tutorials, marketplaces and the AI Prompts menu across Telegram, Mini App and web.',
    tabMember: 'Users',
    tabBroadcast: 'Broadcast',
    tabStats: 'Statistics',
    totalMembers: 'Total Users',
    fromTelegram: 'From Telegram',
    fromWeb: 'From Web',
    activeNow: 'Active Access',
    searchMember: 'Search username or email...',
    allSources: 'All sources',
    telegram: 'Telegram',
    webEmail: 'Web',
    allStatus: 'All statuses',
    active: 'Active',
    locked: 'Expired',
    colMember: 'User',
    colSource: 'Source',
    colStatus: 'Access status',
    colUntil: 'Valid until',
    colLast: 'Last active',
    noMembers: 'No matching users. Try adjusting your search or filters.',
    showing: 'Showing {from}–{to} of {total} users',
    page: 'Page {page} of {pages}',
    prev: 'Previous',
    next: 'Next',
    hoursAgo: '{n} hours ago',
    daysAgo: '{n} days ago',
    justNow: 'Just now',
    messageLabel: 'Message',
    messagePlaceholder: 'Write your broadcast message here...',
    targetLabel: 'Target audience',
    targetAll: 'All users',
    targetTelegram: 'Telegram only',
    targetWeb: 'Web only',
    recipients: '{n} recipients',
    chars: '{n} / {max} characters',
    previewLabel: 'Message preview',
    previewEmpty: 'Your message preview will appear here.',
    previewFrom: 'Belajar AI',
    sendBroadcast: 'Send Broadcast',
    sending: 'Sending...',
    sentReal: 'Broadcast complete. Sent to {sent} Telegram users ({failed} failed). {web} web users logged in the database (email delivery is not active yet).',
    broadcastNote: 'Telegram messages are delivered live. Web recipients are logged in the database only until email delivery is enabled.',
    bold: 'Bold',
    italic: 'Italic',
    underline: 'Underline',
    strike: 'Strikethrough',
    code: 'Code',
    quote: 'Quote',
    spoiler: 'Spoiler',
    link: 'Link',
    totalClicks: 'Total Repo Clicks',
    clicks7: 'Clicks (Last 7 Days)',
    uniqueClickers: 'Unique Users',
    topRepos: 'Popular in the Last 7 Days',
    topTutorials: 'Most Popular Tutorials',
    topMarketplaces: 'Most Popular AI Marketplaces',
    tutorialClicks: 'Tutorial Clicks',
    marketplaceClicks: 'Marketplace Clicks',
    promptClicks: 'AI Prompt Menu Clicks',
    noStatsData: 'No click data recorded yet.',
    clicks: '{n} clicks',
    sourceSplit: 'Clicks by Source',
    viaBot: 'Telegram Bot',
    viaMini: 'Mini App',
    viaWeb: 'Web',
    statsNote: 'Live click data synced across the Telegram bot, Mini App, and web.',
    mockBadge: 'Live Database',
  },
};

async function adminFetch(path, options) {
  const res = await fetch(path, { credentials: 'same-origin', ...options });
  const payload = await res.json().catch(() => null);
  if (!res.ok || !payload || payload.ok !== true) {
    throw new Error((payload && payload.error) || 'request failed');
  }
  return payload;
}

export default function AdminView({ lang, view, go, onExit, Icon, Reveal, data, num, catLabel }) {
  const a = ACOPY[lang];
  const tr = (key, values = {}) => (a[key] || key).replace(/\{(\w+)\}/g, (_, k) => values[k] ?? '');
  const locale = lang === 'id' ? 'id-ID' : 'en-GB';
  const [query, setQuery] = useState('');
  const [sourceFilter, setSourceFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [page, setPage] = useState(1);
  const [message, setMessage] = useState('');
  const [target, setTarget] = useState('all');
  const [sendState, setSendState] = useState('idle');
  const [sendResult, setSendResult] = useState(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [progress, setProgress] = useState({ done: 0, total: 0, sent: 0, failed: 0 });
  const [members, setMembers] = useState([]);
  const [summary, setSummary] = useState({ total: 0, telegram: 0, web: 0, active: 0 });
  const [stats, setStats] = useState(null);
  const [loadState, setLoadState] = useState('idle');
  const [loginError, setLoginError] = useState(false);
  const textRef = useRef(null);

  async function loadData() {
    setLoadState('loading');
    try {
      const [memberPayload, statsPayload] = await Promise.all([
        adminFetch('/admin/api/members'),
        adminFetch('/admin/api/stats'),
      ]);
      setMembers(memberPayload.members.map((m, i) => ({
        id: `${m.source}-${m.user_id || m.email}-${i}`,
        source: m.source,
        identity: m.identity,
        active: m.active,
        until: m.unlock_until ? Date.parse(m.unlock_until) : 0,
        lastActiveAt: m.last_active_at ? Date.parse(m.last_active_at) : null,
      })));
      setSummary(memberPayload.summary);
      const splitTotal = Math.max(1, statsPayload.total_clicks);
      const repoMeta = {};
      data.categories.forEach((c) => c.repos.forEach((r) => {
        repoMeta[r.name] = { cat: c.name, author: r.author };
      }));
      setStats({
        total: statsPayload.total_clicks,
        last7: statsPayload.clicks_7d,
        unique: statsPayload.unique_clickers,
        top: (statsPayload.top_week || []).map((r) => ({
          name: r.repo_name,
          clicks: r.clicks,
          cat: (repoMeta[r.repo_name] || {}).cat || '',
          author: (repoMeta[r.repo_name] || {}).author || '',
        })),
        split: [
          ['viaBot', (statsPayload.source_split.bot || 0) + (statsPayload.source_split.unknown || 0)],
          ['viaMini', statsPayload.source_split.miniapp || 0],
          ['viaWeb', statsPayload.source_split.web || 0],
        ].map(([key, n]) => ({ key, pct: Math.round((n / splitTotal) * 100) })),
        tutorials: statsPayload.tutorials || { total_clicks: 0, clicks_7d: 0, all: [] },
        prompts: statsPayload.prompts || { total_clicks: 0, clicks_7d: 0 },
        marketplaces: statsPayload.marketplaces || { total_clicks: 0, clicks_7d: 0, all: [] },
      });
      setLoadState('ready');
      return true;
    } catch {
      setLoadState('error');
      return false;
    }
  }

  useEffect(() => {
    // Cek otomatis sesi email admin (web_session cookie).
    if (view === 'admin-login') {
      loadData().then((ok) => {
        if (ok) go('admin-member');
        else setLoginError(true);
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const fmtUntil = (ts) =>
    new Intl.DateTimeFormat(locale, {
      timeZone: 'Asia/Makassar', day: '2-digit', month: 'short', year: 'numeric',
      hour: '2-digit', minute: '2-digit', hour12: false,
    }).format(new Date(ts)) + ' WITA';

  const lastText = (timestamp) => {
    if (timestamp == null) return '—';
    const hours = (Date.now() - timestamp) / 3600000;
    if (hours < 1) return a.justNow;
    return hours < 48 ? tr('hoursAgo', { n: num(hours) }) : tr('daysAgo', { n: num(Math.round(hours / 24)) });
  };

  useEffect(() => {
    if (view !== 'admin-member') return;
    const next = members.reduce((end, m) => m.active ? Math.min(end, m.until) : end, Infinity);
    if (!Number.isFinite(next)) return;
    const expire = () => {
      const now = Date.now();
      setMembers(list => list.map(m => m.active && m.until <= now ? {...m, active: false} : m));
    };
    const timer = setTimeout(expire, Math.min(next - Date.now(), 2147483647));
    document.addEventListener('visibilitychange', expire);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', expire);
    };
  }, [members, view]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return members.filter((m) =>
      (sourceFilter === 'all' || m.source === sourceFilter) &&
      (statusFilter === 'all' || (statusFilter === 'active') === m.active) &&
      (!q || m.identity.toLowerCase().includes(q))
    ).sort((a, b) => Number(b.active) - Number(a.active) || b.lastActiveAt - a.lastActiveAt);
  }, [members, query, sourceFilter, statusFilter]);

  const perPage = 20;
  const pages = Math.max(1, Math.ceil(filtered.length / perPage));
  const safePage = Math.min(page, pages);
  const rows = filtered.slice((safePage - 1) * perPage, safePage * perPage);

  const recipients = target === 'all' ? summary.total : target === 'telegram' ? summary.telegram : summary.web;
  const targetName = target === 'all' ? a.targetAll : target === 'telegram' ? a.targetTelegram : a.targetWeb;

  function wrapSelection(before, after) {
    const el = textRef.current;
    if (!el) return;
    const start = el.selectionStart ?? message.length;
    const end = el.selectionEnd ?? message.length;
    const selected = message.slice(start, end) || 'teks';
    const next = message.slice(0, start) + before + selected + after + message.slice(end);
    setMessage(next.slice(0, 4096));
    requestAnimationFrame(() => el.focus());
  }

  async function sendBroadcast() {
    if (!message.trim() || sendState === 'sending') return;
    setConfirmOpen(false);
    setSendState('sending');
    setSendResult(null);
    const estTotal = target === 'web' ? 0 : summary.telegram;
    setProgress({ done: 0, total: estTotal, sent: 0, failed: 0 });
    const sendId = 'admin-web-' + Math.random().toString(36).slice(2) + Date.now().toString(36);
    let retries = 0;
    try {
      while (true) {
        let result;
        try {
          result = await adminFetch('/admin/api/broadcast', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              message,
              target,
              send_id: sendId,
              batch_size: 120,
            }),
          });
          retries = 0;
        } catch (err) {
          if (retries < 3) {
            retries += 1;
            await new Promise((r) => setTimeout(r, 1500));
            continue;
          }
          throw err;
        }
        const total = Number(result.total || 0);
        const sent = Number(result.sent || 0);
        const failed = Number(result.failed || 0);
        const done = Number(result.done ?? (sent + failed));
        setProgress({ done, total, sent, failed });
        if (result.status === 'done' || result.remaining === 0) {
          setSendResult(result);
          setSendState('sent');
          break;
        }
      }
    } catch {
      setSendState('error');
    }
  }

  const tabs = [
    ['admin-member', 'users', a.tabMember],
    ['admin-broadcast', 'send', a.tabBroadcast],
    ['admin-stats', 'chart', a.tabStats],
  ];

  if (view === 'admin-login') {
    return (
      <section className="flow-layout admin-login">
        <div className="flow-heading">
          <a className="logo" href="./" onClick={(e) => { e.preventDefault(); onExit(); }} style={{ marginBottom: 22 }}>
            <img src={LOGO_SRC} alt="Logo Skyzee, Belajar AI" width="40" height="40" />
            <span>
              <span className="logo-title">Belajar AI</span>
              <small>@BelajarAI_SkyBOT</small>
            </span>
          </a>
          <span className="eyebrow">{a.eyebrow}</span>
          <h1>{a.loginTitle}</h1>
          <p className="lead">{a.loginLead}</p>
          <div className="flow-meta"><Icon name="shield" /><span>{a.mockBadge}</span></div>
          <button type="button" className="back-btn" onClick={onExit}>
            <Icon name="arrowLeft" /> {a.backUser}
          </button>
        </div>
        <div className="card gate-box">
          <div className="otp-ico"><Icon name="shield" /></div>
          {loadState === 'loading' ? (
            <p className="note" style={{ marginTop: 8 }}>{a.loginChecking}</p>
          ) : (
            <>
              {loginError && <div className="alert bad show" role="status">{a.loginError}</div>}
              <button className="btn big" type="button" style={{ marginTop: 18 }} onClick={onExit}>
                {a.loginButton}
                <Icon name="arrowRight" className="arr" />
              </button>
              <p className="note">{a.loginNote}</p>
            </>
          )}
        </div>
      </section>
    );
  }

  const title = view === 'admin-member' ? a.memberTitle : view === 'admin-broadcast' ? a.broadcastTitle : a.statsTitle;
  const lead = view === 'admin-member' ? a.memberLead : view === 'admin-broadcast' ? a.broadcastLead : a.statsLead;

  return (
    <section className="admin-wrap">
      <Reveal>
        <div className="admin-head">
          <div>
            <a className="logo" href="./" onClick={(e) => { e.preventDefault(); onExit(); }} style={{ marginBottom: 22 }}>
              <img src={LOGO_SRC} alt="Logo Skyzee, Belajar AI" width="40" height="40" />
              <span>
                <span className="logo-title">Belajar AI</span>
                <small>@BelajarAI_SkyBOT</small>
              </span>
            </a>
            <span className="eyebrow">{a.eyebrow}</span>
            <h1>{title}</h1>
            <p className="lead">{lead}</p>
          </div>
          <span className="admin-mock"><Icon name="shield" className="sm" />{a.mockBadge}</span>
        </div>
      </Reveal>

      <div className="admin-nav">
        <div className="admin-tabs" role="tablist" aria-label={a.eyebrow}>
          {tabs.map(([v, icon, label]) => (
            <button
              key={v}
              type="button"
              role="tab"
              data-admin-tab={v}
              aria-selected={view === v}
              className={view === v ? 'active' : ''}
              onClick={() => go(v)}
            >
              <Icon name={icon} className="sm" />
              {label}
            </button>
          ))}
        </div>
        <button type="button" className="admin-exit" onClick={onExit}>
          <Icon name="arrowLeft" className="sm" /> {a.backUser}
        </button>
      </div>

      {view === 'admin-member' && (
        <>
          <div className="admin-summary">
            {[
              [summary.total, a.totalMembers, false],
              [summary.telegram, a.fromTelegram, false],
              [summary.web, a.fromWeb, false],
              [members.filter(m => m.active).length, a.activeNow, true],
            ].map(([n, label, hot], i) => (
              <Reveal key={label} delay={i * 80}>
                <div className={`admin-stat${hot ? ' hot' : ''}`}>
                  <b>{num(n)}</b>
                  <span>{label}</span>
                </div>
              </Reveal>
            ))}
          </div>

          <div className="admin-tools">
            <div className="searchbar admin-search">
              <label htmlFor="adminSearch">{a.searchMember}</label>
              <span className="ico"><Icon name="search" /></span>
              <input
                id="adminSearch"
                type="search"
                placeholder={a.searchMember}
                aria-label={a.searchMember}
                value={query}
                onChange={(e) => { setQuery(e.target.value); setPage(1); }}
              />
            </div>
            <div className="admin-filter" role="group" aria-label={a.colSource}>
              {[
                ['all', a.allSources],
                ['telegram', a.telegram],
                ['web', a.webEmail],
              ].map(([v, label]) => (
                <button
                  key={v}
                  type="button"
                  data-source-filter={v}
                  aria-pressed={sourceFilter === v}
                  className={sourceFilter === v ? 'active' : ''}
                  onClick={() => { setSourceFilter(v); setPage(1); }}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="admin-filter" role="group" aria-label={a.colStatus}>
              {[
                ['all', a.allStatus],
                ['active', a.active],
                ['locked', a.locked],
              ].map(([v, label]) => (
                <button
                  key={v}
                  type="button"
                  data-status-filter={v}
                  aria-pressed={statusFilter === v}
                  className={statusFilter === v ? 'active' : ''}
                  onClick={() => { setStatusFilter(v); setPage(1); }}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <Reveal>
            <div className="admin-table-card">
              {rows.length ? (
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>{a.colMember}</th>
                      <th>{a.colSource}</th>
                      <th>{a.colStatus}</th>
                      <th>{a.colUntil}</th>
                      <th>{a.colLast}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((m) => (
                      <tr key={m.id} data-source={m.source}>
                        <td data-label={a.colMember}>
                          <span className="member-id">
                            <span className={`member-ava ${m.source}`}>
                              <Icon name={m.source === 'telegram' ? 'send' : 'mail'} className="sm" />
                            </span>
                            <span className="mono">{m.identity}</span>
                          </span>
                        </td>
                        <td data-label={a.colSource}>
                          <span className={`source-badge ${m.source}`}>
                            <Icon name={m.source === 'telegram' ? 'send' : 'mail'} className="sm" />
                            {m.source === 'telegram' ? a.telegram : a.webEmail}
                          </span>
                        </td>
                        <td data-label={a.colStatus}>
                          <span className={`status-badge${m.active ? ' on' : ''}`}>
                            <span className="dot" />
                            {m.active ? a.active : a.locked}
                          </span>
                        </td>
                        <td data-label={a.colUntil} className="mono small-cell">
                          {m.until ? fmtUntil(m.until) : '—'}
                        </td>
                        <td data-label={a.colLast} className="small-cell">{lastText(m.lastActiveAt)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <div className="empty" style={{ margin: 22 }}>{a.noMembers}</div>
              )}
              <div className="admin-pager">
                <span>
                  {filtered.length
                    ? tr('showing', {
                        from: num((safePage - 1) * perPage + 1),
                        to: num(Math.min(safePage * perPage, filtered.length)),
                        total: num(filtered.length),
                      })
                    : tr('showing', { from: 0, to: 0, total: 0 })}
                </span>
                <span className="pager-btns">
                  <button type="button" disabled={safePage <= 1} onClick={() => setPage(safePage - 1)} aria-label={a.prev}>
                    <Icon name="arrowLeft" className="sm" /> {a.prev}
                  </button>
                  {pageWindow(safePage, pages).map((n, i) =>
                    n === '…' ? (
                      <span key={`gap-${i}`} className="pager-ellipsis" aria-hidden="true">…</span>
                    ) : (
                      <button
                        key={n}
                        type="button"
                        data-admin-page={n}
                        aria-current={n === safePage ? 'page' : undefined}
                        className={n === safePage ? 'current' : ''}
                        onClick={() => setPage(n)}
                      >
                        {num(n)}
                      </button>
                    )
                  )}
                  <span className="mono">{tr('page', { page: num(safePage), pages: num(pages) })}</span>
                  <button type="button" data-admin-next disabled={safePage >= pages} onClick={() => setPage(safePage + 1)} aria-label={a.next}>
                    {a.next} <Icon name="arrowRight" className="sm" />
                  </button>
                </span>
              </div>
            </div>
          </Reveal>
        </>
      )}

      {view === 'admin-broadcast' && (
        <div className="broadcast-layout">
          <Reveal>
            <div className="card broadcast-box">
              <span className="examples-label" style={{ marginTop: 0 }}>{a.targetLabel}</span>
              <div className="admin-filter wide" role="group" aria-label={a.targetLabel} style={{ margin: '12px 0 26px' }}>
                {[
                  ['all', a.targetAll, summary.total],
                  ['telegram', a.targetTelegram, summary.telegram],
                  ['web', a.targetWeb, summary.web],
                ].map(([v, label, n]) => (
                  <button
                    key={v}
                    type="button"
                    data-target={v}
                    aria-pressed={target === v}
                    className={target === v ? 'active' : ''}
                    onClick={() => { setTarget(v); setSendState('idle'); }}
                  >
                    {label} <span className="mono">{num(n)}</span>
                  </button>
                ))}
              </div>

              <div className="broadcast-toolbar">
                <label htmlFor="broadcastText" style={{ marginBottom: 0 }}>{a.messageLabel}</label>
                <span className="toolbar-btns">
                  <button type="button" aria-label={a.bold} title={a.bold} onClick={() => wrapSelection('<b>', '</b>')}><b>B</b></button>
                  <button type="button" aria-label={a.italic} title={a.italic} onClick={() => wrapSelection('<i>', '</i>')}><i>I</i></button>
                  <button type="button" aria-label={a.underline} title={a.underline} onClick={() => wrapSelection('<u>', '</u>')}><u>U</u></button>
                  <button type="button" aria-label={a.strike} title={a.strike} onClick={() => wrapSelection('<s>', '</s>')}><s>S</s></button>
                  <button type="button" aria-label={a.code} title={a.code} onClick={() => wrapSelection('<code>', '</code>')}><span className="mono">&lt;/&gt;</span></button>
                  <button type="button" aria-label={a.quote} title={a.quote} onClick={() => wrapSelection('<blockquote>', '</blockquote>')}>“</button>
                  <button type="button" aria-label={a.spoiler} title={a.spoiler} onClick={() => wrapSelection('<tg-spoiler>', '</tg-spoiler>')}>••</button>
                  <button type="button" aria-label={a.link} title={a.link} onClick={() => wrapSelection('<a href="https://">', '</a>')}><Icon name="external" className="sm" /></button>
                </span>
              </div>
              <textarea
                id="broadcastText"
                ref={textRef}
                rows={8}
                maxLength={4096}
                placeholder={a.messagePlaceholder}
                value={message}
                onChange={(e) => { setMessage(e.target.value); setSendState('idle'); }}
              />
              <div className="broadcast-meta">
                <span>{tr('recipients', { n: num(recipients) })}</span>
                <span className="mono">{tr('chars', { n: num(message.length), max: num(4096) })}</span>
              </div>
              <button
                id="broadcastSend"
                type="button"
                className="btn big"
                disabled={!message.trim() || sendState === 'sending'}
                onClick={() => setConfirmOpen(true)}
              >
                <Icon name="send" />
                {sendState === 'sending'
                  ? `${a.sending} (${num(progress.done)} / ${num(progress.total)})`
                  : a.sendBroadcast}
              </button>
              {sendState === 'sending' && (
                <div className="alert info show" role="status" style={{ marginTop: 14 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8 }}>
                    <b>{num(progress.done)} / {num(progress.total)}</b>
                    <span className="mono">{progress.total > 0 ? Math.min(100, Math.round((progress.done / progress.total) * 100)) : 0}%</span>
                  </div>
                  <div className="bar"><span style={{ width: `${progress.total > 0 ? Math.min(100, Math.round((progress.done / progress.total) * 100)) : 0}%` }} /></div>
                  <small className="mono">Terkirim: {num(progress.sent)} · Gagal: {num(progress.failed)}</small>
                </div>
              )}
              {confirmOpen && (
                <div className="modal-backdrop" role="presentation" onClick={() => setConfirmOpen(false)}>
                  <div className="support-modal" role="dialog" aria-modal="true" style={{ textAlign: 'left' }} onClick={(e) => e.stopPropagation()}>
                    <h2 style={{ fontSize: '1.45rem', marginTop: 0 }}>{a.sendBroadcast}</h2>
                    <p className="muted small" style={{ marginTop: 8 }}>
                      {targetName} · <b>{tr('recipients', { n: num(recipients) })}</b>
                    </p>
                    <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 22 }}>
                      <button type="button" className="btn ghost" onClick={() => setConfirmOpen(false)}>Batal</button>
                      <button type="button" className="btn" onClick={sendBroadcast}>{a.sendBroadcast}</button>
                    </div>
                  </div>
                </div>
              )}
              {sendState === 'sent' && sendResult && (
                <div className="alert ok show" role="status">
                  {tr('sentReal', { sent: num(sendResult.sent || 0), failed: num(sendResult.failed || 0), web: num(sendResult.web_total || 0) })}
                </div>
              )}
              {sendState === 'error' && (
                <div className="alert bad show" role="status">{a.loadError}</div>
              )}
              <p className="note" style={{ marginTop: 18 }}>{a.broadcastNote}</p>
            </div>
          </Reveal>
          <Reveal delay={120}>
            <div className="broadcast-preview-wrap">
              <span className="examples-label" style={{ marginTop: 0 }}>{a.previewLabel}</span>
              <div className="broadcast-preview">
                <div className="preview-head">
                  <img src={LOGO_SRC} alt="" width="38" height="38" />
                  <div>
                    <b>{a.previewFrom}</b>
                    <small>{targetName} · {tr('recipients', { n: num(recipients) })}</small>
                  </div>
                </div>
                <div className={`preview-body${message.trim() ? '' : ' empty-text'}`}>
                  {message.trim() ? message : a.previewEmpty}
                </div>
              </div>
            </div>
          </Reveal>
        </div>
      )}

      {view === 'admin-stats' && (
        <>
          <div className="admin-summary stats-summary">
            {stats && [
              [stats.total, a.totalClicks, true],
              [stats.tutorials.total_clicks || 0, a.tutorialClicks, false],
              [stats.marketplaces.total_clicks || 0, a.marketplaceClicks, false],
              [stats.prompts.total_clicks || 0, a.promptClicks, false],
              [stats.last7 + (stats.prompts.clicks_7d || 0) + (stats.tutorials.clicks_7d || 0) + (stats.marketplaces.clicks_7d || 0), a.clicks7, false],
            ].map(([n, label, hot], i) => (
              <Reveal key={label} delay={i * 80}>
                <div className={`admin-stat${hot ? ' hot' : ''}`}>
                  <b>{num(n)}</b>
                  <span>{label}</span>
                </div>
              </Reveal>
            ))}
          </div>

          {!stats && <p className="note">{loadState === 'error' ? a.loadError : a.loading}</p>}
          {stats && (
          <div className="stats-layout">
            <Reveal>
              <div className="card stats-box">
                <h2 className="stats-title">{a.topRepos}</h2>
                <div className="top-rows">
                  {!stats.top.length && <p>{a.noStatsData}</p>}
                  {stats.top.map((r, i) => (
                    <div className="top-row" key={r.name}>
                      <span className="index-num">{String(i + 1).padStart(2, '0')}</span>
                      <div className="top-main">
                        <div className="top-line">
                          <b>{r.name}</b>
                          <span className="mono">{tr('clicks', { n: num(r.clicks) })}</span>
                        </div>
                        <div className="bar"><span style={{ width: `${Math.max(6, (r.clicks / Math.max(1, stats.top[0] ? stats.top[0].clicks : 1)) * 100)}%` }} /></div>
                        <small>{catLabel(r.cat)} · {r.author}</small>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </Reveal>
            <Reveal delay={120}>
              <div className="card stats-box">
                <h2 className="stats-title">{a.sourceSplit}</h2>
                <div className="split-rows">
                  {stats.split.map((s) => (
                    <div className="split-row" key={s.key}>
                      <div className="top-line">
                        <span>{a[s.key]}</span>
                        <span className="mono">{num(s.pct)}%</span>
                      </div>
                      <div className="bar"><span style={{ width: `${s.pct}%` }} /></div>
                    </div>
                  ))}
                </div>
                <p className="note" style={{ marginTop: 26 }}>{a.statsNote}</p>
              </div>
            </Reveal>
          </div>
          )}

          {stats && (
          <div className="stats-layout" style={{ marginTop: 22 }}>
            <Reveal>
              <div className="card stats-box">
                <h2 className="stats-title">{a.topTutorials}</h2>
                <div className="top-rows">
                  {(stats.tutorials.all || []).length ? (stats.tutorials.all || []).map((item, i) => (
                    <div className="top-row" key={item.id}>
                      <span className="index-num">{String(i + 1).padStart(2, '0')}</span>
                      <div className="top-main">
                        <div className="top-line">
                          <b>{item.label}</b>
                          <span className="mono">{tr('clicks', { n: num(item.clicks) })}</span>
                        </div>
                        <div className="bar"><span style={{ width: `${Math.max(6, (item.clicks / Math.max(1, stats.tutorials.all[0] ? stats.tutorials.all[0].clicks : 1)) * 100)}%` }} /></div>
                      </div>
                    </div>
                  )) : <p className="note">{a.noStatsData}</p>}
                </div>
              </div>
            </Reveal>
            <Reveal delay={120}>
              <div className="card stats-box">
                <h2 className="stats-title">{a.topMarketplaces}</h2>
                <div className="top-rows">
                  {(stats.marketplaces.all || []).length ? (stats.marketplaces.all || []).map((item, i) => (
                    <div className="top-row" key={item.id}>
                      <span className="index-num">{String(i + 1).padStart(2, '0')}</span>
                      <div className="top-main">
                        <div className="top-line">
                          <b>{item.label}</b>
                          <span className="mono">{tr('clicks', { n: num(item.clicks) })}</span>
                        </div>
                        <div className="bar"><span style={{ width: `${Math.max(6, (item.clicks / Math.max(1, stats.marketplaces.all[0] ? stats.marketplaces.all[0].clicks : 1)) * 100)}%` }} /></div>
                      </div>
                    </div>
                  )) : <p className="note">{a.noStatsData}</p>}
                </div>
              </div>
            </Reveal>
          </div>
          )}
        </>
      )}
    </section>
  );
}
