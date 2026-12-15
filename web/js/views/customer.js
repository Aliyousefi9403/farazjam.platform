import { api, h, fa, num, go } from '../core.js';
import { orderCard } from './orders.js';

export default async function customer({ params, setTitle }) {
  const c = await api('/api/customers/' + params[0]);
  setTitle(c.name);
  const open = c.orders.filter(o => ['new', 'production', 'ready'].includes(o.state));
  const el = h('div', { class: 'stack' },
    h('div', { class: 'card' },
      h('div', { class: 'row between' },
        h('div', null, h('h1', null, c.name),
          c.phone ? h('a', { href: 'tel:' + c.phone, class: 'ltr', style: { fontWeight: 700, fontSize: '17px' } }, '☎ ' + fa(c.phone)) : null,
          c.address ? h('div', { class: 'muted' }, c.address) : null),
        h('button', { class: 'btn primary', onclick: () => go('#/orders/new') }, '+ سفارش جدید')),
      h('div', { class: 'grid g3', style: { marginTop: '14px' } },
        h('div', null, h('div', { class: 'muted small' }, 'کل سفارش‌ها'), h('b', { style: { fontSize: '22px' } }, num(c.orders.length))),
        h('div', null, h('div', { class: 'muted small' }, 'سفارش‌های باز'), h('b', { style: { fontSize: '22px' } }, num(open.length))),
        h('div', null, h('div', { class: 'muted small' }, 'کل متراژ'), h('b', { style: { fontSize: '22px' } }, num(c.total_m2, 1) + ' م²')))),
    h('div', { class: 'olist' }, c.orders.map(orderCard)));
  return { el };
}
