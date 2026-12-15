import { api, h, clear, num, fa, dueLabel, go, progressBar, stateBadge, empty, stageName, toLatin } from '../core.js';

const FILTERS = [['open', 'باز'], ['new', 'منتظر برش'], ['production', 'در تولید'], ['ready', 'آماده'], ['late', 'دیرکرد'], ['dispatched', 'تحویل‌شده'], ['all', 'همه']];

export function orderCard(o) {
  const chips = Object.entries(o.by_stage || {}).map(([st, n]) => h('span', { class: 'chip' }, stageName(st) + ' ', h('b', null, fa(n))));
  return h('div', { class: 'ocard' + (o.late ? ' late' : o.priority ? ' prio' : ''), onclick: () => go('#/orders/' + o.id) },
    h('div', { class: 'no' }, fa(o.order_no)),
    h('div', null,
      h('div', { class: 'cust' }, o.customer_name, o.priority ? h('span', { class: 'badge amber', style: { marginRight: '6px' } }, 'فوری') : null),
      h('div', { class: 'meta' }, 'تحویل: ', h('b', { style: { color: o.late ? 'var(--red)' : '' } }, dueLabel(o.due_date)),
        ' · ' + num(o.units) + ' عدد · ' + num(o.pieces) + ' قطعه · ' + num(o.m2, 1) + ' م²',
        o.broken ? h('span', { style: { color: 'var(--red)' } }, ' · ' + num(o.broken) + ' شکسته') : null)),
    h('div', { style: { textAlign: 'left' } }, stateBadge(o.state, o.state_name)),
    h('div', { class: 'prog' }, progressBar(o.progress, o.state === 'ready' || o.state === 'dispatched' ? 'green' : ''),
      h('span', { class: 'small muted num', style: { minWidth: '38px' } }, fa(Math.round(o.progress)) + '٪')),
    chips.length && o.state === 'production' ? h('div', { class: 'stage-chips', style: { gridColumn: '1 / -1' } }, chips) : null);
}

export default async function orders({ query }) {
  let status = query.get('status') || 'open';
  let q = '';
  const list = h('div', { class: 'olist' });
  const count = h('span', { class: 'muted small' });
  const seg = h('div', { class: 'seg' }, FILTERS.map(([k, label]) => h('button', { class: k === status ? 'on' : '', onclick: e => {
    status = k; for (const b of seg.children) b.classList.remove('on'); e.target.classList.add('on'); load();
  } }, label)));
  let timer;
  const search = h('input', { type: 'search', placeholder: 'شماره سفارش، نام یا تلفن مشتری', style: { maxWidth: '320px' },
    oninput: () => { clearTimeout(timer); timer = setTimeout(() => { q = toLatin(search.value).trim(); load(); }, 250); } });

  async function load() {
    const r = await api('/api/orders?status=' + status + '&q=' + encodeURIComponent(q));
    clear(list);
    count.textContent = num(r.items.length) + ' سفارش';
    if (!r.items.length) list.appendChild(empty('سفارشی پیدا نشد', '☰'));
    for (const o of r.items) list.appendChild(orderCard(o));
  }

  const el = h('div', null,
    h('div', { class: 'page-h' }, h('div', null, h('h1', null, 'سفارش‌ها'), count),
      h('button', { class: 'btn primary', onclick: () => go('#/orders/new') }, '+ سفارش جدید')),
    h('div', { class: 'row', style: { marginBottom: '14px' } }, seg, h('div', { class: 'spacer' }), search),
    list);
  await load();
  return { el, refresh: load };
}
