/* Định dạng biển số dùng chung cho web và server giả. Giống hệt fmt_plate() trong server/logic.py:
   module AI trả "59-P1 664.80" (dòng trên, dấu cách, dòng dưới); dạng cũ "59X1-12345" được đổi về dạng này. */
(function () {
  const norm = p => String(p || '').toUpperCase().replace(/[\s.\-]/g, '');
  // Seri 2 ký tự (59-P1, 51-AB), 3 ký tự kiểu xe máy điện (29-MĐ1), 1 chữ là ô tô (51A). Chữ Đ hợp lệ.
  const RX = [[/^(\d{2})([A-ZĐ][A-ZĐ0-9])(\d{4,5})$/, true], [/^(\d{2})([A-ZĐ]{2}\d)(\d{4,5})$/, true], [/^(\d{2})([A-ZĐ])(\d{4,5})$/, false]];
  const TOP = /^(\d{2})([A-ZĐ][A-ZĐ0-9]?\d?)$/;
  const join = (a, b, c, moto) => { const bot = c.length === 5 ? c.slice(0, 3) + '.' + c.slice(3) : c; return moto ? `${a}-${b} ${bot}` : `${a}${b} ${bot}`; };
  function fmt(p) {
    if (!p) return p;
    const raw = String(p).trim().toUpperCase().split(/\s+/).join(' ');
    const n = norm(raw);
    if (n.startsWith('UNKNOWN')) return raw;
    const parts = raw.split(' ');
    if (parts.length === 2) {   // người gõ có tách hai dòng thì giữ đúng chỗ tách
      const t = norm(parts[0]).match(TOP), c = norm(parts[1]);
      if (t && /^\d{4,5}$/.test(c)) return join(t[1], t[2], c, t[2].length > 1);
    }
    for (const [rx, moto] of RX) { const m = n.match(rx); if (m) return join(m[1], m[2], m[3], moto); }
    return raw;
  }
  // hai dòng để vẽ biển nhôm: ["59-P1", "664.80"]
  function lines(p) {
    if (!p) return ['—', ''];
    const f = fmt(p), i = f.indexOf(' ');
    if (i > 0) return [f.slice(0, i), f.slice(i + 1)];
    const k = f.indexOf('-');
    return k > 0 ? [f.slice(0, k), f.slice(k + 1)] : [f, ''];
  }
  const valid = p => /^[0-9A-ZĐ]{6,10}$/.test(norm(p));
  window.GV_PLATE = { norm, fmt, lines, valid };
})();
