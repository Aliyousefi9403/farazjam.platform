import { api, h, clear, num, fa, jdate, parseJalali, todayIso, addDays, toLatin, toast, go, state } from '../core.js';
import { icon } from '../icons.js';

const THICK = [3, 4, 5, 6, 8, 10, 12, 15, 19];
const SPACERS = [6, 8, 10, 12, 14, 16, 18, 20];

function glassTypes() { return state.meta.glass_types.map(g => g.name); }

function cmToMm(v) {
  const n = parseFloat(toLatin(v).replace(',', '.'));
  return isFinite(n) ? Math.round(n * 10) : NaN;
}

function select(options, value, attrs = {}) {
  return h('select', attrs, options.map(o => h('option', { value: o, selected: String(o) === String(value) }, typeof o === 'number' ? fa(o) : o)));
}

// One editable order line. Sizes are typed in centimetres like on the paper slips.
function lineEditor(init, onChange, onRemove) {
  const d = Object.assign({ kind: 'single', qty: 1, w: '', hgt: '', a_thickness: 10, a_type: 'سوپرکلیر', a_tempered: true,
    b_thickness: 6, b_type: 'سوپرکلیر', b_tempered: true, spacer_mm: 12, edging: true, holes: 0, notes: '' }, init);
  const types = glassTypes();
  if (!types.includes(d.a_type)) d.a_type = types[0];
  if (!types.includes(d.b_type)) d.b_type = types[0];
  const el = h('div', { class: 'line-ed' });
  const no = h('span', { class: 'line-no' });

  function build() {
    clear(el);
    const kindSeg = h('div', { class: 'seg' },
      h('button', { type: 'button', class: d.kind === 'single' ? 'on' : '', onclick: () => { d.kind = 'single'; build(); onChange(); } }, 'تک‌جداره'),
      h('button', { type: 'button', class: d.kind === 'double' ? 'on' : '', onclick: () => { d.kind = 'double'; build(); onChange(); } }, 'دوجداره'),
      h('button', { type: 'button', class: d.kind === 'laminated' ? 'on' : '', onclick: () => { d.kind = 'laminated'; build(); onChange(); } }, 'لمینت'));
    const inp = (key, attrs = {}) => h('input', Object.assign({ type: 'text', inputmode: 'decimal', value: d[key] ?? '', autocomplete: 'off',
      oninput: e => { d[key] = e.target.value; onChange(); } }, attrs));
    const sel = (key, opts, attrs = {}) => select(opts, d[key], Object.assign({ onchange: e => { d[key] = isNaN(+e.target.value) ? e.target.value : +e.target.value; onChange(); } }, attrs));
    const chk = (key, label) => h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: !!d[key], onchange: e => { d[key] = e.target.checked; onChange(); } }), label);
    const pane = (p, title) => h('div', { class: 'pane-box' }, h('b', null, title),
      h('div', { class: 'grid g3', style: { marginTop: '6px' } },
        h('label', { class: 'field' }, h('span', null, 'ضخامت (میل)'), sel(p + '_thickness', THICK)),
        h('label', { class: 'field' }, h('span', null, 'نوع شیشه'), sel(p + '_type', types)),
        h('div', { class: 'field' }, h('span', null, ' '), chk(p + '_tempered', 'سکوریت'))));
    el.append(no,
      onRemove ? h('button', { type: 'button', class: 'btn ghost sm rm', onclick: onRemove, title: 'حذف ردیف' }, '✕') : null,
      h('div', { class: 'row', style: { marginBottom: '10px' } }, kindSeg),
      h('div', { class: 'grid g4' },
        h('label', { class: 'field' }, h('span', null, 'عرض (سانتی‌متر)'), inp('w', { placeholder: 'مثلاً ۳۰۹٫۵', required: true })),
        h('label', { class: 'field' }, h('span', null, 'ارتفاع (سانتی‌متر)'), inp('hgt', { placeholder: 'مثلاً ۲۱۸', required: true })),
        h('label', { class: 'field' }, h('span', null, 'تعداد'), inp('qty', { inputmode: 'numeric' })),
        h('label', { class: 'field' }, h('span', null, 'سوراخ (عدد)'), inp('holes', { inputmode: 'numeric' }))),
      d.kind === 'single'
        ? h('div', { class: 'grid g4', style: { marginTop: '10px' } },
          h('label', { class: 'field' }, h('span', null, 'ضخامت (میل)'), sel('a_thickness', THICK)),
          h('label', { class: 'field' }, h('span', null, 'نوع شیشه'), sel('a_type', types)),
          h('div', { class: 'field' }, h('span', null, ' '), chk('a_tempered', 'سکوریت')),
          h('div', { class: 'field' }, h('span', null, ' '), chk('edging', 'ابزار / سنگ‌زنی')))
        : h('div', { class: 'grid', style: { marginTop: '10px', gap: '10px' } },
          pane('a', d.kind === 'laminated' ? 'لایه اول (A)' : 'شیشه رو (A)'), pane('b', d.kind === 'laminated' ? 'لایه دوم (B)' : 'شیشه پشت (B)'),
          h('div', { class: 'grid g3' },
            d.kind === 'double' ? h('label', { class: 'field' }, h('span', null, 'اسپیسر (میل)'), sel('spacer_mm', SPACERS)) : null,
            h('div', { class: 'field' }, h('span', null, ' '), chk('edging', 'ابزار / سنگ‌زنی')))),
      h('label', { class: 'field', style: { marginTop: '10px' } }, h('span', null, 'توضیحات ردیف'),
        h('input', { type: 'text', value: d.notes || '', placeholder: 'اختیاری', oninput: e => { d.notes = e.target.value; } })));
  }
  build();
  return {
    el, d,
    setNo(n) { no.textContent = 'ردیف ' + fa(n); },
    payload() {
      const out = { kind: d.kind, qty: toLatin(d.qty), width_mm: cmToMm(d.w), height_mm: cmToMm(d.hgt), a_thickness: d.a_thickness,
        a_type: d.a_type, a_tempered: d.a_tempered, edging: d.edging, holes: toLatin(d.holes) || 0, notes: d.notes };
      if (d.kind !== 'single') Object.assign(out, { b_thickness: d.b_thickness, b_type: d.b_type, b_tempered: d.b_tempered });
      if (d.kind === 'double') out.spacer_mm = d.spacer_mm;
      return out;
    },
  };
}

