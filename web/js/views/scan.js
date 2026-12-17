import { api, h, clear, num, fa, go, stages, stageName, STAGE_ICON, beep, toast, size, glassSpec, dueLabel, promptDialog,
  confirmDialog, toLatin, time } from '../core.js';
import { icon, STAGE_ICON_NAME } from '../icons.js';
import { cameraSupported, startCamera } from '../scanner.js';
import { routeChips } from './order.js';

const OUTBOX_KEY = 'fj_outbox_v1';
function readOutbox() { try { return JSON.parse(localStorage.getItem(OUTBOX_KEY) || '[]'); } catch (e) { return []; } }
function writeOutbox(items) { try { localStorage.setItem(OUTBOX_KEY, JSON.stringify(items)); } catch (e) { /* full */ } }

function stationPicker() {
  const el = h('div', null,
    h('div', { class: 'page-h' }, h('div', null, h('h1', null, 'ایستگاه اسکن'),
      h('div', { class: 'sub' }, 'ایستگاه خود را انتخاب کنید. این گوشی/کامپیوتر آن را به خاطر می‌سپارد.'))),
    h('div', { class: 'stations' }, stages().map(s => h('button', { class: 'station-btn', onclick: () => {
      try { localStorage.setItem('fj_station', s.code); } catch (e) { /* ignore */ }
      go('#/scan/' + s.code);
    } }, h('div', { class: 'ico' }, icon(STAGE_ICON_NAME[s.code] || 'scan', 28)), h('b', null, s.name), h('small', null, 'اسکن و ثبت انجام کار')))),
    h('div', { class: 'card', style: { marginTop: '16px' } },
      h('h3', null, 'راهنما'),
      h('ul', { class: 'muted', style: { margin: '8px 0 0', paddingRight: '18px' } },
        h('li', null, 'با اسکن هر برچسب، کار این ایستگاه برای آن قطعه ثبت می‌شود و قطعه به مرحله بعد می‌رود.'),
        h('li', null, 'اگر ایستگاه قبلی فراموش شده باشد، خودکار ثبت می‌شود.'),
        h('li', null, 'برای کوره از صفحه «کوره» استفاده کنید تا شمارش ورود/خروج و شکستگی خودکار انجام شود.'))));
  return { el };
}

