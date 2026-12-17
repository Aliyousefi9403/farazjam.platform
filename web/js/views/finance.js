import { api, h, clear, num, fa, jdate, toast, hasRole } from '../core.js';
import { icon } from '../icons.js';
import { toman } from './dashboard.js';

function delta(cur, prev) {
  if (!prev) return null;
  const p = Math.round(100 * (cur - prev) / prev);
  return h('span', { class: 'delta ' + (p >= 0 ? 'up' : 'down') }, (p >= 0 ? '▲' : '▼') + ' ' + fa(Math.abs(p)) + '٪');
}

export default async function finance() {
  const el = h('div', { class: 'stack' });

  async function load() { render(await api('/api/finance')); }

  function importCard() {
    const input = h('input', { type: 'file', multiple: true, accept: '.csv', style: { display: 'none' } });
    input.onchange = async () => {
      const files = [];
      for (const f of input.files) files.push({ name: f.name, text: await f.text() });
      try {
        const r = await api('/api/finance/import', { method: 'POST', body: { files } });
        toast('وارد شد: ' + fa(r.imported.map(x => x.rows).reduce((a, b) => a + b, 0)) + ' ردیف', 'ok');
        load();
      } catch (e) { toast(e.message, 'err'); }
      input.value = '';
    };
    return h('div', { class: 'card' },
      h('div', { class: 'card-h' }, h('h3', null, 'دریافت اطلاعات از سپیدار')),
      h('ol', { class: 'small', style: { margin: 0, paddingInlineStart: '18px', lineHeight: 2 } },
        h('li', null, 'روی سرور (SERVER) فایل ', h('b', { class: 'ltr' }, 'tools\\sepidar-finance.bat'), ' را اجرا کنید. فقط می‌خواند، هیچ چیزی در سپیدار تغییر نمی‌کند.'),
        h('li', null, 'فایل‌ها در پوشه ', h('b', { class: 'ltr' }, '\\\\192.168.1.150\\Salon\\FJ-Finance'), ' ساخته می‌شوند و پلتفرم هر ۱۰ دقیقه خودش آن‌ها را می‌خواند.'),
        h('li', null, 'برای به‌روز ماندن خودکار، ', h('b', { class: 'ltr' }, 'sepidar-finance-every-hour.bat'), ' را یک بار اجرا کنید.')),
      hasRole('admin') ? h('div', { class: 'row', style: { marginTop: '12px' } },
        h('button', { class: 'btn sm', onclick: () => input.click() }, icon('plus', 16), 'یا فایل‌های CSV را دستی بارگذاری کنید'), input) : null);
  }

  function render(f) {
    clear(el);
    el.appendChild(h('div', { class: 'row page-h' },
      h('div', null, h('h1', null, 'فروش و مالی'),
        h('div', { class: 'sub' }, f.empty ? 'هنوز اطلاعاتی از سپیدار نیامده' :
          'از سپیدار (فقط خواندنی) · آخرین فاکتور: ' + jdate(f.last_invoice_date) + ' · مبالغ به تومان'))));
    if (f.empty) { el.appendChild(importCard()); return; }
    const k = f.kpi;

    const big = (label, value, sub, d) => h('div', { class: 'tile' },
      h('div', { class: 't-h' }, label), h('div', { class: 't-v' }, value),
      h('div', { class: 't-s row', style: { gap: '6px' } }, d, sub));
    el.appendChild(h('div', { class: 'grid g4' },
      big('فروش ' + k.this_month_label, toman(k.this_month), 'نسبت به همین روزِ ماه قبل', delta(k.this_month, k.prev_month_to_date)),
      big('فروش امسال (' + fa(k.year) + ')', toman(k.ytd), 'نسبت به همین مدت پارسال', delta(k.ytd, k.ytd_last_year_same_period)),
      big('مطالبات (طلب از مشتری)', toman(k.receivables), 'جمع مانده حساب مشتریان', null),
      big('میانگین هر فاکتور', toman(k.avg_invoice_365), num(k.invoices_365) + ' فاکتور در ۱۲ ماه · ' + num(k.active_customers_90) + ' مشتری فعال در ۹۰ روز', null)));

    const maxM = Math.max(1, ...f.months.map(m => m.sales));
    el.appendChild(h('div', { class: 'card' },
      h('div', { class: 'card-h' }, h('h3', null, 'فروش ماهانه — ۱۳ ماه اخیر'), h('span', { class: 'muted small' }, 'میلیون تومان')),
      h('div', { class: 'fin-chart' }, f.months.map((m, i) => h('div', { class: 'b' + (i === f.months.length - 1 ? ' cur' : ''), title: m.label + ': ' + toman(m.sales) + ' تومان · ' + fa(m.invoices) + ' فاکتور' },
        h('div', { class: 'v' }, m.sales ? num(m.sales / 1e7, 0) : ''),
        h('div', { class: 'bar', style: { height: Math.max(1, 100 * m.sales / maxM) + '%' } }),
        h('div', { class: 'lbl' }, m.label.split(' ')[0]))))));

    const rank = (rows, val, sub) => rows.length ? h('div', { class: 'rank' }, rows.map((r, i) => {
      const max = val(rows[0]) || 1;
      return [h('div', { class: 'r' }, h('span', { class: 'i' }, fa(i + 1)), h('span', { class: 'nm', title: r.name || r.item }, r.name || r.item),
        h('b', { class: 'small' }, sub(r))),
      h('div', { class: 'r' }, h('span'), h('div', { class: 'meter' }, h('i', { style: { width: (100 * val(r) / max) + '%' } })))];
    })) : h('div', { class: 'empty' }, 'موردی نیست');

    el.appendChild(h('div', { class: 'grid g2' },
      h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'بهترین مشتری‌ها (۱۲ ماه)')),
        rank(f.top_customers, r => r.sales, r => toman(r.sales) + ' · ' + num(r.share, 1) + '٪')),
      h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'مشتری‌های خوابیده'), h('span', { class: 'badge amber' }, 'فرصت تماس')),
        h('div', { class: 'muted small', style: { marginBottom: '10px' } }, 'امسال حداقل ۳ بار خرید کرده‌اند ولی ۹۰ روز است خبری نیست. یک تماس ساده معمولاً برشان می‌گرداند.'),
        rank(f.sleeping_customers, r => r.sales, r => 'آخرین: ' + jdate(r.last)))));

    el.appendChild(h('div', { class: 'grid g2' },
      h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'پرفروش‌ترین کالاها (۱۲ ماه)')),
        rank(f.top_items, r => r.sales, r => toman(r.sales))),
      h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'بیشترین طلب از مشتری')),
        rank(f.receivables, r => r.remaining, r => toman(r.remaining)))));

    el.appendChild(importCard());
  }

  await load();
  return { el, refresh: load };
}
