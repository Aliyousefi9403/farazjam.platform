import { api, h, clear, num, fa, jdate, dueLabel, ago, go, progressBar, stateBadge, JWEEK, hasRole } from '../core.js';
import { icon, STAGE_ICON_NAME } from '../icons.js';

// Toman with a short unit: 1.2 میلیارد / 350 میلیون
export function toman(rial) {
  const t = (Number(rial) || 0) / 10;
  if (Math.abs(t) >= 1e9) return num(t / 1e9, 2) + ' میلیارد';
  if (Math.abs(t) >= 1e6) return num(t / 1e6, 0) + ' میلیون';
  return num(t, 0);
}

export default async function dashboard() {
  const el = h('div', { class: 'stack' });
  const boss = hasRole('manager');

  async function load() {
    const [d, fin] = await Promise.all([
      api('/api/dashboard'),
      boss ? api('/api/finance').catch(() => null) : Promise.resolve(null),
    ]);
    render(d, fin);
  }

  function tile(ic, label, value, sub, kind, href) {
    return h('div', { class: 'tile ' + (kind || ''), onclick: href ? () => go(href) : null },
      h('div', { class: 't-h' }, icon(ic, 17), label), h('div', { class: 't-v' }, value), h('div', { class: 't-s' }, sub));
  }

  function render(d, fin) {
    clear(el);
    const now = new Date();
    const cut = d.today.done.cutting || { count: 0, m2: 0 };
    const maxWip = Math.max(1, ...d.wip.map(s => s.count));

    el.appendChild(h('div', { class: 'row page-h' },
      h('div', null, h('h1', null, 'امروز در کارخانه'),
        h('div', { class: 'sub' }, JWEEK[now.getDay()] + ' ' + jdate(now.toISOString().slice(0, 10)))),
      h('button', { class: 'btn primary', onclick: () => go('#/orders/new') }, icon('plus', 18), 'سفارش جدید')));

    // The production line: one box per active station, ending at "ready".
    const cells = [];
    d.wip.forEach((s, i) => {
      const done = d.today.done[s.stage];
      const hot = s.count === maxWip && s.count >= 5;
      if (i) cells.push(h('div', { class: 'arrow' }));
      cells.push(h('div', { class: 'st' + (hot ? ' hot' : ''), onclick: () => go('#/scan/' + s.stage), title: 'منتظر در ' + s.name },
        h('div', { class: 'top' }, icon(STAGE_ICON_NAME[s.stage] || 'scan', 17), s.name),
        h('div', { class: 'n' }, num(s.count)),
        h('div', { class: 'm2' }, num(s.m2, 1) + ' متر مربع در صف'),
        h('div', { class: 'load' }, h('i', { style: { width: (100 * s.count / maxWip) + '%' } })),
        h('div', { class: 'today' }, done ? [icon('ready', 13), 'امروز ' + num(done.count) + ' قطعه'] : h('span', { style: { color: '#64748b' } }, 'امروز —'))));
    });
    cells.push(h('div', { class: 'arrow' }));
    cells.push(h('div', { class: 'st end', onclick: () => go('#/dispatch') },
      h('div', { class: 'top' }, icon('dispatch', 17), 'آماده تحویل'),
      h('div', { class: 'n' }, num(d.ready.count)),
      h('div', { class: 'm2' }, num(d.ready.m2, 1) + ' متر مربع'),
      h('div', { class: 'load' }, h('i', { style: { width: '100%' } })),
      h('div', { class: 'today' }, d.today.dispatched.count ? 'ارسال امروز ' + num(d.today.dispatched.count) : h('span', { style: { color: '#64748b' } }, num(d.orders.ready) + ' سفارش کامل'))));

    const inLine = d.wip.reduce((a, s) => a + s.count, 0);
    el.appendChild(h('div', { class: 'line-hero' },
      h('div', { class: 'lh-top' },
        h('div', null, h('h2', null, 'خط تولید — همین الان'), h('div', { class: 'sub' }, 'عدد بزرگ = قطعه‌های منتظر در هر ایستگاه · روی هر ایستگاه بزنید تا اسکن کنید')),
        h('div', { class: 'lh-stat' },
          h('div', null, h('b', null, num(inLine)), h('small', null, 'قطعه در خط')),
          h('div', null, h('b', null, num(cut.m2, 1)), h('small', null, 'م² برش امروز')),
          h('div', null, h('b', { style: d.today.broken.count ? { color: '#fca5a5' } : null }, num(d.today.broken.count)), h('small', null, 'شکسته امروز')))),
      h('div', { class: 'line' }, cells)));

    const tiles = [
      tile('orders', 'سفارش‌های باز', num(d.orders.open), d.orders.due_soon ? num(d.orders.due_soon) + ' تحویل در ۳ روز آینده' : 'تحویل نزدیک ندارد', '', '#/orders'),
      tile('alert', 'دیرکرد', num(d.orders.late), d.orders.late ? 'سفارش از موعد گذشته' : 'همه طبق برنامه', d.orders.late ? 'alert' : 'good', '#/orders'),
      tile('broken', 'شکستگی ۷ روز', fa(d.breakage_week.rate_pct) + '٪', num(d.breakage_week.total) + ' از ' + num(d.breakage_week.produced) + ' قطعه', d.breakage_week.rate_pct > 3 ? 'alert' : ''),
    ];
    if (fin && !fin.empty) {
      const k = fin.kpi;
      tiles.push(tile('finance', 'فروش ' + k.this_month_label, toman(k.this_month), deltaText(k.this_month, k.prev_month_to_date) + ' نسبت به همین روزِ ماه قبل', '', '#/finance'));
    } else {
      tiles.push(tile('cutting', 'برنامه‌های برش', num(d.planned_batches), num(d.open_loads.length) + ' بار باز در کوره', '', '#/cutting'));
    }
    el.appendChild(h('div', { class: 'grid g4' }, tiles));

    const maxDay = Math.max(1, ...d.daily.map(x => x.m2));
    const orderRow = o => h('div', { class: 'ocard' + (o.late ? ' late' : ''), onclick: () => go('#/orders/' + o.id) },
      h('div', { class: 'no' }, fa(o.order_no)),
      h('div', null, h('div', { class: 'cust' }, o.customer_name), h('div', { class: 'meta' }, 'تحویل: ' + dueLabel(o.due_date) + ' · ' + num(o.pieces) + ' قطعه')),
      stateBadge(o.state, o.state_name),
      h('div', { class: 'prog' }, progressBar(o.progress), h('span', { class: 'small muted' }, fa(Math.round(o.progress)) + '٪')));

    el.appendChild(h('div', { class: 'grid g2' },
      h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'دیرکرد و تحویل نزدیک'), h('a', { href: '#/orders' }, 'همه سفارش‌ها')),
        (d.late_orders.length || d.due_soon_orders.length)
          ? h('div', { class: 'olist' }, d.late_orders.map(orderRow), d.due_soon_orders.map(orderRow))
          : h('div', { class: 'empty' }, 'همه سفارش‌ها طبق برنامه هستند')),
      h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'برش ۷ روز اخیر'), h('span', { class: 'muted small' }, 'متر مربع')),
        h('div', { class: 'bars' }, d.daily.map((x, i) => h('div', { class: 'b' + (i === d.daily.length - 1 ? ' today' : '') },
          h('div', { class: 'v' }, x.m2 ? num(x.m2, 0) : ''),
          h('div', { class: 'bar', style: { height: Math.max(2, (x.m2 / maxDay) * 100) + '%' } }),
          h('div', { class: 'lbl' }, i === d.daily.length - 1 ? 'امروز' : JWEEK[new Date(x.day + 'T12:00:00Z').getUTCDay()])))))));

    el.appendChild(h('div', { class: 'card' },
      h('div', { class: 'card-h' }, h('h3', null, 'آخرین رویدادها')),
      d.activity.length ? h('div', { class: 'feed' }, d.activity.map(a => h('div', { class: 'feed-item' },
        h('span', { class: 'feed-kind ' + a.kind }), h('div', { style: { flex: 1 } }, a.text,
          a.user_name ? h('span', { class: 'muted small' }, ' — ' + a.user_name) : null),
        h('span', { class: 't' }, ago(a.at))))) : h('div', { class: 'empty' }, 'هنوز رویدادی ثبت نشده')));
  }

  await load();
  return { el, refresh: load };
}

export function deltaText(cur, prev) {
  if (!prev) return '';
  const p = Math.round(100 * (cur - prev) / prev);
  return (p >= 0 ? '▲ ' : '▼ ') + fa(Math.abs(p)) + '٪';
}
