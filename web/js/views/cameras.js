import { api, h, clear, fa, go, hasRole, empty } from '../core.js';

// Live snapshots from the factory NVR (LAN only). Visible tiles refresh one after another
// (at most 3 requests at a time) so the NVR is never flooded; the big view refreshes every second.
const PARALLEL = 3;
const BIG_MS = 1000;

export default async function cameras() {
  const el = h('div', { class: 'stack' });
  let data = await api('/api/cameras');
  let alive = true;
  const tiles = new Map();   // ch -> {img, msg, badges, visible, url, busy, at}
  let big = null;            // {ch, img, msg, timer, url}
  let filter = (() => { try { return localStorage.getItem('fj_cam_filter') || 'all'; } catch (e) { return 'all'; } })();

  async function grab(ch) {
    const r = await fetch('/api/cameras/' + ch + '/snapshot.jpg?t=' + Date.now(), { credentials: 'same-origin', cache: 'no-store' });
    if (!r.ok) {
      let m = 'خطا ' + r.status;
      try { m = (await r.json()).error || m; } catch (e) { /* not json */ }
      throw new Error(m);
    }
    return URL.createObjectURL(await r.blob());
  }

  function obsBadges(ch) {
    const o = (data.observations || {})[String(ch)];
    if (!o) return [];
    const out = [];
    if (o.people != null) out.push(h('span', { class: 'badge ' + (o.people ? 'blue' : 'gray') }, '👤 ' + fa(o.people)));
    if (o.vehicles) out.push(h('span', { class: 'badge amber' }, '⛟ ' + fa(o.vehicles)));
    if (o.busy != null) out.push(h('span', { class: 'badge ' + (o.busy >= 50 ? 'green' : 'gray') }, fa(o.busy) + '٪ فعال'));
    return out;
  }

  function render() {
    clear(el);
    const s = data.settings;
    const anyObs = Object.keys(data.observations || {}).length > 0;
    el.appendChild(h('div', { class: 'page-h' },
      h('div', null, h('h1', null, 'دوربین‌ها'),
        h('div', { class: 'sub' }, s.host ? fa(data.channels.length) + ' دوربین · فقط مشاهده · فقط شبکه داخلی' : 'دستگاه ضبط هنوز تنظیم نشده')),
      anyObs ? h('div', { class: 'seg' }, [['all', 'همه'], ['people', 'با حضور افراد']].map(([k, l]) =>
        h('button', { class: k === filter ? 'on' : '', onclick: () => { filter = k; try { localStorage.setItem('fj_cam_filter', k); } catch (e) { /* ignore */ } render(); } }, l))) : null,
      hasRole('admin') ? h('button', { class: 'btn ghost sm', onclick: () => go('#/settings') }, '⚙ تنظیم دستگاه ضبط') : null));

    if (!s.host) {
      el.appendChild(empty(hasRole('admin') ? 'در «تنظیمات» آدرس دستگاه ضبط (NVR) و یک کاربر «فقط مشاهده» را وارد کنید.' : 'مدیر سیستم هنوز دستگاه ضبط را تنظیم نکرده است.', '◉'));
      return;
    }
    for (const t of tiles.values()) if (t.url) URL.revokeObjectURL(t.url);
    tiles.clear();
    let list = data.channels;
    if (filter === 'people') list = list.filter(c => { const o = (data.observations || {})[String(c.ch)]; return o && (o.people || o.vehicles); });
    if (!list.length) { el.appendChild(empty('الان در هیچ دوربینی کسی دیده نمی‌شود.', '◉')); return; }

    const grid = h('div', { class: 'cam-grid' });
    for (const c of list) {
      const img = h('img', { alt: '', style: { visibility: 'hidden' } });
      const msg = h('div', { class: 'cam-msg' }, 'در حال بارگذاری…');
      const badges = h('div', { class: 'cam-badges' }, obsBadges(c.ch));
      const tile = h('button', { class: 'cam-tile', onclick: () => openBig(c) },
        h('div', { class: 'cam-img' }, img, msg),
        h('div', { class: 'cam-cap' }, h('b', null, fa(c.ch) + ' · ' + c.name), badges));
      tiles.set(c.ch, { img, msg, badges, visible: false, url: null, busy: false, at: 0, el: tile });
      grid.appendChild(tile);
    }
    el.appendChild(grid);
    if (observer) observer.disconnect();
    observer = new IntersectionObserver(entries => {
      for (const e of entries) for (const [ch, t] of tiles) if (t.el === e.target) t.visible = e.isIntersecting;
    });
    for (const t of tiles.values()) observer.observe(t.el);
  }

  let observer = null;
  async function refreshTile(ch) {
    const t = tiles.get(ch);
    if (!t || t.busy) return;
    t.busy = true;
    try {
      const url = await grab(ch);
      if (t.url) URL.revokeObjectURL(t.url);
      t.url = url; t.img.src = url; t.img.style.visibility = ''; t.msg.style.display = 'none';
    } catch (e) {
      t.msg.textContent = e.message; t.msg.style.display = ''; t.img.style.visibility = 'hidden';
    } finally { t.busy = false; t.at = Date.now(); }
  }

  // Scheduler: always refresh the visible tile that has waited longest.
  async function worker() {
    while (alive) {
      if (big || document.hidden) { await sleep(500); continue; }
      let pick = null;
      for (const [ch, t] of tiles) if (t.visible && !t.busy && (!pick || t.at < tiles.get(pick).at)) pick = ch;
      if (pick == null || Date.now() - tiles.get(pick).at < 1500) { await sleep(300); continue; }
      await refreshTile(pick);
    }
  }

  function openBig(c) {
    const img = h('img', { alt: '', class: 'cam-big-img', style: { visibility: 'hidden' } });
    const msg = h('div', { class: 'cam-msg' }, 'در حال بارگذاری…');
    const chart = h('div', { class: 'cam-hours' });
    const back = h('div', { class: 'modal-back', onclick: e => { if (e.target === back) close(); } },
      h('div', { class: 'modal cam-modal' },
        h('div', { class: 'card-h' }, h('h3', null, fa(c.ch) + ' · ' + c.name), h('button', { class: 'btn ghost sm', onclick: () => close() }, 'بستن ✕')),
        h('div', { class: 'cam-img' }, img, msg), chart));
    document.body.appendChild(back);
    big = { ch: c.ch, img, msg, url: null, back };
    const loop = async () => {
      if (!big || big.ch !== c.ch) return;
      try {
        const url = await grab(c.ch);
        if (!big || big.ch !== c.ch) { URL.revokeObjectURL(url); return; }
        if (big.url) URL.revokeObjectURL(big.url);
        big.url = url; img.src = url; img.style.visibility = ''; msg.style.display = 'none';
      } catch (e) { msg.textContent = e.message; msg.style.display = ''; }
      if (big && big.ch === c.ch) big.timer = setTimeout(loop, BIG_MS);
    };
    loop();
    api('/api/cameras/' + c.ch + '/hourly').then(r => {
      if (!r.items.length) return;
      const max = Math.max(1, ...r.items.map(i => i.people_max || 0));
      chart.appendChild(h('div', { class: 'muted small' }, 'حضور افراد در ۲۴ ساعت گذشته (بیشترین در هر ساعت)'));
      chart.appendChild(h('div', { class: 'cam-bars' }, r.items.map(i => h('div', { class: 'cam-bar', title: fa(i.hour.slice(11)) + ':۰۰ · ' + fa(i.people_max || 0) + ' نفر' },
        h('div', { style: { height: Math.round(100 * (i.people_max || 0) / max) + '%' } })))));
    }).catch(() => {});
  }

  function close() {
    if (!big) return;
    clearTimeout(big.timer);
    if (big.url) URL.revokeObjectURL(big.url);
    big.back.remove();
    big = null;
  }
  const onKey = e => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', onKey);

  render();
  for (let i = 0; i < PARALLEL; i++) worker();

  return {
    el,
    async refresh() {
      // Only the vision numbers change here; keep the images.
      try {
        data = await api('/api/cameras');
        for (const [ch, t] of tiles) { clear(t.badges); for (const b of obsBadges(ch)) t.badges.appendChild(b); }
      } catch (e) { /* offline: keep showing */ }
    },
    destroy() {
      alive = false;
      close();
      document.removeEventListener('keydown', onKey);
      if (observer) observer.disconnect();
      for (const t of tiles.values()) if (t.url) URL.revokeObjectURL(t.url);
    },
  };
}

function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }
