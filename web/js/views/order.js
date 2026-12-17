import { api, h, clear, num, fa, jdate, dueLabel, when, go, progressBar, stateBadge, size, stageName, toast, confirmDialog,
  promptDialog, parseJalali, toLatin, hasRole, STAGE_ICON } from '../core.js';
import { icon } from '../icons.js';

export function routeChips(route, current, status) {
  const out = [];
  const idx = current ? route.indexOf(current) : (status === 'ready' || status === 'dispatched' ? route.length : -1);
  route.forEach((st, i) => {
    if (i) out.push(h('span', { class: 'arr' }, '‹'));
    out.push(h('span', { class: 'st ' + (i < idx ? 'done' : i === idx ? 'current' : '') }, stageName(st)));
  });
  return h('div', { class: 'route' }, out);
}

export function pieceTile(p) {
  const label = p.status === 'active' ? stageName(p.current_stage) : p.status_name;
  return h('div', { class: 'pc ' + p.status, onclick: () => go('#/p/' + encodeURIComponent(p.code)), title: p.code },
    h('div', { class: 'code' }, p.code), h('div', { class: 'small' }, (p.status === 'active' ? (STAGE_ICON[p.current_stage] || '') + ' ' : '') + label));
}

export default async function order({ params, setTitle }) {
  const id = params[0];
  const el = h('div', { class: 'stack' });

  async function load() {
    const o = await api('/api/orders/' + id);
    setTitle('سفارش ' + fa(o.order_no));
    render(o);
  }

  async function edit(o) {
    const r = await promptDialog('ویرایش سفارش ' + fa(o.order_no), [
      { name: 'due', label: 'تاریخ تحویل (شمسی)', value: o.due_date ? toLatin(jdate(o.due_date)) : '', placeholder: '1405/09/30', inputmode: 'numeric' },
      { name: 'priority', label: 'اولویت', options: [{ value: '0', label: 'عادی' }, { value: '1', label: 'فوری' }], value: String(o.priority) },
      { name: 'phone', label: 'تلفن مشتری', value: o.customer_phone || '', type: 'tel' },
      { name: 'notes', label: 'توضیحات', value: o.notes || '' },
    ]);
    if (!r) return;
    const dueIso = r.due ? parseJalali(r.due) : null;
    if (r.due && !dueIso) return toast('تاریخ نامعتبر است', 'error');
    try {
      await api('/api/orders/' + id, { method: 'PATCH', body: { due_date: dueIso, priority: r.priority === '1', notes: r.notes,
        customer_id: o.customer_id, customer: { phone: r.phone } } });
      toast('ذخیره شد', 'success'); load();
    } catch (e) { toast(e.message, 'error'); }
  }

  async function cancel(o) {
    if (!await confirmDialog('لغو سفارش ' + fa(o.order_no) + '؟', 'همه قطعه‌های در حال تولید این سفارش لغو می‌شوند. این کار برگشت‌پذیر نیست.', { ok: 'لغو سفارش', danger: true })) return;
    try { await api('/api/orders/' + id + '/cancel', { method: 'POST' }); toast('سفارش لغو شد'); load(); } catch (e) { toast(e.message, 'error'); }
  }

  async function removeLine(l) {
    if (!await confirmDialog('حذف ردیف ' + fa(l.line_no) + '؟', size(l.width_mm, l.height_mm) + ' × ' + fa(l.qty), { ok: 'حذف', danger: true })) return;
    try { await api('/api/orders/' + id + '/lines/' + l.id, { method: 'DELETE' }); load(); } catch (e) { toast(e.message, 'error'); }
  }

  function render(o) {
    clear(el);
    const canEdit = hasRole('office') && !o.cancelled;
    const spec = l => l.kind === 'double' && l.laminated
      ? 'لمینت: ' + fa(l.a_thickness) + ' ' + l.a_type + (l.a_tempered ? ' سکوریت' : '') + ' + ' + fa(l.b_thickness) + ' ' + l.b_type + (l.b_tempered ? ' سکوریت' : '')
      : l.kind === 'double'
      ? 'دوجداره: ' + fa(l.a_thickness) + ' ' + l.a_type + (l.a_tempered ? ' سکوریت' : '') + ' + اسپیسر ' + fa(l.spacer_mm) + ' + ' + fa(l.b_thickness) + ' ' + l.b_type + (l.b_tempered ? ' سکوریت' : '')
      : fa(l.a_thickness) + ' میل ' + l.a_type + (l.a_tempered ? ' سکوریت' : '');

    el.appendChild(h('div', { class: 'card' },
      h('div', { class: 'row between', style: { alignItems: 'flex-start' } },
        h('div', null,
          h('div', { class: 'row' }, h('h1', null, 'سفارش ' + fa(o.order_no)), stateBadge(o.state, o.state_name),
            o.priority ? h('span', { class: 'badge amber' }, 'فوری') : null, o.late ? h('span', { class: 'badge red' }, 'دیرکرد') : null),
          h('div', { style: { fontSize: '18px', fontWeight: 700, marginTop: '4px' } },
            h('a', { href: '#/customers/' + o.customer_id }, o.customer_name)),
          o.customer_phone ? h('a', { href: 'tel:' + o.customer_phone, class: 'ltr', style: { fontWeight: 700 } }, '' + fa(o.customer_phone)) : null),
        h('div', { class: 'row no-print' },
          canEdit ? h('button', { class: 'btn', title: 'برچسب‌های قطعه‌های باز این سفارش دوباره به چاپگر برچسب فرستاده می‌شود', onclick: async () => {
            if (!await confirmDialog('چاپ دوباره برچسب‌ها؟', 'برچسب همه قطعه‌های در حال تولید این سفارش به چاپگر برچسب فرستاده می‌شود.', { ok: 'بفرست به چاپگر' })) return;
            try { const r = await api('/api/print/order/' + id, { method: 'POST' }); toast(num(r.count) + ' برچسب در صف چاپ', 'success'); } catch (e) { toast(e.message, 'error'); }
          } }, icon('printer', 17), 'چاپ برچسب') : null,
          h('button', { class: 'btn ghost', onclick: () => go('#/print/labels?order=' + id) }, 'پیش‌نمایش برچسب'),
          canEdit ? h('button', { class: 'btn', onclick: () => edit(o) }, 'ویرایش') : null,
          canEdit && !o.dispatched ? h('button', { class: 'btn ghost', style: { color: 'var(--red)' }, onclick: () => cancel(o) }, 'لغو') : null)),
      h('div', { class: 'grid g4', style: { marginTop: '16px' } },
        h('div', null, h('div', { class: 'muted small' }, 'تاریخ تحویل'), h('b', { style: { color: o.late ? 'var(--red)' : '' } }, o.due_date ? jdate(o.due_date) + (dueLabel(o.due_date) !== jdate(o.due_date) ? ' (' + dueLabel(o.due_date) + ')' : '') : '—')),
        h('div', null, h('div', { class: 'muted small' }, 'مقدار'), h('b', null, num(o.units) + ' عدد · ' + num(o.pieces) + ' قطعه · ' + num(o.m2, 1) + ' م²')),
        h('div', null, h('div', { class: 'muted small' }, 'وضعیت قطعه‌ها'), h('b', null,
          num(o.ready) + ' آماده · ' + num(o.dispatched) + ' ارسال‌شده', o.broken ? h('span', { style: { color: 'var(--red)' } }, ' · ' + num(o.broken) + ' شکسته') : null)),
        h('div', null, h('div', { class: 'muted small' }, 'ثبت'), h('b', null, when(o.created_at)), o.created_by_name ? h('div', { class: 'muted small' }, o.created_by_name) : null)),
      h('div', { class: 'row', style: { marginTop: '14px' } }, h('div', { style: { flex: 1 } }, progressBar(o.progress, o.state === 'ready' || o.state === 'dispatched' ? 'green' : '')),
        h('b', null, fa(Math.round(o.progress)) + '٪')),
      Object.keys(o.by_stage).length ? h('div', { class: 'stage-chips', style: { marginTop: '10px' } },
        Object.entries(o.by_stage).map(([st, n]) => h('span', { class: 'chip' }, (STAGE_ICON[st] || '') + ' ' + stageName(st) + ': ', h('b', null, fa(n))))) : null,
      o.notes ? h('div', { class: 'muted', style: { marginTop: '10px' } }, '' + o.notes) : null));

    for (const l of o.lines) {
      const started = l.pieces.some(p => p.status !== 'active' || p.current_stage !== 'cutting');
      el.appendChild(h('div', { class: 'card' },
        h('div', { class: 'card-h' },
          h('h3', null, 'ردیف ' + fa(l.line_no) + ' — ', h('span', { class: 'ltr' }, size(l.width_mm, l.height_mm)), ' سانتی‌متر × ' + fa(l.qty) + ' عدد'),
          canEdit && !started ? h('button', { class: 'btn ghost sm', onclick: () => removeLine(l) }, 'حذف ردیف') : null),
        h('div', { class: 'muted', style: { marginBottom: '6px' } }, spec(l),
          l.holes ? ' · ' + fa(l.holes) + ' سوراخ' : '', l.edging ? ' · ابزار' : ' · بدون ابزار', l.notes ? ' · ' + l.notes : ''),
        h('div', { style: { marginBottom: '10px' } }, routeChips(l.route, null, null)),
        h('div', { class: 'pieces-grid' }, l.pieces.map(pieceTile))));
    }

    if (o.deliveries.length) {
      el.appendChild(h('div', { class: 'card' }, h('h3', null, 'بارگیری‌ها'),
        h('div', { class: 'feed' }, o.deliveries.map(d => h('a', { class: 'feed-item', href: '#/dispatch/' + d.id },
          h('div', { style: { flex: 1 } }, 'بارگیری ' + fa(d.delivery_no) + (d.vehicle ? ' — ' + d.vehicle : '')),
          stateBadge(d.status === 'dispatched' ? 'dispatched' : 'production', d.status === 'dispatched' ? 'ارسال شد ' + when(d.dispatched_at) : 'برنامه‌ریزی'))))));
    }
    el.appendChild(h('div', { class: 'card' }, h('h3', { style: { marginBottom: '8px' } }, 'تاریخچه تولید'),
      o.events.length ? h('div', { class: 'feed' }, o.events.map(e => h('div', { class: 'feed-item' },
        h('span', { class: 'feed-kind ' + (e.action === 'broken' ? 'broken' : e.action === 'dispatched' ? 'dispatch' : '') }),
        h('div', { style: { flex: 1 } }, h('b', { class: 'ltr' }, e.code), ' ',
          e.action === 'broken' ? 'شکست در ' + (e.stage_name || '') + (e.note ? ' (' + e.note + ')' : '')
            : e.action === 'dispatched' ? 'ارسال شد' : e.action === 'undo' ? 'بازگردانی به ' + e.stage_name
              : e.stage_name + (e.action === 'auto' ? ' (خودکار)' : ''),
          e.user ? h('span', { class: 'muted small' }, ' — ' + e.user) : null),
        h('span', { class: 't' }, when(e.at))))) : h('div', { class: 'muted' }, 'هنوز تولید شروع نشده')));
  }

  await load();
  return { el, refresh: load };
}
