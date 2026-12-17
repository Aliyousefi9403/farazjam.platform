// App shell: login gate, navigation, hash router, live refresh.
import { api, h, clear, state, toast, hasRole, go } from './core.js';

const LOGO = '<svg viewBox="0 0 512 512"><path d="M150 120h212l-40 70H220v50h92l-36 64h-56v88h-70z" fill="#fff"/><path d="M300 330l62-108v170h-62z" fill="#fff" opacity=".55"/></svg>';

// [hash, label, icon, min role, show in mobile tab bar]
const NAV = [
  ['#/', 'داشبورد', '◧', 'office', true],
  ['#/orders', 'سفارش‌ها', '☰', 'office', true],
  ['#/scan', 'اسکن', '⌁', 'floor', true],
  ['#/cutting', 'برش', '✂', 'floor', false],
  ['#/furnace', 'کوره', '🔥', 'floor', true],
  ['#/dispatch', 'بارگیری', '⛟', 'floor', true],
  ['#/offcuts', 'ته‌برش‌ها', '▦', 'floor', false],
  ['#/insights', 'هوش تولید', '✦', 'office', false],
  ['#/cameras', 'دوربین‌ها', '◉', 'manager', false],
  ['#/settings', 'تنظیمات', '⚙', 'floor', false],
];

// Route table: regex -> [module, title]
const ROUTES = [
  [/^\/$/, 'dashboard', 'داشبورد'],
  [/^\/orders$/, 'orders', 'سفارش‌ها'],
  [/^\/orders\/new$/, 'order-new', 'سفارش جدید'],
  [/^\/orders\/(\d+)$/, 'order', 'سفارش'],
  [/^\/customers\/(\d+)$/, 'customer', 'مشتری'],
  [/^\/scan$/, 'scan', 'ایستگاه اسکن'],
  [/^\/scan\/(\w+)$/, 'scan', 'ایستگاه اسکن'],
  [/^\/p\/([^/]+)$/, 'piece', 'قطعه'],
  [/^\/s\/([^/]+)$/, 'piece', 'قطعه'],
  [/^\/cutting$/, 'cutting', 'برنامه برش'],
  [/^\/cutting\/(\d+)$/, 'batch', 'برنامه برش'],
  [/^\/furnace$/, 'furnace', 'کوره سکوریت'],
  [/^\/furnace\/(\d+)$/, 'load', 'بار کوره'],
  [/^\/dispatch$/, 'dispatch', 'بارگیری و ارسال'],
  [/^\/dispatch\/(\d+)$/, 'delivery', 'بارگیری'],
  [/^\/offcuts$/, 'offcuts', 'ته‌برش‌ها'],
  [/^\/search$/, 'search', 'جستجو'],
  [/^\/settings$/, 'settings', 'تنظیمات'],
  [/^\/insights$/, 'insights', 'هوش تولید'],
  [/^\/cameras$/, 'cameras', 'دوربین‌ها'],
  [/^\/print\/labels$/, 'print-labels', 'چاپ برچسب'],
  [/^\/print\/cutting\/(\d+)$/, 'print-cutting', 'لیست برش'],
  [/^\/print\/opty\/(\d+)$/, 'print-opty', 'ورود به دستگاه برش'],
  [/^\/print\/delivery\/(\d+)$/, 'print-delivery', 'برگه بارگیری'],
];

let shell = null;
let current = null; // { view, hash }
let online = true;

function stationHome(user) { return user.station === 'tempering' ? '#/furnace' : '#/scan/' + user.station; }
function homeFor(user) { return user.station ? stationHome(user) : user.role === 'floor' ? '#/scan' : '#/'; }
// A phone locked to one station (kiosk) may only show that station's pages.
function allowedForStation(user, path) {
  if (!user.station) return true;
  if (user.station === 'tempering') return /^\/furnace(\/\d+)?$/.test(path) || /^\/scan\/tempering$/.test(path);
  return path === '/scan/' + user.station;
}

async function boot() {
  try {
    const me = await api('/api/me');
    state.demo = me.demo;
    if (!me.user) return showLogin();
    state.user = me.user;
    state.meta = await api('/api/meta');
    state.version = (await api('/api/version')).v;
  } catch (e) {
    clear(document.getElementById('root')).appendChild(
      h('div', { class: 'login' }, h('div', { class: 'login-card' }, h('h2', null, 'سرور در دسترس نیست'),
        h('p', null, e.message), h('button', { class: 'btn primary block', onclick: () => location.reload() }, 'تلاش دوباره'))));
    return;
  }
  buildShell();
  if (!location.hash || location.hash === '#') location.hash = homeFor(state.user);
  route();
}

async function showLogin() {
  const mod = await import('./views/login.js');
  const root = clear(document.getElementById('root'));
  shell = null;
  root.appendChild(mod.default({ demo: state.demo, logo: LOGO, onLogin: async user => {
    state.user = user;
    state.meta = await api('/api/meta');
    state.version = (await api('/api/version')).v;
    buildShell();
    const target = location.hash && !location.hash.startsWith('#/s/') && location.hash !== '#/' ? location.hash : homeFor(user);
    if (location.hash === target) route(); else location.hash = target;
    if (location.hash.startsWith('#/s/')) route();
  } }));
}

function buildShell() {
  const root = clear(document.getElementById('root'));
  const u = state.user;
  const items = NAV.filter(n => hasRole(n[3]));
  const navLinks = items.map(([href, label, ico]) => h('a', { href, 'data-href': href }, h('span', { class: 'ico' }, ico), label));
  const tabItems = items.filter(n => n[4]).slice(0, 5);
  const tabs = tabItems.map(([href, label, ico]) =>
    h('a', { href, 'data-href': href, class: href === '#/scan' ? 'scan-tab' : '' }, h('span', { class: 'ico' }, ico), label));
  const more = h('a', { href: '#/settings', 'data-href': '#/settings' }, h('span', { class: 'ico' }, '⋯'), 'بیشتر');

  const searchInput = h('input', { type: 'search', placeholder: 'جستجوی سفارش، مشتری، کد قطعه…',
    onkeydown: e => { if (e.key === 'Enter' && searchInput.value.trim()) { go('#/search?q=' + encodeURIComponent(searchInput.value.trim())); searchInput.value = ''; } } });
  const title = h('div', { class: 'title' });
  const liveDot = h('span', { class: 'dot' });
  const liveText = h('span', null, 'زنده');
  const searchBtn = h('button', { class: 'icon-btn', title: 'جستجو', onclick: () => go('#/search') }, '🔍');

  shell = {
    title, liveDot, liveText, links: [...navLinks, ...tabs, more],
    content: h('div', { class: 'content' }),
  };
  root.appendChild(h('div', { class: 'app' + (u.station ? ' kiosk' : '') },
    h('aside', { class: 'side' },
      h('div', { class: 'brand' }, h('div', { class: 'brand-mark', html: LOGO }),
        h('div', null, h('b', null, (state.meta.config.company_name || 'فرازجام')), h('small', null, 'سامانه تولید شیشه سکوریت'))),
      h('nav', { class: 'nav' }, navLinks),
      h('div', { class: 'side-foot' },
        h('div', { class: 'who' }, h('div', { class: 'avatar' }, (u.full_name || '?').trim()[0]),
          h('div', null, h('div', null, u.full_name), h('small', { class: 'muted' }, u.role_name))),
        h('button', { class: 'btn ghost sm block', style: { color: '#9fb0c5', marginTop: '6px' }, onclick: logout }, 'خروج'))),
    h('div', { class: 'main' },
      state.demo ? h('div', { class: 'demo-ribbon' }, 'نسخه نمایشی — داده‌ها آزمایشی هستند') : null,
      h('header', { class: 'topbar' }, title,
        h('div', { class: 'topsearch' }, h('span', { class: 'ico' }, '⌕'), searchInput),
        window.innerWidth <= 900 ? searchBtn : null,
        h('span', { class: 'live' }, liveDot, liveText)),
      shell.content),
    h('nav', { class: 'tabbar' }, tabs, more)));
}

