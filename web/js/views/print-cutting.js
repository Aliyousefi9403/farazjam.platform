// A4 cutting list for the machine operator: sizes grouped, big and clear, with check boxes.
import { api, h, num, fa, jdate, todayIso, state } from '../core.js';
import { sheetSvg } from './batch.js';

export default async function printCutting({ params }) {
  const b = await api('/api/cutting/batches/' + params[0]);
  const total = b.sizes.reduce((a, s) => a + s.qty, 0);
  const el = h('div', null,
    h('div', { class: 'print-toolbar' }, h('b', null, 'لیست برش ' + fa(b.batch_no)), h('div', { class: 'spacer' }),
      h('button', { class: 'btn ghost', onclick: () => history.back() }, 'بازگشت'),
      h('button', { class: 'btn primary', onclick: () => window.print() }, '🖨 چاپ')),
    h('div', { class: 'sheet-print' },
      h('div', { style: { display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' } },
        h('h1', null, 'لیست برش شماره ' + fa(b.batch_no)), h('span', null, state.meta.config.company_name + ' · ' + jdate(todayIso()))),
      h('h2', null, 'شیشه: ' + fa(b.thickness) + ' میل ' + b.glass_type + ' — ' + num(total) + ' قطعه · ' + num(b.m2, 1) + ' متر مربع · حدود ' + num(b.estimate.count) + ' شیت'),
      h('table', null,
        h('thead', null, h('tr', null, ['#', 'عرض (سانتی‌متر)', 'ارتفاع (سانتی‌متر)', 'تعداد', 'کد قطعه‌ها', 'مشتری', '✓'].map(t => h('th', null, t)))),
        h('tbody', null, b.sizes.map((s, i) => h('tr', null, h('td', null, fa(i + 1)),
          h('td', { class: 'huge' }, num(s.w / 10, 1)), h('td', { class: 'huge' }, num(s.h / 10, 1)), h('td', { class: 'huge' }, fa(s.qty)),
          h('td', { style: { direction: 'ltr', fontSize: '9pt' } }, s.codes.join('  ')), h('td', { style: { fontSize: '9pt' } }, s.customers.join('، ')),
          h('td', null, h('span', { class: 'check-box' })))))),
      h('p', { style: { fontSize: '9pt', marginTop: '8px' } }, 'بعد از برش، برچسب هر قطعه را با همان اندازه روی شیشه بچسبانید. اگر قطعه‌ای شکست، کد آن را علامت بزنید و به دفتر بدهید.'),
      h('h2', null, 'چیدمان تخمینی'),
      h('div', { style: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px' } }, b.estimate.sheets.map((s, i) =>
        h('div', null, h('div', { style: { fontSize: '9pt' } }, 'شیت ' + fa(i + 1)), sheetSvg(s, b.estimate.sheet_w, b.estimate.sheet_h))))));
  return { el };
}
