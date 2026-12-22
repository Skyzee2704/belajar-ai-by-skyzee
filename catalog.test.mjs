import assert from 'node:assert/strict';
import test from 'node:test';
import {catalogPath, menuPaths, parseCatalogRoute} from './app/lib/routes.mjs';
import {buildPrompt} from './app/lib/prompts.mjs';
import data from './app/lib/data.json' with {type:'json'};
import {catalogPage, indexCatalog, search, sortItems, popularRepos} from './app/lib/catalog.mjs';

const {resources,all} = indexCatalog(data);
const stars = item=>item.stars;
test('URL menu, kategori, item dan tema bisa dibuka kembali tanpa fragmen',()=>{
  const routes = [
    ...Object.keys(menuPaths).map(tab=>({tab})),
    ...data.categories.map(c=>({tab:'explore',cat:c.name})),
    ...all.map(item=>item.promptRoute || {
      tab:item.type==='Tutorial'?'tutorial':item.type==='Marketplace'?'market':'explore',id:item.id
    }),
    {tab:'explore',q:'prompt #1 & tips',group:'design',type:'Prompt AI',page:'2',sort:'az'},
    {tab:'prompts',cat:'review-produk'},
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
    assert.equal(hits.length,themes.length,query);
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

test('Halaman katalog menampilkan paling banyak 12 entri tanpa duplikasi atau celah',()=>{
  const {total}=catalogPage(all,1);
  const pages=Array.from({length:total},(_,i)=>catalogPage(all,i+1).entries);
  assert.ok(pages.every(entries=>entries.length>0 && entries.length<=12));
  assert.deepEqual(pages.flat(),all);
  assert.deepEqual(catalogPage(all,4).entries,all.slice(36,48));
});
test('Nomor halaman di luar jangkauan dan daftar pendek',()=>{
  assert.equal(catalogPage(all,'invalid').current,1);
  assert.equal(catalogPage(all,-1).current,1);
  assert.equal(catalogPage(all.slice(0,13),9).current,2);
  assert.equal(catalogPage(all.slice(0,12),1).total,1);
  assert.deepEqual(catalogPage([],1).entries,[]);
});

test('Setiap tema menghasilkan satu prompt video utuh sesuai rasio, bahasa, dan durasi',()=>{
  for (const group of data.promptGroups) {
    assert.equal(new Set(group.themes.map(t=>t.slug)).size,group.themes.length);
    for (const theme of group.themes) for (const lang of ['id','en']) {
      const generate = (ratio,seconds)=>buildPrompt(group,theme,lang,ratio,seconds);
      assert.ok(!theme.sample && !group.fields);
      for (const ratio of ['16:9','9:16']) for (const n of [1,7,8,14,15,29,30,59,60,120]) {
        const result = generate(ratio,n);
        const spoken = theme.slug !== 'asmr' && n >= 8;
        assert.ok(result.includes(lang==='id'?n+' detik':n+'-second'));
        assert.ok(result.includes(ratio) && !result.includes(ratio==='16:9'?'9:16':'16:9'));
        assert.ok(result.includes(lang==='id'?'Semua detail produk harus 100% persis dengan gambar terlampir':'Every product detail must match the attached image 100%'));
        if (theme.framing) assert.ok(result.includes(theme.framing[ratio][lang]));
        assert.ok(result.includes(theme.setting[lang]));
        assert.match(result, lang==='id' ? /ukuran relatif.*tekstur.*logo/ : /relative size.*texture.*logos/);
        assert.match(result, lang==='id' ? /identitas kreator.*pakaian.*lokasi.*pencahayaan/ : /creator.*outfit.*location.*lighting/);
        assert.ok(result.includes('watermark'));
        if (spoken) {
          assert.ok(result.includes(group.speech[lang]));
          assert.match(result, lang==='id' ? /cek di keranjang ya/i : /check the shopping cart/i);
          assert.ok(result.includes(n<15 ? group.shortVoice[lang] : theme.voice[lang]));
          if (n<15) assert.ok(!result.includes(theme.voice[lang]));
          if (theme.slug==='try-on' && n>=15 && lang==='id') {
            assert.ok(result.includes('Ceritakan kelebihan produk yang terlihat secara natural, seperti sedang merekomendasikannya kepada teman. Tutup dengan “Pengen juga? Cek di keranjang ya.”'));
          }
        } else {
          assert.ok(result.includes(group.sound[lang]));
          assert.ok(!result.includes(group.speech[lang]));
          assert.doesNotMatch(result,/cek di keranjang|check the shopping cart/i);
        }
        if (theme.slug !== 'unboxing') assert.doesNotMatch(result,/unbox|paket|parcel|pembungkus|wrapping/i);
        if (theme.slug === 'try-on') {
          assert.match(result,/sejak detik pertama.*sudah memakai.*sampai akhir|already wearing.*first frame.*throughout/i);
        }
        if (theme.slug === 'beauty') {
          assert.match(result,/belum diaplikasikan.*baru setelah itu|before any product is applied.*only then/i);
        }
        assert.equal(result.includes(theme.short[lang]), n<8);
        for (const shot of theme.shots) assert.equal(result.includes(shot[lang]), n>=shot.from);
        assert.equal(result.includes(group.longCue[lang]), n>=60);
        if (theme.slug==='beauty' && n>=30) {
          assert.ok(result.indexOf(theme.shots[0][lang]) < result.indexOf(theme.shots.find(s=>s.from===8)[lang]));
        }
        assert.doesNotMatch(result,/\{(seconds|product|demo)\}|undefined|NaN/);
      }
      for(const n of [0,-1,NaN,2.5]) assert.equal(generate('9:16',n),'');
    }
  }
});
