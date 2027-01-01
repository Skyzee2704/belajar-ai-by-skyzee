import assert from 'node:assert/strict';
import test from 'node:test';
import {catalogPath, menuPaths, parseCatalogRoute} from '../app/lib/routes.mjs';
import {buildPrompt} from '../app/lib/prompts.mjs';
import data from '../app/lib/data.json' with {type:'json'};
import {catalogPage, indexCatalog, search, sortItems, popularRepos} from '../app/lib/catalog.mjs';

const {resources,all} = indexCatalog(data);
const stars = item=>item.stars;
test('Repo siber terbaru tampil pertama dalam urutan katalog',()=>{
  const names = data.categories.find(c=>c.name==='Bug Bounty').repos.slice(0,3).map(r=>r.name);
  assert.deepEqual(names,['bug-bounty-skills','CyberStrike','ARTEX']);
  assert.deepEqual(resources.filter(r=>r.category==='Bug Bounty').slice(0,3).map(r=>r.name),names);
});
test('URL menu, kategori, item dan tema bisa dibuka kembali tanpa fragmen',()=>{
  const routes = [
    ...Object.keys(menuPaths).map(tab=>({tab})),
    ...data.categories.map(c=>({tab:'explore',cat:c.name})),
    ...all.map(item=>item.promptRoute || {
      tab:item.type==='Tutorial'?'tutorial':item.type==='Marketplace'?'market':'explore',id:item.id
    }),
    {tab:'explore',q:'prompt #1 & tips',group:'design',type:'Prompt AI',page:'2',sort:'az'},
    {tab:'explore',list:'all',page:'2'},
    {tab:'prompts',cat:'review-produk'},
    {tab:'prompts',cat:'film',page:'2'},
  ];
  for (const route of routes) {
    const target=new URL(catalogPath(route,'?tg=1&q=sebelum'), 'https://example.org/');
    assert.equal(target.hash,'');
    assert.equal(target.searchParams.get('tg'),'1');
    assert.deepEqual(parseCatalogRoute(target,data.categories),route,target.href);
  }
  assert.equal(catalogPath({tab:'prompts',cat:'review-produk',theme:'try-on'}),'/prompt-ai/review-produk/try-on');
  assert.equal(catalogPath({tab:'explore',id:'xlsx'}),'/jelajahi/xlsx');
});

test('ID katalog unik dan semua referensi valid',()=>{
  assert.equal(new Set(all.map(x=>x.id)).size,all.length);
  for (const x of all) assert.ok(x.id && x.type && x.desc.id && x.desc.en);
  for (const x of resources) assert.ok(data.groups[x.group] && x.added);
  for (const c of data.categories) {
    assert.ok(c.label.id && c.label.en);
    for (const term of [c.name, c.label.id, c.label.en]) {
      const results = search(all, term, 'id');
      assert.ok(c.repos.every(repo => results.some(x => x.id === repo.name)), term);
    }
  }
});
test('Terbaru mencakup semua jenis konten berdasarkan tanggal penambahan',()=>{
  const {newest} = indexCatalog(data);
  assert.equal(newest.length,resources.length + data.tutorials.length + data.marketplaces.length +
    data.promptGroups.reduce((n,g)=>n+g.themes.length,0));
  assert.deepEqual(new Set(newest.map(x=>x.id)),new Set(all.map(x=>x.id)));
  for (const [i,item] of newest.entries()) {
    assert.match(item.added,/^\d{4}-\d{2}-\d{2}$/);
    if (i) assert.ok(newest[i-1].added >= item.added);
  }
  for (const item of newest.filter(x=>x.promptRoute)) assert.ok(item.title.id && item.title.en);
});
test('Pencarian meliputi tutorial, marketplace, dan istilah sehari-hari',()=>{
  for (const [query,id] of Object.entries({Excel:'xlsx',PowerPoint:'pptx',CDP:'cdp-tanpa-mcp',
    'bikin web':'frontend-design',Muse:'muse-account',n8n:'n8n-creators'})) {
    assert.equal(search(all,query,'id')[0].id,id);
  }
  assert.deepEqual(search(all,'xxxx_no_hits_xxxx','id'),[]);
});
test('Jelajahi menemukan tema prompt dan membuka tema di kategori yang tepat',()=>{
  const themes = data.promptGroups.flatMap(g=>g.themes);
  for (const query of ['prompt','prompt AI','ugc','video affiliate','afiliasi']) {
    const hits = search(all,query,'id').filter(item=>item.promptRoute);
    assert.equal(hits.length,query.startsWith("prompt") ? themes.length : 8,query);
  }
  for (const [query,slug] of Object.entries({
    'prompt baju':'try-on','tryon':'try-on','review skincare':'beauty','buka paket':'unboxing',
    'demo produk':'solusi','daily vlog':'rutinitas','faq produk':'tanya-jawab',
    'video ASMR':'asmr','prompt perbandingan':'perbandingan',
  })) {
    const hit = search(all,query,'id')[0];
    assert.equal(hit?.type,'Prompt AI',query);
    assert.deepEqual(hit.promptRoute,{tab:'prompts',cat:'review-produk',theme:slug},query);
  }
});

