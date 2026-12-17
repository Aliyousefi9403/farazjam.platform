import { api, h, clear, num, fa, go, size, svg, toast, confirmDialog, hasRole, when, empty, ago } from '../core.js';
import { icon } from '../icons.js';

export function sheetSvg(sheet, sw, sh) {
  const W = sw, H = sh;
  return svg('svg', { class: 'sheet-svg', viewBox: '0 0 ' + W + ' ' + H, preserveAspectRatio: 'xMidYMid meet' },
    svg('rect', { class: 'sheet', x: 0, y: 0, width: W, height: H, rx: 20 }),
    sheet.placements.map(p => {
      const fs = Math.max(40, Math.min(110, Math.min(p.w, p.h) / 4));
      return svg('g', null,
        svg('rect', { class: 'pc', x: p.x, y: p.y, width: p.w, height: p.h, rx: 6 }),
        Math.min(p.w, p.h) > 160 ? svg('text', { x: p.x + p.w / 2, y: p.y + p.h / 2, 'text-anchor': 'middle', 'dominant-baseline': 'middle', style: 'font-size:' + fs + 'px' }, p.code) : null);
    }),
    (sheet.leftovers || []).map(l => svg('rect', { class: 'left', x: l.x + 8, y: l.y + 8, width: Math.max(0, l.w - 16), height: Math.max(0, l.h - 16), rx: 10 })));
}

