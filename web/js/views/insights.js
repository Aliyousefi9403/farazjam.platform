import { api, h, clear, num, fa, go, dueLabel, jdate, ago, toast, hasRole, empty, localParts } from '../core.js';

const KIND = { late_risk: ['⏱', 'red'], low_yield: ['✂', 'amber'], pickup: ['⛟', 'blue'], dormant_customer: ['☎', 'teal'],
  breakage: ['⚠', 'red'] };

export default async function insightsView() {
  const el = h('div', { class: 'stack' });

  async function load() {
    const d = await api('/api/insights');
    render(d);
  }

  async function decide(s, status) {
    try { await api('/api/suggestions/' + s.id + '/decide', { method: 'POST', body: { status } }); load(); } catch (e) { toast(e.message, 'error'); }
  }

  function suggestionCard(s) {
    const [ico, kind] = KIND[s.kind] || ['✦', 'brand'];
    const link = s.payload && s.payload.order_id ? '#/orders/' + s.payload.order_id
      : s.payload && s.payload.customer_id ? '#/customers/' + s.payload.customer_id : s.kind === 'low_yield' ? '#/cutting' : null;
    return h('div', { class: 'feed-item', style: { alignItems: 'flex-start', padding: '12px 2px' } },
      h('span', { class: 'badge ' + kind, style: { fontSize: '15px' } }, ico),
      h('div', { style: { flex: 1 } },
        h('div', null, h('b', null, s.title)),
        s.body ? h('div', { class: 'muted small', style: { whiteSpace: 'pre-wrap' } }, s.body) : null,
        h('div', { class: 'muted small' }, (s.source === 'rules' ? 'تحلیل خودکار' : 'عامل ' + s.source) + ' · ' + ago(s.created_at))),
      h('div', { class: 'row', style: { gap: '4px' } },
        link ? h('button', { class: 'btn sm', onclick: () => go(link) }, 'باز کردن') : null,
        hasRole('manager') ? h('button', { class: 'btn sm primary', onclick: () => decide(s, 'approved') }, '✓ انجام می‌شود') : null,
        hasRole('manager') ? h('button', { class: 'btn sm ghost', onclick: () => decide(s, 'dismissed') }, 'رد') : null));
  }

  function render(d) {
    clear(el);
    el.appendChild(h('div', { class: 'page-h' },
      h('div', null, h('h1', null, 'هوش تولید'), h('div', { class: 'sub' }, 'تحلیل خودکار داده‌های کارخانه — پیشنهادها فقط با تأیید شما اجرا می‌شوند')),
      hasRole('manager') ? h('button', { class: 'btn', onclick: async () => {
        const r = await api('/api/insights/run', { method: 'POST' }); toast(num(r.created) + ' پیشنهاد جدید', 'success'); load();
      } }, '↻ تحلیل دوباره') : null));

    el.appendChild(h('div', { class: 'grid g2', style: { alignItems: 'start' } },
      h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'گزارش امروز'), h('button', { class: 'btn sm ghost', onclick: async () => {
          try { await navigator.clipboard.writeText(d.brief); toast('کپی شد — در واتساپ/ایتا بفرستید', 'success'); } catch (e) { toast('کپی ممکن نشد'); }
        } }, '⧉ کپی')),
        h('div', { style: { whiteSpace: 'pre-wrap', lineHeight: 2 } }, d.brief)),
      h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'پیشنهادها'), h('span', { class: 'badge ' + (d.suggestions.length ? 'amber' : 'green') }, num(d.suggestions.length))),
        d.suggestions.length ? h('div', { class: 'feed' }, d.suggestions.map(suggestionCard)) : empty('پیشنهاد جدیدی نیست', '✦'))));

    const risk = d.forecast.filter(o => o.at_risk);
    el.appendChild(h('div', { class: 'card' },
      h('div', { class: 'card-h' }, h('h3', null, 'پیش‌بینی زمان آماده شدن سفارش‌ها'),
        h('span', { class: 'badge ' + (risk.length ? 'red' : 'green') }, risk.length ? num(risk.length) + ' در خطر دیرکرد' : 'همه به موقع')),
      h('p', { class: 'muted small' }, 'بر اساس زمان واقعی هر ایستگاه در ۳۰ روز اخیر و مراحل باقی‌مانده هر قطعه.'),
      d.forecast.length ? h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
        h('thead', null, h('tr', null, ['سفارش', 'مشتری', 'تحویل قول داده‌شده', 'پیش‌بینی آماده', 'ساعت باقی‌مانده', 'گلوگاه', ''].map(t => h('th', null, t)))),
        h('tbody', null, d.forecast.slice(0, 20).map(o => h('tr', { class: 'click', onclick: () => go('#/orders/' + o.order_id) },
          h('td', null, h('b', null, fa(o.order_no))), h('td', null, o.customer_name), h('td', null, dueLabel(o.due_date)),
          h('td', null, h('b', { style: { color: o.at_risk ? 'var(--red)' : 'var(--green)' } }, dueLabel(o.eta_date))),
          h('td', null, num(o.hours_left)), h('td', null, o.bottleneck_name),
          h('td', null, o.at_risk ? h('span', { class: 'badge red' }, fa(o.days_late) + ' روز دیر') : h('span', { class: 'badge green' }, 'به موقع'))))))) : empty('سفارش باز نیست')));

    el.appendChild(h('div', { class: 'grid g2', style: { alignItems: 'start' } },
      h('div', { class: 'card' }, h('h3', { style: { marginBottom: '8px' } }, 'بازده برش در صف (کمتر ضایعات)'),
        h('p', { class: 'muted small' }, 'اگر بازده پایین است و عجله‌ای نیست، صبر کنید تا سفارش‌های هم‌شیشه جمع شوند یا از ته‌برش استفاده کنید.'),
        d.queue_yield.length ? h('div', { class: 'grid', style: { gap: '10px' } }, d.queue_yield.map(g => h('div', null,
          h('div', { class: 'row between small' }, h('b', null, fa(g.thickness) + ' میل ' + g.glass_type),
            h('span', { class: 'muted' }, num(g.count) + ' قطعه · ' + num(g.sheets) + ' شیت · ' + num(g.yield_pct, 0) + '٪')),
          h('div', { class: 'progress' + (g.yield_pct >= 70 ? ' green' : '') }, h('div', { style: { width: g.yield_pct + '%', background: g.yield_pct < 55 ? 'var(--amber)' : '' } }))))) : empty('صف برش خالی است', '✂')),
      h('div', { class: 'card' }, h('h3', { style: { marginBottom: '8px' } }, 'زمان واقعی هر ایستگاه'),
        h('div', { class: 'grid', style: { gap: '6px' } }, d.stage_hours.map(s => h('div', { class: 'row between' },
          h('span', null, s.name), h('span', null, h('b', null, num(s.hours, 1) + ' ساعت'), ' ',
            h('span', { class: 'muted small' }, s.measured ? '(' + num(s.samples) + ' نمونه)' : '(پیش‌فرض)'))))))));

    const br = d.breakage;
    el.appendChild(h('div', { class: 'grid g2', style: { alignItems: 'start' } },
      h('div', { class: 'card' }, h('div', { class: 'card-h' }, h('h3', null, 'تحلیل شکستگی ۳۰ روز'), h('span', { class: 'badge ' + (br.rate_pct > 3 ? 'red' : 'green') }, fa(br.rate_pct) + '٪')),
        h('div', { class: 'muted small' }, num(br.broken) + ' قطعه · ' + num(br.lost_m2, 1) + ' متر مربع از دست رفته'),
        br.by_material.length ? h('table', { class: 'tbl', style: { marginTop: '8px' } }, h('tbody', null, br.by_material.map(m => h('tr', null,
          h('td', null, m.material), h('td', null, num(m.broken) + ' از ' + num(m.cut)), h('td', null, m.rate_pct === null ? '—' : fa(m.rate_pct) + '٪'))))) : null,
        br.by_reason.length ? h('div', { class: 'stage-chips', style: { marginTop: '10px' } }, br.by_reason.map(r => h('span', { class: 'chip' }, r.reason + ' ', h('b', null, fa(r.count))))) : null),
      h('div', { class: 'card' }, h('h3', { style: { marginBottom: '8px' } }, 'مشتری‌ها'),
        h('div', { class: 'muted small' }, num(d.customers.customers) + ' مشتری · ۳ مشتری اول ' + fa(d.customers.top_share_pct) + '٪ متراژ ۹۰ روز'),
        h('div', { class: 'feed', style: { marginTop: '6px' } }, d.customers.top.slice(0, 6).map(c => h('a', { class: 'feed-item', href: '#/customers/' + c.id },
          h('span', { style: { flex: 1 } }, c.name), h('b', null, num(c.m2, 0) + ' م²'), h('span', { class: 'muted small' }, num(c.orders) + ' سفارش')))),
        d.customers.dormant.length ? h('div', null, h('h4', { style: { margin: '12px 0 4px' } }, 'مشتری‌های قدیمی که مدتی سفارش نداده‌اند'),
          h('div', { class: 'feed' }, d.customers.dormant.slice(0, 5).map(c => h('a', { class: 'feed-item', href: '#/customers/' + c.id },
            h('span', { style: { flex: 1 } }, c.name), h('span', { class: 'muted small' }, fa(c.days_since) + ' روز'))))) : null)));
  }

  await load();
  return { el, refresh: load };
}
