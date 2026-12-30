'use client';

import Image from 'next/image';
import PromptLibrary from './PromptLibrary';
import CreatorLinks from './CreatorLinks';
import { catalogPath, migrateCatalogHash, parseCatalogRoute } from './lib/routes.mjs';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { House, Compass, BookOpen, Store, MessageSquareText, Heart, Search, ArrowRight,
  ArrowLeft, ChevronRight, Star, X, Sparkles, Lightbulb,
  Check, ArrowUpRight, Globe, Clock3, LogOut, Share2, ChevronDown,
  Shuffle, MessageCircle, Laptop, Flame, Bookmark, PanelsTopLeft, Clapperboard, Presentation, Box } from 'lucide-react';
import { categories } from './lib/categories';
import data from './lib/data.json';
import { pageWindow } from './lib/pager.js';
import { catalogPage, indexCatalog, title, search, sortItems, popularRepos } from './lib/catalog.mjs';
import { localPreview as preview } from './lib/preview';
import './catalog.css';

const {resources, tutorials, all, newest} = indexCatalog(data);

function FeedbackForm({kind, item, send, tr}) {
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState('');
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState('');
  const isReport = kind === 'link';


  async function submit(event) {
    event.preventDefault();
    if (sending || !message.trim()) return;
    setSending(true);
    setResult('');
    try {
      await send({kind, item_id: item?.id || '', message: message.trim()});
      setMessage('');
      setOpen(false);
      setResult(tr('Masukan sudah dikirim ke admin.', 'Feedback sent to the admin.'));
    } catch (error) {
      setResult(error.message === 'rate limited'
        ? tr('Kamu sudah mengirim 2 masukan dalam 7 hari terakhir.', 'You have sent 2 submissions in the last 7 days.')
        : error.message === 'access expired'
          ? tr('Akses sudah habis. Buka kembali akses katalog.', 'Access has expired. Unlock the catalog again.')
          : tr('Masukan belum tersimpan. Coba lagi.', 'Feedback could not be saved. Try again.'));
    } finally {
      setSending(false);
    }
  }

  return <>
    {isReport && <button type="button" className="v-secondary" aria-expanded={open} disabled={sending}
      onClick={() => { setOpen(!open); setResult(''); }}><MessageCircle/>{tr('Lapor link rusak', 'Report broken link')}</button>}
    {(!isReport || open) && <form className="v-feedback" onSubmit={submit}>
      <label>{isReport ? tr('Apa yang terjadi saat link dibuka?', 'What happened when you opened the link?')
        : tr('Apa yang bisa kami perbaiki?', 'What can we improve?')}
        <textarea rows={3} maxLength={1000} required value={message}
          placeholder={isReport ? undefined : tr('Tulis kritik atau saranmu…', 'Share your feedback…')}
          onChange={event => setMessage(event.target.value)} disabled={sending}/>
      </label>
      <div className="v-feedback-submit">
        <button type="submit" className="v-primary" disabled={sending || !message.trim()}>
          {sending ? tr('Mengirim…', 'Sending…') : tr('Kirim ke admin', 'Send to admin')}
        </button>
        {!isReport && <small>{tr('Maks. 2 masukan per 7 hari', 'Up to 2 submissions per 7 days')}</small>}
      </div>
    </form>}
    {result && <p role="status" className="v-feedback">{result}</p>}
  </>;
}
const sections = [
  ['home',House,'Beranda','Home'],['explore',Compass,'Jelajahi','Explore'],
  ['tutorial',BookOpen,'Tutorial','Tutorials'],['prompts',MessageSquareText,'Prompt AI','AI Prompts'],
  ['market',Store,'Marketplace','Marketplace']
];
const goals = [
  [PanelsTopLeft, 'Bikin website', 'Build a website', 'website', '#c3a6ff'],
  [Clapperboard, 'Bikin video pendek', 'Make a short video', 'video pendek', '#ff9873', 'short video'],
  [Presentation, 'Bikin presentasi', 'Create a presentation', 'PowerPoint', '#f6c463'],
  [Box, 'Bikin model 3D', 'Model in 3D', 'Blender', '#66d4b1'],
];
const byId = new Map(all.filter(x=>!x.promptRoute).map(x=>[x.id,x]));
const types = [...new Set(all.map(x=>x.type))];
const labels = new Map(data.categories.map(c=>[c.name,c.label]));
const isGuide = item=>item.type==='Tutorial';
const isShop = item=>item.type==='Marketplace';

