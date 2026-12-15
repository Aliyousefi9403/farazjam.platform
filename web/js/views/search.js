import { api, h, clear, fa, go, empty, toLatin, stateBadge, size, num } from '../core.js';
import { orderCard } from './orders.js';
import { pieceTile } from './order.js';

export default async function search({ query }) {
  const input = h('input', { type: 'search', placeholder: 'شماره سفارش، نام مشتری، تلفن یا کد قطعه', value: query.get('q') || '', style: { height: '52px', fontSize: '17px' } });
  const out = h('div', { class: 'stack' });
  let timer;

  async function run() {
    const q = toLatin(input.value).trim();
    clear(out);
    if (!q) { out.appendChild(empty('برای پاسخ به تماس مشتری: نام، تلفن یا شماره سفارش را بنویسید', '⌕')); return; }
    const r = await api('/api/search?q=' + encodeURIComponent(q));
    if (r.pieces.length === 1 && !r.orders.length && !r.customers.length) { go('#/p/' + encodeURIComponent(r.pieces[0].code)); return; }
    if (r.pieces.length) out.appendChild(h('div', { class: 'card' }, h('h3', { style: { marginBottom: '10px' } }, 'قطعه‌ها'), h('div', { class: 'pieces-grid' }, r.pieces.map(pieceTile))));
    if (r.customers.length) out.appendChild(h('div', { class: 'card' }, h('h3', { style: { marginBottom: '6px' } }, 'مشتری‌ها'),
      h('div', { class: 'feed' }, r.customers.map(c => h('a', { class: 'feed-item', href: '#/customers/' + c.id },
        h('b', { style: { flex: 1 } }, c.name), c.phone ? h('span', { class: 'ltr muted' }, fa(c.phone)) : null, h('span', { class: 'badge' }, num(c.order_count) + ' سفارش'))))));
    if (r.orders.length) out.appendChild(h('div', null, h('h3', { style: { margin: '6px 0 10px' } }, 'سفارش‌ها'), h('div', { class: 'olist' }, r.orders.map(orderCard))));
    if (r.offcuts.length) out.appendChild(h('div', { class: 'card' }, h('h3', null, 'ته‌برش‌ها'),
      r.offcuts.map(o => h('div', null, o.code + ' — ', h('span', { class: 'ltr' }, size(o.width_mm, o.height_mm)), ' · قفسه ' + (o.rack || '—')))));
    if (!out.children.length) out.appendChild(empty('چیزی پیدا نشد', '⌕'));
  }
  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(run, 250); });
  const el = h('div', { class: 'stack' }, input, out);
  await run();
  return { el, mounted() { input.focus(); } };
}
