function skillExamples(item) {
  if (!Array.isArray(item.extra_skills) || !item.extra_skills.length) return item.examples;
  const examples = [...(item.examples || [])];
  const seen = new Set(examples.map(name => name.trim().toLowerCase()));
  for (const raw of item.extra_skills) {
    if (typeof raw !== 'string') continue;
    const name = raw.trim();
    if (!name || seen.has(name.toLowerCase())) continue;
    examples.push(name);
    seen.add(name.toLowerCase());
  }
  return examples;
}

export function indexCatalog(data) {
  const resources = data.categories.flatMap(category => category.repos.map(item => ({
    ...item, id: item.name, category: category.name, labels: category.label, group: category.group,
    examples: skillExamples(item)
  })));
  const tutorials = data.tutorials.map(t => ({ ...t, desc: t.summary }));
  const prompts = (data.promptGroups || []).flatMap(group => group.themes.map(theme => ({
    id: `prompt:${group.slug}:${theme.slug}`, type: 'Prompt AI',
    title: theme.title, desc: theme.summary, added: theme.added, labels: group.title,
    tags: [...(group.tags || []), ...(theme.tags || [])],
    promptRoute: {tab: 'prompts', cat: group.slug, theme: theme.slug}
  })));
  const all = [...resources, ...tutorials, ...data.marketplaces, ...prompts];
  return { resources, tutorials, all, newest: sortItems(all, 'new') };
}

export function title(item, lang) {
  return item.title?.[lang] || item.name;
}

function normalize(value) {
  return value.toLowerCase().replace(/[-_/.,]+/g, ' ').replace(/\s+/g, ' ').trim();
}

export function search(items, query, lang) {
  const q = normalize(query);
  if (!q) return items;
  const terms = q.split(' ').filter(word => !['bikin','buat','membuat','untuk','cara','mau','cari','jadi','menjadi','how','to','make','a','the'].includes(word));
  if (!terms.length) terms.push(q);
  return items.map(item => {
    const name = normalize(title(item, lang));
    const tags = (item.tags || []).map(normalize);
    const keywords = normalize([item.author, item.category, item.labels?.id, item.labels?.en, item.type, ...(item.tags || []), ...(item.examples || [])].join(' '));
    const body = normalize([item.desc?.id, item.desc?.en, item.details?.id, item.details?.en, item.title?.en, item.title?.id, item.focus?.id, item.focus?.en,
      item.whenToUse?.id, item.whenToUse?.en, ...(item.useCases?.id || []), ...(item.useCases?.en || [])].join(' '));
    const phrase = terms.length > 1 && body.includes(terms.join(' '));
    const scores = terms.map(t => tags.includes(t) ? 7 : name.includes(t) ? 5 : keywords.includes(t) ? 3 : body.includes(t) ? 1 : 0);
    return { item, score: scores.includes(0) ? 0 : scores.reduce((a,b) => a+b, name === q ? 20 : phrase ? 4 : 0) };
  }).filter(hit => hit.score).sort((a,b) => b.score-a.score).map(hit => hit.item);
}

export function sortItems(items, sort, lang, stars) {
  if (sort === 'az') return [...items].sort((a,b) => title(a,lang).localeCompare(title(b,lang)));
  if (sort === 'new') return [...items].sort((a,b) => (b.added || '').localeCompare(a.added || ''));
  if (sort === 'stars') return [...items].sort((a,b) => (stars(b) || 0) - (stars(a) || 0));
  return items;
}

export function popularRepos(items, rows) {
  const byName = new Map(items.map(item => [item.name, item]));
  return rows.filter(row => byName.has(row.repo_name) && row.clicks > 0)
    .map(row => ({ ...byName.get(row.repo_name), weeklyClicks: row.clicks }));
}

export function catalogPage(items, page) {
  const size = 12;
  const total = Math.ceil(items.length / size);
  const current = Math.max(1, Math.min(parseInt(page, 10) || 1, total));
  const start = (current - 1) * size;
  return { current, total, entries: items.slice(start, start + size) };
}
