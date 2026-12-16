'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { LOGO_SRC } from './lib/logo.js';
import { pageWindow } from './lib/pager.js';

const ACOPY = {
  id: {
    eyebrow: 'Panel admin',
    loginTitle: 'Masuk sebagai admin',
    loginLead: 'Kelola user Telegram dan web, kirim broadcast, dan lihat statistik katalog dari satu tempat.',
    password: 'Kata sandi admin',
    passwordPlaceholder: 'Kata sandi',
    loginButton: 'Masuk admin',
    loginNote: 'Login memakai kata sandi admin server yang sama dengan panel /admin.',
    loginError: 'Kata sandi salah atau server belum bisa dihubungi.',
    loading: 'Memuat data dari database...',
    loadError: 'Data belum bisa dimuat. Masuk lagi atau coba sebentar lagi.',
    backUser: 'Kembali ke tampilan user',
    memberTitle: 'User',
    memberLead: 'User Telegram dari bot dan user web email yang pernah berhasil jawab kuis, dalam satu daftar. Sumbernya ditandai di tiap baris.',
    broadcastTitle: 'Broadcast',
    broadcastLead: 'Tulis pesan sekali, pilih penerimanya, lalu cek tampilannya sebelum dikirim.',
    statsTitle: 'Statistik',
    statsLead: 'Repo yang paling sering dibuka dari katalog, dari bot, Mini App, dan web.',
    tabMember: 'User',
    tabBroadcast: 'Broadcast',
    tabStats: 'Statistik',
    totalMembers: 'Total user',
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
    colMember: 'User',
    colSource: 'Sumber',
    colStatus: 'Status akses',
    colUntil: 'Berlaku sampai',
    colLast: 'Terakhir aktif',
    noMembers: 'Tidak ada user yang cocok. Coba ubah pencarian atau filternya.',
    showing: 'Menampilkan {from} sampai {to} dari {total} user',
    page: 'Halaman {page} dari {pages}',
    prev: 'Sebelumnya',
    next: 'Berikutnya',
    hoursAgo: '{n} jam lalu',
    daysAgo: '{n} hari lalu',
    justNow: 'Baru saja',
    expired: 'Sudah habis',
    messageLabel: 'Isi pesan',
    messagePlaceholder: 'Tulis pesan untuk user di sini.',
    targetLabel: 'Kirim ke',
    targetAll: 'Semua user',
    targetTelegram: 'Telegram saja',
    targetWeb: 'Web email saja',
    recipients: '{n} penerima',
    chars: '{n} dari {max} karakter',
    previewLabel: 'Pratinjau pesan',
    previewEmpty: 'Pesan kamu akan tampil di sini.',
    previewFrom: 'Belajar AI',
    sendBroadcast: 'Kirim broadcast',
    sending: 'Mengirim...',
    sentReal: 'Selesai. Terkirim ke {sent} user Telegram, gagal {failed}. Penerima web tercatat {web} (belum diemail, belum ada jalur email).',
    broadcastNote: 'Pesan Telegram dikirim asli. Penerima web email dicatat di database, belum diemail karena belum ada jalur email.',
    bold: 'Tebal',
    italic: 'Miring',
    link: 'Tautan',
    totalClicks: 'Total klik repo',
    clicks7: 'Klik 7 hari terakhir',
    uniqueClickers: 'User yang klik',
    topRepos: 'Repo terpopuler',
    clicks: '{n} klik',
    sourceSplit: 'Klik menurut sumber',
    viaBot: 'Bot Telegram',
    viaMini: 'Mini App',
    viaWeb: 'Web email',
    statsNote: 'Angka dari klik asli di database yang sama dengan bot. Klik lama sebelum pencatatan sumber masuk kelompok tidak tercatat.',
    mockBadge: 'Data asli database',
    viaUnknown: 'Tidak tercatat',
  },
  en: {
    eyebrow: 'Admin panel',
    loginTitle: 'Sign in as admin',
    loginLead: 'Manage Telegram and web users, send broadcasts, and check catalog stats in one place.',
    password: 'Admin password',
    passwordPlaceholder: 'Password',
    loginButton: 'Open admin',
    loginNote: 'Sign-in uses the same server admin password as the /admin panel.',
    loginError: 'Wrong password, or the server could not be reached.',
    loading: 'Loading data from the database...',
    loadError: 'Data could not be loaded. Sign in again or retry shortly.',
    backUser: 'Back to user view',
    memberTitle: 'Users',
    memberLead: 'Telegram bot users and email web users who passed the quiz, in one list. Each row shows its source.',
    broadcastTitle: 'Broadcast',
    broadcastLead: 'Write the message once, pick the recipients, then check how it looks before sending.',
    statsTitle: 'Statistics',
    statsLead: 'The most opened catalog repos across the bot, Mini App, and web.',
    tabMember: 'Users',
    tabBroadcast: 'Broadcast',
    tabStats: 'Statistics',
    totalMembers: 'Total users',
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
    colMember: 'User',
    colSource: 'Source',
    colStatus: 'Access status',
    colUntil: 'Valid until',
    colLast: 'Last active',
    noMembers: 'No users match. Try changing the search or filters.',
    showing: 'Showing {from} to {to} of {total} users',
    page: 'Page {page} of {pages}',
    prev: 'Previous',
    next: 'Next',
    hoursAgo: '{n} hours ago',
    daysAgo: '{n} days ago',
    justNow: 'Just now',
    expired: 'Expired',
    messageLabel: 'Message',
    messagePlaceholder: 'Write your message to users here.',
    targetLabel: 'Send to',
    targetAll: 'All users',
    targetTelegram: 'Telegram only',
    targetWeb: 'Email web only',
    recipients: '{n} recipients',
    chars: '{n} of {max} characters',
    previewLabel: 'Message preview',
    previewEmpty: 'Your message will appear here.',
    previewFrom: 'Belajar AI',
    sendBroadcast: 'Send broadcast',
    sending: 'Sending...',
    sentReal: 'Done. Sent to {sent} Telegram users, {failed} failed. Web recipients recorded: {web} (not emailed yet, no email channel).',
    broadcastNote: 'Telegram messages are sent for real. Email web recipients are recorded in the database, not emailed yet.',
    bold: 'Bold',
    italic: 'Italic',
    link: 'Link',
    totalClicks: 'Total repo clicks',
    clicks7: 'Clicks in the last 7 days',
    uniqueClickers: 'Users who clicked',
    topRepos: 'Most popular repos',
    clicks: '{n} clicks',
    sourceSplit: 'Clicks by source',
    viaBot: 'Telegram bot',
    viaMini: 'Mini App',
    viaWeb: 'Email web',
    statsNote: 'Numbers come from real clicks in the same database as the bot. Older clicks predate source tracking.',
    mockBadge: 'Live database data',
    viaUnknown: 'Not recorded',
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
  const [password, setPassword] = useState('');
  const [query, setQuery] = useState('');
  const [sourceFilter, setSourceFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [page, setPage] = useState(1);
  const [message, setMessage] = useState('');
  const [target, setTarget] = useState('all');
  const [sendState, setSendState] = useState('idle');
  const [sendResult, setSendResult] = useState(null);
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
        lastHours: m.last_active_at
          ? Math.max(0, (Date.now() - Date.parse(m.last_active_at)) / 3600000)
          : 9999,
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
        top: statsPayload.top.map((r) => ({
          name: r.repo_name,
          clicks: r.clicks,
          cat: (repoMeta[r.repo_name] || {}).cat || '',
          author: (repoMeta[r.repo_name] || {}).author || '',
        })),
        split: [
          ['viaBot', statsPayload.source_split.bot],
          ['viaMini', statsPayload.source_split.miniapp],
          ['viaWeb', statsPayload.source_split.web],
          ['viaUnknown', statsPayload.source_split.unknown],
        ].map(([key, n]) => ({ key, pct: Math.round((n / splitTotal) * 100) })),
      });
      setLoadState('ready');
      return true;
    } catch {
      setLoadState('error');
      return false;
    }
  }

  useEffect(() => {
    // Sesi admin yang masih berlaku langsung masuk tanpa login ulang.
    if (view === 'admin-login') {
      loadData().then((ok) => { if (ok) go('admin-member'); });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function submitAdminLogin(e) {
    e.preventDefault();
    setLoginError(false);
    try {
      const res = await fetch('/admin/login', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({ password }).toString(),
      });
      if (!res.ok) throw new Error('login failed');
      if (await loadData()) {
        go('admin-member');
      } else {
        setLoginError(true);
      }
    } catch {
      setLoginError(true);
    }
  }

  const fmtUntil = (ts) =>
    new Intl.DateTimeFormat(locale, {
      timeZone: 'Asia/Makassar', day: '2-digit', month: 'short', year: 'numeric',
      hour: '2-digit', minute: '2-digit', hour12: false,
    }).format(new Date(ts)) + ' WITA';

  const lastText = (h) => (h < 1 ? a.justNow : h < 48 ? tr('hoursAgo', { n: num(h) }) : tr('daysAgo', { n: num(Math.round(h / 24)) }));

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return members.filter((m) =>
      (sourceFilter === 'all' || m.source === sourceFilter) &&
      (statusFilter === 'all' || (statusFilter === 'active') === m.active) &&
      (!q || m.identity.toLowerCase().includes(q))
    );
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
    setSendState('sending');
    setSendResult(null);
    try {
      const result = await adminFetch('/admin/api/broadcast', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message,
          target,
          send_id: 'admin-web-' + Math.random().toString(36).slice(2) + Date.now().toString(36),
        }),
      });
      setSendResult(result);
      setSendState('sent');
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
        <form
          className="card gate-box"
          onSubmit={submitAdminLogin}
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
          {loginError && <div className="alert bad show" role="status">{a.loginError}</div>}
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
              [summary.active, a.activeNow, true],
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
          <div className="admin-summary">
            {stats && [
              [stats.total, a.totalClicks, true],
              [stats.last7, a.clicks7, false],
              [stats.unique, a.uniqueClickers, false],
              [summary.active, a.activeNow, false],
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
        </>
      )}
    </section>
  );
}
