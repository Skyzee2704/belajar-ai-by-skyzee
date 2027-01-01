'use client';

import { useState } from 'react';
import { ArrowLeft, ArrowRight, ArrowUpRight, Check, Copy, RectangleVertical, RectangleHorizontal } from 'lucide-react';
import CatalogArt from './CatalogArt';
import { categories } from './lib/categories';
import { Chapter, Emblem } from './Studio';
import { buildPrompt } from './lib/prompts.mjs';
import PromptEmblem from './PromptEmblem';

const visuals = {
  kamera: <PromptEmblem slug="foto"/>,
  poster: <PromptEmblem slug="foto-video"/>,
  suasana: <CatalogArt name="sun"/>,
  unboxing: <CatalogArt name="cube"/>,
  solusi: categories.Tool,
  rutinitas: <CatalogArt name="sun"/>,
  'tanya-jawab': <Emblem tab="prompts"/>,
  asmr: <CatalogArt name="sound"/>,
  perbandingan: <CatalogArt name="compare"/>,
  'try-on': <CatalogArt name="shirt"/>,
  beauty: <CatalogArt name="beauty"/>,
};

export function PromptThemeArt({ group, theme }) {
  return visuals[theme] ?? <PromptEmblem slug={group}/>;
}

async function copyPrompt(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Some embedded browsers only support copying a selected form value.
    const previous = document.activeElement;
    const field = document.createElement('textarea');
    field.value = text;
    field.readOnly = true;
    field.style.cssText = 'position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;font-size:16px';
    document.body.appendChild(field);
    try {
      field.focus({preventScroll:true});
      field.select();
      field.setSelectionRange(0, text.length);
      return document.execCommand('copy');
    } catch {
      return false;
    } finally {
      field.remove();
      previous?.focus({preventScroll:true});
    }
  }
}

export default function PromptLibrary({renderList, groups, category, themeId, lang, go, back, notify, origin}) {
  const tr = (id, en) => lang === 'id' ? id : en;
  const group = groups.find(g => g.slug === category);
  if (!group) return <div className="ugc">
    <Chapter tab="prompts" title={tr('Prompt AI','AI Prompts')}/>
    <p>{tr('Pilih kategori untuk melihat tema prompt yang tersedia.', 'Choose a category to browse its prompts.')}</p>
    {renderList(groups, g=>(
      <button className="ugc-category v-card" key={g.slug} onClick={()=>go({tab:'prompts',cat:g.slug})}>
        <span className="prompt-art"><PromptEmblem slug={g.slug}/></span>
        <strong>{g.title[lang]}</strong>
        <span className="ugc-summary">{g.summary[lang]}</span>
        <span className="ugc-count">{g.themes.length} {tr('tema','themes')} <ArrowRight aria-hidden="true"/></span>
      </button>
    ), 'ugc-categories')}
  </div>;
  return <PromptGroup key={group.slug} {...{renderList, group, themeId, lang, go, back, notify, tr, origin}}/>;
}

