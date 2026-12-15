import { api, h, num, fa, jdate, todayIso, size, state } from '../core.js';

export default async function printDelivery({ params }) {
  const d = await api('/api/deliveries/' + params[0]);
  const el = h('div', null,
    h('div', { class: 'print-toolbar' }, h('b', null, 'برگه بارگیری ' + fa(d.delivery_no)), h('div', { class: 'spacer' }),
      h('button', { class: 'btn ghost', onclick: () => history.back() }, 'بازگشت'),
      h('button', { class: 'btn primary', onclick: () => window.print() }, '🖨 چاپ')),
    h('div', { class: 'sheet-print' },
      h('div', { style: { display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' } },
        h('h1', null, 'برگه بارگیری شماره ' + fa(d.delivery_no)), h('span', null, state.meta.config.company_name + ' · ' + jdate(todayIso()))),
      h('p', null, 'خودرو: ' + (d.vehicle || '—') + ' · راننده: ' + (d.driver || '—') + ' · وزن کل ≈ ' + num(d.total_kg) + ' کیلوگرم · ' + num(d.units) + ' عدد'),
      h('h2', null, 'مسیر تحویل'),
      h('table', null, h('thead', null, h('tr', null, ['ترتیب', 'مشتری', 'تلفن', 'سفارش', 'امضای تحویل‌گیرنده'].map(t => h('th', null, t)))),
        h('tbody', null, d.stops.map(s => h('tr', null, h('td', null, fa(s.stop_no)), h('td', null, s.customer_name),
          h('td', { style: { direction: 'ltr' } }, s.customer_phone || ''), h('td', null, fa(s.order_no)), h('td', { style: { height: '34px', width: '30%' } }))))),
      h('h2', null, 'ترتیب چیدن (شماره ۱ اول بار می‌شود)'),
      h('table', null, h('thead', null, h('tr', null, ['#', 'اندازه (س‌م)', 'شیشه', 'کد', 'مشتری', 'مقصد', 'وزن', '✓'].map(t => h('th', null, t)))),
        h('tbody', null, d.plan.map(u => h('tr', null, h('td', null, fa(u.seq)), h('td', { class: 'huge' }, size(u.width_mm, u.height_mm)),
          h('td', { style: { fontSize: '9pt' } }, u.kind === 'double' ? 'دوجداره' : u.spec[0]), h('td', { style: { direction: 'ltr', fontSize: '9pt' } }, u.codes.join(' + ')),
          h('td', { style: { fontSize: '9pt' } }, u.customer_name), h('td', null, fa(u.stop_no)), h('td', null, num(u.kg, 0)), h('td', null, h('span', { class: 'check-box' }))))))));
  return { el };
}
