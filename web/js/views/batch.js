import { api, h, clear, num, fa, go, size, svg, toast, confirmDialog, hasRole, when, empty } from '../core.js';

export function sheetSvg(sheet, sw, sh) {
  const W = sw, H = sh;
  return svg('svg', { class: 'sheet-svg', viewBox: '0 0 ' + W + ' ' + H, preserveAspectRatio: 'xMidYMid meet' },
    svg('rect', { class: 'sheet', x: 0, y: 0, width: W, height: H, rx: 20 }),
    sheet.placements.map(p => {
      const fs = Math.max(40, Math.min(110, Math.min(p.w, p.h) / 4));
      return svg('g', null,
        svg('rect', { class: 'pc', x: p.x, y: p.y, width: p.w, height: p.h, rx: 6 }),
        Math.min(p.w, p.h) > 160 ? svg('text', { x: p.x + p.w / 2, y: p.y + p.h / 2, 'text-anchor': 'middle', 'dominant-baseline': 'middle', style: 'font-size:' + fs + 'px' }, p.code) : null);
    }));
}

export default async function batch({ params, setTitle }) {
  const id = params[0];
  const el = h('div', { class: 'stack' });

  async function load() {
    const b = await api('/api/cutting/batches/' + id);
    setTitle('برنامه برش ' + fa(b.batch_no));
    render(b);
  }

  async function markCut(b) {
    const broken = new Set();
    const list = h('div', { class: 'pieces-grid', style: { maxHeight: '40vh', overflow: 'auto' } },
      b.pieces.filter(p => p.status === 'active' && p.current_stage === 'cutting').map(p => {
        const tile = h('div', { class: 'pc', onclick: () => {
          if (broken.has(p.id)) broken.delete(p.id); else broken.add(p.id);
          tile.classList.toggle('broken', broken.has(p.id));
        } }, h('div', { class: 'code' }, p.code), h('div', { class: 'small ltr' }, size(p.width_mm, p.height_mm)));
        return tile;
      }));
    const ok = await confirmDialog('برش برنامه ' + fa(b.batch_no) + ' انجام شد؟',
      'اگر قطعه‌ای هنگام برش شکست، روی آن بزنید تا قرمز شود؛ جایگزین آن خودکار به صف برش برمی‌گردد.', { ok: 'ثبت برش', body: list });
    if (!ok) return;
    try {
      const r = await api('/api/cutting/batches/' + id + '/cut', { method: 'POST', body: { broken_ids: [...broken] } });
      toast('برش ثبت شد: ' + num(r.done) + ' قطعه' + (r.broken ? ' · ' + num(r.broken) + ' شکسته' : ''), 'success');
      load();
    } catch (e) { toast(e.message, 'error'); }
  }

  async function cancel(b) {
    if (!await confirmDialog('لغو برنامه برش ' + fa(b.batch_no) + '؟', 'قطعه‌ها به صف برش برمی‌گردند.', { ok: 'لغو برنامه', danger: true })) return;
    try { await api('/api/cutting/batches/' + id + '/cancel', { method: 'POST' }); toast('لغو شد'); go('#/cutting'); } catch (e) { toast(e.message, 'error'); }
  }

  function render(b) {
    clear(el);
    const est = b.estimate;
    const statusBadge = { planned: h('span', { class: 'badge blue' }, 'آماده برش'), cut: h('span', { class: 'badge green' }, 'برش خورده ' + when(b.cut_at)),
      cancelled: h('span', { class: 'badge red' }, 'لغو شده') }[b.status];
    el.appendChild(h('div', { class: 'card' },
      h('div', { class: 'row between' },
        h('div', null, h('div', { class: 'row' }, h('h1', null, 'برنامه برش ' + fa(b.batch_no)), statusBadge),
          h('div', { style: { fontSize: '18px', fontWeight: 700 } }, fa(b.thickness) + ' میل ' + b.glass_type)),
        h('div', { class: 'row' },
          h('button', { class: 'btn', onclick: () => go('#/print/cutting/' + id) }, '🖨 لیست برش برای اپراتور'),
          h('button', { class: 'btn', onclick: () => go('#/print/labels?batch=' + id) }, '🏷 چاپ برچسب‌ها'),
          h('a', { class: 'btn ghost', href: '/api/cutting/batches/' + id + '/csv', download: '' }, 'CSV'),
          b.status === 'planned' ? h('button', { class: 'btn primary', onclick: () => markCut(b) }, '✓ برش انجام شد') : null,
          b.status === 'planned' && hasRole('office') ? h('button', { class: 'btn ghost', style: { color: 'var(--red)' }, onclick: () => cancel(b) }, 'لغو') : null)),
      h('div', { class: 'grid g4', style: { marginTop: '14px' } },
        h('div', null, h('div', { class: 'muted small' }, 'قطعه'), h('b', { style: { fontSize: '22px' } }, num(b.pieces.length))),
        h('div', null, h('div', { class: 'muted small' }, 'متراژ'), h('b', { style: { fontSize: '22px' } }, num(b.m2, 1) + ' م²')),
        h('div', null, h('div', { class: 'muted small' }, 'شیت لازم (تخمین)'), h('b', { style: { fontSize: '22px' } }, num(est.count) + ' شیت')),
        h('div', null, h('div', { class: 'muted small' }, 'بازده تخمینی'), h('b', { style: { fontSize: '22px' } }, num(est.yield_pct, 0) + '٪')))));

    if (b.offcut_suggestions.length && b.status === 'planned') {
      el.appendChild(h('div', { class: 'card', style: { borderColor: 'var(--green)' } },
        h('h3', null, '♻ این قطعه‌ها را می‌شود از ته‌برش‌های موجود برید'),
        h('div', { class: 'feed', style: { marginTop: '8px' } }, b.offcut_suggestions.map(s => h('div', { class: 'feed-item' },
          h('b', { class: 'ltr' }, s.piece_code), h('span', { style: { flex: 1 } }, ' ← ته‌برش ' + s.offcut.code + ' (', h('span', { class: 'ltr' }, size(s.offcut.width_mm, s.offcut.height_mm)), ') قفسه ' + (s.offcut.rack || '—')),
          h('span', { class: 'badge green' }, 'استفاده ' + fa(s.use_pct) + '٪'))))));
    }

    el.appendChild(h('div', { class: 'card' },
      h('div', { class: 'card-h' }, h('h3', null, 'لیست اندازه‌ها (همان چیزی که در دستگاه وارد می‌شود)')),
      h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
        h('thead', null, h('tr', null, ['#', 'عرض (س‌م)', 'ارتفاع (س‌م)', 'تعداد', 'کدها', 'مشتری'].map(t => h('th', null, t)))),
        h('tbody', null, b.sizes.map((s, i) => h('tr', null, h('td', null, fa(i + 1)),
          h('td', null, h('b', { style: { fontSize: '17px' } }, num(s.w / 10, 1))), h('td', null, h('b', { style: { fontSize: '17px' } }, num(s.h / 10, 1))),
          h('td', null, h('b', null, fa(s.qty))), h('td', { class: 'ltr small' }, s.codes.join(' ')), h('td', { class: 'small' }, s.customers.join('، ')))))))));

    el.appendChild(h('div', { class: 'card' },
      h('div', { class: 'card-h' }, h('h3', null, 'چیدمان تخمینی روی شیت'),
        h('span', { class: 'muted small' }, 'شیت ' + num(est.sheet_w / 10, 1) + ' × ' + num(est.sheet_h / 10, 1) + ' — بهینه‌سازی نهایی با نرم‌افزار دستگاه')),
      est.oversize && est.oversize.length ? h('div', { class: 'outbox', style: { marginBottom: '10px' } }, 'بزرگ‌تر از شیت: ' + est.oversize.map(p => p.code).join('، ')) : null,
      est.sheets.length ? h('div', { class: 'sheets' }, est.sheets.map((s, i) => h('div', null,
        h('div', { class: 'row between small', style: { marginBottom: '4px' } }, h('b', null, 'شیت ' + fa(i + 1)), h('span', { class: 'muted' }, 'بازده ' + num(s.yield_pct, 0) + '٪')),
        sheetSvg(s, est.sheet_w, est.sheet_h)))) : empty('قطعه فعالی نمانده')));
  }

  await load();
  return { el, refresh: load };
}