export default async function orderNew() {
  const custs = await api('/api/customers?limit=200');
  const dl = h('datalist', { id: 'cust-list' }, custs.items.map(c => h('option', { value: c.name }, c.phone || '')));
  const name = h('input', { type: 'text', list: 'cust-list', required: true, placeholder: 'نام مشتری یا شرکت', autocomplete: 'off',
    oninput: () => { const c = custs.items.find(x => x.name === name.value); if (c && c.phone && !phone.value) phone.value = c.phone; } });
  const phone = h('input', { type: 'tel', inputmode: 'tel', dir: 'ltr', placeholder: '0912…' });
  const due = h('input', { type: 'text', inputmode: 'numeric', dir: 'ltr', placeholder: '1405/09/30', oninput: showDue });
  const dueInfo = h('span', { class: 'muted small' });
  const prio = h('input', { type: 'checkbox', onchange: () => update() });
  const notes = h('textarea', { rows: 2, placeholder: 'توضیحات سفارش (اختیاری)' });
  const lines = [];
  const linesBox = h('div', { class: 'lines-editor' });
  const summary = h('div', { class: 'row', style: { fontWeight: 700 } });
  const submitBtn = h('button', { class: 'btn primary lg', type: 'submit' }, 'ثبت سفارش و صدور قطعه‌ها');

  function showDue() {
    const iso = parseJalali(due.value);
    dueInfo.textContent = due.value ? (iso ? '✓ ' + jdate(iso) : 'تاریخ نامعتبر — مثل ۱۴۰۵/۰۹/۳۰') : '';
    dueInfo.style.color = due.value && !iso ? 'var(--red)' : '';
  }
  function setDueDays(n) { due.value = toLatin(jdate(addDays(todayIso(), n))); showDue(); }

  function update() {
    lines.forEach((l, i) => l.setNo(i + 1));
    let units = 0, pieces = 0, m2 = 0;
    for (const l of lines) {
      const p = l.payload(); const q = parseInt(p.qty) || 0;
      const panes = p.kind === 'single' ? 1 : 2;
      units += q; pieces += q * panes;
      if (p.width_mm && p.height_mm) m2 += q * panes * p.width_mm * p.height_mm / 1e6;
    }
    clear(summary).append(h('span', null, num(lines.length) + ' ردیف'), h('span', { class: 'muted' }, '·'),
      h('span', null, num(units) + ' عدد'), h('span', { class: 'muted' }, '·'), h('span', null, num(pieces) + ' قطعه شیشه'),
      h('span', { class: 'muted' }, '·'), h('span', null, num(m2, 2) + ' متر مربع'));
    clearTimeout(etaTimer); etaTimer = setTimeout(estimate, 500);
  }

  // Live delivery estimate from real station speeds and what is already waiting in the line.
  const etaBox = h('div', { class: 'eta hidden' });
  let etaTimer = null, etaSeq = 0;
  async function estimate() {
    const payload = lines.map(l => l.payload()).filter(p => p.width_mm && p.height_mm);
    if (!payload.length) { etaBox.classList.add('hidden'); return; }
    const seq = ++etaSeq;
    let r;
    try { r = await api('/api/orders/estimate', { method: 'POST', body: { lines: payload, priority: prio.checked } }); } catch (e) { return; }
    if (seq !== etaSeq || !r.ok) return;
    const dueIso = due.value ? parseJalali(due.value) : null;
    const late = dueIso && r.ready_date > dueIso;
    clear(etaBox).append(
      h('div', { class: 'row' }, icon('clock', 18),
        h('span', { class: 'muted small' }, 'آماده شدن تخمینی:'),
        h('span', { class: 'big', style: late ? { color: 'var(--red)' } : null }, jdate(r.ready_date)),
        h('span', { class: 'badge' }, '≈ ' + num(r.working_days, 1) + ' روز کاری'),
        late ? h('span', { class: 'badge red' }, 'دیرتر از تاریخ تحویل') : null,
        dueIso && !late ? h('span', { class: 'badge green' }, 'به موعد می‌رسد') : null,
        !dueIso ? h('button', { type: 'button', class: 'btn sm ghost', onclick: () => { due.value = toLatin(jdate(r.ready_date)); showDue(); } }, 'همین را تاریخ تحویل بگذار') : null),
      h('div', { class: 'steps' }, r.stages.map(s => h('span', { class: s.stage === r.bottleneck ? 'bn' : '', title: 'صف فعلی: ' + num(s.backlog_m2, 0) + ' م² · سرعت: ' + num(s.m2_per_day, 0) + ' م² در روز' },
        s.name + ' · ' + num(s.end_day, 1) + ' روز'))),
      h('div', { class: 'muted small', style: { marginTop: '6px' } }, r.basis));
    etaBox.classList.remove('hidden');
  }
  function addLine(init) {
    const prev = lines.length ? lines[lines.length - 1].d : null;
    const base = prev ? { kind: prev.kind, a_thickness: prev.a_thickness, a_type: prev.a_type, a_tempered: prev.a_tempered,
      b_thickness: prev.b_thickness, b_type: prev.b_type, b_tempered: prev.b_tempered, spacer_mm: prev.spacer_mm, edging: prev.edging } : {};
    const l = lineEditor(Object.assign(base, init || {}), update, () => {
      if (lines.length === 1) return toast('حداقل یک ردیف لازم است');
      lines.splice(lines.indexOf(l), 1); l.el.remove(); update();
    });
    lines.push(l); linesBox.appendChild(l.el); update();
    return l;
  }

  // Paste rows from Excel: width, height, qty[, thickness][, type]  (cm)
  const pasteBox = h('textarea', { rows: 4, dir: 'ltr', placeholder: '309.5\t218\t2\n299\t218\t1\t10\tسوپرکلیر' });
  const pasteCard = h('div', { class: 'card flat hidden' },
    h('h3', null, 'چسباندن از اکسل'),
    h('p', { class: 'muted small' }, 'ستون‌ها به ترتیب: عرض (سانتی‌متر)، ارتفاع، تعداد، ضخامت (اختیاری)، نوع شیشه (اختیاری). ردیف‌ها را از اکسل کپی و اینجا paste کنید.'),
    pasteBox,
    h('div', { class: 'row', style: { marginTop: '10px' } },
      h('button', { type: 'button', class: 'btn primary sm', onclick: () => {
        const rows = toLatin(pasteBox.value).split(/\r?\n/).map(r => r.split(/\t|;|,(?=\s*\d)|\s{2,}/).map(s => s.trim())).filter(r => r.length >= 2 && r[0]);
        if (!rows.length) return toast('ردیفی پیدا نشد', 'error');
        if (lines.length === 1 && !lines[0].d.w && !lines[0].d.hgt) { lines[0].el.remove(); lines.length = 0; }
        for (const r of rows) {
          const init = { w: r[0], hgt: r[1], qty: r[2] || 1 };
          if (r[3] && THICK.includes(+r[3])) init.a_thickness = +r[3];
          if (r[4] && glassTypes().includes(r[4])) init.a_type = r[4];
          addLine(init);
        }
        pasteBox.value = ''; pasteCard.classList.add('hidden'); toast(num(rows.length) + ' ردیف اضافه شد', 'success');
      } }, 'افزودن ردیف‌ها'),
      h('button', { type: 'button', class: 'btn ghost sm', onclick: () => pasteCard.classList.add('hidden') }, 'بستن')));

  async function submit(e) {
    e.preventDefault();
    const dueIso = due.value ? parseJalali(due.value) : null;
    if (due.value && !dueIso) return toast('تاریخ تحویل نامعتبر است', 'error');
    const payload = {
      customer: { name: name.value.trim(), phone: toLatin(phone.value).trim() },
      due_date: dueIso, priority: prio.checked, notes: notes.value.trim(),
      lines: lines.map(l => l.payload()),
    };
    for (const [i, l] of payload.lines.entries()) {
      if (!l.width_mm || !l.height_mm) return toast('ردیف ' + fa(i + 1) + ': عرض و ارتفاع را وارد کنید', 'error');
    }
    submitBtn.disabled = true;
    try {
      const o = await api('/api/orders', { method: 'POST', body: payload });
      toast('سفارش ' + fa(o.order_no) + ' ثبت شد — ' + num(o.pieces) + ' قطعه', 'success');
      go('#/orders/' + o.id);
    } catch (ex) {
      toast(ex.message, 'error', 5000);
    } finally {
      submitBtn.disabled = false;
    }
  }

  addLine();
  const el = h('form', { class: 'stack', onsubmit: submit, autocomplete: 'off' }, dl,
    h('div', { class: 'page-h' }, h('div', null, h('h1', null, 'سفارش جدید'),
      h('div', { class: 'sub' }, 'اندازه‌ها به سانتی‌متر، همان‌طور که روی برگه نوشته می‌شود'))),
    h('div', { class: 'card' }, h('div', { class: 'grid g2' },
      h('label', { class: 'field' }, h('span', null, 'مشتری'), name),
      h('label', { class: 'field' }, h('span', null, 'تلفن'), phone),
      h('div', { class: 'field' }, h('span', null, 'تاریخ تحویل (شمسی)'), due,
        h('div', { class: 'row' }, dueInfo, h('div', { class: 'spacer' }),
          [3, 5, 7].map(n => h('button', { type: 'button', class: 'btn sm ghost', onclick: () => setDueDays(n) }, '+' + fa(n) + ' روز')))),
      h('div', { class: 'field' }, h('span', null, 'اولویت'), h('label', { class: 'check', style: { height: '44px' } }, prio, 'سفارش فوری'))),
      h('label', { class: 'field', style: { marginTop: '12px' } }, h('span', null, 'توضیحات'), notes)),
    h('div', { class: 'card' },
      h('div', { class: 'card-h' }, h('h3', null, 'ردیف‌های شیشه'),
        h('button', { type: 'button', class: 'btn sm', onclick: () => pasteCard.classList.toggle('hidden') }, icon('orders', 16), 'چسباندن از اکسل')),
      pasteCard, linesBox,
      h('button', { type: 'button', class: 'btn block', style: { marginTop: '12px', borderStyle: 'dashed' }, onclick: () => {
        const l = addLine(); const first = l.el.querySelector('input'); if (first) first.focus();
      } }, icon('plus', 16), 'افزودن ردیف')),
    etaBox,
    h('div', { class: 'card row between' }, summary, submitBtn));
  return { el };
}
