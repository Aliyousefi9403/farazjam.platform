import { api, h, clear, num, fa, go, toast, promptDialog, state, hasRole, ago, when, toLatin, qrSvg } from '../core.js';

export default async function settings() {
  const el = h('div', { class: 'stack' });

  async function load() {
    clear(el);
    const u = state.user;
    el.appendChild(h('div', { class: 'page-h' }, h('div', null, h('h1', null, 'تنظیمات'), h('div', { class: 'sub' }, u.full_name + ' · ' + u.role_name))));

    // Quick links (mobile "more" menu)
    el.appendChild(h('div', { class: 'stations' },
      [['#/insights', '✦', 'هوش تولید'], ['#/cutting', '✂', 'برنامه برش'], ['#/offcuts', '▦', 'ته‌برش‌ها'], ['#/search', '⌕', 'جستجو'], ['#/scan?pick', '⌁', 'انتخاب ایستگاه'],
        hasRole('office') ? ['#/orders', '☰', 'سفارش‌ها'] : null, hasRole('manager') ? ['#/cameras', '◉', 'دوربین‌ها'] : null].filter(x => x && (x[0] !== '#/insights' || hasRole('office'))).map(([href, ico, label]) =>
        h('button', { class: 'station-btn', onclick: () => go(href) }, h('div', { class: 'ico' }, ico), h('b', null, label)))));

    const theme = (() => { try { return localStorage.getItem('fj_theme') || 'auto'; } catch (e) { return 'auto'; } })();
    el.appendChild(h('div', { class: 'card' }, h('h3', { style: { marginBottom: '10px' } }, 'حساب من'),
      h('div', { class: 'row' },
        h('button', { class: 'btn', onclick: async () => {
          const r = await promptDialog('تغییر رمز', [{ name: 'old_pin', label: 'رمز فعلی', type: 'password', inputmode: 'numeric', required: true },
            { name: 'new_pin', label: 'رمز جدید (۴ تا ۱۲ رقم)', type: 'password', inputmode: 'numeric', required: true }]);
          if (!r) return;
          try { await api('/api/me/pin', { method: 'POST', body: r }); toast('رمز تغییر کرد', 'success'); } catch (e) { toast(e.message, 'error'); }
        } }, 'تغییر رمز'),
        h('div', { class: 'seg' }, [['auto', 'خودکار'], ['light', 'روشن'], ['dark', 'تیره']].map(([k, l]) => h('button', { class: k === theme ? 'on' : '', onclick: () => {
          try { localStorage.setItem('fj_theme', k); } catch (e) { /* ignore */ }
          if (k === 'auto') document.documentElement.removeAttribute('data-theme'); else document.documentElement.setAttribute('data-theme', k);
          load();
        } }, l))),
        h('button', { class: 'btn ghost', style: { color: 'var(--red)' }, onclick: () => window.dispatchEvent(new Event('fj:logout-click')) }, 'خروج از حساب'))));

    if (hasRole('manager')) {
      const gt = await api('/api/glass-types');
      const inp = h('input', { type: 'text', placeholder: 'نوع جدید، مثلاً «رفلکس نقره‌ای»' });
      el.appendChild(h('div', { class: 'card' }, h('h3', { style: { marginBottom: '10px' } }, 'انواع شیشه'),
        h('div', { class: 'row', style: { marginBottom: '10px' } }, gt.items.map(g => h('button', { class: 'badge ' + (g.active ? 'brand' : 'gray'), style: { border: 0, cursor: 'pointer' },
          title: g.active ? 'غیرفعال کردن' : 'فعال کردن', onclick: async () => {
            await api('/api/glass-types/' + g.id, { method: 'PATCH', body: { active: !g.active } });
            state.meta = await api('/api/meta'); load();
          } }, g.name, g.active ? '' : ' (غیرفعال)'))),
        h('form', { class: 'row', onsubmit: async e => {
          e.preventDefault();
          try { await api('/api/glass-types', { method: 'POST', body: { name: inp.value } }); state.meta = await api('/api/meta'); load(); } catch (ex) { toast(ex.message, 'error'); }
        } }, h('div', { style: { flex: 1 } }, inp), h('button', { class: 'btn', type: 'submit' }, 'افزودن'))));
    }

    if (hasRole('admin')) {
      const [users, backups] = await Promise.all([api('/api/users'), api('/api/admin/backups')]);
      const roleOpts = Object.entries(state.meta.roles).map(([value, label]) => ({ value, label }));
      const stationOpts = [{ value: '', label: 'همه ایستگاه‌ها (قفل نیست)' }].concat(state.meta.stages.map(s => ({ value: s.code, label: 'فقط ' + s.name })));
      el.appendChild(h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'کاربران'), h('button', { class: 'btn primary sm', onclick: async () => {
          const r = await promptDialog('کاربر جدید', [
            { name: 'full_name', label: 'نام و نام خانوادگی', required: true },
            { name: 'username', label: 'نام کاربری (انگلیسی)', required: true, placeholder: 'مثلاً reza' },
            { name: 'role', label: 'نقش', options: roleOpts, value: 'floor' },
            { name: 'station', label: 'قفل ایستگاه (برای گوشی‌های اسکن)', options: stationOpts, value: '' },
            { name: 'pin', label: 'رمز (۴ تا ۱۲ رقم)', inputmode: 'numeric', required: true }]);
          if (!r) return;
          try { await api('/api/users', { method: 'POST', body: r }); toast('کاربر ساخته شد', 'success'); load(); } catch (e) { toast(e.message, 'error'); }
        } }, '+ کاربر')),
        h('p', { class: 'muted small' }, 'سالن تولید: فقط اسکن و کوره و بارگیری · دفتر: + ثبت سفارش · مدیریت: + تنظیمات · مدیر سیستم: همه چیز'),
        h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
          h('thead', null, h('tr', null, ['نام', 'نام کاربری', 'نقش', 'ایستگاه', 'آخرین ورود', 'وضعیت', ''].map(t => h('th', null, t)))),
          h('tbody', null, users.items.map(x => h('tr', { style: { opacity: x.active ? 1 : 0.5 } },
            h('td', null, h('b', null, x.full_name)), h('td', { class: 'ltr' }, x.username), h('td', null, x.role_name),
            h('td', null, x.station ? h('span', { class: 'badge brand' }, '🔒 ' + state.meta.stages.find(s => s.code === x.station).name) : '—'),
            h('td', { class: 'muted small' }, x.last_seen ? ago(x.last_seen) : '—'),
            h('td', null, x.active ? h('span', { class: 'badge green' }, 'فعال') : h('span', { class: 'badge gray' }, 'غیرفعال')),
            h('td', null, h('button', { class: 'btn ghost sm', onclick: async () => {
              const r = await promptDialog('ویرایش ' + x.full_name, [
                { name: 'full_name', label: 'نام', value: x.full_name },
                { name: 'role', label: 'نقش', options: roleOpts, value: x.role },
                { name: 'station', label: 'قفل ایستگاه', options: stationOpts, value: x.station || '' },
                { name: 'active', label: 'وضعیت', options: [{ value: '1', label: 'فعال' }, { value: '0', label: 'غیرفعال' }], value: x.active ? '1' : '0' },
                { name: 'pin', label: 'رمز جدید (خالی = بدون تغییر)', inputmode: 'numeric' }]);
              if (!r) return;
              const body = { full_name: r.full_name, role: r.role, active: r.active === '1', station: r.station };
              if (r.pin) body.pin = r.pin;
              try { await api('/api/users/' + x.id, { method: 'PATCH', body }); toast('ذخیره شد', 'success'); load(); } catch (e) { toast(e.message, 'error'); }
            } }, 'ویرایش')))))))));

      const fileIn = h('input', { type: 'file', accept: '.csv,.txt', style: { display: 'none' }, onchange: async e => {
        const f = e.target.files[0]; if (!f) return;
        const buf = await f.arrayBuffer();
        let text = new TextDecoder('utf-8').decode(buf);
        if (text.includes('\uFFFD')) text = new TextDecoder('windows-1256').decode(buf);
        try {
          const r = await api('/api/admin/customers/import', { method: 'POST', body: { text } });
          toast(num(r.added) + ' مشتری جدید، ' + num(r.updated) + ' به‌روز شد (ستون نام: ' + r.columns.name + ')', 'success');
        } catch (err) { toast(err.message, 'error'); }
        e.target.value = '';
      } });
      el.appendChild(h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'ورود مشتری‌ها از سپیدار'), h('button', { class: 'btn sm', onclick: () => fileIn.click() }, '⬆ انتخاب فایل CSV'), fileIn),
        h('p', { class: 'muted small' }, 'در سپیدار فهرست طرف‌حساب‌ها (مشتری‌ها) را به اکسل ببرید، در اکسل Save As ← «CSV UTF-8» بزنید و اینجا انتخاب کنید. ستون‌های نام، تلفن/موبایل، آدرس و کد خودکار پیدا می‌شوند. مشتری تکراری دوباره ساخته نمی‌شود. هیچ چیزی در سپیدار تغییر نمی‌کند.')));

      const tokens = await api('/api/admin/tokens');
      el.appendChild(h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'کلیدهای دسترسی عامل‌های هوشمند'), h('button', { class: 'btn sm', onclick: async () => {
          const r = await promptDialog('کلید جدید برای عامل', [{ name: 'name', label: 'نام عامل', placeholder: 'مثلاً production', required: true },
            { name: 'scope', label: 'دسترسی', options: [{ value: 'suggest', label: 'خواندن + ثبت پیشنهاد' }, { value: 'read', label: 'فقط خواندن' }] }]);
          if (!r) return;
          try {
            const t = await api('/api/admin/tokens', { method: 'POST', body: r });
            await promptDialog('این کلید را الان کپی کنید (دوباره نمایش داده نمی‌شود)', [{ name: 'k', label: 'کلید', value: t.token }], { ok: 'کپی کردم' });
            load();
          } catch (e) { toast(e.message, 'error'); }
        } }, '+ کلید')),
        h('p', { class: 'muted small' }, 'عامل‌ها (روی کامپیوتر شما در لندن یا لپ‌تاپ) با این کلید فقط می‌خوانند و پیشنهاد می‌دهند؛ هیچ تغییری در سفارش یا پول نمی‌دهند. هر پیشنهاد در «هوش تولید» منتظر تأیید است.'),
        tokens.items.length ? h('div', { class: 'feed' }, tokens.items.map(t => h('div', { class: 'feed-item', style: { opacity: t.active ? 1 : 0.5 } },
          h('b', { style: { flex: 1 } }, t.name), h('span', { class: 'badge' }, t.scope === 'read' ? 'فقط خواندن' : 'خواندن + پیشنهاد'),
          h('span', { class: 'muted small' }, t.last_used ? 'آخرین استفاده ' + ago(t.last_used) : 'استفاده نشده'),
          t.active ? h('button', { class: 'btn ghost sm', onclick: async () => { await api('/api/admin/tokens/' + t.id + '/revoke', { method: 'POST' }); load(); } }, 'باطل') : h('span', { class: 'muted small' }, 'باطل شده')))) : null));

      const cam = await api('/api/cameras');
      const cs = cam.settings;
      const namesText = Object.entries(cs.names || {}).map(([k, v]) => k + ' = ' + v).join('\n');
      const camForm = {
        brand: h('select', null, [['hikvision', 'Hikvision / HiLook / OEM'], ['dahua', 'Dahua'], ['custom', 'دیگر (مسیر دستی)']].map(([v, l]) => h('option', { value: v, selected: cs.brand === v }, l))),
        host: h('input', { value: cs.host || '', placeholder: '192.168.1.64', dir: 'ltr', inputmode: 'decimal' }),
        port: h('input', { value: String(cs.port || 80), dir: 'ltr', inputmode: 'numeric' }),
        user: h('input', { value: cs.user || '', dir: 'ltr', autocomplete: 'off' }),
        password: h('input', { type: 'password', placeholder: cs.has_password ? '•••••• (برای تغییر بنویسید)' : '', dir: 'ltr', autocomplete: 'new-password' }),
        channels: h('input', { value: String(cs.channels || 32), dir: 'ltr', inputmode: 'numeric' }),
        hidden: h('input', { value: (cs.hidden || []).join(', '), dir: 'ltr', placeholder: 'مثلاً 29, 30' }),
        names: h('textarea', { rows: 6, placeholder: '1 = میز برش\n2 = کوره\n3 = درب ورودی' }, namesText),
      };
      const field = (label, input) => h('label', { class: 'field' }, h('span', null, label), input);
      el.appendChild(h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'دوربین‌ها (دستگاه ضبط / NVR)'), h('button', { class: 'btn sm', onclick: () => go('#/cameras') }, '◉ دیدن دوربین‌ها')),
        h('p', { class: 'muted small' }, 'فقط شبکه داخلی. روی دستگاه ضبط یک کاربر جدید فقط با اجازه «Live View / مشاهده زنده» بسازید (نه admin) و اینجا وارد کنید. رمز فقط روی سرور کارخانه می‌ماند و به مرورگر یا لندن فرستاده نمی‌شود.'),
        h('div', { class: 'form' },
          field('نوع دستگاه', camForm.brand), field('آدرس IP دستگاه ضبط', camForm.host), field('پورت وب (معمولاً 80)', camForm.port),
          field('نام کاربری (فقط مشاهده)', camForm.user), field('رمز', camForm.password), field('تعداد کانال', camForm.channels),
          field('کانال‌های پنهان (خالی/بی‌استفاده)', camForm.hidden), field('نام هر دوربین (هر خط: شماره = نام)', camForm.names),
          h('button', { class: 'btn primary', onclick: async () => {
            const names = {};
            for (const line of toLatin(camForm.names.value).split('\n')) {
              const m = line.match(/^\s*(\d+)\s*[=:]\s*(.+?)\s*$/);
              if (m) names[m[1]] = m[2];
            }
            const body = { brand: camForm.brand.value, host: toLatin(camForm.host.value).trim(), port: toLatin(camForm.port.value), user: camForm.user.value.trim(),
              channels: toLatin(camForm.channels.value), names,
              hidden: toLatin(camForm.hidden.value).split(/[^0-9]+/).filter(Boolean).map(Number) };
            if (camForm.password.value) body.password = camForm.password.value;
            try { await api('/api/cameras/settings', { method: 'POST', body }); toast('ذخیره شد', 'success'); load(); } catch (e) { toast(e.message, 'error'); }
          } }, 'ذخیره'))));

      const ow = (await api('/api/optyway/settings')).settings;
      const sample = { w: 1250, h: 800, qty: 1, label: 'TEST-01', order: '1001', customer: '', thickness: 6, glass: '', n: 1 };
      const fmt = mm => { let v = ow.units === 'cm' ? mm / 10 : mm; return String(Math.round(v * 10) / 10).replace('.', ow.decimal_sep); };
      const renderRow = (t, keys) => t.replace(/\{([A-Za-z]+)\}/g, (m, k) => k === 'TAB' ? '\t' : k === 'ENTER' ? (keys ? '\r' : '⏎') : (k === 'w' || k === 'h') ? fmt(sample[k]) : String(sample[k] ?? ''));
      const testPayload = renderRow(ow.key_row, true).repeat(1);
      el.appendChild(h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'دستگاه برش (اپتی‌وی)'), h('button', { class: 'btn sm', onclick: async () => {
          const r = await promptDialog('تنظیم ورود سفارش به اپتی‌وی', [
            { name: 'mode', label: 'ردیف‌ها', value: ow.mode, options: [{ value: 'pieces', label: 'هر قطعه یک ردیف (کد قطعه در Label)' }, { value: 'sizes', label: 'هر اندازه یک ردیف با تعداد' }] },
            { name: 'units', label: 'واحد اندازه در اپتی‌وی', value: ow.units, options: [{ value: 'mm', label: 'میلی‌متر' }, { value: 'cm', label: 'سانتی‌متر' }] },
            { name: 'decimal_sep', label: 'جداکننده اعشار', value: ow.decimal_sep, options: ['.', ','] },
            { name: 'key_row', label: 'الگوی تایپ با اسکنر', value: ow.key_row },
            { name: 'rows_per_qr', label: 'چند ردیف در هر QR', value: String(ow.rows_per_qr), inputmode: 'numeric' },
            { name: 'file_header', label: 'سطر اول فایل (اختیاری)', value: ow.file_header },
            { name: 'file_row', label: 'الگوی هر سطر فایل', value: ow.file_row },
            { name: 'file_ext', label: 'پسوند فایل', value: ow.file_ext },
            { name: 'file_encoding', label: 'کدگذاری فایل', value: ow.file_encoding, options: ['cp1252', 'ascii', 'utf-8', 'utf-8-sig', 'cp1256'] },
            { name: 'file_dir', label: 'پوشه مشترک روی این کامپیوتر (اختیاری)', value: ow.file_dir, placeholder: 'C:\\farazjam-platform\\optyway' }]);
          if (!r) return;
          try { await api('/api/optyway/settings', { method: 'POST', body: r }); toast('ذخیره شد', 'success'); load(); } catch (e) { toast(e.message, 'error'); }
        } }, 'ویرایش')),
        h('p', { class: 'muted small' }, 'اسکنر QR که به کامپیوتر دستگاه برش وصل است مثل کیبورد تایپ می‌کند. هر کد در صفحه «ارسال به دستگاه برش» یک ردیف سفارش را با Tab و Enter در جدول اپتی‌وی می‌نویسد. نشانه‌ها: ',
          h('span', { class: 'ltr' }, '{w} {h} {qty} {label} {order} {n} {TAB} {ENTER}')),
        h('div', { class: 'row', style: { alignItems: 'flex-start', gap: '16px', flexWrap: 'wrap' } },
          h('div', { style: { textAlign: 'center' } }, qrSvg(testPayload, 140), h('div', { class: 'small muted' }, 'کد آزمایشی')),
          h('div', { class: 'small', style: { flex: 1, minWidth: '220px' } },
            h('div', null, 'الگوی اسکنر: ', h('b', { class: 'ltr' }, ow.key_row)),
            h('div', null, 'خروجی نمونه: ', h('bdi', { dir: 'ltr', style: { fontWeight: 700, fontFeatureSettings: 'normal', fontFamily: 'Tahoma, Arial, sans-serif' } }, renderRow(ow.key_row, false).replace(/\t/g, ' ⇥ '))),
            h('div', null, 'واحد: ', ow.units === 'cm' ? 'سانتی‌متر' : 'میلی‌متر', ' · ', ow.mode === 'pieces' ? 'هر قطعه یک ردیف' : 'هر اندازه یک ردیف'),
            h('div', null, 'فایل: ', h('b', { class: 'ltr' }, ow.file_row), ' ', h('span', { class: 'ltr muted' }, ow.file_ext + ' · ' + ow.file_encoding)),
            h('div', null, 'پوشه: ', ow.file_dir ? h('b', { class: 'ltr' }, ow.file_dir) : 'تعیین نشده'),
            h('p', { class: 'muted' }, 'آزمایش: Notepad را روی کامپیوتر دستگاه برش باز کنید و کد آزمایشی را اسکن کنید. باید همان «خروجی نمونه» بالا را ببینید (⇥ یعنی Tab، ⏎ یعنی رفتن به خط بعد).')))));

      el.appendChild(h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'پشتیبان‌گیری'), h('button', { class: 'btn sm', onclick: async () => {
          try { const r = await api('/api/admin/backup', { method: 'POST' }); toast('پشتیبان ساخته شد: ' + r.name, 'success'); load(); } catch (e) { toast(e.message, 'error'); }
        } }, 'پشتیبان‌گیری الان')),
        h('p', { class: 'muted small' }, 'پشتیبان خودکار هر ' + fa(state.meta.config.backup_interval_hours || 6) + ' ساعت. پوشه: ', h('span', { class: 'ltr' }, backups.dir),
          '. این پوشه را هر هفته روی فلش یا کامپیوتر دیگری کپی کنید.'),
        h('div', { class: 'feed' }, backups.items.slice(0, 8).map(b => h('div', { class: 'feed-item' }, h('span', { class: 'ltr', style: { flex: 1 } }, b.name),
          h('span', { class: 'muted small' }, num(b.size / 1024, 0) + ' KB · ' + ago(b.modified)))))));
    }
    el.appendChild(h('div', { class: 'muted small', style: { textAlign: 'center' } }, 'نسخه ' + state.meta.version));
  }

  await load();
  return { el };
}