async function logout() {
  try { await api('/api/logout', { method: 'POST' }); } catch (e) { /* ignore */ }
  state.user = null;
  location.hash = '';
  showLogin();
}
window.addEventListener('fj:logout-click', logout);
window.addEventListener('fj:logout', () => { if (state.user) { state.user = null; showLogin(); } });

function parseHash() {
  const raw = (location.hash || '#/').slice(1) || '/';
  const [path, qs] = raw.split('?');
  return { path, query: new URLSearchParams(qs || '') };
}

let routeSeq = 0;
async function route() {
  if (!state.user || !shell) return;
  const seq = ++routeSeq;
  const { path, query } = parseHash();
  if (!allowedForStation(state.user, path)) { location.hash = stationHome(state.user); return; }
  let found = null;
  for (const [re, mod, title] of ROUTES) {
    const m = path.match(re);
    if (m) { found = { mod, title, params: m.slice(1).map(decodeURIComponent) }; break; }
  }
  if (!found) { location.hash = homeFor(state.user); return; }
  for (const a of shell.links) {
    const href = a.getAttribute('data-href');
    const on = href === '#/' ? path === '/' : ('#' + path).startsWith(href);
    a.classList.toggle('on', on);
  }
  if (current && current.view.destroy) { try { current.view.destroy(); } catch (e) { /* ignore */ } }
  current = null;
  shell.title.textContent = found.title;
  document.title = found.title + ' — فرازجام';
  const content = clear(shell.content);
  content.appendChild(h('div', { class: 'spinner-wrap' }, h('div', { class: 'spinner' })));
  try {
    const mod = await import('./views/' + found.mod + '.js');
    if (seq !== routeSeq) return;
    const view = await mod.default({ params: found.params, query, setTitle: t => { shell.title.textContent = t; document.title = t + ' — فرازجام'; } });
    if (seq !== routeSeq) { if (view.destroy) view.destroy(); return; }
    clear(content).appendChild(view.el);
    current = { view };
    window.scrollTo(0, 0);
    if (view.mounted) view.mounted();
  } catch (e) {
    if (seq !== routeSeq) return;
    console.error(e);
    clear(content).appendChild(h('div', { class: 'card' }, h('h3', null, 'خطا'), h('p', { class: 'muted' }, e.message || String(e)),
      h('button', { class: 'btn', onclick: route }, 'تلاش دوباره')));
  }
}
window.addEventListener('hashchange', route);

// Live updates: poll the data version; when it changes, refresh the open view.
let refreshing = false;
async function poll() {
  if (!state.user || document.hidden) return;
  try {
    const { v } = await api('/api/version', { timeout: 8000 });
    setOnline(true);
    if (v !== state.version) {
      state.version = v;
      if (current && current.view.refresh && !refreshing) {
        const active = document.activeElement;
        const typing = active && /INPUT|TEXTAREA|SELECT/.test(active.tagName) && !active.dataset.scanner;
        if (!typing || current.view.alwaysRefresh) {
          refreshing = true;
          try { await current.view.refresh(); } catch (e) { /* next poll */ } finally { refreshing = false; }
        }
      }
    }
  } catch (e) {
    setOnline(false);
  }
}
function setOnline(on) {
  if (on === online || !shell) { online = on; return; }
  online = on;
  shell.liveDot.classList.toggle('off', !on);
  shell.liveText.textContent = on ? 'زنده' : 'قطع ارتباط';
  if (on) window.dispatchEvent(new Event('fj:online'));
  toast(on ? 'ارتباط با سرور برقرار شد' : 'ارتباط با سرور قطع است', on ? 'success' : 'error');
}
setInterval(poll, 5000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });

try {
  const t = localStorage.getItem('fj_theme');
  if (t === 'light' || t === 'dark') document.documentElement.setAttribute('data-theme', t);
} catch (e) { /* ignore */ }

boot();
