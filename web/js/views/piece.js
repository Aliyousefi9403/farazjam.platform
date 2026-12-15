import { api, h, clear, fa, jdate, dueLabel, when, go, size, glassSpec, stateBadge, toast, promptDialog, confirmDialog, stageName, qrSvg, state } from '../core.js';

export default async function piece({ params, setTitle }) {
  const code = params[0];
  const el = h('div', { class: 'stack' });

  async function load() {
    const p = await api('/api/pieces/' + encodeURIComponent(code));
    setTitle('قطعه ' + p.code);
    render(p);
  }

  async function broken(p) {
    const r = await promptDialog('ثبت شکستگی ' + p.code, [
      { name: 'stage', label: 'در کدام مرحله؟', options: p.route.map(s => ({ value: s, label: stageName(s) })), value: p.current_stage || p.route[p.route.length - 1] },
      { name: 'reason', label: 'علت', options: ['شکستگی', 'ترک', 'لب‌پریدگی', 'خط و خش', 'اندازه اشتباه', 'حباب / ایراد شیشه'] },
    ], { ok: 'ثبت شکستگی' });
    if (!r) return;
    try {
      const res = await api('/api/pieces/' + p.id + '/broken', { method: 'POST', body: r });
      toast('ثبت شد' + (res.remake ? ' — جایگزین: ' + res.remake.code : ''), 'success');
      load();
    } catch (e) { toast(e.message, 'error'); }
  }

  async function undo(p) {
    if (!await confirmDialog('بازگردانی آخرین مرحله؟', 'آخرین مرحله ثبت‌شده برای ' + p.code + ' برداشته می‌شود.')) return;
    try { await api('/api/pieces/' + p.id + '/undo', { method: 'POST' }); toast('بازگردانی شد', 'success'); load(); } catch (e) { toast(e.message, 'error'); }
  }

  function render(p) {
    clear(el);
    const statusKind = p.status === 'active' ? 'production' : p.status;
    const payload = '1-' + p.id;
    el.appendChild(h('div', { class: 'grid g2' },
      h('div', { class: 'card' },
        h('div', { class: 'row between', style: { alignItems: 'flex-start' } },
          h('div', null, h('div', { class: 'big-code' }, p.code),
            h('div', { class: 'row', style: { marginTop: '4px' } }, stateBadge(statusKind, p.status === 'active' ? 'در ' + p.stage_name : p.status_name),
              p.remake_of_code ? h('span', { class: 'badge amber' }, 'جایگزین ' + p.remake_of_code) : null,
              p.pane ? h('span', { class: 'badge brand' }, 'دوجداره — شیشه ' + (p.pane === 'A' ? 'رو' : 'پشت')) : null)),
          h('div', { style: { background: '#fff', padding: '6px', borderRadius: '10px' } }, qrSvg(payload, 92))),
        h('div', { class: 'grid g2', style: { marginTop: '16px', gap: '12px' } },
          h('div', null, h('div', { class: 'muted small' }, 'اندازه (سانتی‌متر)'), h('b', { class: 'ltr', style: { fontSize: '20px' } }, size(p.width_mm, p.height_mm))),
          h('div', null, h('div', { class: 'muted small' }, 'شیشه'), h('b', null, glassSpec(p))),
          h('div', null, h('div', { class: 'muted small' }, 'مشتری'), h('b', null, h('a', { href: '#/customers/' + p.customer_id }, p.customer_name))),
          h('div', null, h('div', { class: 'muted small' }, 'سفارش'), h('b', null, h('a', { href: '#/orders/' + p.order_id }, fa(p.order_no)), ' · ردیف ' + fa(p.line_no))),
          h('div', null, h('div', { class: 'muted small' }, 'تحویل'), h('b', null, dueLabel(p.due_date))),
          h('div', null, h('div', { class: 'muted small' }, 'مساحت'), h('b', null, fa(p.area_m2) + ' م²'))),
        p.partner ? h('div', { class: 'card flat', style: { marginTop: '14px', padding: '10px 14px' } },
          'شیشه جفت: ', h('a', { href: '#/p/' + encodeURIComponent(p.partner.code), class: 'ltr' }, p.partner.code), ' — ',
          p.partner.status === 'active' ? 'در ' + p.partner.stage_name : (state.meta.piece_status[p.partner.status] || p.partner.status)) : null,
        p.replaced_by ? h('div', { class: 'outbox', style: { marginTop: '14px' } }, 'این قطعه شکسته و با ',
          h('a', { href: '#/p/' + encodeURIComponent(p.replaced_by.code) }, p.replaced_by.code), ' جایگزین شده است.') : null,
        h('div', { class: 'row', style: { marginTop: '16px' } },
          h('button', { class: 'btn', onclick: () => go('#/print/labels?pieces=' + p.id) }, '🏷 چاپ برچسب'),
          ['active', 'ready'].includes(p.status) ? h('button', { class: 'btn', style: { color: 'var(--red)' }, onclick: () => broken(p) }, '⚠ ثبت شکستگی') : null,
          ['active', 'ready'].includes(p.status) && p.steps.some(s => s.state === 'done' || s.state === 'auto') ? h('button', { class: 'btn ghost', onclick: () => undo(p) }, '↶ بازگردانی') : null)),
      h('div', { class: 'card' }, h('h3', { style: { marginBottom: '12px' } }, 'مسیر تولید'),
        h('div', { class: 'timeline' }, p.steps.map(s => h('div', { class: 'tl ' + s.state },
          h('div', { class: 'nm' }, s.name, s.state === 'current' ? h('span', { class: 'badge brand', style: { marginRight: '8px' } }, 'الان اینجاست') : null,
            s.state === 'auto' ? h('span', { class: 'badge gray', style: { marginRight: '8px' } }, 'خودکار') : null),
          s.at ? h('div', { class: 'when' }, when(s.at) + (s.user ? ' — ' + s.user : '')) : null)),
        h('div', { class: 'tl ' + (p.status === 'ready' || p.status === 'dispatched' ? 'done' : 'pending') },
          h('div', { class: 'nm' }, p.status === 'dispatched' ? 'ارسال شد' : 'آماده تحویل'))))));

    el.appendChild(h('div', { class: 'card' }, h('h3', { style: { marginBottom: '8px' } }, 'همه رویدادها'),
      h('div', { class: 'feed' }, p.events.slice().reverse().map(e => h('div', { class: 'feed-item', style: { opacity: e.undone ? 0.45 : 1 } },
        h('span', { class: 'feed-kind ' + (e.action === 'broken' ? 'broken' : e.action === 'dispatched' ? 'dispatch' : '') }),
        h('div', { style: { flex: 1 } },
          { created: 'ایجاد', done: 'انجام ' + (e.stage_name || ''), auto: 'ثبت خودکار ' + (e.stage_name || ''), broken: 'شکستگی در ' + (e.stage_name || ''),
            dispatched: 'ارسال', undo: 'بازگردانی به ' + (e.stage_name || '') }[e.action],
          e.note ? h('span', { class: 'muted' }, ' — ' + e.note) : null, e.undone ? ' (لغوشده)' : '',
          e.user ? h('span', { class: 'muted small' }, ' · ' + e.user) : null),
        h('span', { class: 't' }, when(e.at)))))));
  }

  await load();
  return { el, refresh: load };
}
