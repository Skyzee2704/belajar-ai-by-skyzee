'use client';

import { memo, useEffect, useRef, useState } from 'react';
import { Pause, Play, ArrowUpRight } from 'lucide-react';
import { makeScene } from './lib/skyline.mjs';
import data from './lib/data.json';

const sections = [
  ['explore', 'Skill & Tool', 'Skills & Tools', data.categories.length, 'kategori', 'categories'],
  ['tutorial', 'Tutorial', 'Tutorials', data.tutorials.length, 'panduan', 'guides'],
  ['prompts', 'Prompt AI', 'AI Prompts', data.promptGroups.reduce((n, g) => n + g.themes.length, 0), 'tema', 'themes'],
  ['market', 'Marketplace', 'Marketplace', data.marketplaces.length, 'platform', 'platforms'],
];

const Flight = memo(function Flight({ lang }) {
  const canvas = useRef(null);
  const [paused,setPaused] = useState(true);
  const motion = useRef(null);
  useEffect(() => {
    const element = canvas.current;
    const scene = makeScene(element);
    if (!scene) return;
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    let visible = false, stopped = reduced.matches, timer, last, time = .12;
    function frame() {
      const now = performance.now();
      time += Math.min(now - last, 120) / 1000;
      last = now;
      scene.draw(time);
      timer = setTimeout(frame, 1000/24);
    }
    function sync() {
      clearTimeout(timer);
      setPaused(stopped);
      if (!stopped && visible && !document.hidden) {
        last = performance.now();
        frame();
      }
    }
    function resize() {
      scene.resize();
      scene.draw(time);
    }
    function preference() { stopped = reduced.matches; sync(); }
    motion.current = () => { stopped = !stopped; sync(); };
    const intersection = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      sync();
    });
    const size = new ResizeObserver(resize);
    size.observe(element);
    intersection.observe(element);
    reduced.addEventListener('change', preference);
    document.addEventListener('visibilitychange', sync);
    return () => {
      clearTimeout(timer);
      size.disconnect();
      intersection.disconnect();
      reduced.removeEventListener('change', preference);
      document.removeEventListener('visibilitychange', sync);
      motion.current = null;
    };
  }, []);
  const label = lang==='en' ? (paused?'Play animation':'Pause animation') : (paused?'Putar animasi':'Jeda animasi');
  return <>
    <canvas ref={canvas} className="flight" aria-hidden="true"/>
    <button type="button" className="flight-toggle" onClick={()=>motion.current?.()} aria-label={label} title={label}>
      {paused ? <Play/> : <Pause/>}
    </button>
  </>;
});

export function Studio({ children, lang }) {
  return <div className="studio">
    <Flight lang={lang}/>
    <div className="studio-copy">{children}</div>
  </div>;
}

// Each symbol is drawn on a 32-unit grid with the same ink and highlights as the plane.
export function Emblem({tab}) {
  return <svg className="emblem" viewBox="0 0 32 32" aria-hidden="true" shapeRendering="crispEdges">
    <path fill="#221d48" opacity=".12" d="M4 28h24v2H4z"/>
    {tab==='explore' && <>
      <path fill="#201936" d="M4 3h24v2h2v18h-2v2h-8v2h5v2H7v-2h5v-2H4v-2H2V5h2z"/>
      <path fill="#c86634" d="M4 5h24v18H4zM14 24h4v3h-4z"/>
      <path fill="#ffd18d" d="M4 5h24v15H4z"/>
      <path fill="#37283b" d="M6 7h20v11H6z"/>
      <path fill="#fff0bc" d="M11 9h2v2h-2v1H9v1h2v1h2v2h-2v-1H9v-1H7v-3h2v-1h2zM19 9h2v1h2v1h2v3h-2v1h-2v1h-2v-2h2v-1h2v-1h-2v-1h-2zM16 9h2v4h-2v3h-2v-4h2z"/>
      <path fill="#fff" d="M23 21h3v1h-3z"/>
    </>}
    {tab==='tutorial' && <>
      <path fill="#201936" d="M1 6h3V4h10v2h4V4h10v2h3v21H19v2h-6v-2H1z"/>
      <path fill="#ff7540" d="M3 8h26v17H18v2h-4v-2H3z"/>
      <path fill="#fff4cc" d="M5 6h8v2h2v16h-2v-2H5zM17 8h2V6h8v16h-8v2h-2z"/>
      <path fill="#c77942" d="M7 10h6v2H7zM7 14h5v2H7zM19 14h6v2h-6zM19 18h5v2h-5z"/>
      <path fill="#eb4633" d="M20 5h5v7h-2v-2h-1v2h-2z"/>
    </>}
    {tab==='prompts' && <>
      <path fill="#201936" d="M5 5h19v2h3v3h2v12h-3v3H14v2h-3v2H6v-5H3v-3H1V9h2V7h2z"/>
      <path fill="#db682e" d="M5 8h19v3h3v10h-3v2H13v2h-3v2H8v-5H5v-2H3V10h2z"/>
      <path fill="#ffcb7a" d="M5 7h17v3h2v9H5z"/>
      <path fill="#201936" d="M7 13h3v3H7zM13 13h3v3h-3zM19 13h3v3h-3zM25 0h3v4h4v3h-4v4h-3V7h-4V4h4z"/>
      <path fill="#ffd452" d="M26 2h1v3h3v1h-3v3h-1V6h-3V5h3z"/>
    </>}
    {tab==='market' && <>
      <path fill="#201936" d="M5 3h22v4h2v4h2v7h-3v11H4V18H1v-7h2V7h2z"/>
      <path fill="#ffbb50" d="M6 16h20v11H6z"/>
      <path fill="#201936" d="M8 19h8v8H8zM18 19h6v6h-6z"/>
      <path fill="#88ddfa" d="M10 21h4v6h-4zM19 20h4v4h-4z"/>
      <path fill="#f47835" d="M7 5h18v3h2v4h2v4h-5v-2h-4v2h-8v-2H8v2H3v-4h2V8h2z"/>
      <path fill="#fff3ca" d="M10 5h4v6h-1v5H8v-5h2zM18 5h4v6h2v5h-5v-5h-1z"/>
    </>}
  </svg>;
}

export function Shelves({ lang, onSelect }) {
  const en = lang === 'en';
  return <nav className="studio-shelf" aria-label={en ? 'Browse the catalog' : 'Jelajahi katalog'}>
    {sections.map(([tab, id, english, count, unit, unitEn]) =>
      <button key={tab} onClick={() => onSelect(tab)}>
        <Emblem tab={tab}/>
        <strong>{en ? english : id}</strong>
        <small>{count} {en ? unitEn : unit}</small>
        <ArrowUpRight aria-hidden="true"/>
      </button>
    )}
  </nav>;
}

export function Chapter({ tab, title, children }) {
  return <div className="studio-chapter">
    <Emblem tab={tab}/>
    <h1>{title}</h1>
    {children}
  </div>;
}
