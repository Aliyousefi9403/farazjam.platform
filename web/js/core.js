// Shared helpers: API calls, DOM builder, formatting (Persian/Jalali), toasts, sounds.

export const state = { user: null, meta: null, version: 0, demo: false };

// ---------------------------------------------------------------- API

export class ApiError extends Error {
  constructor(message, status, data) { super(message); this.status = status; this.data = data; }
}

export async function api(path, { method = 'GET', body, timeout = 20000 } = {}) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeout);
  let res;
  try {
    res = await fetch(path, {
      method,
      headers: { 'Content-Type': 'application/json', 'X-FJ-Client': '1' },
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'same-origin',
      signal: ctrl.signal,
    });
  } catch (e) {
    throw new ApiError('ارتباط با سرور برقرار نشد', 0);
  } finally {
    clearTimeout(timer);
  }
  let data = null;
  try { data = await res.json(); } catch (e) { /* not json */ }
  if (!res.ok) {
    if (res.status === 401 && path !== '/api/login') window.dispatchEvent(new Event('fj:logout'));
    throw new ApiError((data && data.error) || 'خطا (' + res.status + ')', res.status, data && data.data);
  }
  return data;
}

// ---------------------------------------------------------------- DOM

export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else if (k === 'html') el.innerHTML = v;
      else if (k in el && typeof v !== 'string') el[k] = v;
      else el.setAttribute(k, v === true ? '' : v);
    }
  }
  append(el, children);
  return el;
}

function append(el, children) {
  for (const c of children) {
    if (c === null || c === undefined || c === false) continue;
    if (Array.isArray(c)) append(el, c);
    else el.appendChild(c instanceof Node ? c : document.createTextNode(String(c)));
  }
}

export function svg(tag, attrs, ...children) {
  const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v !== undefined && v !== null) el.setAttribute(k, v);
  for (const c of children.flat()) if (c) el.appendChild(c instanceof Node ? c : document.createTextNode(String(c)));
  return el;
}

export function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }

// ---------------------------------------------------------------- numbers & text

const FA = '۰۱۲۳۴۵۶۷۸۹';
export function fa(v) { return String(v ?? '').replace(/\d/g, d => FA[d]); }
export function toLatin(s) {
  return String(s ?? '').replace(/[۰-۹]/g, d => '0123456789'['۰۱۲۳۴۵۶۷۸۹'.indexOf(d)])
    .replace(/[٠-٩]/g, d => '0123456789'['٠١٢٣٤٥٦٧٨٩'.indexOf(d)]).replace(/٫/g, '.');
}
export function num(v, digits = 0) {
  if (v === null || v === undefined || v === '') return '—';
  return Number(v).toLocaleString('fa-IR', { maximumFractionDigits: digits, minimumFractionDigits: 0 });
}
export function cm(mm) { // factory writes sizes in cm (e.g. 309.5)
  const v = Number(mm) / 10;
  return num(v, 1);
}
export function size(w, h) { return cm(w) + ' × ' + cm(h); }

// ---------------------------------------------------------------- Jalali calendar

export function g2j(gy, gm, gd) {
  const gdm = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
  const gy2 = gm > 2 ? gy + 1 : gy;
  let days = 355666 + 365 * gy + Math.floor((gy2 + 3) / 4) - Math.floor((gy2 + 99) / 100) +
    Math.floor((gy2 + 399) / 400) + gd + gdm[gm - 1];
  let jy = -1595 + 33 * Math.floor(days / 12053);
  days %= 12053;
  jy += 4 * Math.floor(days / 1461);
  days %= 1461;
  if (days > 365) { jy += Math.floor((days - 1) / 365); days = (days - 1) % 365; }
  const jm = days < 186 ? 1 + Math.floor(days / 31) : 7 + Math.floor((days - 186) / 30);
  const jd = 1 + (days < 186 ? days % 31 : (days - 186) % 30);
  return [jy, jm, jd];
}

