'use client';

import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, Send, RotateCcw } from 'lucide-react';
import './simulator.css';

const key = 'sky.v2.bot.simulation';

export default function Simulator() {
  const [screen, setScreen] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [input, setInput] = useState('');
  const field = useRef(null);
  const state = useRef({});

  async function show(action, query) {
    setBusy(true);
    setError(false);
    try {
      const response = await fetch('/local-bot', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, query, state: state.current }),
      });
      if (!response.ok) throw Error();
      const next = await response.json();
      state.current = next.state;
      try { localStorage.setItem(key, JSON.stringify(next.state)); } catch {}
      setScreen(next);
      setInput('');
      window.scrollTo({top: 0, behavior: 'instant'});
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    try { state.current = JSON.parse(localStorage.getItem(key)) || {}; } catch {}
    show('menu:main');
  }, []);
  useEffect(() => { if (screen?.search) field.current?.focus(); }, [screen]);

  function send(query) {
    query = query.trim();
    if (!query || busy) return;
    const commands = { '/start':'menu:main', '/kategori':'v2:categories', '/status':'menu:status', '/skill':'menu:cari' };
    show(commands[query] || 'search', query.replace(/^\/skill\s+/i, ''));
  }

  return <main className="sim">
    <div className="sim-wrap">
      <aside>
        <a href="/"><ArrowLeft size={18}/> Kembali ke katalog</a>
        <small>V2.0 · SIMULATOR LOKAL</small>
        <h1>Bot Telegram</h1>
        <p>Pilih Cari atau ketik /skill diikuti kata kunci. Simulator otomatis menambahkan /skill untuk teks biasa. Favorit simulasi tersimpan di browser ini.</p>
        <div className="sim-examples">
          {['/start','/kategori','/skill Excel','/skill potong video podcast','/status'].map(cmd =>
            <button key={cmd} disabled={busy} onClick={()=>send(cmd)}>{cmd}</button>)}
        </div>
        <p>Tanpa kirim pesan ke Telegram. Tautan sumber akan membuka situs aslinya.</p>
      </aside>
      <section className="sim-chat">
        <header>
          <img src="/logo/BelajarAI.png" width="42" height="42" alt=""/>
          <div>Belajar AI oleh Skyzee<small>bot · simulasi</small></div>
          <button aria-label="Kembali ke beranda bot" disabled={busy} onClick={()=>show('menu:main')}><RotateCcw size={19}/></button>
        </header>
        <div className="sim-content" aria-live="polite" aria-busy={busy}>
          {error && <button onClick={()=>show('menu:main')}>Simulator belum terhubung. Coba lagi</button>}
          {!screen && !error && 'Memuat menu…'}
          {screen && <>
            {/* Hanya markup buatan bot. Isi tutorial melewati _telegram_html. */}
            <div className="sim-message" dangerouslySetInnerHTML={{__html:screen.text}} />
            {screen.rows.map((row,i)=><div key={i} className="sim-row">{row.map(btn=>btn.url
              ? <a key={btn.label} href={btn.url} target="_blank" rel="noreferrer">{btn.label}</a>
              : <button key={btn.action + ":" + btn.label} disabled={busy} onClick={()=>show(btn.action)}>{btn.label}</button>
            )}</div>)}
          </>}
        </div>
        <form onSubmit={e=>{e.preventDefault();send(input);}}>
          <input ref={field} placeholder={screen?.search?'Kata kunci…':'/skill Excel'} aria-label="Pesan bot" value={input} maxLength={120} onChange={e=>setInput(e.target.value)} />
          <button aria-label="Kirim" disabled={busy||!input.trim()}><Send size={22}/></button>
        </form>
      </section>
    </div>
  </main>;
}
