import { api, h, clear, num, fa, go, size, toast, confirmDialog, when, hasRole } from '../core.js';

export default async function delivery({ params, setTitle }) {
  const id = params[0];
  const el = h('div', { class: 'stack' });

  async function load() {
    const d = await api('/api/deliveries/' + id);
    setTitle('بارگیری ' + fa(d.delivery_no));
    render(d);
  }

  function render(d) {
    clear(el);
    el.appendChild(h('div', { class: 'card' },
      h('div', { class: 'row between' },
        h('div', null, h('div', { class: 'row' }, h('h1', null, 'بارگیری ' + fa(d.delivery_no)),
          h('span', { class: 'badge ' + ({ planned: 'blue', dispatched: 'teal', cancelled: 'red' }[d.status]) },
            { planned: 'آماده بارگیری', dispatched: 'ارسال شد ' + when(d.dispatched_at), cancelled: 'لغو' }[d.status])),
          h('div', { class: 'muted' }, (d.vehicle || 'خودرو نامشخص') + (d.driver ? ' · ' + d.driver : ''))),
        h('div', { class: 'row' },
          h('button', { class: 'btn', onclick: () => go('#/print/delivery/' + id) }, '🖨 برگه بارگیری'),
          d.status === 'planned' ? h('button', { class: 'btn primary', onclick: async () => {
            if (!await confirmDialog('ارسال بارگیری ' + fa(d.delivery_no) + '؟', num(d.pieces) + ' قطعه به وضعیت «ارسال شده» می‌رود.', { ok: 'ثبت ارسال' })) return;
            try { await api('/api/deliveries/' + id + '/dispatch', { method: 'POST' }); toast('ارسال ثبت شد', 'success'); load(); } catch (e) { toast(e.message, 'error'); }
          } }, '⛟ ثبت ارسال') : null,
          d.status === 'planned' && hasRole('office') ? h('button', { class: 'btn ghost', style: { color: 'var(--red)' }, onclick: async () => {
            if (!await confirmDialog('لغو این بارگیری؟', 'سفارش‌ها دوباره در لیست آماده ارسال قرار می‌گیرند.', { ok: 'لغو', danger: true })) return;
            try { await api('/api/deliveries/' + id + '/cancel', { method: 'POST' }); go('#/dispatch'); } catch (e) { toast(e.message, 'error'); }
          } }, 'لغو') : null)),
      h('div', { class: 'counter', style: { marginTop: '14px' } },
        h('div', null, h('b', null, num(d.stops.length)), h('span', { class: 'muted small' }, 'مقصد')),
        h('div', null, h('b', null, num(d.units)), h('span', { class: 'muted small' }, 'عدد شیشه')),
        h('div', null, h('b', null, num(d.m2, 1)), h('span', { class: 'muted small' }, 'متر مربع')),
        h('div', { class: d.over_capacity ? 'miss' : '' }, h('b', null, num(d.total_kg)), h('span', { class: 'muted small' },
          'کیلوگرم' + (d.capacity_kg ? ' از ' + num(d.capacity_kg) : '')))),
      d.over_capacity ? h('div', { class: 'outbox', style: { marginTop: '12px', background: 'var(--red-soft)', color: 'var(--red)' } }, '⚠ وزن بار از ظرفیت خودرو بیشتر است') : null));

    el.appendChild(h('div', { class: 'grid g2', style: { alignItems: 'start' } },
      h('div', { class: 'card' }, h('h3', { style: { marginBottom: '10px' } }, 'مسیر (ترتیب تحویل)'),
        h('div', { class: 'truck' }, d.stops.map(s => h('div', { class: 'u' }, h('span', { class: 'seq' }, fa(s.stop_no)),
          h('div', null, h('b', null, s.customer_name), h('div', { class: 'muted small' }, 'سفارش ' + fa(s.order_no) + (s.address ? ' · ' + s.address : ''))),
          s.customer_phone ? h('a', { href: 'tel:' + s.customer_phone, class: 'btn sm' }, '☎') : h('span'))))),
      h('div', { class: 'card' }, h('h3', null, 'ترتیب چیدن در کامیون'),
        h('p', { class: 'muted small', style: { margin: '4px 0 10px' } }, 'شماره ۱ اول بار زده می‌شود (ته کامیون). مقصد آخر اول بار می‌شود؛ شیشه‌های بزرگ‌تر کنار هم و به بدنه.'),
        h('div', { class: 'truck' }, d.plan.map(u => h('div', { class: 'u' }, h('span', { class: 'seq' }, fa(u.seq)),
          h('div', null, h('b', { class: 'ltr' }, size(u.width_mm, u.height_mm)), ' ', h('span', { class: 'muted small' }, u.kind === 'double' ? 'دوجداره' : u.spec[0]),
            h('div', { class: 'muted small' }, u.customer_name + ' · ', h('span', { class: 'ltr' }, u.codes.join(' + ')))),
          h('span', { class: 'badge' }, 'مقصد ' + fa(u.stop_no) + ' · ' + num(u.kg, 0) + ' kg')))))));
  }

  await load();
  return { el, refresh: load };
}