export function j2g(jy, jm, jd) {
  jy += 1595;
  let days = -355668 + 365 * jy + Math.floor(jy / 33) * 8 + Math.floor(((jy % 33) + 3) / 4) + jd +
    (jm < 7 ? (jm - 1) * 31 : (jm - 7) * 30 + 186);
  let gy = 400 * Math.floor(days / 146097);
  days %= 146097;
  if (days > 36524) { gy += 100 * Math.floor(--days / 36524); days %= 36524; if (days >= 365) days++; }
  gy += 4 * Math.floor(days / 1461);
  days %= 1461;
  if (days > 365) { gy += Math.floor((days - 1) / 365); days = (days - 1) % 365; }
  let gd = days + 1;
  const leap = (gy % 4 === 0 && gy % 100 !== 0) || gy % 400 === 0;
  const ml = [0, 31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  let gm = 0;
  for (gm = 0; gm < 13 && gd > ml[gm]; gm++) gd -= ml[gm];
  return [gy, gm, gd];
}

const pad = n => String(n).padStart(2, '0');
export const JMONTHS = ['فروردین', 'اردیبهشت', 'خرداد', 'تیر', 'مرداد', 'شهریور', 'مهر', 'آبان', 'آذر', 'دی', 'بهمن', 'اسفند'];
export const JWEEK = ['یکشنبه', 'دوشنبه', 'سه‌شنبه', 'چهارشنبه', 'پنج‌شنبه', 'جمعه', 'شنبه'];

// 'YYYY-MM-DD' (gregorian) -> '۱۴۰۵/۰۹/۲۴'
export function jdate(iso) {
  if (!iso) return '—';
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  const [jy, jm, jd] = g2j(y, m, d);
  return fa(jy + '/' + pad(jm) + '/' + pad(jd));
}
export function jdateLong(iso) {
  if (!iso) return '—';
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  const [jy, jm, jd] = g2j(y, m, d);
  const wd = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
  return JWEEK[wd] + ' ' + fa(jd) + ' ' + JMONTHS[jm - 1] + ' ' + fa(jy);
}
// '1405/9/24' or '۱۴۰۵/۰۹/۲۴' -> '2026-12-15' (or null)
export function parseJalali(text) {
  const m = toLatin(text).trim().match(/^(\d{2,4})[\/\-.](\d{1,2})[\/\-.](\d{1,2})$/);
  if (!m) return null;
  let [jy, jm, jd] = [Number(m[1]), Number(m[2]), Number(m[3])];
  if (jy < 100) jy += 1400;
  if (jm < 1 || jm > 12 || jd < 1 || jd > 31 || (jm > 6 && jd > 30)) return null;
  const [gy, gm, gd] = j2g(jy, jm, jd);
  return gy + '-' + pad(gm) + '-' + pad(gd);
}

// Local (Tehran) date of a UTC timestamp, using the configured offset.
function tzOffset() { return (state.meta && state.meta.config.tz_offset_minutes) || 210; }
export function localParts(ts) {
  const d = new Date(new Date(ts).getTime() + tzOffset() * 60000);
  return { iso: d.toISOString().slice(0, 10), hm: pad(d.getUTCHours()) + ':' + pad(d.getUTCMinutes()) };
}
export function todayIso() { return localParts(new Date().toISOString()).iso; }
export function addDays(iso, n) {
  const d = new Date(iso + 'T00:00:00Z');
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
export function time(ts) { return ts ? fa(localParts(ts).hm) : '—'; }
export function when(ts) {
  if (!ts) return '—';
  const p = localParts(ts);
  const today = todayIso();
  if (p.iso === today) return 'امروز ' + fa(p.hm);
  if (p.iso === addDays(today, -1)) return 'دیروز ' + fa(p.hm);
  return jdate(p.iso) + ' ' + fa(p.hm);
}
export function ago(ts) {
  if (!ts) return '';
  const s = (Date.now() - new Date(ts).getTime()) / 1000;
  if (s < 60) return 'همین الان';
  if (s < 3600) return fa(Math.floor(s / 60)) + ' دقیقه پیش';
  if (s < 86400) return fa(Math.floor(s / 3600)) + ' ساعت پیش';
  return when(ts);
}
export function dueLabel(iso) {
  if (!iso) return 'بدون تاریخ';
  const t = todayIso();
  if (iso === t) return 'امروز';
  if (iso === addDays(t, 1)) return 'فردا';
  if (iso === addDays(t, -1)) return 'دیروز';
  return jdate(iso);
}

// ---------------------------------------------------------------- stages

export const STAGE_ICON = {
  cutting: '✂', edging: '◈', drilling: '◎', washing: '≋', tempering: '▲', qc: '✓', laminating: '≡', assembly: '⧉',
};
export function stageName(code) {
  const s = state.meta && ((state.meta.stages_all || state.meta.stages).find(x => x.code === code));
  return s ? s.name : code;
}
export function stages() { return state.meta ? state.meta.stages : []; }

export function glassSpec(p) {
  return fa(p.thickness) + ' میل ' + p.glass_type + (p.tempered ? ' سکوریت' : '');
}

// ---------------------------------------------------------------- feedback

let toastBox;
export function toast(message, kind = 'info', ms = 3200) {
  if (!toastBox) { toastBox = h('div', { class: 'toasts', 'aria-live': 'polite' }); document.body.appendChild(toastBox); }
  const t = h('div', { class: 'toast ' + kind }, message);
  toastBox.appendChild(t);
  requestAnimationFrame(() => t.classList.add('in'));
  setTimeout(() => { t.classList.remove('in'); setTimeout(() => t.remove(), 300); }, ms);
}

let audio;
export function beep(kind = 'ok') {
  try {
    audio = audio || new (window.AudioContext || window.webkitAudioContext)();
    const tones = { ok: [[880, 0.09]], ready: [[880, 0.08], [1320, 0.12]], warn: [[440, 0.15]], error: [[220, 0.18], [180, 0.25]] };
    let t = audio.currentTime;
    for (const [freq, dur] of tones[kind] || tones.ok) {
      const o = audio.createOscillator(); const g = audio.createGain();
      o.type = kind === 'error' ? 'square' : 'sine';
      o.frequency.value = freq; g.gain.setValueAtTime(0.18, t); g.gain.exponentialRampToValueAtTime(0.001, t + dur);
      o.connect(g); g.connect(audio.destination); o.start(t); o.stop(t + dur); t += dur + 0.03;
    }
  } catch (e) { /* no audio */ }
  if (navigator.vibrate) navigator.vibrate(kind === 'error' ? [80, 60, 80] : 40);
}

export function confirmDialog(title, text, { ok = 'تأیید', danger = false, body = null } = {}) {
  return new Promise(resolve => {
    const close = v => { back.remove(); resolve(v); };
    const back = h('div', { class: 'modal-back', onclick: e => { if (e.target === back) close(false); } },
      h('div', { class: 'modal' },
        h('h3', null, title),
        text ? h('p', { class: 'muted' }, text) : null,
        body,
        h('div', { class: 'modal-actions' },
          h('button', { class: 'btn ' + (danger ? 'danger' : 'primary'), onclick: () => close(true) }, ok),
          h('button', { class: 'btn ghost', onclick: () => close(false) }, 'انصراف'))));
    document.body.appendChild(back);
    back.querySelector('.btn').focus();
  });
}

export function promptDialog(title, fields, { ok = 'ثبت' } = {}) {
  // fields: [{name, label, type, value, options, required}]
  return new Promise(resolve => {
    const inputs = {};
    const form = h('form', { class: 'form', onsubmit: e => { e.preventDefault(); done(true); } },
      fields.map(f => {
        let input;
        if (f.options) {
          input = h('select', { name: f.name }, f.options.map(o => h('option', { value: o.value ?? o, selected: (o.value ?? o) === f.value }, o.label ?? o)));
        } else {
          input = h('input', { name: f.name, type: f.type || 'text', value: f.value ?? '', required: !!f.required,
            inputmode: f.inputmode, placeholder: f.placeholder || '', autocomplete: 'off' });
        }
        inputs[f.name] = input;
        return h('label', { class: 'field' }, h('span', null, f.label), input);
      }));
    const back = h('div', { class: 'modal-back' }, h('div', { class: 'modal' }, h('h3', null, title), form,
      h('div', { class: 'modal-actions' },
        h('button', { class: 'btn primary', onclick: () => form.requestSubmit() }, ok),
        h('button', { class: 'btn ghost', onclick: () => done(false) }, 'انصراف'))));
    function done(okd) {
      if (okd && !form.reportValidity()) return;
      back.remove();
      if (!okd) return resolve(null);
      const out = {};
      for (const [k, el] of Object.entries(inputs)) out[k] = toLatin(el.value);
      resolve(out);
    }
    document.body.appendChild(back);
    const first = form.querySelector('input,select');
    if (first) first.focus();
  });
}

// Small helpers for views
export function badge(text, kind = '') { return h('span', { class: 'badge ' + kind }, text); }
export function stateBadge(state, name) {
  const k = { new: 'gray', production: 'blue', ready: 'green', dispatched: 'teal', cancelled: 'red',
    active: 'blue', broken: 'red' }[state] || '';
  return badge(name, k);
}
export function progressBar(pct, kind = '') {
  return h('div', { class: 'progress ' + kind }, h('div', { style: { width: Math.max(0, Math.min(100, pct)) + '%' } }));
}
export function empty(text, icon = '◌') { return h('div', { class: 'empty' }, h('div', { class: 'empty-icon' }, icon), text); }
export function spinner() { return h('div', { class: 'spinner-wrap' }, h('div', { class: 'spinner' })); }
export function hasRole(min) {
  const rank = { floor: 1, office: 2, manager: 3, admin: 4 };
  return state.user && rank[state.user.role] >= rank[min];
}
export function go(hash) { if (location.hash !== hash) location.hash = hash; }

// QR code as an SVG element (uses vendor/qrcode.js global)
export function qrSvg(text, sizePx) {
  const qr = window.qrcode(0, 'M');
  qr.addData(text);
  qr.make();
  const n = qr.getModuleCount();
  let d = '';
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (qr.isDark(r, c)) d += 'M' + c + ' ' + r + 'h1v1h-1z';
  const el = svg('svg', { viewBox: '-1 -1 ' + (n + 2) + ' ' + (n + 2), width: sizePx, height: sizePx, 'shape-rendering': 'crispEdges', class: 'qr' },
    svg('rect', { x: -1, y: -1, width: n + 2, height: n + 2, fill: '#fff' }), svg('path', { d, fill: '#000' }));
  return el;
}
