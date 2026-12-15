import { api, h, clear, num, fa, go, toast, promptDialog, state, hasRole, ago, when, toLatin } from '../core.js';

export default async function settings() {
  const el = h('div', { class: 'stack' });

  async function load() {
    clear(el);
    const u = state.user;
    el.appendChild(h('div', { class: 'page-h' }, h('div', null, h('h1', null, 'تنظیمات'), h('div', { class: 'sub' }, u.full_name + ' · ' + u.role_name))));

    // Quick links (mobile "more" menu)
    el.appendChild(h('div', { class: 'stations' },
      [['#/cutting', '✂', 'برنامه برش'], ['#/offcuts', '▦', 'ته‌برش‌ها'], ['#/search', '⌕', 'جستجو'], ['#/scan?pick', '⌁', 'انتخاب ایستگاه'],
        hasRole('office') ? ['#/orders', '☰', 'سفارش‌ها'] : null].filter(Boolean).map(([href, ico, label]) =>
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
      el.appendChild(h('div', { class: 'card' },
        h('div', { class: 'card-h' }, h('h3', null, 'کاربران'), h('button', { class: 'btn primary sm', onclick: async () => {
          const r = await promptDialog('کاربر جدید', [
            { name: 'full_name', label: 'نام و نام خانوادگی', required: true },
            { name: 'username', label: 'نام کاربری (انگلیسی)', required: true, placeholder: 'مثلاً reza' },
            { name: 'role', label: 'نقش', options: roleOpts, value: 'floor' },
            { name: 'pin', label: 'رمز (۴ تا ۱۲ رقم)', inputmode: 'numeric', required: true }]);
          if (!r) return;
          try { await api('/api/users', { method: 'POST', body: r }); toast('کاربر ساخته شد', 'success'); load(); } catch (e) { toast(e.message, 'error'); }
        } }, '+ کاربر')),
        h('p', { class: 'muted small' }, 'سالن تولید: فقط اسکن و کوره و بارگیری · دفتر: + ثبت سفارش · مدیریت: + تنظیمات · مدیر سیستم: همه چیز'),
        h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
          h('thead', null, h('tr', null, ['نام', 'نام کاربری', 'نقش', 'آخرین ورود', 'وضعیت', ''].map(t => h('th', null, t)))),
          h('tbody', null, users.items.map(x => h('tr', { style: { opacity: x.active ? 1 : 0.5 } },
            h('td', null, h('b', null, x.full_name)), h('td', { class: 'ltr' }, x.username), h('td', null, x.role_name),
            h('td', { class: 'muted small' }, x.last_seen ? ago(x.last_seen) : '—'),
            h('td', null, x.active ? h('span', { class: 'badge green' }, 'فعال') : h('span', { class: 'badge gray' }, 'غیرفعال')),
            h('td', null, h('button', { class: 'btn ghost sm', onclick: async () => {
              const r = await promptDialog('ویرایش ' + x.full_name, [
                { name: 'full_name', label: 'نام', value: x.full_name },
                { name: 'role', label: 'نقش', options: roleOpts, value: x.role },
                { name: 'active', label: 'وضعیت', options: [{ value: '1', label: 'فعال' }, { value: '0', label: 'غیرفعال' }], value: x.active ? '1' : '0' },
                { name: 'pin', label: 'رمز جدید (خالی = بدون تغییر)', inputmode: 'numeric' }]);
              if (!r) return;
              const body = { full_name: r.full_name, role: r.role, active: r.active === '1' };
              if (r.pin) body.pin = r.pin;
              try { await api('/api/users/' + x.id, { method: 'PATCH', body }); toast('ذخیره شد', 'success'); load(); } catch (e) { toast(e.message, 'error'); }
            } }, 'ویرایش')))))))));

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
