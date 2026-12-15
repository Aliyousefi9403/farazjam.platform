import { api, h, clear, num, fa, go, dueLabel, empty, toast, when, hasRole } from '../core.js';

export default async function dispatch() {
  const el = h('div', { class: 'stack' });
  const chosen = []; // order ids in stop order

  async function load() {
    const r = await api('/api/dispatch/ready');
    render(r);
  }

  async function create(r, form) {
    if (!chosen.length) return toast('سفارش‌ها را به ترتیب مقصد انتخاب کنید', 'error');
    try {
      const d = await api('/api/deliveries', { method: 'POST', body: {
        order_ids: chosen, vehicle: form.vehicle.value, driver: form.driver.value, capacity_kg: form.cap.value || null } });
      chosen.length = 0;
      go('#/dispatch/' + d.id);
    } catch (e) { toast(e.message, 'error'); }
  }

  function render(r) {
    clear(el);
    for (let i = chosen.length - 1; i >= 0; i--) if (!r.items.some(o => o.order_id === chosen[i])) chosen.splice(i, 1);
    el.appendChild(h('div', { class: 'page-h' }, h('div', null, h('h1', null, 'بارگیری و ارسال'),
      h('div', { class: 'sub' }, 'سفارش‌ها را به ترتیب مقصد (اول اولین مقصد) انتخاب کنید؛ سیستم ترتیب چیدن در کامیون را می‌سازد.'))));

    const total = h('b');
    const form = { vehicle: h('input', { type: 'text', placeholder: 'مثلاً نیسان ۱۲-ایران ۴۵۶' }), driver: h('input', { type: 'text', placeholder: 'نام راننده' }),
      cap: h('input', { type: 'text', inputmode: 'numeric', placeholder: 'مثلاً ۳۰۰۰' }) };
    const updTotal = () => {
      const sel = r.items.filter(o => chosen.includes(o.order_id));
      total.textContent = num(sel.length) + ' سفارش · ' + num(sel.reduce((a, o) => a + o.pieces, 0)) + ' قطعه · ' + num(sel.reduce((a, o) => a + o.kg, 0)) + ' کیلوگرم';
    };
    const cards = r.items.map(o => {
      const stopBadge = h('span', { class: 'truck' });
      const card = h('div', { class: 'ocard', onclick: () => {
        const i = chosen.indexOf(o.order_id);
        if (i >= 0) chosen.splice(i, 1); else chosen.push(o.order_id);
        refreshSel(); updTotal();
      } },
        h('div', { class: 'no' }, stopBadge),
        h('div', null, h('div', { class: 'cust' }, o.customer_name, ' ', h('span', { class: 'muted small' }, '· سفارش ' + fa(o.order_no))),
          h('div', { class: 'meta' }, num(o.units) + ' عدد · ' + num(o.pieces) + ' قطعه · ' + num(o.m2, 1) + ' م² · ≈' + num(o.kg) + ' کیلو · تحویل ' + dueLabel(o.due_date))),
        o.complete ? h('span', { class: 'badge green' }, 'کامل') : h('span', { class: 'badge amber' }, 'ناقص (' + num(o.pieces) + ' از ' + num(o.order_pieces) + ')'));
      card._o = o; card._badge = stopBadge;
      return card;
    });
    function refreshSel() {
      for (const c of cards) {
        const i = chosen.indexOf(c._o.order_id);
        c.style.borderColor = i >= 0 ? 'var(--brand)' : '';
        c.style.background = i >= 0 ? 'var(--brand-soft)' : '';
        clear(c._badge).append(i >= 0 ? h('span', { class: 'seq', style: { width: '30px', height: '30px', borderRadius: '9px', background: 'var(--brand)', color: '#fff', display: 'grid', placeItems: 'center', fontWeight: 800 } }, fa(i + 1)) : h('span', { class: 'muted' }, '○'));
      }
    }
    refreshSel(); updTotal();

    el.appendChild(h('div', { class: 'grid g2', style: { alignItems: 'start' } },
      h('div', { class: 'card' }, h('div', { class: 'card-h' }, h('h3', null, 'آماده ارسال'), h('span', { class: 'badge green' }, num(r.items.length) + ' سفارش')),
        r.items.length ? h('div', { class: 'olist' }, cards) : empty('فعلاً سفارش آماده‌ای نیست', '⛟')),
      hasRole('office') ? h('div', { class: 'card', style: { position: 'sticky', top: '80px' } },
        h('h3', { style: { marginBottom: '12px' } }, 'بارگیری جدید'),
        h('div', { class: 'form' },
          h('label', { class: 'field' }, h('span', null, 'خودرو / پلاک'), form.vehicle),
          h('label', { class: 'field' }, h('span', null, 'راننده'), form.driver),
          h('label', { class: 'field' }, h('span', null, 'ظرفیت (کیلوگرم)'), form.cap),
          h('div', { class: 'outbox', style: { background: 'var(--gray-soft)', color: 'var(--ink)' } }, total),
          h('button', { class: 'btn primary lg block', onclick: () => create(r, form) }, 'ساخت برنامه بارگیری'))) : null));

    if (r.deliveries.length) {
      el.appendChild(h('div', { class: 'card' }, h('h3', { style: { marginBottom: '8px' } }, 'بارگیری‌ها'),
        h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
          h('thead', null, h('tr', null, ['شماره', 'وضعیت', 'خودرو', 'راننده', 'مشتری‌ها', 'قطعه', 'زمان'].map(t => h('th', null, t)))),
          h('tbody', null, r.deliveries.map(d => h('tr', { class: 'click', onclick: () => go('#/dispatch/' + d.id) },
            h('td', null, h('b', null, fa(d.delivery_no))),
            h('td', null, h('span', { class: 'badge ' + ({ planned: 'blue', dispatched: 'teal', cancelled: 'red' }[d.status]) }, { planned: 'آماده بارگیری', dispatched: 'ارسال شد', cancelled: 'لغو' }[d.status])),
            h('td', null, d.vehicle || '—'), h('td', null, d.driver || '—'), h('td', { class: 'small' }, d.customers || '—'),
            h('td', null, num(d.piece_count)), h('td', { class: 'muted small' }, when(d.dispatched_at || d.created_at)))))))));
    }
  }

  await load();
  return { el, refresh: load };
}
