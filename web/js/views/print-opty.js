// Send a cutting batch to Opty-Way without typing sizes.
// A USB 2D scanner on the cutting PC acts as a keyboard: scanning a QR here "types" the row(s)
// (sizes + Tab/Enter) into Opty-Way's order grid. Nothing is installed on the cutting PC.
import { api, h, clear, fa, go, qrSvg, toast, hasRole } from '../core.js';


export default async function printOpty({ params }) {
  const id = params[0];
  const r = await api('/api/cutting/batches/' + id + '/optyway');
  const s = r.settings;
  let idx = 0;
  const el = h('div');

  // Latin digits in Opty-Way's units: exactly what the scanner types
  const lat = mm => String(s.units === 'cm' ? Math.round(mm) / 10 : mm).replace('.', s.decimal_sep);
  function rowText(x) {
    return h('bdi', { dir: 'ltr' }, lat(x.w) + ' × ' + lat(x.h) + (x.qty > 1 ? '  ×' + x.qty : '') + (x.label ? '   ' + x.label : ''));
  }

  async function send() {
    try { const res = await api('/api/cutting/batches/' + id + '/optyway/send', { method: 'POST' }); toast('فایل نوشته شد: ' + res.path, 'success'); }
    catch (e) { toast(e.message, 'error'); }
  }

  // One QR at a time, big, for scanning straight off a phone or monitor.
  function screenMode() {
    clear(el);
    const box = h('div', { class: 'opty-one' });
    const draw = () => {
      clear(box);
      const c = r.codes[idx];
      box.append(
        h('div', { class: 'opty-count' }, fa(idx + 1) + ' از ' + fa(r.codes.length)),
        h('div', { class: 'opty-qr' }, qrSvg(c.payload, 300)),
        h('div', { class: 'opty-rows' }, c.rows.map(x => h('div', null, h('b', null, fa(x.n) + '. '), rowText(x)))),
        h('div', { class: 'row', style: { justifyContent: 'center', gap: '12px', marginTop: '12px' } },
          h('button', { class: 'btn', disabled: idx === 0, onclick: () => { idx--; draw(); } }, '→ قبلی'),
          h('button', { class: 'btn primary', disabled: idx >= r.codes.length - 1, onclick: () => { idx++; draw(); } }, 'بعدی ←')));
    };
    draw();
    el.append(toolbar(), h('div', { class: 'card', style: { maxWidth: '520px', margin: '16px auto' } }, help(), box));
  }

  function sheetMode() {
    clear(el);
    el.append(toolbar(),
      h('div', { class: 'sheet-print' },
        h('h1', null, 'ورود برنامه برش ' + fa(r.batch_no) + ' به دستگاه — ' + fa(r.thickness) + ' میل ' + r.glass_type),
        help(),
        h('div', { class: 'opty-grid' }, r.codes.map((c, i) => h('div', { class: 'opty-cell' },
          h('div', { class: 'opty-n' }, fa(i + 1)),
          qrSvg(c.payload, 130),
          h('div', { class: 'opty-txt' }, c.rows.map(x => h('div', null, rowText(x))))))),
        h('details', { class: 'no-print', style: { marginTop: '16px' } }, h('summary', null, 'فایل ورود سفارش (' + r.file_name + ')'),
          h('pre', { class: 'ltr', style: { fontSize: '12px', whiteSpace: 'pre-wrap' } }, r.file_preview))));
  }

  function help() {
    return h('ol', { class: 'opty-help' },
      h('li', null, 'در اپتی‌وی یک سفارش جدید باز کنید و روی اولین خانه «عرض» کلیک کنید.'),
      h('li', null, 'کد شماره ۱ را با اسکنر بخوانید؛ ردیف خودش تایپ می‌شود. بعد کد بعدی.'),
      h('li', null, 'ترتیب ستون‌ها و واحد (' + (s.units === 'cm' ? 'سانتی‌متر' : 'میلی‌متر') + ') در «تنظیمات ← دستگاه برش» قابل تغییر است.'));
  }

  function toolbar() {
    return h('div', { class: 'print-toolbar' }, h('b', null, 'ارسال به دستگاه برش · برنامه ' + fa(r.batch_no)),
      h('span', { class: 'muted small' }, fa(r.codes.length) + ' کد'),
      h('span', { class: 'badge', title: 'برای type-batch.bat روی لپ‌تاپ دفتر' }, 'شماره برای تایپ خودکار: ' + id),
      h('div', { class: 'spacer' }),
      h('button', { class: 'btn ghost', onclick: () => history.back() }, 'بازگشت'),
      h('button', { class: 'btn', onclick: screenMode }, '📱 یکی‌یکی روی صفحه'),
      h('button', { class: 'btn', onclick: sheetMode }, '▦ همه روی کاغذ'),
      h('a', { class: 'btn', href: '/api/cutting/batches/' + id + '/optyway/file', download: r.file_name }, '⬇ فایل'),
      s.file_dir ? h('button', { class: 'btn', onclick: send }, '📂 نوشتن در پوشه مشترک') : null,
      hasRole('admin') ? h('button', { class: 'btn ghost', onclick: () => go('#/settings') }, '⚙ تنظیم') : null,
      h('button', { class: 'btn primary', onclick: () => { sheetMode(); setTimeout(() => window.print(), 50); } }, '🖨 چاپ'));
  }

  if (!r.codes.length) { el.append(h('div', { class: 'card' }, 'این برنامه قطعه‌ای ندارد.')); return { el }; }
  if (window.matchMedia('(max-width: 700px)').matches) screenMode(); else sheetMode();
  return { el };
}