export default async function batch({ params, setTitle }) {
  const id = params[0];
  const el = h('div', { class: 'stack' });

  async function load() {
    const [b, plan] = await Promise.all([api('/api/cutting/batches/' + id), api('/api/cutting/batches/' + id + '/plan')]);
    setTitle('برنامه برش ' + fa(b.batch_no));
    render(b, plan);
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

  async function printLabels(b, sheet) {
    try {
      const r = await api('/api/print/batch/' + id, { method: 'POST', body: { sheet } });
      toast(num(r.count) + ' برچسب به ترتیب ورق در صف چاپ', 'success'); load();
    } catch (e) { toast(e.message, 'error'); }
  }

  // Labels grouped per sheet: a black header label "sheet k of N", then that sheet's pieces in cutting order.
  function sheetPrintCard(b, plan) {
    const byId = new Map(b.pieces.map(p => [p.id, p]));
    const JOB = { queued: ['در صف', 'amber'], done: ['چاپ شد', 'green'], failed: ['خطا', 'red'], cancelled: ['لغو', ''] };
    return h('div', { class: 'card' },
      h('div', { class: 'card-h' }, h('h3', null, 'برچسب‌ها، ورق به ورق'),
        h('button', { class: 'btn primary sm', onclick: () => printLabels(b, null) }, icon('printer', 16), 'چاپ همه به ترتیب ورق')),
      h('div', { class: 'muted small', style: { marginBottom: '6px' } },
        'برای هر ورق اول یک برچسب سیاه «ورق ۱ از N» چاپ می‌شود، بعد برچسب قطعه‌های همان ورق به ترتیب برش (ردیف بالا، از چپ به راست). چیدمان تخمینی است؛ اگر دستگاه جابه‌جا چید، از روی اندازهٔ درشت روی برچسب پیدا کنید.'),
      plan.sheets.map(s => h('div', { class: 'sheet-row' },
        h('div', { class: 'sn' }, s.sheet_no ? fa(s.sheet_no) : '!'),
        h('div', { style: { flex: 1, minWidth: '200px' } },
          h('b', null, s.sheet_no ? 'ورق ' + fa(s.sheet_no) + ' از ' + fa(plan.sheet_count) : 'بزرگ‌تر از ورق'),
          h('span', { class: 'muted small' }, ' · ' + num(s.pieces.length) + ' قطعه' + (s.yield_pct ? ' · بازده ' + num(s.yield_pct, 0) + '٪' : '')),
          h('div', { class: 'small', style: { color: 'var(--ink-2)', marginTop: '2px' } },
            s.pieces.map(pid => byId.get(pid)).filter(Boolean).map(p => size(p.width_mm, p.height_mm)).join('  ·  '))),
        h('button', { class: 'btn sm', onclick: () => printLabels(b, s.sheet_no) }, icon('printer', 15), 'چاپ این ورق'))),
      plan.jobs.length ? h('div', { class: 'row', style: { marginTop: '10px' } }, plan.jobs.slice(0, 5).map(j =>
        h('span', { class: 'badge ' + (JOB[j.status] || ['', ''])[1], title: j.title }, fa(j.count) + ' برچسب · ' + (JOB[j.status] || [j.status])[0] + ' · ' + ago(j.done_at || j.created_at)))) : null);
  }

  function render(b, plan) {
    clear(el);
    const est = b.estimate;
    const statusBadge = { planned: h('span', { class: 'badge blue' }, 'آماده برش'), cut: h('span', { class: 'badge green' }, 'برش خورده ' + when(b.cut_at)),
      cancelled: h('span', { class: 'badge red' }, 'لغو شده') }[b.status];
    el.appendChild(h('div', { class: 'card' },
      h('div', { class: 'row between' },
        h('div', null, h('div', { class: 'row' }, h('h1', null, 'برنامه برش ' + fa(b.batch_no)), statusBadge),
          h('div', { style: { fontSize: '18px', fontWeight: 700 } }, fa(b.thickness) + ' میل ' + b.glass_type)),
        h('div', { class: 'row' },
          h('button', { class: 'btn primary', onclick: () => go('#/print/opty/' + id) }, icon('cutting', 17), 'ارسال به دستگاه برش'),
          h('button', { class: 'btn', onclick: () => go('#/print/cutting/' + id) }, icon('orders', 17), 'لیست برش برای اپراتور'),
          h('a', { class: 'btn ghost', href: '/api/cutting/batches/' + id + '/csv', download: '' }, 'CSV'),
          b.status === 'planned' ? h('button', { class: 'btn dark', onclick: () => markCut(b) }, icon('ready', 17), 'برش انجام شد') : null,
          b.status === 'planned' && hasRole('office') ? h('button', { class: 'btn ghost', style: { color: 'var(--red)' }, onclick: () => cancel(b) }, 'لغو') : null)),
      h('div', { class: 'grid g4', style: { marginTop: '14px' } },
        h('div', null, h('div', { class: 'muted small' }, 'قطعه'), h('b', { style: { fontSize: '22px' } }, num(b.pieces.length))),
        h('div', null, h('div', { class: 'muted small' }, 'متراژ'), h('b', { style: { fontSize: '22px' } }, num(b.m2, 1) + ' م²')),
        h('div', null, h('div', { class: 'muted small' }, 'شیت لازم (تخمین)'), h('b', { style: { fontSize: '22px' } }, num(est.count) + ' شیت')),
        h('div', null, h('div', { class: 'muted small' }, 'بازده تخمینی'), h('b', { style: { fontSize: '22px' } }, num(est.yield_pct, 0) + '٪')))));

    if (b.status !== 'cancelled' && plan.sheets.length) el.appendChild(sheetPrintCard(b, plan));

    if (b.fill && b.fill.pieces.length && b.status === 'planned') {
      el.appendChild(h('div', { class: 'card', style: { borderColor: 'var(--brand)', background: 'var(--brand-soft)' } },
        h('div', { class: 'card-h' }, h('h3', null, 'جای خالی روی شیت‌ها: ' + num(b.fill.pieces.length) + ' قطعه دیگر بدون شیت اضافه جا می‌شود'),
          hasRole('office') ? h('button', { class: 'btn primary sm', onclick: async () => {
            try {
              await api('/api/cutting/batches/' + id + '/add', { method: 'POST', body: { piece_ids: b.fill.pieces.map(p => p.id) } });
              toast('اضافه شد — بازده ' + num(b.fill.yield_after, 0) + '٪', 'success'); load();
            } catch (e) { toast(e.message, 'error'); }
          } }, 'افزودن همه') : null),
        h('div', { class: 'muted small', style: { marginBottom: '8px' } }, 'بازده از ' + num(b.fill.yield_before, 0) + '٪ به ' + num(b.fill.yield_after, 0) + '٪ می‌رسد، با همان ' + num(b.fill.sheets) + ' شیت.'),
        h('div', { class: 'stage-chips' }, b.fill.pieces.map(p => h('span', { class: 'chip' }, h('b', { class: 'ltr' }, p.code), ' ', h('span', { class: 'ltr' }, size(p.width_mm, p.height_mm)), ' · ' + p.customer_name)))));
    }
    const leftovers = est.sheets.reduce((a, s) => a.concat(s.leftovers || []), []);
    if (leftovers.length && b.status !== 'cancelled') {
      el.appendChild(h('div', { class: 'card' }, h('h3', null, 'ته‌برش‌های قابل نگهداری بعد از این برش'),
        h('p', { class: 'muted small' }, 'این تکه‌ها (کادر سبز در نقشه) بزرگ‌تر از ۳۰×۳۰ هستند. بعد از برش با دکمه «ثبت ته‌برش» در قفسه ثبت کنید تا برای سفارش‌های بعدی پیشنهاد شوند.'),
        h('div', { class: 'stage-chips' }, leftovers.map(l => h('span', { class: 'chip ltr' }, size(Math.max(l.w, l.h), Math.min(l.w, l.h))))),
        h('button', { class: 'btn sm', style: { marginTop: '10px' }, onclick: () => go('#/offcuts') }, 'ثبت ته‌برش')));
    }
    if (b.offcut_suggestions.length && b.status === 'planned') {
      el.appendChild(h('div', { class: 'card', style: { borderColor: 'var(--green)' } },
        h('h3', null, 'این قطعه‌ها را می‌شود از ته‌برش‌های موجود برید'),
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
