import { api, h, clear, num, fa, go, when, empty, toast } from '../core.js';

const STATE = { loading: 'در حال بارگذاری', firing: 'در کوره / تخلیه', closed: 'بسته شده' };

export default async function furnace() {
  const el = h('div', { class: 'stack' });
  async function load() {
    const r = await api('/api/furnace/loads');
    clear(el);
    el.appendChild(h('div', { class: 'page-h' },
      h('div', null, h('h1', null, 'کوره سکوریت'), h('div', { class: 'sub' }, 'هر بار کوره: اسکن ورود ← پخت ← اسکن خروج. قطعه‌ای که خارج نشود، شکسته ثبت می‌شود.')),
      h('button', { class: 'btn primary lg', onclick: async () => {
        try { const l = await api('/api/furnace/loads', { method: 'POST', body: {} }); go('#/furnace/' + l.id); } catch (e) { toast(e.message, 'error'); }
      } }, '+ شروع بار جدید')));
    if (!r.items.length) { el.appendChild(h('div', { class: 'card' }, empty('هنوز باری ثبت نشده', '🔥'))); return; }
    el.appendChild(h('div', { class: 'card' }, h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
      h('thead', null, h('tr', null, ['بار', 'وضعیت', 'قطعه', 'خارج‌شده', 'شکسته', 'متراژ', 'شروع', ''].map(t => h('th', null, t)))),
      h('tbody', null, r.items.map(l => h('tr', { class: 'click', onclick: () => go('#/furnace/' + l.id) },
        h('td', null, h('b', null, fa(l.load_no))), h('td', null, h('span', { class: 'load-state ' + l.status }, STATE[l.status])),
        h('td', null, num(l.total)), h('td', null, num(l.out_count)),
        h('td', null, l.broken ? h('b', { style: { color: 'var(--red)' } }, num(l.broken)) : '۰'),
        h('td', null, num(l.m2, 1) + ' م²'), h('td', { class: 'muted small' }, when(l.started_at)),
        h('td', null, l.status !== 'closed' ? h('span', { class: 'badge blue' }, 'ادامه ←') : null))))))));
  }
  await load();
  return { el, refresh: load };
}
