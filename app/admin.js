'use client';

import { useMemo, useRef, useState } from 'react';
import { LOGO_SRC } from './lib/logo.js';

const ACOPY = {
  id: {
    eyebrow: 'Panel admin',
    loginTitle: 'Masuk sebagai admin',
    loginLead: 'Kelola member Telegram dan web, kirim broadcast, dan lihat statistik katalog dari satu tempat.',
    password: 'Kata sandi admin',
    passwordPlaceholder: 'Kata sandi',
    loginButton: 'Masuk admin',
    loginNote: 'Login admin disimulasikan di preview ini. Versi asli wajib memakai autentikasi admin di server.',
    backUser: 'Kembali ke tampilan user',
    memberTitle: 'Member',
    memberLead: 'Member Telegram dari bot dan user web email dalam satu daftar. Sumbernya ditandai di tiap baris.',
    broadcastTitle: 'Broadcast',
    broadcastLead: 'Tulis pesan sekali, pilih penerimanya, lalu cek tampilannya sebelum dikirim.',
    statsTitle: 'Statistik',
    statsLead: 'Repo yang paling sering dibuka dari katalog, dari bot, Mini App, dan web.',
    tabMember: 'Member',
    tabBroadcast: 'Broadcast',
    tabStats: 'Statistik',
    totalMembers: 'Total member',
    fromTelegram: 'Dari Telegram',
    fromWeb: 'Dari web email',
    activeNow: 'Akses aktif',
    searchMember: 'Cari username atau email',
    allSources: 'Semua sumber',
    telegram: 'Telegram',
    webEmail: 'Web email',
    allStatus: 'Semua status',
    active: 'Aktif',
    locked: 'Terkunci',
    colMember: 'Member',
    colSource: 'Sumber',
    colStatus: 'Status akses',
    colUntil: 'Berlaku sampai',
    colLast: 'Terakhir aktif',
    noMembers: 'Tidak ada member yang cocok. Coba ubah pencarian atau filternya.',
    showing: 'Menampilkan {from} sampai {to} dari {total} member',
    page: 'Halaman {page} dari {pages}',
    prev: 'Sebelumnya',
    next: 'Berikutnya',
    hoursAgo: '{n} jam lalu',
    daysAgo: '{n} hari lalu',
    justNow: 'Baru saja',
    expired: 'Sudah habis',
    messageLabel: 'Isi pesan',
    messagePlaceholder: 'Tulis pesan untuk member di sini.',
    targetLabel: 'Kirim ke',
    targetAll: 'Semua member',
    targetTelegram: 'Telegram saja',
    targetWeb: 'Web email saja',
    recipients: '{n} penerima',
    chars: '{n} dari {max} karakter',
    previewLabel: 'Pratinjau pesan',
    previewEmpty: 'Pesan kamu akan tampil di sini.',
    previewFrom: 'Belajar AI',
    sendBroadcast: 'Kirim broadcast',
    sending: 'Mengirim...',
    sentMock: 'Simulasi selesai. Di versi asli pesan ini terkirim ke {n} penerima ({target}).',
    broadcastNote: 'Broadcast disimulasikan di preview ini. Tidak ada pesan yang benar-benar dikirim.',
    bold: 'Tebal',
    italic: 'Miring',
    link: 'Tautan',
    totalClicks: 'Total klik repo',
    clicks7: 'Klik 7 hari terakhir',
    uniqueClickers: 'Member yang klik',
    topRepos: 'Repo terpopuler',
    clicks: '{n} klik',
    sourceSplit: 'Klik menurut sumber',
    viaBot: 'Bot Telegram',
    viaMini: 'Mini App',
    viaWeb: 'Web email',
    statsNote: 'Angka di preview ini data contoh untuk tampilan. Versi asli membaca klik dari database yang sama dengan bot.',
    mockBadge: 'Data contoh preview',
  },
  en: {
    eyebrow: 'Admin panel',
    loginTitle: 'Sign in as admin',
    loginLead: 'Manage Telegram and web members, send broadcasts, and check catalog stats in one place.',
    password: 'Admin password',
    passwordPlaceholder: 'Password',
    loginButton: 'Open admin',
    loginNote: 'Admin sign-in is simulated in this preview. The real version must use server-side admin authentication.',
    backUser: 'Back to user view',
    memberTitle: 'Members',
    memberLead: 'Telegram bot members and email web users in one list. Each row shows its source.',
    broadcastTitle: 'Broadcast',
    broadcastLead: 'Write the message once, pick the recipients, then check how it looks before sending.',
    statsTitle: 'Statistics',
    statsLead: 'The most opened catalog repos across the bot, Mini App, and web.',
    tabMember: 'Members',
    tabBroadcast: 'Broadcast',
    tabStats: 'Statistics',
    totalMembers: 'Total members',
    fromTelegram: 'From Telegram',
    fromWeb: 'From email web',
    activeNow: 'Access active',
    searchMember: 'Search username or email',
    allSources: 'All sources',
    telegram: 'Telegram',
    webEmail: 'Email web',
    allStatus: 'All statuses',
    active: 'Active',
    locked: 'Locked',
    colMember: 'Member',
    colSource: 'Source',
    colStatus: 'Access status',
    colUntil: 'Valid until',
    colLast: 'Last active',
    noMembers: 'No members match. Try changing the search or filters.',
    showing: 'Showing {from} to {to} of {total} members',
    page: 'Page {page} of {pages}',
    prev: 'Previous',
    next: 'Next',
    hoursAgo: '{n} hours ago',
    daysAgo: '{n} days ago',
    justNow: 'Just now',
    expired: 'Expired',
    messageLabel: 'Message',
    messagePlaceholder: 'Write your message to members here.',
    targetLabel: 'Send to',
    targetAll: 'All members',
    targetTelegram: 'Telegram only',
    targetWeb: 'Email web only',
    recipients: '{n} recipients',
    chars: '{n} of {max} characters',
    previewLabel: 'Message preview',
    previewEmpty: 'Your message will appear here.',
    previewFrom: 'Belajar AI',
    sendBroadcast: 'Send broadcast',
    sending: 'Sending...',
    sentMock: 'Simulation done. In the real version this message goes to {n} recipients ({target}).',
    broadcastNote: 'Broadcast is simulated in this preview. No message is actually sent.',
    bold: 'Bold',
    italic: 'Italic',
    link: 'Link',
    totalClicks: 'Total repo clicks',
    clicks7: 'Clicks in the last 7 days',
    uniqueClickers: 'Members who clicked',
    topRepos: 'Most popular repos',
    clicks: '{n} clicks',
    sourceSplit: 'Clicks by source',
    viaBot: 'Telegram bot',
    viaMini: 'Mini App',
    viaWeb: 'Email web',
    statsNote: 'Numbers in this preview are sample data for layout. The real version reads clicks from the same database as the bot.',
    mockBadge: 'Preview sample data',
  },
};

function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const FIRST = ['rizki', 'putri', 'bima', 'sinta', 'dimas', 'ayu', 'fajar', 'nadia', 'galih', 'tania', 'yoga', 'dewi', 'rendra', 'maya', 'ilham', 'citra', 'bagas', 'laras', 'reza', 'intan', 'farhan', 'nabila', 'adi', 'sari', 'hendra', 'wulan', 'teguh', 'rani', 'bayu', 'dinda'];
const LAST = ['pratama', 'saputra', 'rahma', 'kurnia', 'wijaya', 'lestari', 'firmansyah', 'anggraini', 'setiawan', 'puspita', 'hidayat', 'nugroho', 'safitri', 'ramadhan', 'utami', 'permana', 'yuliana', 'santoso', 'melati', 'fauzi'];
const DOMAINS = ['gmail.com', 'gmail.com', 'yahoo.co.id', 'outlook.com', 'proton.me'];
const ANCHOR = Date.UTC(2026, 11, 16, 1, 0, 0); // 16 Des 2026 09:00 WITA

function buildMembers() {
  const rand = rng(20261216);
  const members = [];
  const make = (i, source) => {
    const first = FIRST[Math.floor(rand() * FIRST.length)];
    const last = LAST[Math.floor(rand() * LAST.length)];
    const num = 10 + Math.floor(rand() * 89);
    const lastHours = Math.floor(Math.pow(rand(), 1.6) * 24 * (source === 'web' ? 6 : 21));
    const active = rand() < (lastHours < 12 ? 0.78 : lastHours < 72 ? 0.45 : 0.18);
    const untilOffset = active ? (1 + Math.floor(rand() * 11)) * 3600000 + Math.floor(rand() * 59) * 60000 : -(1 + Math.floor(rand() * 96)) * 3600000;
    return {
      id: `${source}-${i}`,
      source,
      identity: source === 'telegram' ? `@${first}${last}${num}` : `${first}.${last}${num}@${DOMAINS[Math.floor(rand() * DOMAINS.length)]}`,
      active,
      until: ANCHOR + untilOffset,
      lastHours,
    };
  };
  for (let i = 0; i < 289; i++) members.push(make(i, 'telegram'));
  for (let i = 0; i < 47; i++) members.push(make(i, 'web'));
  return members.sort((a, b) => a.lastHours - b.lastHours);
}

