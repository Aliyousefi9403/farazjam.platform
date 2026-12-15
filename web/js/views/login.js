import { api, h, toLatin } from '../core.js';

const DEMO = [['admin', '1111', 'مدیر سیستم'], ['manager', '4444', 'مدیریت'], ['office', '2222', 'دفتر'], ['floor', '3333', 'سالن تولید'], ['edge', '5555', 'گوشی قفل‌شده سنگ‌زنی']];

export default function login({ demo, logo, onLogin }) {
  const user = h('input', { type: 'text', autocomplete: 'username', autocapitalize: 'off', spellcheck: false, dir: 'ltr', required: true });
  const pin = h('input', { type: 'password', class: 'pin', inputmode: 'numeric', autocomplete: 'current-password', required: true });
  const err = h('div', { class: 'hidden', style: { color: '#fca5a5', fontWeight: 700, fontSize: '14px' } });
  const btn = h('button', { class: 'btn primary lg block', type: 'submit' }, 'ورود');

  async function submit(e) {
    if (e) e.preventDefault();
    err.classList.add('hidden');
    btn.disabled = true;
    try {
      const r = await api('/api/login', { method: 'POST', body: { username: toLatin(user.value).trim(), pin: toLatin(pin.value).trim() } });
      await onLogin(r.user);
    } catch (ex) {
      err.textContent = ex.message;
      err.classList.remove('hidden');
      pin.value = '';
      pin.focus();
    } finally {
      btn.disabled = false;
    }
  }

  const el = h('div', { class: 'login' },
    h('div', { class: 'login-card' },
      h('div', { class: 'brand' }, h('div', { class: 'brand-mark', html: logo }),
        h('div', null, h('b', null, 'فرازجام'), h('small', null, 'سامانه پیگیری تولید شیشه سکوریت'))),
      h('form', { class: 'form', onsubmit: submit },
        h('label', { class: 'field' }, h('span', null, 'نام کاربری'), user),
        h('label', { class: 'field' }, h('span', null, 'رمز (PIN)'), pin),
        err, btn),
      demo ? h('div', null,
        h('div', { style: { marginTop: '22px', fontSize: '13px', color: '#9fb0c5' } }, 'نسخه نمایشی — ورود سریع:'),
        h('div', { class: 'demo-users' }, DEMO.map(([u, p, label]) =>
          h('button', { type: 'button', onclick: () => { user.value = u; pin.value = p; submit(); } }, h('b', null, label), u + ' / ' + p)))) : null));
  setTimeout(() => user.focus(), 50);
  return el;
}
