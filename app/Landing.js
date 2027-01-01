'use client';

import { useEffect, useState } from 'react';
import CatalogArt from './CatalogArt';
import { Studio, Shelves, Emblem } from './Studio';
import { ArrowRight, ChevronRight, Clock3, Mail } from 'lucide-react';
import data from './lib/data.json';
import { categories } from './lib/categories';

const metrics = [
  ['repos', <CatalogArt name="folder"/>, 'Repo', 'Repositories'],
  ['categories', <CatalogArt name="grid"/>, 'Kategori', 'Categories'],
  ['tutorials', <Emblem tab="tutorial"/>, 'Tutorial', 'Tutorials'],
  ['skills_and_tools', categories.Tool, 'Skill & Tool', 'Skills & Tools'],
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
        {metrics.map(([key, art, label, labelEn]) => (
          <div key={key}>
            <dt>{art}{id ? label : labelEn}</dt>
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
    [<CatalogArt name="mail"/>, tr('Verifikasi email', 'Verify your email'), tr('Cek emailmu, lalu masukkan 6 angka yang kami kirim.', 'Enter the six-digit code sent to your inbox.')],
    [<CatalogArt name="plane"/>, tr('Shopee dan Telegram', 'Open the link & join'), tr('Buka link afiliasi Shopee dan ingat nama brand produknya. Setelah itu, gabung ke Telegram Skyzee.', 'Open the Shopee affiliate link, note the product’s brand name, then join the Telegram channel.')],
    [<CatalogArt name="check"/>, tr('Pilih nama brand', 'Choose the brand name'), tr('Pilih brand yang kamu lihat tadi. Kalau benar, kamu bisa buka katalog gratis selama 12 jam.', 'Pick the brand you saw on Shopee to unlock the catalog for 12 hours.')],
  ];

  return (
    <div className="sky-intro">
      <Studio lang={lang}>
        <h1>{tr('Belajar AI,', 'Learn AI')} <br/><em>{tr('langsung praktik.', 'by doing.')}</em></h1>
        <p>{tr(
          'Cari tool dan prompt untuk bikin website, edit video, atau menyusun presentasi.',
          'Find AI tools, skills, and prompts for building websites, editing videos, or making presentations.'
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
      </Studio>
      <Shelves lang={lang} onSelect={tab => selectPreview({tab})}/>
      <CatalogStats lang={lang} stats={stats} />
      <section>
        <h2>{tr('Cara masuk ke katalog', 'How to unlock the catalog')}</h2>
        <ol className="sky-steps">
          {steps.map(([art, title, detail], index) => (
            <li key={title}>
              <div>{art}<span>0{index+1}</span></div>
              <h3>{title}</h3><p>{detail}</p>
            </li>
          ))}
        </ol>
      </section>
      <section>
        <h2>{tr('Pilih kategori', 'Browse categories')}</h2>
        <p>{tr('Pilih dulu yang kamu suka. Setelah masuk, kamu langsung bisa lihat isinya.', 'Choose a category to open after signing in.')}</p>
        <div className="sky-topics">
          {data.categories.map(c => (
            <button key={c.name} onClick={() => selectPreview({tab:'explore', cat:c.name})}>
              {categories[c.name] ?? categories.Tool}{c.label?.[lang] || c.name}
              <span>{c.repos.length}</span><ChevronRight aria-hidden="true"/>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
