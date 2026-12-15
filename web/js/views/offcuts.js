import { api, h, clear, num, fa, go, size, toast, promptDialog, confirmDialog, empty, state, ago } from '../core.js';

export default async function offcuts() {
  const el = h('div', { class: 'stack' });
  let status = 'available';

  async function load() {
    const r = await api('/api/offcuts?status=' + status);
    render(r.items);
  }

  async function add() {
    const types = state.meta.glass_types.map(g => g.name);
    const r = await promptDialog('ثبت ته‌برش جدید', [
      { name: 'thickness', label: 'ضخامت (میل)', options: ['4', '5', '6', '8', '10', '12', '15', '19'], value: '10' },
      { name: 'glass_type', label: 'نوع شیشه', options: types },
      { name: 'w', label: 'عرض (سانتی‌متر)', inputmode: 'decimal', required: true },
      { name: 'h', label: 'ارتفاع (سانتی‌متر)', inputmode: 'decimal', required: true },
      { name: 'rack', label: 'قفسه / محل نگهداری', placeholder: 'مثلاً A1' },
    ]);
    if (!r) return;
    try {
      const oc = await api('/api/offcuts', { method: 'POST', body: { thickness: r.thickness, glass_type: r.glass_type,
        width_mm: Math.round(parseFloat(r.w) * 10), height_mm: Math.round(parseFloat(r.h) * 10), rack: r.rack } });
      toast('ته‌برش ' + oc.code + ' ثبت شد', 'success');
      if (await confirmDialog('برچسب چاپ شود؟', 'برچسب QR برای ' + oc.code, { ok: 'چاپ برچسب' })) go('#/print/labels?offcuts=' + oc.id);
      else load();
    } catch (e) { toast(e.message, 'error'); }
  }

  async function setStatus(o, st) {
    let used_for = null;
    if (st === 'used') {
      const r = await promptDialog('مصرف ته‌برش ' + o.code, [{ name: 'used_for', label: 'برای کدام قطعه/سفارش؟', placeholder: 'اختیاری' }]);
      if (!r) return;
      used_for = r.used_for;
    }
    try { await api('/api/offcuts/' + o.id + '/status', { method: 'POST', body: { status: st, used_for } }); load(); } catch (e) { toast(e.message, 'error'); }
  }

  function render(items) {
    clear(el);
    const totalM2 = items.reduce((a, o) => a + o.m2, 0);
    el.appendChild(h('div', { class: 'page-h' }, h('div', null, h('h1', null, 'ته‌برش‌ها'),
      h('div', { class: 'sub' }, 'شیشه‌های اضافه قابل استفاده، با محل نگهداری. سیستم هنگام برنامه برش پیشنهاد استفاده می‌دهد.')),
      h('div', { class: 'seg' }, [['available', 'موجود'], ['used', 'مصرف‌شده'], ['scrapped', 'دورریز']].map(([k, l]) =>
        h('button', { class: k === status ? 'on' : '', onclick: () => { status = k; load(); } }, l))),
      h('button', { class: 'btn primary', onclick: add }, '+ ثبت ته‌برش')));
    if (!items.length) { el.appendChild(h('div', { class: 'card' }, empty('ته‌برشی ثبت نشده', '▦'))); return; }
    el.appendChild(h('div', { class: 'card' },
      h('div', { class: 'card-h' }, h('h3', null, num(items.length) + ' ته‌برش · ' + num(totalM2, 1) + ' م²')),
      h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
        h('thead', null, h('tr', null, ['کد', 'شیشه', 'اندازه (س‌م)', 'متراژ', 'قفسه', 'ثبت', ''].map(t => h('th', null, t)))),
        h('tbody', null, items.map(o => h('tr', null,
          h('td', null, h('b', { class: 'ltr' }, o.code)), h('td', null, fa(o.thickness) + ' میل ' + o.glass_type),
          h('td', null, h('b', { class: 'ltr' }, size(o.width_mm, o.height_mm))), h('td', null, num(o.m2, 2)),
          h('td', null, o.rack ? h('span', { class: 'badge brand' }, o.rack) : '—'), h('td', { class: 'muted small' }, ago(o.created_at)),
          h('td', null, h('div', { class: 'row', style: { gap: '4px', flexWrap: 'nowrap' } },
            h('button', { class: 'btn ghost sm', onclick: () => go('#/print/labels?offcuts=' + o.id) }, '🏷'),
            o.status === 'available' ? h('button', { class: 'btn sm', onclick: () => setStatus(o, 'used') }, 'مصرف شد') : null,
            o.status === 'available' ? h('button', { class: 'btn ghost sm', onclick: () => setStatus(o, 'scrapped') }, 'دورریز') : h('button', { class: 'btn ghost sm', onclick: () => setStatus(o, 'available') }, 'بازگشت'))))))))));
  }

  await load();
  return { el, refresh: load };
}