export default async function scan({ params }) {
  let stage = params[0];
  if (!stage) {
    let saved = null;
    try { saved = localStorage.getItem('fj_station'); } catch (e) { /* ignore */ }
    if (saved && stages().some(s => s.code === saved) && !location.hash.includes('pick')) { go('#/scan/' + saved); return { el: h('div') }; }
    return stationPicker();
  }
  if (!stages().some(s => s.code === stage)) return stationPicker();

  const input = h('input', { type: 'text', autocomplete: 'off', autocapitalize: 'characters', spellcheck: false, enterkeyhint: 'go',
    placeholder: 'برچسب را اسکن کنید یا کد را بنویسید', 'data-scanner': '1' });
  const result = h('div', { class: 'scan-result idle' }, h('div', { class: 'res-icon' }, '⌁'), h('div', { class: 'res-msg' }, 'آماده اسکن'),
    h('div', { class: 'res-sub' }, 'اسکنر را روی QR برچسب بگیرید'));
  const statDone = h('b', null, '—'), statWait = h('b', null, '—'), statSession = h('b', null, '۰');
  const recent = h('div', { class: 'recent-scans' });
  const outboxBar = h('div', { class: 'outbox hidden' });
  const camBox = h('div');
  const actions = h('div', { class: 'row' });
  let session = 0;
  let lastPiece = null;
  let cam = null;
  let busy = false;
  let refocusTimer = null;

  async function loadStats() {
    try {
      const s = await api('/api/stations/' + stage);
      statDone.textContent = num(s.done_today);
      statWait.textContent = num(s.waiting);
    } catch (e) { /* offline */ }
  }

  function showResult(kind, icon, code, msg, sub, piece) {
    clear(result);
    result.className = 'scan-result ' + kind;
    result.append(h('div', { class: 'res-icon' }, icon));
    if (code) result.append(h('div', { class: 'res-code' }, code));
    result.append(h('div', { class: 'res-msg' }, msg));
    if (sub) result.append(h('div', { class: 'res-sub' }, sub));
    if (piece) {
      result.append(h('div', { class: 'res-sub', style: { marginTop: '8px', fontSize: '16px' } },
        h('b', null, piece.customer_name), ' · سفارش ' + fa(piece.order_no) + ' · ', h('span', { class: 'ltr' }, size(piece.width_mm, piece.height_mm)),
        ' · ' + glassSpec(piece)),
      h('div', { style: { marginTop: '10px', display: 'flex', justifyContent: 'center' } }, routeChips(piece.route, piece.current_stage, piece.status)));
    }
  }

  function addRecent(code, text, kind) {
    recent.prepend(h('div', { class: 'rs' }, h('span', { class: 'code' }, code), h('span', { style: { flex: 1 } }, text),
      h('span', { class: 'badge ' + (kind === 'error' ? 'red' : kind === 'already' ? 'amber' : kind === 'queued' ? 'gray' : 'green') },
        kind === 'error' ? 'خطا' : kind === 'already' ? 'تکراری' : kind === 'queued' ? 'در صف' : 'ثبت'),
      h('span', { class: 'muted small' }, time(new Date().toISOString()))));
    while (recent.children.length > 12) recent.lastChild.remove();
  }

  function renderActions() {
    clear(actions);
    if (!lastPiece) return;
    const p = lastPiece;
    actions.append(
      h('button', { class: 'btn', onclick: () => go('#/p/' + encodeURIComponent(p.code)) }, 'جزئیات ' + p.code),
      ['active', 'ready'].includes(p.status) ? h('button', { class: 'btn', style: { color: 'var(--red)' }, onclick: () => reportBroken(p) }, 'ثبت شکستگی') : null,
      p.status === 'active' || p.status === 'ready' ? h('button', { class: 'btn ghost', onclick: () => undo(p) }, '↶ بازگردانی') : null);
  }

  async function reportBroken(p) {
    const r = await promptDialog('ثبت شکستگی ' + p.code, [
      { name: 'reason', label: 'علت', options: ['شکستگی', 'ترک', 'لب‌پریدگی', 'خط و خش', 'اندازه اشتباه', 'حباب / ایراد شیشه'] },
    ], { ok: 'ثبت شکستگی' });
    if (!r) return refocus();
    try {
      const res = await api('/api/pieces/' + p.id + '/broken', { method: 'POST', body: { stage, reason: r.reason } });
      beep('warn');
      lastPiece = res.piece;
      showResult('error', '', p.code, 'شکستگی ثبت شد', res.remake ? 'قطعه جایگزین ' + res.remake.code + ' به صف برش اضافه شد' : '', res.piece);
      addRecent(p.code, 'شکستگی', 'error');
      renderActions(); loadStats();
    } catch (e) { toast(e.message, 'error'); }
    refocus();
  }

  async function undo(p) {
    if (!await confirmDialog('بازگردانی آخرین ثبت ' + p.code + '؟', 'آخرین مرحله ثبت‌شده برای این قطعه برداشته می‌شود.', { ok: 'بازگردانی' })) return refocus();
    try {
      const res = await api('/api/pieces/' + p.id + '/undo', { method: 'POST' });
      lastPiece = res.piece;
      showResult('already', '↶', p.code, 'بازگردانی شد — مرحله فعلی: ' + stageName(res.piece.current_stage), '', res.piece);
      renderActions(); loadStats();
    } catch (e) { toast(e.message, 'error'); }
    refocus();
  }

  async function submit(raw) {
    const code = toLatin(raw).trim();
    if (!code || busy) return;
    busy = true;
    input.value = '';
    try {
      const r = await api('/api/scan', { method: 'POST', body: { code, stage }, timeout: 8000 });
      const p = r.piece;
      lastPiece = p;
      if (r.result === 'already') {
        beep('warn');
        showResult('already', '↺', p.code, r.message, null, p);
        addRecent(p.code, r.message, 'already');
      } else {
        beep(r.result === 'ready' ? 'ready' : 'ok');
        session += 1; statSession.textContent = num(session);
        const sub = r.auto && r.auto.length ? 'ثبت خودکار مراحل جاافتاده: ' + r.auto.map(a => a.name).join('، ') : null;
        showResult(r.result === 'ready' ? 'ready' : 'ok', r.result === 'ready' ? '★' : '✓', p.code, r.message, sub, p);
        addRecent(p.code, r.message, 'ok');
      }
      if (r.station) { statDone.textContent = num(r.station.done_today); statWait.textContent = num(r.station.waiting); }
      renderActions();
    } catch (e) {
      if (e.status === 0) {
        const box = readOutbox(); box.push({ code, stage, at: new Date().toISOString() }); writeOutbox(box);
        beep('warn');
        showResult('already', '⇅', code, 'اینترنت/شبکه قطع است — اسکن ذخیره شد', 'بعد از وصل شدن خودکار ارسال می‌شود');
        addRecent(code, 'در صف ارسال', 'queued');
        renderOutbox();
      } else {
        beep('error');
        showResult('error', '✕', code, e.message);
        addRecent(code, e.message, 'error');
        lastPiece = null; renderActions();
      }
    } finally {
      busy = false;
      refocus();
    }
  }

  function renderOutbox() {
    const n = readOutbox().length;
    outboxBar.classList.toggle('hidden', !n);
    outboxBar.textContent = n ? '⇅ ' + num(n) + ' اسکن در انتظار ارسال (شبکه قطع بود)' : '';
  }

  let flushing = false;
  async function flushOutbox() {
    if (flushing) return;
    let box = readOutbox();
    if (!box.length) return;
    flushing = true;
    try {
      while (box.length) {
        const item = box[0];
        try {
          await api('/api/scan', { method: 'POST', body: { code: item.code, stage: item.stage }, timeout: 8000 });
        } catch (e) {
          if (e.status === 0) break; // still offline
          addRecent(item.code, 'ارسال صف: ' + e.message, 'error');
        }
        box.shift(); writeOutbox(box);
      }
    } finally {
      flushing = false;
      renderOutbox(); loadStats();
    }
  }

  function refocus() {
    clearTimeout(refocusTimer);
    refocusTimer = setTimeout(() => {
      if (!document.querySelector('.modal-back') && document.activeElement !== input && !(document.activeElement && document.activeElement.closest('.topsearch'))) {
        input.focus({ preventScroll: true });
      }
    }, 120);
  }

  async function toggleCamera(btn) {
    if (cam) { cam.stop(); cam = null; clear(camBox); btn.textContent = 'دوربین'; return; }
    try {
      cam = await startCamera(text => submit(text));
      camBox.appendChild(cam.el);
      btn.textContent = '✕ بستن دوربین';
    } catch (e) {
      toast('دسترسی به دوربین ممکن نشد', 'error');
    }
  }

  input.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); submit(input.value); } });
  input.addEventListener('blur', refocus);
  const onOnline = () => flushOutbox();
  window.addEventListener('fj:online', onOnline);
  const flushTimer = setInterval(flushOutbox, 15000);

  const camBtn = cameraSupported() ? h('button', { class: 'btn', onclick: e => toggleCamera(e.currentTarget) }, 'دوربین') : null;
  const el = h('div', { class: 'stack' },
    h('div', { class: 'scan-head' },
      h('span', { style: { display: 'inline-flex' } }, icon(STAGE_ICON_NAME[stage] || 'scan', 30)),
      h('div', { style: { flex: 1 } }, h('div', { class: 'muted small' }, 'ایستگاه'), h('div', { class: 'st-name' }, stageName(stage))),
      camBtn,
      h('button', { class: 'btn ghost kiosk-hide', onclick: () => go('#/scan?pick') }, 'تغییر ایستگاه')),
    stage === 'tempering' ? h('div', { class: 'outbox', style: { background: 'var(--brand-soft)', color: 'var(--brand)' } },
      'برای شمارش ورود و خروج کوره و ثبت خودکار شکستگی، از ', h('a', { href: '#/furnace' }, 'صفحه کوره'), ' استفاده کنید.') : null,
    outboxBar,
    h('div', { class: 'scan-input' }, input),
    camBox,
    result,
    actions,
    h('div', { class: 'scan-stats' },
      h('div', { class: 'card' }, statDone, h('span', { class: 'muted small' }, 'انجام‌شده امروز')),
      h('div', { class: 'card' }, statWait, h('span', { class: 'muted small' }, 'منتظر این ایستگاه')),
      h('div', { class: 'card' }, statSession, h('span', { class: 'muted small' }, 'اسکن شما'))),
    h('div', null, h('h3', { style: { marginBottom: '8px' } }, 'اسکن‌های اخیر'), recent));

  renderOutbox();
  loadStats();
  flushOutbox();
  return {
    el,
    mounted() { input.focus(); },
    refresh: loadStats,
    alwaysRefresh: true,
    destroy() { if (cam) cam.stop(); clearInterval(flushTimer); clearTimeout(refocusTimer); window.removeEventListener('fj:online', onOnline); },
  };
}
