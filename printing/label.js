// Draws 60 x 40 mm labels on a canvas (8 dots/mm = 480 x 320) and returns 1-bit rows (base64).
// Input: ITEMS (from app.domain.labels) and D (dots per mm). Runs in headless Edge/Chromium.
(function () {
  const PD = '۰۱۲۳۴۵۶۷۸۹';
  const fa = s => String(s).replace(/[0-9]/g, d => PD[d]);
  const cm = mm => { const v = Math.round(Number(mm)) / 10; return (v % 1 ? v.toFixed(1) : String(v)); };
  const out = ITEMS.map(it => {
    const c = document.createElement('canvas'), g = c.getContext('2d');
    c.width = 60 * D; c.height = 40 * D;
    g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.fillStyle = '#000';
    g.scale(D, D);
    function txt(s, x, y, size, maxW, align, dir) {
      g.font = 'bold ' + size + 'px Tahoma, "DejaVu Sans", Arial, sans-serif';
      g.textAlign = align || 'right'; g.direction = dir || 'rtl';
      g.fillText(String(s), x, y, maxW);
    }
    if (it.kind === 'sheet') {
      // Sheet header: black band, "sheet k of N", piece count, glass, first sizes.
      g.fillRect(0, 0, 60, 11);
      g.fillStyle = '#fff';
      txt(it.sheet_no ? 'ورق ' + fa(it.sheet_no) + ' از ' + fa(it.sheet_count) : 'بزرگ‌تر از ورق', 58, 8.2, 6.4, 40);
      txt('برش ' + fa(it.batch_no), 2, 8, 3.6, 16, 'left');
      g.fillStyle = '#000';
      txt(fa(it.count) + ' قطعه', 58, 20, 6.2, 56);
      txt(fa(it.thickness) + ' میل ' + (it.glass_type || ''), 58, 26.5, 3.8, 56);
      const sz = (it.sizes || []).map(s => cm(s[0]) + '×' + cm(s[1])).join('  ');
      txt(sz, 2, 32.5, 3.0, 56, 'left', 'ltr');
      g.fillRect(2, 35, 56, 0.4);
      txt('برچسب‌های بعدی مال همین ورق است', 58, 39, 2.6, 56);
    } else {
    // header: piece code (left) and unit n/N (right)
    txt(it.code, 2, 5, 3.6, 38, 'left', 'ltr');
    if (it.kind === 'piece') txt(fa(it.unit_no) + '/' + fa(it.total_units), 58, 5, 3.4, 16);
    else txt('ته‌برش', 58, 5, 3.4, 16);
    g.fillRect(2, 6.6, 56, 0.3);
    // QR on the left, 24 mm
    const qr = qrcode(0, 'M'); qr.addData(it.payload); qr.make();
    const n = qr.getModuleCount(), px = Math.floor(23 * D / (n + 2)) / D, q0x = 1.5 + px, q0y = 8 + px;
    for (let r = 0; r < n; r++) for (let k = 0; k < n; k++) if (qr.isDark(r, k)) g.fillRect(q0x + k * px, q0y + r * px, px + 0.01, px + 0.01);
    // right side: size (cm, width x height, left-to-right), customer, glass, tags
    txt(cm(it.width_mm) + ' × ' + cm(it.height_mm), 58, 14.5, 6.2, 33, 'right', 'ltr');
    if (it.kind === 'piece') {
      txt(it.customer_name || '', 58, 20.5, 3.8, 33);
      txt(fa(it.thickness) + ' میل ' + (it.glass_type || '') + (it.spacer_mm ? '  |  اسپیسر ' + fa(it.spacer_mm) : ''), 58, 25.5, 3.3, 33);
      const tags = [];
      if (it.tempered) tags.push('سکوریت');
      if (it.pane) tags.push((it.laminated ? 'لمینت ' : 'دوجداره ') + it.pane);
      if (it.holes) tags.push(fa(it.holes) + ' سوراخ');
      if (it.edging) tags.push('ابزار');
      if (it.remake) tags.push('جایگزین');
      txt(tags.join('  |  '), 58, 30.5, 3.2, 33);
      const foot = [];
      if (it.priority) foot.push('فوری');
      if (it.sheet_no) foot.push('ورق ' + fa(it.sheet_no));
      if (it.order_no) foot.push('سفارش ' + fa(it.order_no));
      txt(foot.join('  |  '), 58, 36, 3.2, 33);
    } else {
      txt(fa(it.thickness) + ' میل ' + (it.glass_type || ''), 58, 21, 3.5, 33);
      txt('قفسه ' + (it.rack || '—'), 58, 27, 3.5, 33);
    }
    txt('سانتی‌متر', 58, 39, 2.4, 20);
    }
    // pack to 1 bit per pixel (1 = white), rows top-down
    const a = g.getImageData(0, 0, c.width, c.height).data;
    let raw = '';
    for (let i = 0; i < a.length; i += 32) {
      let b = 0; for (let j = 0; j < 8; j++) b = b * 2 + (a[i + j * 4] > 140 ? 1 : 0);
      raw += String.fromCharCode(b);
    }
    return btoa(raw);
  });
  document.body.textContent = 'FJOUT' + JSON.stringify(out) + 'FJEND';
})();