test('Setiap repo menjelaskan fungsi, situasi, dan dua contoh di kedua bahasa',()=>{
  for (const lang of ['id','en']) {
    for (const item of resources) {
      const timeIntro = lang === 'id' ? /^(?:Saat|Ketika|Sewaktu|Begitu|Setelah|Sebelum|Selagi|Semasa|Tatkala|Pada saat) / : /^(?:When|While|Before|After|Once) /;
      assert.match(item.whenToUse[lang], timeIntro, item.name);
      const cases = item.useCases[lang];
      assert.equal(cases.length,2,item.name);
      const copy = [item.desc[lang], item.details[lang], item.whenToUse[lang], ...cases].map(s=>s.trim());
      assert.ok(copy.every(Boolean),item.name);
      assert.equal(new Set(copy).size,5,item.name);
    }
  }
});

test('Dokumentasi mengarah ke repo atau skill yang sesuai',()=>{
  for (const item of resources) {
    if (!item.url.startsWith('https://github.com/')) continue;
    const url = item.url;
    const expected = url.includes('/tree/') ? url.replace('/tree/', '/blob/') + '/SKILL.md' : url.split('/releases/')[0] + '#readme';
    assert.equal(item.documentation, expected, item.name);
  }
});

test('Skill tambahan bisa dicari tanpa mengubah daftar contoh lama',()=>{
  const repo = {name:'demo', type:'Agent Skill', skills:17, examples:['slide'],
    extra_skills:['Slide', ' edit-audio ', 'EDIT-AUDIO', '']};
  const {resources} = indexCatalog({categories:[{name:'Media', repos:[repo]}], tutorials:[], marketplaces:[]});
  assert.deepEqual(resources[0].examples, ['slide','edit-audio']);
  assert.deepEqual(repo.examples, ['slide']);
  assert.equal(search(resources,'edit audio','id')[0].name,'demo');
});

test('Tugas dan situasi bisa dicari tanpa mengetahui nama repo',()=>{
  for (const [query, id] of Object.entries({
    'mau cari cara hapus baris duplikat':'xlsx', 'ubah video panjang jadi pendek':'autoclip',
    'buat surat penawaran':'docx', 'poster acara':'canvas-design', 'ambil tabel':'pdf',
    'kalender konten':'social', 'edit video':'hyperframes', 'merge invoices':'pdf',
    ffprobe:'FFmpeg', ScrollTrigger:'gsap-skills',
    'sensor':'ola', 'lampu meja':'img2threejs', 'roda gigi':'anatomy', 'nomor pesanan':'xlsx',
    'folder kerja terpisah':'using-git-worktrees', 'a long recording':'autoclip',
  })) {
    assert.equal(search(all,query,'id')[0]?.id,id,query);
  }
});

test('Peringkat mengikuti top_week admin per resource tanpa fallback bintang',()=>{
  const items = [{name:'a',stars:100},{name:'b',stars:0}];
  const rows = [{repo_name:'b',clicks:7},{repo_name:'a',clicks:1},{repo_name:'lama',clicks:4}];
  assert.deepEqual(popularRepos(items,rows).map(x=>[x.name,x.weeklyClicks]),[['b',7],['a',1]]);
  assert.deepEqual(popularRepos(items,[]),[]);
});
test('Terbaru mengikuti tanggal entri',()=>{
  const recent=sortItems(resources,'new','id',stars);
  assert.ok(recent.every((x,i)=>!i||x.added<=recent[i-1].added));
});

test('Halaman katalog menampilkan paling banyak 16 entri tanpa duplikasi atau celah',()=>{
  const {total}=catalogPage(all,1);
  const pages=Array.from({length:total},(_,i)=>catalogPage(all,i+1).entries);
  assert.equal(total, Math.ceil(all.length/16));
  assert.ok(pages.slice(0,-1).every(entries=>entries.length===16));
  assert.ok(pages.at(-1).length>0 && pages.at(-1).length<=16);
  assert.deepEqual(pages.flat(),all);
  assert.deepEqual(catalogPage(all,4).entries,all.slice(48,64));
});
test('Nomor halaman di luar jangkauan dan daftar pendek',()=>{
  assert.equal(catalogPage(all,'invalid').current,1);
  assert.equal(catalogPage(all,-1).current,1);
  assert.equal(catalogPage(all.slice(0,17),9).current,2);
  assert.equal(catalogPage(all.slice(0,16),1).total,1);
  assert.deepEqual(catalogPage(all.slice(0,17),2).entries,[all[16]]);
  assert.deepEqual(catalogPage([],1).entries,[]);
});

