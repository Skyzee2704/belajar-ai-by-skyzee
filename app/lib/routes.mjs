export const menuPaths = {
  home: '/', explore: '/jelajahi', tutorial: '/tutorial', prompts: '/prompt-ai',
  market: '/marketplace', profile: '/profil', saved: '/favorit',
  new: '/terbaru', popular: '/terpopuler', feedback: '/masukan',
};

const filters = ['q', 'group', 'type', 'page', 'sort', 'list'];
const slug = name => name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

function fields(params, keys) {
  return Object.fromEntries(keys.filter(key => params.get(key)).map(key => [key, params.get(key)]));
}

export function catalogPath(route, search = '') {
  const {tab, id, cat, theme} = route;
  let path = Object.hasOwn(menuPaths, tab) ? menuPaths[tab] : '/';
  if (id) {
    const base = tab === 'market' || tab === 'tutorial' ? path : menuPaths.explore;
    path = base + '/' + encodeURIComponent(id);
  } else if (tab === 'prompts' && cat) {
    path += '/' + encodeURIComponent(cat);
    if (theme) path += '/' + encodeURIComponent(theme);
  } else if (tab === 'explore' && cat) {
    path += '/kategori/' + slug(cat);
  }
  // Keep launch mode on internal navigation, never on copied links.
  const params = new URLSearchParams(fields(new URLSearchParams(search), ['tg','access','unlocked']));
  if (!id) for (const key of filters) {
    if (route[key]) params.set(key, route[key]);
  }
  return path + (params.size ? '?' + params : '');
}

export function parseCatalogRoute({pathname, search}, categories) {
  let parts;
  try {
    parts = pathname.split('/').filter(Boolean).map(decodeURIComponent);
  } catch {
    return {tab:'home'};
  }
  const [base, first, second] = parts;
  const tab = Object.keys(menuPaths).find(key => menuPaths[key] === '/' + (base || '')) || 'home';
  const route = {tab, ...fields(new URLSearchParams(search), filters)};
  if (tab === 'prompts' && first) {
    route.cat = first;
    if (second) route.theme = second;
  } else if (tab === 'explore' && first === 'kategori' && second) {
    route.cat = categories.find(c => slug(c.name) === second)?.name || second;
  } else if (first && ['explore','tutorial','market'].includes(tab)) {
    route.id = first;
  }
  return route;
}

// Accept previously shared #tab= links without consuming Telegram launch data.
export function migrateCatalogHash() {
  const params = new URLSearchParams(location.hash.slice(1));
  if (!Object.hasOwn(menuPaths, params.get('tab'))) return;
  const route = fields(params, ['tab','id','cat','theme',...filters]);
  history.replaceState(history.state, '', catalogPath(route, location.search));
}
