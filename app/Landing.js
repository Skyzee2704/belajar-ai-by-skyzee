'use client';

import { useEffect, useState } from 'react';
import Image from 'next/image';
import { ArrowRight, BookOpen, ChevronRight, CircleCheck, Clock3, FolderGit2, LayoutGrid, Mail, Send, Sparkles, Store } from 'lucide-react';
import data from './lib/data.json';
import { categories } from './lib/categories';

const metrics = [
  ['repos', FolderGit2, 'Repo', 'Repositories', '#91bbff'],
  ['categories', LayoutGrid, 'Kategori', 'Categories', '#bda5ff'],
  ['tutorials', BookOpen, 'Tutorial', 'Tutorials', '#73d9bd'],
  ['skills_and_tools', Sparkles, 'Skill & Tool', 'Skills & Tools', '#ff9950'],
];

function useCatalogStats() {
  const [stats, setStats] = useState(null);
  useEffect(() => {
    let active = true;
    let pending = null;

    async function refresh() {
      if (document.hidden || pending) return;
      const request = new AbortController();
      pending = request;
      const timeout = setTimeout(() => request.abort(), 8000);
      try {
        const response = await fetch('/api/public/stats', {signal:request.signal, cache:'no-cache'});
        const data = response.ok ? await response.json() : null;
        if (!data?.ok || !metrics.every(([key]) => Number.isSafeInteger(data[key]) && data[key] >= 0)) {
          throw new Error('Invalid catalog counts');
        }
        if (active) setStats(data);
      } catch {
        // Keep the most recent valid counts through temporary network errors.
        if (active) setStats(previous => previous ?? false);
      } finally {
        clearTimeout(timeout);
        pending = null;
      }
    }

    refresh();
    const interval = setInterval(refresh, 60_000);
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      active = false;
      clearInterval(interval);
      pending?.abort();
      window.removeEventListener('focus', refresh);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, []);

  return stats;
}

function CatalogStats({ lang, stats }) {
  if (stats === false) return null;
  const id = lang === 'id';
  const format = new Intl.NumberFormat(id ? 'id-ID' : 'en-US');
  return (
    <section className="sky-overview" aria-label={id ? 'Statistik katalog' : 'Catalog statistics'} aria-busy={!stats}>
      <dl>
        {metrics.map(([key, Glyph, label, labelEn, color]) => (
          <div key={key} style={{'--metric-color':color}}>
            <dt><Glyph aria-hidden="true"/>{id ? label : labelEn}</dt>
            <dd>{stats ? format.format(stats[key]) : '—'}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export default function Landing({ lang, t, email, setEmail, emailAlert, authBusy, submitLogin, selectPreview }) {
  const tr = (id, en) => lang === 'id' ? id : en;
  const stats = useCatalogStats();
  const steps = [
    [Mail, tr('Verifikasi email', 'Verify your email'), tr('Cek emailmu, lalu masukkan 6 angka yang kami kirim.', 'Enter the six-digit code sent to your inbox.')],
    [Send, tr('Cek Shopee dan gabung Telegram', 'Open the link & join'), tr('Buka link afiliasi Shopee dan ingat nama brand produknya. Setelah itu, gabung ke Telegram Skyzee.', 'Open the Shopee affiliate link, note the product’s brand name, then join the Telegram channel.')],
    [CircleCheck, tr('Pilih nama brand', 'Choose the brand name'), tr('Pilih brand yang kamu lihat tadi. Kalau benar, kamu bisa buka katalog gratis selama 12 jam.', 'Pick the brand you saw on Shopee to unlock the catalog for 12 hours.')],
  ];
  const extras = [
    ['tutorial', BookOpen, 'Tutorial', stats?.tutorials ?? data.tutorials.length, '#f5bc68'],
    ['market', Store, 'Marketplace AI', stats?.marketplaces ?? data.marketplaces.length, '#66d4b1'],
  ];

  return (
    <div className="sky-intro">
      <section className="v-hero">
        <Image src="/sky-study-v2.png" width={1536} height={1024} alt="" loading="eager" fetchPriority="high"
          sizes="(max-width:720px) 42vw, (max-width:1280px) 43vw, 540px" />
        <div className="sky-title">
          <h1>{tr('Tool& Skill ai', 'AI tools & skills')}<br/><em>{tr('untuk AI Agent mu', 'for your AI agent')}</em></h1>
        </div>
        <p>{tr(
          'Cari skill & tool ai sesuai kebutuhanmu, dari bikin website, games, audit keamanan, sampai edit video. Cek dulu fungsinya dan kapan kamu bisa pakai.',
          'Find AI skills and tools for building websites and games, reviewing security, or editing videos. See what each tool does and when to use it.'
        )}</p>
        <form onSubmit={submitLogin} noValidate>
          <label htmlFor="emailInput">{tr('Masuk dengan email', 'Sign in with email')}</label>
          <div className="sky-email">
            <Mail aria-hidden="true"/>
            <input id="emailInput" type="email" autoComplete="email" placeholder={t.emailPlaceholder}
              value={email} onChange={e => setEmail(e.target.value)} aria-invalid={!!emailAlert}
              aria-describedby={emailAlert ? 'sky-error' : undefined}/>
            <button type="submit" disabled={authBusy === 'sending'}>
              {authBusy === 'sending' ? t.sendingCode : t.sendCode} <ArrowRight aria-hidden="true"/>
            </button>
          </div>
          {emailAlert && <div id="sky-error" role="alert">{emailAlert}</div>}
          <div className="sky-terms"><Clock3 aria-hidden="true"/>{tr('Gratis 12 jam · Nggak perlu beli apa pun', '12 hours free · No purchase required')}</div>
        </form>
      </section>
      <CatalogStats lang={lang} stats={stats} />
      <section>
        <h2>{tr('Cara masuk ke katalog', 'How to unlock the catalog')}</h2>
        <ol className="sky-steps">
          {steps.map(([Glyph, title, detail], index) => (
            <li key={title}>
              <div><Glyph aria-hidden="true"/><span>0{index+1}</span></div>
              <h3>{title}</h3><p>{detail}</p>
            </li>
          ))}
        </ol>
      </section>
      <section>
        <h2>{tr('Mau cari apa?', 'What are you looking for?')}</h2>
        <p>{tr('Pilih dulu yang kamu suka. Setelah masuk, kamu langsung bisa lihat isinya.', 'Choose a category to open after signing in.')}</p>
        <div className="sky-topics">
          {data.categories.map(c => {
            const [Glyph, color] = categories[c.name] || [Sparkles, '#ff8b39'];
            return <button key={c.name} onClick={() => selectPreview({tab:'explore', cat:c.name})}>
              <Glyph color={color}/>{c.label?.[lang] || c.name}<span>{c.repos.length}</span><ChevronRight/>
            </button>;
          })}
        </div>
        <div className="sky-extras">
          {extras.map(([tab, Glyph, title, size, color]) => (
            <button key={tab} onClick={() => selectPreview({tab})}>
              <Glyph color={color}/>{title}<span>{size}</span><ChevronRight/>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