test('Delapan tema Shopee siap salin dengan audio sesuai tema di kedua bahasa',()=>{
  const group = data.promptGroups.find(g=>g.slug==='review-produk');
  assert.deepEqual(group.themes.map(t=>t.slug), [
    'try-on','unboxing','solusi','rutinitas','tanya-jawab','asmr','perbandingan','beauty',
  ]);
  for (const lang of ['id','en']) {
    const scenes = new Set();
    for (const theme of group.themes) {
      const result = buildPrompt(group,theme,lang);
      scenes.add(theme.scene[lang]);
      assert.ok(result.includes(theme.scene[lang]));
      assert.match(result,/Shopee.*(tepat 30 detik|exactly 30 seconds)/);
      assert.match(result,/9:16.*iPhone handheld|9:16.*handheld iPhone/);
      assert.match(result,/wolfcut.*wing eyeliner.*(kupu-kupu|butterfly).*hijab/i);
      assert.match(result,/100%.*(ukuran relatif|relative size).*(tekstur|texture).*logo/);
      if (theme.slug==='asmr') {
        for (const seconds of [1,7,8,14,15,30,120]) {
          const clip = buildPrompt(group,theme,lang,'16:9',seconds);
          assert.ok(clip.includes(group.sound[lang]));
          assert.doesNotMatch(clip,/keranjang ya|sela kalimat|closing line|lip-sync/i);
        }
      } else {
        assert.match(result,/Indonesi.*Jir\.\.\..*Jujurly.*Aku kira bakal biasa aja, ternyata/);
        assert.equal(result.split('Pengen juga? Cek di keranjang ya.').length,2);
        assert.match(result,/(Dilarang membuka|Never open).*Bestie.*Hai guys.*Halo teman-teman/);
      }
      assert.match(result,/morphing.*subtitle.*watermark/);
      assert.doesNotMatch(result,/16:9|[{}\[\]]|undefined|\bNaN\b/i);
      if (theme.slug==='try-on') assert.match(result,/frame pertama.*full body.*menunjuk ke bawah|first frame.*full-body.*pointing down/i);
      if (theme.slug==='beauty') assert.match(result,/belum diaplikasikan.*baru setelah itu|before application.*only then/i);
    }
    assert.equal(scenes.size,8);
  }
});

test('Foto Produk, Naskah Jualan, dan Foto Jadi Video siap disalin dalam dua bahasa',()=>{
  for (const kind of ['image','text','video']) {
    const group = data.promptGroups.find(g=>g.kind===kind);
    assert.equal(group.themes.length,kind==='text' ? 2 : 3);
    for (const theme of group.themes) for (const lang of ['id','en']) {
      assert.equal(buildPrompt(group,theme,lang),group.intro[lang]+'\n\n'+theme.prompt[lang]);
      const hit = search(all,theme.title[lang],lang)[0];
      assert.deepEqual(hit.promptRoute,{tab:'prompts',cat:group.slug,theme:theme.slug});
    }
  }
});

test('25 tema baru dapat dicari dalam dua bahasa dan disalin sesuai pengaturan',()=>{
  for (const slug of ['film','riset','visual']) {
    const group = data.promptGroups.find(g=>g.slug===slug);
    assert.equal(group.themes.length,slug==='film' ? 7 : 9);
    for (const lang of ['id','en']) {
      const hits = search(all,group.title[lang],lang);
      assert.equal(hits.filter(x=>x.promptRoute?.cat===slug).length,group.themes.length);
      for (const theme of group.themes) {
        const hit = search(all,theme.title[lang],lang)[0];
        assert.deepEqual(hit.promptRoute,{tab:'prompts',cat:slug,theme:theme.slug});
        const result = buildPrompt(group,theme,lang);
        assert.ok(result.includes(theme.prompt[lang]));
        if (slug!=='film') {
          assert.equal(result,group.intro[lang]+'\n\n'+theme.prompt[lang]);
          continue;
        }
        assert.match(result,/120 .*9:16/);
        for (const seconds of [1,47, ...group.presets]) {
          const custom = buildPrompt(group,theme,lang,'16:9',seconds);
          assert.equal(custom,group.intro[lang].replace('{seconds}',seconds).replace('{ratio}','16:9')+'\n\n'+theme.prompt[lang]);
        }
        for (const invalid of [0,-1,1.5,NaN]) assert.equal(buildPrompt(group,theme,lang,'9:16',invalid),'');
        assert.equal(buildPrompt(group,theme,lang,'1:1',30),'');
      }
    }
  }
});

test('Pencarian topik gabungan mengarah ke tema film yang dipertahankan',()=>{
  for (const [id,en,theme] of [
    ['Drama Satu Lokasi','One-Location Drama','duet'],
    ['Konsistensi Karakter dan Kostum','Character and Wardrobe Continuity','papan']
  ]) {
    for (const [lang,query] of Object.entries({id,en})) {
      assert.deepEqual(search(all,query,lang)[0]?.promptRoute,{tab:'prompts',cat:'film',theme});
    }
  }
  for (const group of data.promptGroups.filter(g=>['film','riset','visual'].includes(g.slug))) {
    for (const theme of group.themes) for (const lang of ['id','en']) {
      const result = buildPrompt(group,theme,lang);
      assert.match(result,/\[[^\[\]]+\]/);
      assert.doesNotMatch(result.replace(/\[[^\[\]]+\]/g,''),/[{}\[\]]/);
    }
  }
});