const MEMBERS = buildMembers();
const SUMMARY = {
  total: MEMBERS.length,
  telegram: MEMBERS.filter((m) => m.source === 'telegram').length,
  web: MEMBERS.filter((m) => m.source === 'web').length,
  active: MEMBERS.filter((m) => m.active).length,
};

function buildStats(data) {
  const rand = rng(777);
  const flat = data.categories.flatMap((c) => c.repos.map((r) => ({ name: r.name, author: r.author, cat: c.name })));
  const scored = flat
    .map((r) => ({ ...r, score: rand() }))
    .sort((a, b) => b.score - a.score)
    .slice(0, 10)
    .map((r, i) => ({ ...r, clicks: Math.round(486 * Math.pow(0.82, i) + rand() * 22) }));
  const total = scored.reduce((n, r) => n + r.clicks, 0) + 1731;
  return {
    top: scored,
    total,
    last7: Math.round(total * 0.31),
    unique: 214,
    split: [
      { key: 'viaBot', pct: 54 },
      { key: 'viaMini', pct: 27 },
      { key: 'viaWeb', pct: 19 },
    ],
  };
}

export default function AdminView({ lang, view, go, onExit, Icon, Reveal, data, num, catLabel }) {
  const a = ACOPY[lang];
  const tr = (key, values = {}) => (a[key] || key).replace(/\{(\w+)\}/g, (_, k) => values[k] ?? '');
  const locale = lang === 'id' ? 'id-ID' : 'en-GB';
  const [password, setPassword] = useState('');
  const [query, setQuery] = useState('');
  const [sourceFilter, setSourceFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [page, setPage] = useState(1);
  const [message, setMessage] = useState('');
  const [target, setTarget] = useState('all');
  const [sendState, setSendState] = useState('idle');
  const textRef = useRef(null);
  const stats = useMemo(() => buildStats(data), [data]);

  const fmtUntil = (ts) =>
    new Intl.DateTimeFormat(locale, {
      timeZone: 'Asia/Makassar', day: '2-digit', month: 'short', year: 'numeric',
      hour: '2-digit', minute: '2-digit', hour12: false,
    }).format(new Date(ts)) + ' WITA';

  const lastText = (h) => (h < 1 ? a.justNow : h < 48 ? tr('hoursAgo', { n: num(h) }) : tr('daysAgo', { n: num(Math.round(h / 24)) }));

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return MEMBERS.filter((m) =>
      (sourceFilter === 'all' || m.source === sourceFilter) &&
      (statusFilter === 'all' || (statusFilter === 'active') === m.active) &&
      (!q || m.identity.toLowerCase().includes(q))
    );
  }, [query, sourceFilter, statusFilter]);

  const perPage = 10;
  const pages = Math.max(1, Math.ceil(filtered.length / perPage));
  const safePage = Math.min(page, pages);
  const rows = filtered.slice((safePage - 1) * perPage, safePage * perPage);

  const recipients = target === 'all' ? SUMMARY.total : target === 'telegram' ? SUMMARY.telegram : SUMMARY.web;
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

  function sendBroadcast() {
    if (!message.trim() || sendState === 'sending') return;
    setSendState('sending');
    setTimeout(() => setSendState('sent'), 900);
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
          <span className="eyebrow">{a.eyebrow}</span>
          <h1>{a.loginTitle}</h1>
          <p className="lead">{a.loginLead}</p>
          <div className="flow-meta"><Icon name="shield" /><span>{a.mockBadge}</span></div>
          <button type="button" className="back-btn" onClick={onExit}>
            <Icon name="arrowLeft" /> {a.backUser}
          </button>
        </div>
        <form
          className="card gate-box"
          onSubmit={(e) => { e.preventDefault(); go('admin-member'); }}
        >
          <div className="otp-ico"><Icon name="shield" /></div>
          <label htmlFor="adminPassword">{a.password}</label>
          <input
            id="adminPassword"
            type="password"
            autoComplete="current-password"
            placeholder={a.passwordPlaceholder}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <button className="btn big" type="submit" style={{ marginTop: 18 }}>
            {a.loginButton}
            <Icon name="arrowRight" className="arr" />
          </button>
          <p className="note">{a.loginNote}</p>
        </form>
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
              [SUMMARY.total, a.totalMembers, false],
              [SUMMARY.telegram, a.fromTelegram, false],
              [SUMMARY.web, a.fromWeb, false],
              [SUMMARY.active, a.activeNow, true],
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
                            <Icon name={m.source === 'telegram' ? 'send' : 'globe'} className="sm" />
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
                          {m.active ? fmtUntil(m.until) : a.expired}
                        </td>
                        <td data-label={a.colLast} className="small-cell">{lastText(m.lastHours)}</td>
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
                  ['all', a.targetAll, SUMMARY.total],
                  ['telegram', a.targetTelegram, SUMMARY.telegram],
                  ['web', a.targetWeb, SUMMARY.web],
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
                  <button type="button" aria-label={a.bold} onClick={() => wrapSelection('**', '**')}><b>B</b></button>
                  <button type="button" aria-label={a.italic} onClick={() => wrapSelection('_', '_')}><i>I</i></button>
                  <button type="button" aria-label={a.link} onClick={() => wrapSelection('[', '](https://)')}><Icon name="external" className="sm" /></button>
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
                onClick={sendBroadcast}
              >
                <Icon name="send" />
                {sendState === 'sending' ? a.sending : a.sendBroadcast}
              </button>
              {sendState === 'sent' && (
                <div className="alert ok show" role="status">
                  {tr('sentMock', { n: num(recipients), target: targetName })}
                </div>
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
          <div className="admin-summary">
            {[
              [stats.total, a.totalClicks, true],
              [stats.last7, a.clicks7, false],
              [stats.unique, a.uniqueClickers, false],
              [SUMMARY.active, a.activeNow, false],
            ].map(([n, label, hot], i) => (
              <Reveal key={label} delay={i * 80}>
                <div className={`admin-stat${hot ? ' hot' : ''}`}>
                  <b>{num(n)}</b>
                  <span>{label}</span>
                </div>
              </Reveal>
            ))}
          </div>

          <div className="stats-layout">
            <Reveal>
              <div className="card stats-box">
                <h2 className="stats-title">{a.topRepos}</h2>
                <div className="top-rows">
                  {stats.top.map((r, i) => (
                    <div className="top-row" key={r.name}>
                      <span className="index-num">{String(i + 1).padStart(2, '0')}</span>
                      <div className="top-main">
                        <div className="top-line">
                          <b>{r.name}</b>
                          <span className="mono">{tr('clicks', { n: num(r.clicks) })}</span>
                        </div>
                        <div className="bar"><span style={{ width: `${Math.max(6, (r.clicks / stats.top[0].clicks) * 100)}%` }} /></div>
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
        </>
      )}
    </section>
  );
}
