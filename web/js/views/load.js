import { api, h, clear, num, fa, go, size, glassSpec, toast, beep, confirmDialog, when, toLatin, empty } from '../core.js';
import { pieceTile } from './order.js';

export default async function loadView({ params, setTitle }) {
  const id = params[0];
  const el = h('div', { class: 'stack' });
  const input = h('input', { type: 'text', autocomplete: 'off', spellcheck: false, 'data-scanner': '1', enterkeyhint: 'go' });
  const msg = h('div', { class: 'scan-result idle', style: { padding: '14px' } }, h('div', { class: 'res-msg' }, 'آماده اسکن'));
  const body = h('div', { class: 'stack' });
  let data = null;
  let busy = false;

  function flash(kind, text) {
    clear(msg); msg.className = 'scan-result ' + kind; msg.style.padding = '14px';
    msg.append(h('div', { class: 'res-msg' }, text));
  }

  async function load() {
    data = await api('/api/furnace/loads/' + id);
    setTitle('بار کوره ' + fa(data.load_no));
    render();
  }

  async function act(path, payload) {
    const r = await api('/api/furnace/loads/' + id + '/' + path, { method: 'POST', body: payload || {} });
    data = r.load;
    render();
    return r;
  }

  async function onScan() {
    const code = toLatin(input.value).trim();
    input.value = '';
    if (!code || busy || !data) return;
    busy = true;
    try {
      const r = await act(data.status === 'loading' ? 'add' : 'unload', { code });
      beep(r.result === 'already' ? 'warn' : 'ok');
      flash(r.result === 'already' ? 'already' : 'ok', r.message + (r.auto && r.auto.length ? ' — ثبت خودکار: ' + r.auto.map(a => a.name).join('، ') : ''));
    } catch (e) {
      beep('error');
      flash('error', e.message);
    } finally {
      busy = false;
      input.focus();
    }
  }

  async function fire() {
    if (!await confirmDialog('بار ' + fa(data.load_no) + ' وارد کوره شد؟', num(data.pieces.length) + ' قطعه · ' + num(data.m2, 1) + ' م²', { ok: 'شروع پخت' })) return;
    try { await act('fire'); toast('بار در کوره است — بعد از خروج، قطعه‌ها را اسکن کنید', 'success'); } catch (e) { toast(e.message, 'error'); }
  }

  async function close() {
    try {
      const r = await act('close', { confirm: false });
      if (r.closed) { toast('بار بسته شد', 'success'); return; }
      const list = h('div', { class: 'pieces-grid' }, r.missing.map(p => h('div', { class: 'pc broken' }, h('div', { class: 'code' }, p.code),
        h('div', { class: 'small' }, p.customer_name))));
      const ok = await confirmDialog(num(r.missing.length) + ' قطعه خارج نشده است', 'این قطعه‌ها شکسته ثبت می‌شوند و جایگزین آن‌ها خودکار به صف برش اضافه می‌شود. اگر قطعه سالم است، اول آن را اسکن کنید.',
        { ok: 'ثبت شکستگی و بستن بار', danger: true, body: list });
      if (!ok) return;
      const r2 = await act('close', { confirm: true });
      beep('warn');
      toast('بار بسته شد — ' + num(r2.broken) + ' شکستگی ثبت شد', 'success', 5000);
    } catch (e) { toast(e.message, 'error'); }
  }

  async function remove(p) {
    try { await act('remove', { piece_id: p.id }); } catch (e) { toast(e.message, 'error'); }
  }

  function render() {
    const d = data;
    clear(body);
    const inCount = d.pieces.filter(p => p.load_state === 'in').length;
    const outCount = d.pieces.filter(p => p.load_state === 'out').length;
    const broken = d.pieces.filter(p => p.load_state === 'broken').length;
    const phase = d.status;
    input.placeholder = phase === 'loading' ? 'اسکن قطعه‌ها قبل از ورود به کوره' : 'اسکن قطعه‌ها بعد از خروج از کوره';

    body.append(
      h('div', { class: 'card' },
        h('div', { class: 'row between' },
          h('div', null, h('div', { class: 'row' }, h('h1', null, 'بار کوره ' + fa(d.load_no)),
            h('span', { class: 'load-state ' + phase }, { loading: '① بارگذاری', firing: '② تخلیه', closed: 'بسته' }[phase])),
          h('div', { class: 'muted small' }, 'شروع ' + when(d.started_at) + (d.fired_at ? ' · ورود به کوره ' + when(d.fired_at) : '') + (d.closed_at ? ' · بسته ' + when(d.closed_at) : ''))),
          h('div', { class: 'row' },
            phase === 'loading' ? h('button', { class: 'btn primary lg', onclick: fire, disabled: !d.pieces.length }, '🔥 ورود به کوره') : null,
            phase === 'firing' ? h('button', { class: 'btn primary lg', onclick: close }, '✓ پایان و بستن بار') : null)),
        h('div', { class: 'counter', style: { marginTop: '14px' } },
          h('div', null, h('b', null, num(d.pieces.length)), h('span', { class: 'muted small' }, 'وارد شده')),
          h('div', null, h('b', null, num(outCount)), h('span', { class: 'muted small' }, 'خارج شده')),
          phase !== 'loading' ? h('div', { class: inCount && phase === 'firing' ? 'miss' : '' }, h('b', null, num(phase === 'closed' ? broken : inCount)),
            h('span', { class: 'muted small' }, phase === 'closed' ? 'شکسته' : 'هنوز خارج نشده')) : null,
          h('div', null, h('b', null, num(d.m2, 1)), h('span', { class: 'muted small' }, 'متر مربع')))),
      phase !== 'closed' ? h('div', { class: 'stack' }, h('div', { class: 'scan-input' }, input), msg) : null,
      h('div', { class: 'card' }, h('h3', { style: { marginBottom: '10px' } }, 'قطعه‌های این بار'),
        d.pieces.length ? h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
          h('thead', null, h('tr', null, ['کد', 'اندازه', 'شیشه', 'مشتری', 'وضعیت', ''].map(t => h('th', null, t)))),
          h('tbody', null, d.pieces.map(p => h('tr', null,
            h('td', null, h('a', { href: '#/p/' + encodeURIComponent(p.code), class: 'ltr' }, h('b', null, p.code))),
            h('td', null, h('span', { class: 'ltr' }, size(p.width_mm, p.height_mm))), h('td', { class: 'small' }, glassSpec(p)),
            h('td', null, p.customer_name),
            h('td', null, { in: h('span', { class: 'badge ' + (phase === 'firing' ? 'amber' : 'blue') }, phase === 'firing' ? 'در کوره' : 'آماده ورود'),
              out: h('span', { class: 'badge green' }, 'خارج شد ✓'), broken: h('span', { class: 'badge red' }, 'شکسته') }[p.load_state]),
            h('td', null, phase === 'loading' ? h('button', { class: 'btn ghost sm', onclick: () => remove(p) }, 'برداشتن') : null)))))) : empty('هنوز قطعه‌ای اسکن نشده', '🔥')),
      phase === 'loading' && d.waiting.length ? h('div', { class: 'card' },
        h('h3', { style: { marginBottom: '10px' } }, 'منتظر کوره (' + num(d.waiting.length) + ')'),
        h('div', { class: 'pieces-grid' }, d.waiting.slice(0, 60).map(pieceTile))) : null);
    if (phase !== 'closed') setTimeout(() => { if (!document.querySelector('.modal-back')) input.focus(); }, 50);
  }

  input.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); onScan(); } });
  el.appendChild(body);
  await load();
  return { el, refresh: load, alwaysRefresh: false };
}