function PromptGroup({renderList, group, themeId, lang, go, back, notify, tr, origin}) {
  const theme = group.themes.find(t => t.slug === themeId);
  const video = Boolean(group.ratios);
  const [duration, setDuration] = useState(String(group.duration ?? ''));
  const [ratio, setRatio] = useState(group.ratios?.[0].value);
  const [copied, setCopied] = useState('');
  const originLabel = {
    explore: tr('Kembali ke Jelajahi', 'Back to Explore'),
    new: tr('Kembali ke Terbaru', 'Back to Latest'),
    home: tr('Kembali ke Beranda', 'Back to Home'),
  }[origin];
  const returnButton = <button className="v-back" onClick={back}>
    <ArrowLeft/>{originLabel || (theme ? tr('Semua tema', 'All themes') : tr('Semua kategori','All categories'))}
  </button>;

  if (!theme) return <div className="ugc">
    {returnButton}
    <h1>{group.title[lang]}</h1>
    <p>{group.hint?.[lang] || tr('Pilih tema, atur rasio dan durasi, lalu salin prompt ke AI pembuat video bersama foto karakter dan foto produk.',
      'Pick a theme, aspect ratio and duration. Paste the prompt into your video generator and attach the character and product photos.')}</p>
    <div className="v-heading"><h2>{tr('Pilih tema','Choose a theme')}</h2>
      <span>{group.themes.length} {tr('tema','themes')}</span></div>
    {renderList(group.themes, t=>(
      <button key={t.slug} className="ugc-tile v-card"
        onClick={()=>go({tab:'prompts',cat:group.slug,theme:t.slug})}>
        <span className="v-icon"><PromptThemeArt group={group.slug} theme={t.slug}/></span>
        <strong>{t.title[lang]}</strong>
        <span>{t.summary[lang]}</span>
        <span className="ugc-link">{tr('Pakai tema','Use theme')} <ArrowUpRight/></span>
      </button>
    ))}
  </div>;

  const seconds = /^[0-9]+$/.test(duration) ? Number(duration) : 0;
  const valid = Number.isSafeInteger(seconds) && seconds>0;
  const prompt = buildPrompt(group, theme, lang, ratio, seconds);
  async function copy() {
    if (await copyPrompt(prompt)) {
      setCopied(prompt);
      notify(tr('Prompt lengkap tersalin','Full prompt copied'));
    } else {
      setCopied('');
      notify(tr('Gagal menyalin prompt. Coba lagi.', 'Couldn’t copy the prompt. Try again.'));
    }
  }
  return <div className="ugc">
    {returnButton}
    <div className="ugc-label"><PromptEmblem slug={group.slug}/>{group.title[lang]}</div>
    <h1>{theme.title[lang]}</h1>
    <p>{theme.summary[lang]}</p>
    <div className={video ? "ugc-editor" : undefined}>
      {video && (
      <div className="ugc-panel">
        <h2>{tr('Atur video','Video settings')}</h2>
        <div className="ugc-field">
          <span>{tr('Rasio video','Aspect ratio')}</span>
          <div className="ugc-options">{group.ratios.map((r,i)=>{
            const Icon = i===0?RectangleVertical:RectangleHorizontal;
            return <button key={r.value} aria-pressed={ratio===r.value} onClick={()=>setRatio(r.value)}>
              <Icon/>{r.label[lang]} {r.value}
            </button>;
          })}</div>
        </div>
        <div className="ugc-field">
          <label htmlFor="ugc-duration">{tr('Durasi','Duration')}</label>
          <div className="ugc-options ugc-times">
            {group.presets.map(n=><button key={n} aria-pressed={n===seconds} onClick={()=>setDuration(String(n))}>{n}s</button>)}
            <label className="ugc-number">
              <input id="ugc-duration" type="text" inputMode="numeric" value={duration}
                aria-invalid={!valid} onFocus={e=>e.target.select()} onChange={e=>setDuration(e.target.value)}/>
              <span>{tr('detik','sec')}</span>
            </label>
          </div>
          <small>{valid ? tr('Bisa ketik sendiri. Sesuaikan dengan batas AI yang kamu pakai.', 'Enter any whole number your generator supports.')
            : tr('Masukkan angka bulat mulai dari 1 detik.', 'Enter a whole number of seconds starting at 1.')}</small>
        </div>
      </div>)}
      <div className="ugc-panel ugc-result">
        <div className="ugc-result-head">
          <h2>{!video ? 'Prompt' : tr('Prompt video','Video prompt')}</h2>
          {video && <span>{ratio} · {valid?seconds:'–'} {tr('detik','sec')}</span>}
        </div>
        <div className="ugc-text" dir="auto">{prompt || tr('Isi durasi untuk melihat prompt.', 'Enter a duration to see your prompt.')}</div>
        <button className="v-primary" onClick={copy} disabled={!prompt}>
          {prompt && copied===prompt?<><Check/>{tr('Tersalin','Copied')}</>:<><Copy/>{tr('Salin prompt lengkap','Copy full prompt')}</>}
        </button>
        <small>{group.hint?.[lang] || tr('Tempel prompt di AI pembuat video, lalu lampirkan foto karakter dan foto produk.', 'Paste the prompt into your video generator and attach the character and product photos.')}</small>
      </div>
    </div>
  </div>;
}
