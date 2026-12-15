import { api, h, clear, num, fa, go, size, dueLabel, empty, toast, hasRole, when } from '../core.js';

export default async function cutting() {
  const el = h('div', { class: 'stack' });
  const selected = new Map(); // groupKey -> Set(ids)

  async function load() {
    const r = await api('/api/cutting/queue');
    render(r);
  }

  async function createBatch(g, ids) {
    try {
      const b = await api('/api/cutting/batches', { method: 'POST', body: { piece_ids: ids } });
      toast('برنامه برش ' + fa(b.batch_no) + ' ساخته شد', 'success');
      go('#/cutting/' + b.id);
    } catch (e) { toast(e.message, 'error'); }
  }

  function render(r) {
    clear(el);
    el.appendChild(h('div', { class: 'page-h' }, h('div', null, h('h1', null, 'برنامه برش'),
      h('div', { class: 'sub' }, 'قطعه‌های منتظر برش، دسته‌بندی‌شده بر اساس ضخامت و نوع شیشه'))));

    if (r.batches.length) {
      el.appendChild(h('div', { class: 'card' }, h('div', { class: 'card-h' }, h('h3', null, 'برنامه‌های آماده برش')),
        h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
          h('thead', null, h('tr', null, ['شماره', 'شیشه', 'قطعه', 'متراژ', 'شیت (تخمین)', 'بازده', 'ساخته شده', ''].map(t => h('th', null, t)))),
          h('tbody', null, r.batches.map(b => h('tr', { class: 'click', onclick: () => go('#/cutting/' + b.id) },
            h('td', null, h('b', null, fa(b.batch_no))), h('td', null, fa(b.thickness) + ' میل ' + b.glass_type),
            h('td', null, num(b.piece_count)), h('td', null, num(b.m2, 1) + ' م²'), h('td', null, num(b.est_sheets)),
            h('td', null, num(b.est_yield, 0) + '٪'), h('td', { class: 'muted small' }, when(b.created_at)),
            h('td', null, h('span', { class: 'badge blue' }, 'باز کردن ←')))))))));
    }

    if (!r.groups.length) {
      el.appendChild(h('div', { class: 'card' }, empty('همه قطعه‌ها برنامه برش دارند. سفارش جدید که ثبت شود اینجا ظاهر می‌شود.', '✂')));
      return;
    }
    for (const g of r.groups) {
      const key = g.thickness + '|' + g.glass_type;
      if (!selected.has(key)) selected.set(key, new Set(g.pieces.map(p => p.id)));
      const sel = selected.get(key);
      for (const id of [...sel]) if (!g.pieces.some(p => p.id === id)) sel.delete(id);
      const countLbl = h('b');
      const btn = h('button', { class: 'btn primary sm', onclick: () => createBatch(g, [...sel]) });
      const upd = () => {
        const m2 = g.pieces.filter(p => sel.has(p.id)).reduce((a, p) => a + p.area_m2, 0);
        countLbl.textContent = num(sel.size) + ' از ' + num(g.count) + ' · ' + num(m2, 1) + ' م²';
        btn.textContent = 'ساخت برنامه برش (' + num(sel.size) + ')';
        btn.disabled = !sel.size;
      };
      const rows = g.pieces.map(p => {
        const cb = h('input', { type: 'checkbox', checked: sel.has(p.id), onchange: e => { e.target.checked ? sel.add(p.id) : sel.delete(p.id); upd(); } });
        return h('tr', null,
          h('td', null, cb), h('td', null, h('b', { class: 'ltr' }, p.code), p.remake_of ? h('span', { class: 'badge red', style: { marginRight: '6px' } }, 'جایگزین') : null),
          h('td', null, h('span', { class: 'ltr' }, size(p.width_mm, p.height_mm))), h('td', null, p.customer_name),
          h('td', null, fa(p.order_no)), h('td', null, p.priority ? h('span', { class: 'badge amber' }, 'فوری') : null, ' ', dueLabel(p.due_date)));
      });
      const allCb = h('input', { type: 'checkbox', checked: sel.size === g.count, onchange: e => {
        if (e.target.checked) g.pieces.forEach(p => sel.add(p.id)); else sel.clear();
        rows.forEach((tr, i) => { tr.querySelector('input').checked = sel.has(g.pieces[i].id); });
        upd();
      } });
      upd();
      el.appendChild(h('div', { class: 'mat-group' },
        h('div', { class: 'mat-head' },
          h('span', { class: 'mat' }, fa(g.thickness) + ' میل ' + g.glass_type),
          h('span', { class: 'badge' }, num(g.count) + ' قطعه · ' + num(g.m2, 1) + ' م²'),
          g.urgent ? h('span', { class: 'badge amber' }, num(g.urgent) + ' فوری') : null,
          g.remakes ? h('span', { class: 'badge red' }, num(g.remakes) + ' جایگزین شکسته') : null,
          g.earliest_due ? h('span', { class: 'muted small' }, 'زودترین تحویل: ' + dueLabel(g.earliest_due)) : null,
          h('div', { class: 'spacer' }), countLbl, hasRole('office') ? btn : null),
        h('div', { class: 'mat-body tbl-wrap' }, h('table', { class: 'tbl' },
          h('thead', null, h('tr', null, h('th', null, allCb), ['کد', 'اندازه (س‌م)', 'مشتری', 'سفارش', 'تحویل'].map(t => h('th', null, t)))),
          h('tbody', null, rows)))));
    }
  }

  await load();
  return { el, refresh: load };
}
