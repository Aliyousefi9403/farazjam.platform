// Label sheet for the label printer. Each label = one page sized to the label (CSS @page),
// so any Windows label printer driver (Zebra, TSC, Godex, Xprinter…) prints it 1:1.
import { api, h, clear, num, fa, size, jdate, qrSvg, toast, cm } from '../core.js';

export default async function printLabels({ query }) {
  const qs = new URLSearchParams();
  for (const k of ['pieces', 'batch', 'order', 'offcuts']) if (query.get(k)) qs.set(k, query.get(k));
  const r = await api('/api/labels?' + qs.toString());
  const w = r.label.w, hgt = r.label.h;

  const pageStyle = h('style', null, '@page { size: ' + w + 'mm ' + hgt + 'mm; margin: 0; } :root { --lw: ' + w + 'mm; --lh: ' + hgt + 'mm; }');

  const labels = r.items.map(it => {
    if (it.kind === 'offcut') {
      return h('div', { class: 'label' },
        h('div', { class: 'l-top' }, h('span', { class: 'l-code' }, it.code), h('span', null, 'ته‌برش · قفسه ' + (it.rack || '—'))),
        h('div', null, h('div', { class: 'l-size' }, cm(it.width_mm) + '×' + cm(it.height_mm)),
          h('div', { class: 'l-info' }, fa(it.thickness) + ' میل ' + it.glass_type)),
        h('div', { class: 'l-qr' }, qrSvg(it.payload, 80)),
        h('div', { class: 'l-foot' }, h('span', { class: 'l-tag inv' }, 'OFFCUT'), jdate(it.created_at.slice(0, 10))));
    }
    const tags = [];
    if (it.tempered) tags.push(h('span', { class: 'l-tag inv' }, 'سکوریت'));
    if (it.pane) tags.push(h('span', { class: 'l-tag' }, 'دوجداره ' + it.pane));
    if (it.holes) tags.push(h('span', { class: 'l-tag' }, fa(it.holes) + ' سوراخ'));
    if (it.priority) tags.push(h('span', { class: 'l-tag inv' }, 'فوری'));
    if (it.remake) tags.push(h('span', { class: 'l-tag' }, 'جایگزین'));
    return h('div', { class: 'label' },
      h('div', { class: 'l-top' }, h('span', { class: 'l-code' }, it.code), h('span', null, fa(it.unit_no) + '/' + fa(it.total_units))),
      h('div', null,
        h('div', { class: 'l-size' }, cm(it.width_mm) + '×' + cm(it.height_mm)),
        h('div', { class: 'l-info' }, h('b', null, it.customer_name)),
        h('div', { class: 'l-info' }, fa(it.thickness) + ' میل ' + it.glass_type + (it.spacer_mm ? ' · اسپیسر ' + fa(it.spacer_mm) : '')),
        it.due_date ? h('div', { class: 'l-info' }, 'تحویل ' + jdate(it.due_date)) : null),
      h('div', { class: 'l-qr' }, qrSvg(it.payload, 80)),
      h('div', { class: 'l-foot' }, tags));
  });

  async function doPrint() {
    window.print();
    const ids = r.items.filter(i => i.kind === 'piece').map(i => i.id);
    if (ids.length) { try { await api('/api/labels/printed', { method: 'POST', body: { piece_ids: ids } }); } catch (e) { /* ignore */ } }
  }

  const el = h('div', null, pageStyle,
    h('div', { class: 'print-toolbar' },
      h('b', null, num(r.items.length) + ' برچسب'),
      h('span', { class: 'muted small' }, 'اندازه برچسب: ' + fa(w) + '×' + fa(hgt) + ' میلی‌متر — در پنجره چاپ، چاپگر برچسب را انتخاب کنید و حاشیه را «هیچ» بگذارید.'),
      h('div', { class: 'spacer' }),
      h('button', { class: 'btn ghost', onclick: () => history.back() }, 'بازگشت'),
      h('button', { class: 'btn primary', onclick: doPrint, disabled: !r.items.length }, '🖨 چاپ')),
    r.items.length ? h('div', { class: 'labels-preview' }, labels) : h('div', { class: 'empty' }, 'برچسبی برای چاپ نیست'));
  if (!r.items.length) toast('قطعه فعالی برای برچسب نیست');
  return { el };
}
