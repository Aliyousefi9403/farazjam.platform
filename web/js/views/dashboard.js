import { api, h, clear, num, fa, jdate, dueLabel, when, ago, STAGE_ICON, go, progressBar, stateBadge, g2j, JWEEK } from '../core.js';

export default async function dashboard() {
  const el = h('div', { class: 'stack' });
  async function load() {
    const d = await api('/api/dashboard');
    render(d);
  }

  function kpi(label, value, sub, icon, kind = '', onclick) {
    return h('div', { class: 'card kpi ' + kind, style: onclick ? { cursor: 'pointer' } : null, onclick },
      h('div', { class: 'k-ico' }, icon), h('div', { class: 'k-label' }, label), h('div', { class: 'k-val' }, value),
      h('div', { class: 'k-sub' }, sub));
  }

  function render(d) {
    clear(el);
    const doneToday = Object.values(d.today.done);
    const cutToday = d.today.done.cutting || { count: 0, m2: 0 };
    const temperedToday = d.today.done.tempering || { count: 0, m2: 0 };
    const now = new Date();
    const [jy, jm, jd] = g2j(now.getFullYear(), now.getMonth() + 1, now.getDate());

    el.appendChild(h('div', { class: 'page-h' },
      h('div', null, h('h1', null, 'امروز در کارخانه'),
        h('div', { class: 'sub' }, JWEEK[now.getDay()] + ' ' + jdate(now.toISOString().slice(0, 10)) + ' · به‌روزرسانی زنده')),
      h('button', { class: 'btn primary', onclick: () => go('#/orders/new') }, '+ سفارش جدید')));

    el.appendChild(h('div', { class: 'grid g4' },
      kpi('برش امروز', num(cutToday.count), num(cutToday.m2, 1) + ' متر مربع', '✂', '', () => go('#/cutting')),
      kpi('سکوریت امروز', num(temperedToday.count), num(temperedToday.m2, 1) + ' متر مربع', '🔥', 'warn', () => go('#/furnace')),
      kpi('آماده تحویل', num(d.ready.count), num(d.ready.m2, 1) + ' متر مربع · ' + num(d.orders.ready) + ' سفارش کامل', '✓', 'good', () => go('#/dispatch')),
      kpi('سفارش‌های باز', num(d.orders.open), d.orders.late ? num(d.orders.late) + ' سفارش دیرکرد' : 'بدون دیرکرد', '☰',
        d.orders.late ? 'alert' : '', () => go('#/orders'))));

    // Production flow: where every piece is right now
    el.appendChild(h('div', { class: 'card' },
      h('div', { class: 'card-h' }, h('h3', null, 'جریان تولید — قطعه‌ها الان کجا هستند'),
        h('span', { class: 'muted small' }, 'عدد بزرگ: منتظر در ایستگاه · سبز: انجام‌شده امروز')),
      h('div', { class: 'flow' }, d.wip.map(s => {
        const done = d.today.done[s.stage];
        const max = Math.max(...d.wip.map(x => x.count));
        return h('div', { class: 'flow-st' + (s.count && s.count === max && max > 4 ? ' hot' : ''), onclick: () => go('#/scan/' + s.stage) },
          done ? h('span', { class: 'done' }, '✓ ' + num(done.count)) : null,
          h('div', { class: 'ico' }, STAGE_ICON[s.stage]), h('div', { class: 'n' }, num(s.count)),
          h('div', { class: 'nm' }, s.name), h('div', { class: 'm2' }, num(s.m2, 1) + ' م²'));
      }))));

    // 7-day output + alerts
    const maxDay = Math.max(1, ...d.daily.map(x => x.m2));
    el.appendChild(h('div', { class: 'grid g2' },
      h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'برش ۷ روز اخیر'), h('span', { class: 'muted small' }, 'متر مربع')),
        h('div', { class: 'bars' }, d.daily.map((x, i) => h('div', { class: 'b' + (i === d.daily.length - 1 ? ' today' : '') },
          h('div', { class: 'v' }, x.m2 ? num(x.m2, 0) : ''),
          h('div', { class: 'bar', style: { height: Math.max(2, (x.m2 / maxDay) * 100) + '%' } }),
          h('div', { class: 'lbl' }, i === d.daily.length - 1 ? 'امروز' : JWEEK[new Date(x.day + 'T12:00:00Z').getUTCDay()].replace('‌شنبه', 'ش')))))),
      h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'شکستگی ۷ روز اخیر'),
          h('span', { class: 'badge ' + (d.breakage_week.rate_pct > 3 ? 'red' : 'green') }, fa(d.breakage_week.rate_pct) + '٪')),
        d.breakage_week.total ? h('div', { class: 'stack' },
          h('div', { class: 'muted small' }, num(d.breakage_week.total) + ' قطعه شکسته از ' + num(d.breakage_week.produced) + ' قطعه برش‌خورده · همه قطعه‌ها خودکار دوباره در صف برش قرار گرفتند'),
          h('div', { class: 'grid', style: { gap: '8px' } }, d.breakage_week.by_stage.sort((a, b) => b.count - a.count).map(s =>
            h('div', { class: 'row' }, h('span', { style: { minWidth: '120px' } }, s.name),
              h('div', { class: 'progress', style: { flex: 1 } }, h('div', { style: { width: (100 * s.count / d.breakage_week.total) + '%', background: 'var(--red)' } })),
              h('b', null, num(s.count)))))) : h('div', { class: 'empty' }, 'بدون شکستگی 👌'),
        h('div', { class: 'row', style: { marginTop: '14px' } },
          d.today.broken.count ? h('span', { class: 'badge red' }, 'امروز: ' + num(d.today.broken.count) + ' شکسته') : h('span', { class: 'badge green' }, 'امروز بدون شکستگی'),
          d.today.dispatched.count ? h('span', { class: 'badge teal' }, 'ارسال امروز: ' + num(d.today.dispatched.count) + ' قطعه') : null,
          d.planned_batches ? h('span', { class: 'badge blue' }, num(d.planned_batches) + ' برنامه برش در انتظار') : null,
          d.open_loads.length ? h('span', { class: 'badge amber' }, num(d.open_loads.length) + ' بار باز در کوره') : null))));

    const orderRow = o => h('div', { class: 'ocard' + (o.late ? ' late' : ''), onclick: () => go('#/orders/' + o.id) },
      h('div', { class: 'no' }, fa(o.order_no)),
      h('div', null, h('div', { class: 'cust' }, o.customer_name), h('div', { class: 'meta' }, 'تحویل: ' + dueLabel(o.due_date) + ' · ' + num(o.pieces) + ' قطعه')),
      stateBadge(o.state, o.state_name),
      h('div', { class: 'prog' }, progressBar(o.progress), h('span', { class: 'small muted' }, fa(Math.round(o.progress)) + '٪')));

    el.appendChild(h('div', { class: 'grid g2' },
      h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'دیرکرد و تحویل نزدیک'), h('a', { href: '#/orders' }, 'همه سفارش‌ها ←')),
        (d.late_orders.length || d.due_soon_orders.length)
          ? h('div', { class: 'olist' }, d.late_orders.map(orderRow), d.due_soon_orders.map(orderRow))
          : h('div', { class: 'empty' }, 'همه سفارش‌ها طبق برنامه هستند')),
      h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'آخرین رویدادها')),
        d.activity.length ? h('div', { class: 'feed' }, d.activity.map(a => h('div', { class: 'feed-item' },
          h('span', { class: 'feed-kind ' + a.kind }), h('div', { style: { flex: 1 } }, a.text,
            a.user_name ? h('span', { class: 'muted small' }, ' — ' + a.user_name) : null),
          h('span', { class: 't' }, ago(a.at))))) : h('div', { class: 'empty' }, 'هنوز رویدادی ثبت نشده'))));
  }

  await load();
  return { el, refresh: load };
}