function readList(key) {
  try {
    const ids = JSON.parse(localStorage.getItem(key));
    if (Array.isArray(ids)) return ids.filter(id => byId.has(id));
  } catch {}
  return [];
}

export default function Catalog({lang, changeLang, mode, identity, accountKey, logout, stars, countdown, lifetime, support, renderBody, sendFeedback}) {
  const en = lang === 'en';
  const tr = (id,english)=> en ? english : id;
  const label = name=> labels.get(name)?.[lang] || name;
  const storageKey = 'sky.v2.' + accountKey;
  const [route,setRoute] = useState({});
  const [saved,setSaved] = useState([]);
  const [weekly,setWeekly] = useState(null);
  const [retry,setRetry] = useState(0);
  const [message,setMessage] = useState('');
  const [input,setInput] = useState('');
  const [copied,setCopied] = useState(false);
  const searchRef = useRef(null);
  const restoreY = useRef(null);
  const { tab='home', q='', cat='', group='', type='', sort='', id='', page='1' } = route;
  const item = byId.get(id);
  const listStart = useRef(null);
  const focusPage = useRef(false);
  const home = tab==='home' && !item;
  const showWeekly = home || (tab==='popular' && !item);
  useEffect(()=>{
    if (!showWeekly) return;
    let active = true;
    let pending = false;
    async function refresh() {
      if (pending || document.hidden) return;
      pending = true;
      try {
        const response = await fetch('/api/popular',{cache:'no-store'});
        const data = await response.json();
        if (!response.ok || !Array.isArray(data.top_week)) throw Error();
        if (active) setWeekly(data.top_week);
      } catch {
        if (active) setWeekly(false);
      } finally { pending = false; }
    }
    refresh();
    const timer = setInterval(refresh,60000);
    window.addEventListener('focus',refresh);
    document.addEventListener('visibilitychange',refresh);
    return ()=>{
      active=false;
      clearInterval(timer);
      window.removeEventListener('focus',refresh);
      document.removeEventListener('visibilitychange',refresh);
    };
  },[showWeekly,retry]);
  const current = sections.find(([key])=>key===tab);
  const name = (identity || 'Skyzee').split('@').filter(Boolean)[0] || 'Skyzee';
  const displayName = name.slice(0,1).toUpperCase()+name.slice(1,22);
  const storeList = (key,list)=>{
    try {localStorage.setItem(storageKey+key,JSON.stringify(list));}
    catch {setMessage(tr('Belum bisa menyimpan di perangkat ini.','Device storage unavailable.'));}
  };

  useEffect(()=>{
    const restore=()=>{
      restoreY.current = history.state?.skyY ?? null;
      migrateCatalogHash();
      const next = parseCatalogRoute(location, data.categories);
      setRoute(next);
      setInput(next.q||'');
      setCopied(false);
      setMessage('');
    };
    restore();
    setSaved(readList(storageKey+'.saved'));
    window.addEventListener('popstate',restore);
    window.addEventListener('hashchange',restore);
    return ()=>{
      window.removeEventListener('popstate',restore);
      window.removeEventListener('hashchange',restore);
    };
  },[storageKey]);

  // Restore only after the requested page has rendered.
  useLayoutEffect(()=>{
    if (focusPage.current) {
      focusPage.current = false;
      const results = listStart.current;
      results?.querySelector('.v-hit')?.focus({preventScroll:true});
      results?.scrollIntoView({block:'start',behavior:'instant'});
    }
    if(restoreY.current == null) return;
    window.scrollTo({top:restoreY.current,behavior:'instant'});
    restoreY.current = null;
  },[route]);

  useEffect(()=>{
    if(!item) return;
    if(isGuide(item)) fetch('/t/'+encodeURIComponent(item.id)+'?src='+(mode==='telegram'?'miniapp':'web'),{method:'POST',keepalive:true}).catch(()=>{});
  },[item,storageKey,mode]);

  useEffect(()=>{
    if(!message) return;
    const timer=setTimeout(()=>setMessage(''),2500);
    return ()=>clearTimeout(timer);
  },[message]);

  useEffect(()=>{
    const button=window.Telegram?.WebApp?.BackButton;
    if(mode!=='telegram'||!button) return;
    const handle=()=>back();
    if(home) button.hide(); else button.show();
    button.onClick(handle);
    return ()=>{button.offClick(handle);button.hide();};
  },[route,mode]);

  function go(next,replace=false,scroll=true) {
    const clean = Object.fromEntries(Object.entries(next).filter(([,v])=>v));
    const url = catalogPath(clean, location.search);
    if(location.pathname + location.search !== url) {
      if (clean.tab === 'prompts' && clean.cat && clean.theme) {
        const params = new URLSearchParams({
          src: mode === 'telegram' ? 'miniapp' : 'web',
          item: `prompt:${clean.cat}:${clean.theme}`,
        });
        fetch('/api/prompt-click?' + params, {method:'POST', keepalive:true}).catch(()=>{});
      }
      const depth = history.state?.skyDepth || 0;
      if (!replace) history.replaceState({skyDepth:depth, skyY:window.scrollY}, '', location.href);
      const state={skyDepth:depth+(replace?0:1)};
      if (clean.theme) state.promptOrigin=tab;
      history[replace?'replaceState':'pushState'](state,'',url);
    }
    setRoute(clean); setInput(clean.q||''); setCopied(false); setMessage('');
    if(scroll) window.scrollTo({top:0,behavior:'instant'});
  }
  function openMenu(key) {
    if (key === 'prompts') {
      const source = mode === 'telegram' ? 'miniapp' : 'web';
      fetch('/api/prompt-click?src=' + source, {method:'POST', keepalive:true}).catch(()=>{});
    }
    go({tab:key});
  }
  function back(){
    if(history.state?.skyDepth) history.back();
    else if(tab==='prompts' && route.theme) go({tab,cat},true);
    else if(tab==='prompts' && cat) go({tab},true);
    else go({tab:item?tab:'home'},true);
  }
  function favorite(entry) {
    const has=saved.includes(entry.id);
    const list=has?saved.filter(x=>x!==entry.id):[entry.id,...saved];
    setSaved(list); storeList('.saved',list);
    setMessage(has?tr('Dihapus dari favorit','Removed from favorites'):tr('Disimpan ke favorit','Saved to favorites'));
  }
  function link(entry) {
    return (isShop(entry)?'/m/':'/r/')+encodeURIComponent(entry.id)+'?src='+(mode==='telegram'?'miniapp':'web');
  }
  function favoriteButton(entry) {
    const active=saved.includes(entry.id);
    const tip=active?tr('Hapus dari favorit','Remove favorite'):tr('Simpan ke favorit','Save favorite');
    return <button type="button" className="v-heart" aria-label={tip+' · '+title(entry,lang)} title={tip} onClick={()=>favorite(entry)} aria-pressed={active}><Heart fill={active?'currentColor':'none'}/></button>;
  }
  function detailRoute(entry) {
    return {tab:isGuide(entry)?'tutorial':isShop(entry)?'market':'explore', id:entry.id};
  }
  function open(entry){go(entry.promptRoute || detailRoute(entry));}
  function iconFor(entry){
    if (entry.promptRoute) return [MessageSquareText,'#ff9950'];
    return categories[entry.category] || (isGuide(entry)?[BookOpen,'#efae66']:[Store,'#66d4b1']);
  }
  function card(entry){
    const [Glyph,tint]=iconFor(entry);
    return <article key={entry.id} className="v-card" style={{'--tint':tint}}>
      <button className="v-hit" aria-label={title(entry,lang)} onClick={()=>open(entry)}/>
      <div className="v-icon"><Glyph/></div>
      {!entry.promptRoute && favoriteButton(entry)}
      <div className="v-info">
        <h3>{title(entry,lang)}</h3>
        <p>{entry.desc[lang]}</p>
        <div className="v-meta"><span>{entry.type}</span>
        {entry.weeklyClicks ? <span className="v-clicks"><Flame/>{clicks(entry.weeklyClicks)}</span> : stars(entry)>0&&<span title="GitHub Stars"><Star/>{new Intl.NumberFormat('en',{notation:'compact',maximumFractionDigits:1}).format(stars(entry))}</span>}
        <ArrowUpRight/></div>
      </div>
    </article>;
  }
  const legend=(heading,next,cta=tr('Lihat semua','View all'))=><div className="v-heading"><h2>{heading}</h2>{next&&<button onClick={()=>go(next)}>{cta}<ArrowRight/></button>}</div>;
  const categoryButton=name=>{
    const [Glyph,tint]=categories[name] || [Sparkles,'#fd9fbd'];
    const count=data.categories.find(c=>c.name===name).repos.length;
    return <button className="v-cat" key={name} style={{'--tint':tint}} onClick={()=>go({tab:'explore',cat:name})}>
      <span className="v-icon"><Glyph/></span><span>{label(name)}<small>{count} {en?'resources':'resource'}</small></span>
    </button>;
  };
  function searchBox(instant=false){
    return <form className="v-search" role="search" onSubmit={e=>{
      e.preventDefault();
      go(instant?{...route,q:input.trim(),page:''}:{tab:'explore',q:input.trim()},instant);
    }}>
      <Search/><input ref={searchRef} value={input} aria-label={tr('Cari di katalog','Search catalog')} placeholder={tr('Coba cari “kecilkan video”','Try “compress video”')}
        onChange={e=>{const value=e.target.value;setInput(value);if(instant)go({...route,q:value,page:''},true,false);}}/>
      {input&&<button type="button" aria-label={tr('Hapus pencarian','Clear search')} onClick={()=>{setInput('');if(instant)go({...route,q:'',page:''},true,false);searchRef.current?.focus();}}><X/></button>}
      <button className="v-enter" aria-label={tr('Cari','Search')}><ArrowRight/></button>
    </form>;
  }
  function grid(list,ref){
    return <div className="v-grid" ref={ref}>{list.map(card)}</div>;
  }
  function renderList(list){
    if(!list.length) return <div className="v-empty"><Bookmark/><h3>{tab==='saved'?tr('Belum ada yang kamu simpan','No favorites yet'):tr('Belum ketemu yang cocok','No matching results')}</h3>
      <p>{tab==='saved'?tr('Ketuk tanda hati di kartu yang kamu suka. Nanti kamu bisa menemukannya lagi di sini.','Tap the heart on a card to save it.'):tr('Coba kata yang lebih singkat, misalnya “video” atau “Excel”.','Browse all categories or try a different keyword.')}</p>
      <button className="v-primary" onClick={()=>go({tab:'explore'})}>{tr('Jelajahi katalog','Back to Explore')}</button></div>;
    const {current, total, entries} = catalogPage(list, page);
    if (total <= 1) return grid(entries);

    function changePage(target) {
      if (target === current) return;
      focusPage.current = true;
      go({...route, page:String(target)}, false, false);
    }

    const previous = tr('Sebelumnya','Previous');
    const next = tr('Berikutnya','Next');
    return <>
      {grid(entries,listStart)}
      <nav className="v-pagination" aria-label={tr('Halaman daftar','List pages')}>
        <button disabled={current === 1} aria-label={previous} onClick={()=>changePage(current-1)}>
          <ArrowLeft/><span>{previous}</span>
        </button>
        {pageWindow(current,total).map((n,i)=> n === '…'
          ? <span key={'gap'+i} aria-hidden="true">…</span>
          : <button key={n} aria-label={tr('Halaman ','Page ')+n}
              aria-current={n===current?'page':undefined} onClick={()=>changePage(n)}>{n}</button>
        )}
        <button disabled={current === total} aria-label={next} onClick={()=>changePage(current+1)}>
          <span>{next}</span><ArrowRight/>
        </button>
      </nav>
    </>;
  }
  const popular=popularRepos(resources,weekly || []);
  const clicks = n => n.toLocaleString(en?'en-GB':'id-ID') + tr(' klik',n===1?' click':' clicks');
  const weeklyNotice = !popular.length && <div className="v-weekly-empty" role="status">
    <Flame/>
    <div>{weekly === null ? tr('Memuat peringkat…','Loading rankings…')
      : weekly === false ? tr('Peringkat belum bisa dimuat.','Ranking unavailable.')
      : tr('Belum ada yang membuka link dari katalog dalam 7 hari terakhir.','No source clicks in the last 7 days.')}
      {weekly === false && <button onClick={()=>{setWeekly(null);setRetry(n=>n+1);}}>{tr('Coba lagi','Try again')}</button>}
      {Array.isArray(weekly) && <button onClick={()=>go({tab:'explore'})}>{tr('Jelajahi katalog','Explore the catalog')} →</button>}
    </div>
  </div>;
  const collections={saved:saved.map(k=>byId.get(k)),new:newest,popular,tutorial:tutorials,market:data.marketplaces};
  const names={saved:tr('Favorit','Favorites'),new:tr('Baru ditambahkan','Recently added'),popular:tr('Terpopuler 7 Hari','Popular in the Last 7 Days')};
  const shortcuts=[['saved',Heart],['new',Clock3],['popular',Flame]];
  const backButton=<button className="v-back" onClick={back}><ArrowLeft/>{tr('Kembali','Back')}</button>;
  function browse(){
    const query = q.trim();
    const showList = Boolean(query || group || cat || type || sort || route.list === 'all');
    const heading = query ? tr('Hasil untuk','Results for')+' “'+query+'”'
      : label(cat) || type || data.groups[group]?.[lang] || tr('Isi katalog','Full catalog');
    const results=sortItems(search(all.filter(x=>(!cat||x.category===cat)&&(!group||x.group===group)&&(!type||x.type===type)),q,lang),sort,lang,stars);
    function filter(key,value,options,placeholder){
      return <label className="v-filter"><select aria-label={placeholder} value={value} onChange={e=>go({...route,[key]:e.target.value,...(key==='group'?{cat:''}:{}),page:''},false,false)}>
        <option value="">{placeholder}</option>{options.map(([value,label])=><option key={value} value={value}>{label}</option>)}
      </select><ChevronDown/></label>;
    }
    return <>
      <div className="v-explore-title"><h1>{tr('Jelajahi','Explore')}</h1>
        <button className="v-secondary" disabled={!results.length} onClick={()=>open(results[Math.floor(Math.random()*results.length)])}>
          <Shuffle/>{tr('Acak','Random')}
        </button>
      </div>{searchBox(true)}
      <div className="v-filters">
        {filter('group',group,Object.entries(data.groups).map(([key,val])=>[key,val[lang]]),tr('Semua bidang','All fields'))}
        {filter('cat',cat,data.categories.filter(c=>!group||c.group===group).map(c=>[c.name,label(c.name)]),tr('Semua kategori','All categories'))}
        {filter('type',type,types.map(t=>[t,t]),tr('Semua jenis','All types'))}
        {showList && filter('sort',sort,[['new',tr('Terbaru','Latest')],['az','A → Z'],['stars','GitHub Stars']],tr('Relevansi','Relevance'))}
        {showList&&<button className="v-back" onClick={()=>go({tab:'explore'},false,false)}><X/>{tr('Reset','Clear all')}</button>}
      </div>
      {showList ? <section className="v-results">
        {legend(heading+' ('+results.length+')')}
        {renderList(results)}
      </section> : <>
        <section className="v-start">
          {legend(tr('Mau bikin apa?', 'What do you want to make?'))}
          <div className="v-goals">
            {goals.map(([Glyph,idLabel,enLabel,term,tint,enTerm=term])=>
              <button key={idLabel} style={{'--tint':tint}} onClick={()=>go({tab:'explore',q:tr(term,enTerm)},false,false)}>
                <Glyph/><span>{tr(idLabel,enLabel)}</span><ArrowRight/>
              </button>
            )}
          </div>
        </section>
        <section className="v-directory">
          {legend(tr('Semua kategori','All categories'),{tab:'explore',list:'all'},tr('Buka katalog','View catalog'))}
          <div className="v-groups">
            {Object.entries(data.groups).map(([key,val])=><div key={key}>
              <h3>{val[lang]}</h3>
              <div className="v-cats">{data.categories.filter(c=>c.group===key).map(c=>categoryButton(c.name))}</div>
            </div>)}
          </div>
        </section>
      </>}
    </>;
  }
  function details(entry){
    const [Glyph,tint]=iconFor(entry);
    const skills = entry.examples?.filter(skill => skill !== entry.name);
    const related=all.filter(x=>x.id!==entry.id&&(entry.category?x.category===entry.category:x.type===entry.type)).slice(0,3);
    const copy=async(value,link=false)=>{
      try {await navigator.clipboard.writeText(value);setCopied(link);setMessage(tr('Tersalin','Copied'));}
      catch {setMessage(tr('Belum bisa menyalin. Coba izinkan browser menyalin teks dulu.','Please allow clipboard access.'));}
    };
    return <>{backButton}<article className="v-detail" style={{'--tint':tint}}>
      <div className="v-icon"><Glyph/></div>{favoriteButton(entry)}
      <div className="v-kicker">{[label(entry.category),entry.type].filter(Boolean).join(' · ')}</div>
      <h1>{title(entry,lang)}</h1>
      <p>{entry.desc[lang]}</p>
      {entry.details?.[lang] && <p className="v-explanation">{entry.details[lang]}</p>}
      {entry.creatorX && <a className="v-doc" href={entry.creatorX} target="_blank" rel="noopener noreferrer">
        {tr('Follow kreator di X', 'Follow the creator on X')}<ArrowUpRight aria-hidden="true"/>
      </a>}
      {entry.documentation?.endsWith('/SKILL.md') && <a className="v-doc" href={entry.documentation} target="_blank" rel="noopener noreferrer">
        {tr('Lihat panduan asli', 'Read the original guide')}<ArrowUpRight aria-hidden="true"/>
      </a>}
      {entry.whenToUse && <div className="v-usage">
        <h2><Lightbulb aria-hidden="true"/>{tr('Kapan dipakai?', 'When to use it')}</h2>
        <p>{entry.whenToUse[lang]}</p>
      </div>}
      <div className="v-tags">
        {entry.author&&<span>{entry.author.replace(/^@+/, '')}</span>}
        {stars(entry)>0&&<span><Star/>{stars(entry).toLocaleString()} GitHub</span>}
        {entry.license&&<span>{entry.license==='NOASSERTION'?tr('Cek izin pakai di sumber asli','Check license at source'):entry.license}</span>}
        {entry.added&&<span>{tr('Ditambahkan','Added')} {entry.added}</span>}
        {entry.share&&<span>{entry.share[lang]}</span>}
        {entry.focus&&<span>{entry.focus[lang]}</span>}
      </div>
      {isShop(entry)&&<><h3>{tr('Biaya','Fees')}</h3><p>{entry.fee[lang]}</p><h3>{tr('Pencairan','Payout')}</h3><p>{entry.payout[lang]}</p>
        <div className="v-tags">{entry.payout_methods?.map(method=><span key={method.id}>{method[lang]}</span>)}</div>
        <p>{tr('Sebelum mulai jualan, cek lagi biaya dan aturannya di situs resminya.','Verify current terms on the platform website.')}</p></>}
      <div className="v-actions">{entry.url&&<a className="v-primary" href={link(entry)} target="_blank" rel="noopener noreferrer">{isShop(entry) ? tr('Buka','Open')+' '+new URL(entry.url).hostname.replace('www.','') : tr('Buka Repository','Open Repository')}<ArrowUpRight/></a>}
        <button className="v-secondary" onClick={()=>copy(location.origin+catalogPath(detailRoute(entry)),true)}>{copied?<Check/>:<Share2/>}{tr('Salin tautan','Copy link')}</button>
        {entry.url && <FeedbackForm key={entry.id} kind="link" item={entry} send={sendFeedback} tr={tr}/>}
      </div>
      {skills?.length>0&&<><h3>{tr('Skill di dalamnya','Included skills')}</h3><div className="v-tags">{skills.map(x=><span key={x}>{x}</span>)}</div></>}
      {entry.body&&<div className="tut-body" onClick={e=>{if(e.target.closest('button[data-copy]')) copy(e.target.closest('pre').querySelector('code').textContent);}}>{renderBody(entry.body[lang])}</div>}
    </article><section>{legend(tr('Coba lihat juga','Related'))}{grid(related)}</section></>;
  }
  function profile(){
    return <><h1>{tr('Akun saya','My account')}</h1><div className="v-profile">
      <h2>{identity||displayName}</h2><p>{mode==='telegram'?'Telegram Mini App':'Web'} · {lifetime?'Lifetime':tr('Sisa akses ','Access left ')+countdown}</p>
      <button onClick={()=>go({tab:'saved'})}><Heart/>{names.saved} ({saved.length})<ChevronRight/></button>
      <button onClick={()=>changeLang(en?'id':'en')}><Globe/>{en?'English → Indonesia':'Bahasa Indonesia → English'}<ChevronRight/></button>
      <button onClick={support}><Heart/>{tr('Dukung Skyzee','Support Skyzee')}<ChevronRight/></button>
      <p>{tr('Daftar favoritmu tersimpan di browser ini.','Favorites are saved in this browser.')}</p>
      {preview&&<><a href="/bot-preview"><MessageCircle/>Simulator bot Telegram<ChevronRight/></a><a href={mode==='telegram'?'/':'/?tg=1'}><Laptop/>{mode==='telegram'?'Web':'Mini App'}<ChevronRight/></a></>}
      {mode==='web'&&<button onClick={logout}><LogOut/>{tr('Keluar','Sign out')}</button>}
    </div></>;
  }
  function start(){
    return <>
      <div className="v-hero">
        <Image src="/sky-study-v2.png" width={1536} height={1024} alt=""
          loading="eager" fetchPriority="high"
          sizes={mode==='telegram'?'(max-width: 560px) 47vw, 320px':'(max-width: 740px) 47vw, (max-width: 1280px) 40vw, 500px'} />
        <div className="v-greeting"><span>✳</span>{tr('Halo','Hello')}, {displayName}!</div>
        <h1>{tr('Mau cari apa','What do you need')} <em>{tr('hari ini?','today?')}</em></h1>
        {searchBox()}
        <div className="v-quick">
          {shortcuts.map(([key,Glyph])=><button key={key} onClick={()=>go({tab:key})}><Glyph/>{key==='new'?tr('Terbaru','New'):names[key]}</button>)}
        </div>
      </div>
      <section>{legend(tr('Cari lewat kategori','Explore categories'),{tab:'explore'})}<div className="v-cats">{Object.keys(categories).slice(0,6).map(categoryButton)}</div></section>
      <div className="v-columns">{['new','popular'].map(key=><section key={key}>{legend(names[key],collections[key].length ? {tab:key} : null)}{key==='popular' && weeklyNotice}
        {collections[key].slice(0,4).map(entry=>{
          const [Glyph,tint]=iconFor(entry);
          return <button className="v-row" key={entry.id} style={{'--tint':tint}} onClick={()=>open(entry)}><span className="v-icon"><Glyph/></span><strong>{title(entry,lang)}</strong><small>{key==='popular'?clicks(entry.weeklyClicks):label(entry.category)||entry.type}</small><ChevronRight/></button>;
        })}
      </section>)}</div>
      <section>{legend(tr('Tutorial buat dicoba','Hands-on tutorials'),{tab:'tutorial'})}{grid(tutorials)}</section>
    </>;
  }
  return <div className={'v-app '+(mode==='telegram'?'v-mini':'')}>
    <div className="v-head"><div className="v-inner">
      <button className="v-brand" onClick={()=>go({tab:'home'})}><img src="/logo/BelajarAI.png" width="42" height="42" alt=""/><span>Belajar <b>AI</b><small>{tr('oleh Skyzee','by Skyzee')}</small></span></button>
      <nav aria-label={tr('Menu utama','Main menu')}>{sections.map(([key,Glyph,idName,enName])=>
        <button key={key} aria-current={(tab===key||(['new','popular'].includes(tab)&&key==='explore'))?'page':undefined} onClick={()=>openMenu(key)}><Glyph/>{en?enName:idName}</button>)}</nav>
      <div className="v-tools">
        <button type="button" className="v-feedback-link" aria-current={tab==='feedback'?'page':undefined}
          onClick={()=>go({tab:'feedback'})}><MessageCircle aria-hidden="true"/>{tr('Masukan','Feedback')}</button>
        <button className="v-lang" onClick={()=>changeLang(en?'id':'en')}><Globe/>{lang.toUpperCase()}</button>
        <button aria-label={tr('Favorit','Favorites')} aria-current={tab==='saved'?'page':undefined} onClick={()=>go({tab:'saved'})}><Heart/></button>
        <button className="v-avatar" aria-label={tr('Akun saya','My account')} aria-current={tab==='profile'?'page':undefined} onClick={()=>go({tab:'profile'})}>{displayName[0]}</button>
      </div>
    </div></div>
    <main className="v-inner">{item?details(item):home?start():tab==='explore'?browse():tab==='profile'?profile():tab==='prompts'?
      <PromptLibrary groups={data.promptGroups} lang={lang} category={cat} themeId={route.theme}
        go={go} back={back} notify={setMessage} origin={history.state?.promptOrigin}/>:<>
      {tab==='feedback' ? <>
        {backButton}
        <section className="v-feedback-card v-card">
          <h1>{tr('Kritik dan saran','Feedback')}</h1>
          <FeedbackForm kind="suggestion" send={sendFeedback} tr={tr}/>
          <p className="v-feedback-note">{tr('Untuk link rusak, buka detail repo atau marketplace dan pilih Lapor link rusak.', 'For a broken link, open the repository or marketplace details and select Report broken link.')}</p>
        </section>
      </> : <>
      {names[tab]&&backButton}<h1>{names[tab]||current?.[en?3:2]}</h1>
      {tab==='popular'&&<p>{tr('Di sini kamu bisa lihat hingga 10 link yang paling sering dibuka dari web, Mini App, dan bot selama 7 hari terakhir.','Top 10 resources by source link clicks from the web, Mini App and bot over the last 7 days.')}</p>}
      {tab==='market'&&<p>{tr('Mau jualan di mana? Pilih salah satu untuk cek biaya dan cara menerima pembayaran.','Select a platform for fees and payouts. Verify the latest terms at the source.')}</p>}

      {tab==='popular' && weeklyNotice ? weeklyNotice : renderList(collections[tab]||[])}
      {tab==='market'&&<section>{legend(tr('Tips sebelum jualan','Selling tips'))}<ul>{data.marketplace_tips[lang].map(tip=><li key={tip}>{tip}</li>)}</ul></section>}
      </>}
    </>}</main>
    <footer className="v-foot v-inner">
      <span>Belajar AI · Skyzee</span>
      <div className="v-foot-actions">
        <button type="button" className="v-secondary v-foot-support" onClick={support}>
          <Heart aria-hidden="true"/>{tr('Support Saya','Support Me')}
        </button>
        <div className="v-foot-creator" role="group" aria-label={tr('Akun kreator','Creator accounts')}>
          <CreatorLinks/>
        </div>
      </div>
      {preview&&<><a href="/admin">Admin</a><a href="/bot-preview">Simulator bot</a><a href={mode==='telegram'?'/':'/?tg=1'}>{mode==='telegram'?'Web':'Mini App'}</a><a href="/?access=1">{tr('Demo akses','Access demo')}</a></>}
    </footer>
    {message&&<div role="status" className="v-toast">{message}</div>}
  </div>;
}
