/* Định dạng biển số dùng chung cho web và server giả. Giống hệt fmt_plate() trong server/logic.py:
   module AI trả "59-P1 664.80" (dòng trên, dấu cách, dòng dưới); dạng cũ "59X1-12345" được đổi về dạng này. */
(function () {
  const norm = p => String(p || '').toUpperCase().replace(/[\s.\-]/g, '');
  const RX = [/^(\d{2})([A-Z][A-Z0-9])(\d{4,5})$/, /^(\d{2})([A-Z])(\d{4,5})$/];
  function fmt(p) {
    if (!p) return p;
    const n = norm(p);
    if (n.startsWith('UNKNOWN')) return String(p).trim().toUpperCase();
    for (let i = 0; i < RX.length; i++) {
      const m = n.match(RX[i]);
      if (m) {
        const bot = m[3].length === 5 ? m[3].slice(0, 3) + '.' + m[3].slice(3) : m[3];
        return i === 0 ? `${m[1]}-${m[2]} ${bot}` : `${m[1]}${m[2]} ${bot}`;
      }
    }
    return String(p).trim().toUpperCase();
  }
  // hai dòng để vẽ biển nhôm: ["59-P1", "664.80"]
  function lines(p) {
    if (!p) return ['—', ''];
    const f = fmt(p), i = f.indexOf(' ');
    if (i > 0) return [f.slice(0, i), f.slice(i + 1)];
    const k = f.indexOf('-');
    return k > 0 ? [f.slice(0, k), f.slice(k + 1)] : [f, ''];
  }
  const valid = p => /^[0-9A-Z]{6,10}$/.test(norm(p));
  window.GV_PLATE = { norm, fmt, lines, valid };
})();
