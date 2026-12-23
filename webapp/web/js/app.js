/* Logic giao diện (Alpine.js). Mỗi hàm có tên theo việc nó làm. */
function app() {
  const cfg = window.GV_CONFIG, api = window.GV_API, PL = window.GV_PLATE;
  const GATES = [{ id: 'IN', name: 'Cổng A', dir: 'VÀO' }, { id: 'OUT', name: 'Cổng B', dir: 'RA' }];
  const TITLES = { dashboard: 'Giám sát cổng', history: 'Lịch sử', lot: 'Xe đang trong bãi', devices: 'Thiết bị', stats: 'Thống kê', profile: 'Tài khoản', users: 'Người dùng' };
  const STATUS = {
    OK: { label: 'Hợp lệ', cls: 'ok', icon: 'check' },
    DUPLICATE_IN: { label: 'Biển đã có trong bãi', cls: 'hold', icon: 'alert' },
    MISMATCH: { label: 'Không khớp xe nào trong bãi', cls: 'hold', icon: 'alert' },
    FUZZY: { label: 'Gần giống, cần xác nhận', cls: 'hold', icon: 'alert' },
    UNREADABLE: { label: 'Không đọc được biển', cls: 'err', icon: 'x' },
    MANUAL: { label: 'Mở chắn bằng tay', cls: 'man', icon: 'check' }
  };
  // lý do mở tay hay gặp; chọn "Thử thanh chắn" thì không ghi xe vào/ra bãi
  const MO_REASONS = [
    { k: 'expired', t: 'Lượt giữ đã hết hạn, đã kiểm tra bằng mắt', track: true },
    { k: 'nocap', t: 'Camera không chụp được xe, đã kiểm tra bằng mắt', track: true },
    { k: 'priority', t: 'Xe ưu tiên (cấp cứu, cứu hỏa, công an)', track: false },
    { k: 'test', t: 'Thử thanh chắn, không có xe', track: false },
    { k: 'other', t: 'Lý do khác', track: true }
  ];
  const DEL_RANGES = [
    { k: '1h', t: '1 giờ qua', ms: 3600e3 }, { k: '24h', t: '24 giờ qua', ms: 86400e3 },
    { k: '7d', t: '7 ngày qua', ms: 7 * 86400e3 }, { k: '28d', t: '4 tuần qua', ms: 28 * 86400e3 },
    { k: 'all', t: 'Từ trước đến nay', ms: 0 }
  ];
  const BARRIER = {
    CLOSED: { t: 'Đã hạ', c: 'ok' },
    OPEN: { t: 'Đang mở, chờ xe qua', c: 'hold' },
    HELD_OPEN: { t: 'Giữ mở: cảm biến chưa báo xe qua', c: 'err' },
    UNKNOWN: { t: 'Không rõ (chưa nối được thanh chắn)', c: 'off' }
  };
  const norm = p => String(p || '').toUpperCase().replace(/[\s.\-]/g, '');
  const fmt = new Intl.DateTimeFormat('vi-VN', { timeZone: cfg.TZ, hour12: false, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' });

  return {
    cfg, cloud: !!cfg.CLOUD, link: null, mock: cfg.USE_MOCK, devtools: !!(cfg.USE_MOCK || cfg.DEV_TOOLS), gates: GATES, titles: TITLES,
    booted: false, user: null, route: 'dashboard',
    loginForm: { username: '', password: '', error: '', busy: false },
    events: [], alerts: [], devices: [], sessions: [], stats: null, users: [], moReasons: MO_REASONS,
    gateSt: { IN: { gate: 'IN', barrier: 'UNKNOWN' }, OUT: { gate: 'OUT', barrier: 'UNKNOWN' } },
    mo: { open: false, gate: 'IN', reason: 'expired', other: '', plate: '', sessionId: '', track: true, busy: false, error: '' },
    exporting: false, wsState: 'connecting', ws: null, wsTry: 0, wsGen: 0, wsTimer: null, refreshT: null,
    nowMs: Date.now(), sound: false, audio: null, toast: null, toastT: null, camErr: {}, menu: false, deskSel: null,
    dlg: { open: false, ev: null, action: '', manual: '', sessionId: '', busy: false, error: '' },
    detail: null,
    hist: { items: [], cursor: null, loading: false, f: { plate: '', gate: '', status: '', from: '', to: '' } },
    // xóa lịch sử kiểu trình duyệt (chỉ admin): chọn nhiều lượt hoặc theo khoảng thời gian
    sel: [],
    del: { open: false, mode: 'range', range: '1h', ids: [], preview: null, loading: false, busy: false, error: '' },
    delRanges: DEL_RANGES,
    lotQ: '', histErr: '',
    pw: { old: '', n1: '', n2: '', error: '', busy: false },
    prof: { name: '', msg: '' },
    newUser: { username: '', display_name: '', role: 'staff', password: '', error: '', busy: false },

    /* ---------- khởi động ---------- */
    async init() {
      setInterval(() => { this.nowMs = Date.now(); }, 1000);
      window.addEventListener('hashchange', () => this.syncRoute());
      window.addEventListener('keydown', e => {
        if (e.key !== 'Escape') return;
        if (this.mo.open) { if (!this.mo.busy) this.mo.open = false; }
        else if (this.dlg.open) { if (!this.dlg.busy) this.dlg.open = false; }
        else if (this.detail) this.detail = null;
      });
      let opener = null;
      const track = (open) => { if (open) { opener = document.activeElement; } else if (opener && opener.focus) { const o = opener; opener = null; setTimeout(() => o.focus(), 0); } };
      this.$watch('dlg.open', v => { track(v); if (v) this.$nextTick(() => { const b = document.getElementById('dlg-confirm'); if (b) b.focus(); }); });
      this.$watch('del.open', v => { track(v); if (v) this.$nextTick(() => { const b = document.getElementById(this.del.mode === 'range' ? 'del-range' : 'del-cancel'); if (b) b.focus(); }); });
      this.$watch('mo.open', v => { track(v); if (v) this.$nextTick(() => { const b = document.getElementById('mo-reason'); if (b) b.focus(); }); });
      this.$watch('detail', v => { track(!!v); if (v) this.$nextTick(() => { const b = document.querySelector('#dlg-detail-close'); if (b) b.focus(); }); });
      window.addEventListener('keydown', e => { if (e.key === 'Escape') { if (!this.del.busy) this.del.open = false; if (!this.mo.busy) this.mo.open = false; this.dlg.open = false; this.detail = null; } });
      try { this.sound = localStorage.getItem('gv_sound') === '1'; } catch (_) {}
      try { this.user = await api.request('GET', '/users/me'); await this.afterLogin(); } catch (_) {}
      this.booted = true;
    },
    async afterLogin() {
      this.prof.name = this.user.display_name;
      if (this.user.must_change_password) return;
      await this.resync();
      this.startWS();
      this.syncRoute();
    },
    async resync() {
      await Promise.all([this.loadEvents(), this.loadAlerts(), this.loadDevices(), this.loadSessions(), this.loadStats(), this.loadGates(), this.loadLink()]);
    },
    syncRoute() {
      let h = location.hash.slice(1);
      if (!TITLES[h] || (h === 'users' && !(this.user && this.user.role === 'admin'))) h = 'dashboard';
      this.route = h; this.menu = false;
      if (h === 'history') this.loadHistory(true);
      if (h === 'lot') this.loadSessions();
      if (h === 'stats') this.loadStats();
      if (h === 'devices') { this.loadDevices(); this.loadLink(); }
      if (h === 'users') this.loadUsers();
    },
    go(r) { location.hash = r; },

    /* ---------- đăng nhập ---------- */
    async doLogin() {
      const f = this.loginForm; f.error = ''; f.busy = true;
      try {
        this.user = await api.request('POST', '/auth/login', { body: { username: f.username.trim(), password: f.password } });
        f.password = '';
        await this.afterLogin();
      } catch (e) { f.error = e.message; }
      f.busy = false;
    },
    async doLogout() {
      try { await api.request('POST', '/auth/logout'); } catch (_) {}
      this.stopWS(); this.user = null; this.events = []; this.alerts = []; this.sessions = []; this.hist.items = [];
      this.hist.cursor = null; location.hash = '';
    },
    async changePassword(forced) {
      const p = this.pw; p.error = '';
      if (p.n1.length < 8) { p.error = 'Mật khẩu mới cần ít nhất 8 ký tự.'; return; }
      if (p.n1 !== p.n2) { p.error = 'Hai lần nhập mật khẩu mới chưa giống nhau.'; return; }
      p.busy = true;
      try {
        this.user = await api.request('POST', '/users/me/password', { body: { old_password: p.old, new_password: p.n1 } });
        p.old = p.n1 = p.n2 = '';
        if (forced) await this.afterLogin(); else this.say('Đã đổi mật khẩu.');
      } catch (e) { p.error = e.message; }
      p.busy = false;
    },
    async saveName() {
      this.prof.msg = '';
      try { this.user = await api.request('PATCH', '/users/me', { body: { display_name: this.prof.name } }); this.say('Đã lưu tên hiển thị.'); }
      catch (e) { this.prof.msg = e.message; }
    },

    /* ---------- tải dữ liệu ---------- */
    async loadEvents() { try { this.events = (await api.request('GET', '/events', { query: { limit: 40 } })).items; } catch (e) { this.say(e.message, 'err'); } },
    async loadAlerts() { try { this.alerts = (await api.request('GET', '/alerts', { query: { status: 'OPEN' } })).items; } catch (_) {} },
    async loadDevices() { try { this.devices = (await api.request('GET', '/devices')).items; } catch (_) {} },
    async loadSessions() { try { this.sessions = (await api.request('GET', '/sessions', { query: { status: 'IN' } })).items; } catch (_) {} },
    async loadGates() { try { (await api.request('GET', '/gates')).items.forEach(g => { this.gateSt[g.gate] = g; }); } catch (_) {} },
    async loadLink() { if (cfg.USE_MOCK) return; try { this.link = await api.request('GET', '/link'); } catch (_) {} },
    async loadStats() { try { this.stats = await api.request('GET', '/stats'); } catch (_) {} },
    async loadUsers() { try { this.users = (await api.request('GET', '/users')).items; } catch (e) { this.say(e.message, 'err'); } },
    async loadHistory(reset) {
      const h = this.hist; if (h.loading) return;
      if (reset) { h.items = []; h.cursor = null; this.sel = []; }
      h.loading = true; this.histErr = '';
      try {
        const r = await api.request('GET', '/events', { query: { ...h.f, limit: 20, cursor: h.cursor || '' } });
        h.items = h.items.concat(r.items); h.cursor = r.next_cursor;
      } catch (e) { this.histErr = e.message; }
      h.loading = false;
    },
    async exportCsv() {
      if (this.exporting) return;
      this.exporting = true; this.histErr = '';
      try {
        const rows = []; let cursor = '';
        for (let i = 0; i < 25; i++) {   // tối đa 5000 dòng
          const r = await api.request('GET', '/events', { query: { ...this.hist.f, limit: 200, cursor } });
          rows.push(...r.items); cursor = r.next_cursor;
          if (!cursor) break;
        }
        const q = v => { v = v == null ? '' : String(v); if (/^[=+\-@]/.test(v)) v = "'" + v; return '"' + v.replace(/"/g, '""') + '"'; };
        const head = ['Mã lượt', 'Thời gian', 'Cổng', 'Biển số', 'Trạng thái', 'Độ tin cậy (%)', 'Quyết định', 'Kết quả xử lý', 'Người xử lý', 'Biển nhập tay'];
        const lines = [head.map(q).join(',')];
        for (const e of rows) {
          const res = e.resolution;
          lines.push([e.event_id, this.time(e.time), e.gate === 'IN' ? 'A vào' : 'B ra', e.plate || '', this.statusInfo(e).label,
            e.confidence != null ? this.pct(e.confidence) : '', e.decision, this.resultText(e), res && res.operator_name || '', res && res.manual_plate || ''].map(q).join(','));
        }
        const blob = new Blob(['\ufeff' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
        const a = document.createElement('a'); a.href = URL.createObjectURL(blob);
        a.download = 'lich-su-gatevision-' + new Date().toISOString().slice(0, 10) + '.csv';
        document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
        this.say('Đã tải ' + rows.length + ' dòng' + (cursor ? ' (đủ 5000 dòng đầu, hãy lọc hẹp hơn để lấy phần còn lại)' : '') + '.');
      } catch (e) { this.histErr = e.message; }
      this.exporting = false;
    },
    clearFilters() { this.hist.f = { plate: '', gate: '', status: '', from: '', to: '' }; this.loadHistory(true); },

    /* ---------- thời gian thực ---------- */
    startWS() {
      this.stopWS();
      const gen = ++this.wsGen;
      this.wsState = this.wsTry ? 'down' : 'connecting';
      this.ws = api.connectWS({
        onopen: () => { if (gen !== this.wsGen) return; const again = this.wsTry > 0; this.wsTry = 0; this.wsState = 'up'; if (again) this.resync(); },
        onclose: () => {
          if (gen !== this.wsGen) return;
          this.wsState = 'down';
          const wait = Math.min(1000 * 2 ** this.wsTry, 5000); this.wsTry++;
          this.wsTimer = setTimeout(() => { if (gen === this.wsGen) this.startWS(); }, wait);
        },
        onmessage: m => { if (gen === this.wsGen) this.onWS(m); }
      });
    },
    stopWS() { this.wsGen++; clearTimeout(this.wsTimer); if (this.ws) this.ws.close(); this.ws = null; },
    upsert(list, item, key) {
      const i = list.findIndex(x => x[key] === item[key]);
      if (i >= 0) list.splice(i, 1, item); else list.unshift(item);
    },
    onWS(m) {
      const d = m.data;
      if (m.type === 'event_created') {
        this.upsert(this.events, d, 'event_id'); this.events.sort((a, b) => b.event_id - a.event_id); this.events.splice(60);
        if (d.decision === 'HOLD') { this.beep(); this.say(this.gateName(d.gate) + ': cần xử lý, ' + STATUS[d.status].label.toLowerCase() + '.', 'hold'); }
      } else if (m.type === 'event_updated') {
        this.upsert(this.events, d, 'event_id');
        const h = this.hist.items.findIndex(x => x.event_id === d.event_id); if (h >= 0) this.hist.items.splice(h, 1, d);
      } else if (m.type === 'alert') {
        const fresh = d.status === 'OPEN' && !this.alerts.some(a => a.id === d.id);
        this.upsert(this.alerts, d, 'id'); this.alerts = this.alerts.filter(a => a.status === 'OPEN');
        if (fresh && d.type === 'C2_TIMEOUT') { this.beep(); this.say('Thanh chắn ' + this.gateName(this.alertGate(d)) + ' đang giữ mở, cần ra kiểm tra.', 'err'); }
      }
      else if (m.type === 'gate_status') { this.gateSt[d.gate] = d; }
      else if (m.type === 'link_status') { this.link = d; }
      else if (m.type === 'resync') { this.resync(); }
      else if (m.type === 'events_deleted') { this.dropEvents(d.ids || []); }
      else if (m.type === 'device_status') { this.upsert(this.devices, d, 'device_id'); if (d.online) this.camErr[d.gate] = false; }
      clearTimeout(this.refreshT);
      this.refreshT = setTimeout(() => { this.loadSessions(); this.loadStats(); }, 400);
    },

    /* ---------- dữ liệu hiển thị ---------- */
    gateName(id) { const g = GATES.find(x => x.id === id); return g.name + ' (' + g.dir + ')'; },
    device(gate) { return this.devices.find(d => d.gate === gate) || null; },
    lastEvent(gate) { return this.events.find(e => e.gate === gate) || null; },
    recent(gate) { return this.events.filter(e => e.gate === gate).slice(0, 5); },
    get holds() { return this.events.filter(e => e.decision === 'HOLD' && !e.resolution).sort((a, b) => b.event_id - a.event_id); },
    get desk() { const h = this.holds; if (!h.length) return null; return h.find(e => e.event_id === this.deskSel) || h[h.length - 1]; },
    get queue() { const d = this.desk; return this.holds.filter(e => !d || e.event_id !== d.event_id).reverse(); },
    get logEvents() { return this.events.slice(0, 30); },
    explain(ev) {
      if (ev.status === 'DUPLICATE_IN') return 'Biển này đang có trong bãi. Có thể xe đã vào trước đó, hoặc camera đọc nhầm.';
      if (ev.status === 'MISMATCH') return 'Không có xe nào trong bãi mang biển này.';
      if (ev.status === 'FUZZY') return 'Giống biển: ' + (ev.fuzzy_candidates || []).map(c => c.plate).join(', ') + '. Hãy đối chiếu với xe thật.';
      if (ev.status === 'UNREADABLE') return ev.gate === 'IN' ? 'Camera không đọc được biển. Bạn có thể nhập tay biển khi cho qua.' : 'Camera không đọc được biển. Hãy đối chiếu với xe thật rồi quyết định.';
      return '';
    },
    get offlineAlerts() { return this.alerts.filter(a => a.type === 'DEVICE_OFFLINE'); },
    get c2Alerts() { return this.alerts.filter(a => a.type === 'C2_TIMEOUT'); },
    alertGate(a) {
      const e = this.events.find(x => x.event_id === a.event_id); if (e) return e.gate;
      const d = this.devices.find(x => x.device_id === a.device_id); return d ? d.gate : 'IN';
    },
    barrier(gate) { const st = this.gateSt[gate] || { barrier: 'UNKNOWN' }; return BARRIER[st.barrier] || BARRIER.UNKNOWN; },
    canManual(gate) { return this.wsState === 'up' && (this.gateSt[gate] || {}).barrier === 'CLOSED'; },
    holdAt(gate) { return this.holds.find(e => e.gate === gate) || null; },
    get filteredLot() {
      const q = norm(this.lotQ);
      return this.sessions.filter(s => s.status === 'IN' && (!q || norm(s.plate).includes(q)));
    },
    // Ô camera: luồng trực tiếp nếu thiết bị có stream_url (Q8 chưa chốt, firmware hiện chưa phát luồng);
    // không thì ảnh thật của lượt gần nhất có ảnh (lượt mở tay không có ảnh); ảnh SVG là ảnh giả lập.
    camView(gate) {
      if (!this.user) return { src: '', kind: 'none' };
      const d = this.device(gate);
      if (d && d.stream_url) return { src: d.stream_url, kind: 'live' };
      const e = this.events.find(x => x.gate === gate && x.image_url);
      if (e) return { src: e.image_url, kind: /\.svg$|^data:image\/svg/.test(e.image_url) ? 'demo' : 'last', time: e.time };
      if ((cfg.USE_MOCK || cfg.DEV_TOOLS) && api.idleFrame) return { src: api.idleFrame, kind: 'demo' };
      return { src: '', kind: 'none' };
    },
    camSrc(gate) { return this.camView(gate).src; },
    camNote(gate) {
      const v = this.camView(gate);
      return v.kind === 'live' ? 'Trực tiếp' : v.kind === 'last' ? 'Ảnh lượt gần nhất · ' + this.timeShort(v.time) : v.kind === 'demo' ? 'Hình mẫu (giả lập)' : '';
    },
    // web public vẫn cho xem ảnh cũ khi cổng mất mạng
    camOk(gate) { const d = this.device(gate); return !!(d && d.online) && !this.camErr[gate]; },
    statusInfo(ev) { return STATUS[ev.status] || STATUS.OK; },
    // con dấu trên vé gửi xe: kết quả cuối cùng của lượt
    stamp(ev) {
      const r = ev.resolution;
      if (r && r.action === 'MANUAL_OPEN') return { t: 'Mở tay', c: 'man' };
      if (r) return r.action === 'PASS' ? { t: 'Đã cho qua', c: 'ok' } : r.action === 'DENY' ? { t: 'Từ chối', c: 'err' } : { t: 'Hết hạn', c: 'off' };
      if (ev.decision === 'HOLD') return { t: 'Chờ duyệt', c: 'hold' };
      return { t: ev.gate === 'IN' ? 'Đã vào' : 'Đã ra', c: 'ok' };
    },
    sessNo(s) { return 'Phiên #' + String(s.id).padStart(4, '0'); },
    ticketNo(ev) { return 'Vé #' + String(ev.event_id).padStart(4, '0'); },
    today() { return new Intl.DateTimeFormat('vi-VN', { timeZone: cfg.TZ, weekday: 'long', day: '2-digit', month: '2-digit', year: 'numeric' }).format(new Date()); },
    resultText(ev) {
      const r = ev.resolution;
      if (!r) return ev.decision === 'OPEN' ? 'Đã mở cổng' : 'Đang giữ, chờ người trực';
      if (r.action === 'EXPIRED') return 'Hết hạn, cổng không mở';
      if (r.action === 'MANUAL_OPEN') return 'Mở tay bởi ' + (r.operator_name || 'người trực') + ': ' + (r.reason || '');
      const who = r.operator_name || 'người trực';
      return r.action === 'PASS' ? 'Cho qua bởi ' + who : 'Từ chối bởi ' + who;
    },
    plateLines(plate) { return PL.lines(plate); },
    pct(c) { return c == null ? 0 : Math.round(c * 100); },
    holdLeft(ev) { return ev.hold_expires_at ? Math.max(0, Math.floor((Date.parse(ev.hold_expires_at) - this.nowMs) / 1000)) : 0; },
    holdText(ev) { const s = this.holdLeft(ev); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); },
    // web public: Pi phải đang nối và cho phép duyệt từ xa
    get linkDown() { return this.cloud && !!this.link && !this.link.online; },
    get remoteOk() { return !this.cloud || !!(this.link && this.link.online && this.link.approve); },
    canAct(ev) { return this.wsState === 'up' && this.remoteOk && this.holdLeft(ev) > 0; },
    time(iso) { return iso ? fmt.format(new Date(iso)).replace(',', '') : '—'; },
    timeShort(iso) { return iso ? this.time(iso).split(' ')[0] : '—'; },
    ago(iso) {
      const s = Math.max(0, Math.floor((this.nowMs - Date.parse(iso)) / 1000));
      if (s < 60) return s + ' giây trước';
      if (s < 3600) return Math.floor(s / 60) + ' phút trước';
      return Math.floor(s / 3600) + ' giờ ' + Math.floor(s % 3600 / 60) + ' phút trước';
    },
    duration(iso) {
      const m = Math.max(0, Math.floor((this.nowMs - Date.parse(iso)) / 60000));
      return Math.floor(m / 60) + ' giờ ' + String(m % 60).padStart(2, '0') + ' phút';
    },
    uptime(s) { const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60); return (d ? d + ' ngày ' : '') + h + ' giờ ' + m + ' phút'; },
    rssiLevel(r) { return r >= -60 ? 'Tốt' : r >= -70 ? 'Khá' : 'Yếu'; },
    stateText(s) {
      return { IDLE: 'Sẵn sàng', DETECTED: 'Phát hiện xe', CAPTURING: 'Đang chụp', WAITING_SERVER: 'Chờ máy chủ', GATE_OPENING: 'Đang mở cổng', GATE_OPEN: 'Cổng đang mở', GATE_CLOSING: 'Đang đóng cổng', COOLDOWN: 'Nghỉ ngắn', HOLD: 'Đang giữ xe', ERROR_RETRY: 'Lỗi, đang thử lại', OFFLINE: 'Mất kết nối' }[s] || s;
    },

    /* ---------- xử lý lượt bị giữ ---------- */
    openOverride(ev, action) {
      const first = ev.fuzzy_candidates && ev.fuzzy_candidates[0];
      this.dlg = { open: true, ev, action, manual: '', sessionId: first ? String(first.session_id) : '', busy: false, error: '' };
      this.$nextTick(() => { const el = document.getElementById('dlg-confirm'); if (el) el.focus(); });
    },
    get sessionOptions() {
      const ev = this.dlg.ev; if (!ev) return [];
      if (ev.status === 'FUZZY') return (ev.fuzzy_candidates || []).map(c => ({ v: String(c.session_id), l: c.plate }));
      return this.sessions.map(s => ({ v: String(s.id), l: s.plate + ' · vào lúc ' + this.timeShort(s.time_in) }));
    },
    get needsSession() { return this.dlg.ev && this.dlg.action === 'PASS' && this.dlg.ev.gate === 'OUT'; },
    async confirmOverride() {
      const d = this.dlg; if (d.busy) return;
      d.error = ''; d.busy = true;
      try {
        const body = { event_id: d.ev.event_id, action: d.action, manual_plate: d.manual.trim() || null, session_id: d.sessionId ? +d.sessionId : null };
        const r = await api.request('POST', '/gate/' + d.ev.gate + '/override', { body });
        this.upsert(this.events, r.event, 'event_id');
        d.open = false;
        this.say(d.action === 'PASS' ? 'Đã cho qua.' : 'Đã từ chối.');
      } catch (e) {
        d.error = e.message + (e.status === 0 ? ' Lệnh chưa được gửi, hãy kiểm tra rồi bấm lại.' : '');
        if (e.status === 409) this.loadEvents();
      }
      d.busy = false;
    },

    /* ---------- mở chắn bằng tay ---------- */
    openManual(gate) {
      this.mo = { open: true, gate, reason: this.holdAt(gate) ? 'other' : 'expired', other: '', plate: '', sessionId: '', track: true, busy: false, error: '' };
    },
    get moReason() { return MO_REASONS.find(r => r.k === this.mo.reason) || MO_REASONS[0]; },
    get moTrack() { return this.moReason.track; },
    get moSessionOptions() { return this.sessions.map(s => ({ v: String(s.id), l: s.plate + ' · vào lúc ' + this.timeShort(s.time_in) })); },
    async confirmManual() {
      const m = this.mo; if (m.busy) return;
      m.error = '';
      const reason = m.reason === 'other' ? m.other.trim() : this.moReason.t;
      if (reason.length < 3) { m.error = 'Hãy ghi lý do mở chắn.'; return; }
      if (this.moTrack && m.gate === 'IN' && m.plate.trim() && !PL.valid(m.plate)) { m.error = 'Biển số nhập tay chưa đúng định dạng.'; return; }
      m.busy = true;
      try {
        const body = { reason, track_vehicle: this.moTrack, plate: this.moTrack && m.gate === 'IN' ? (m.plate.trim() || null) : null,
          session_id: this.moTrack && m.gate === 'OUT' && m.sessionId ? +m.sessionId : null };
        const r = await api.request('POST', '/gate/' + m.gate + '/manual-open', { body });
        this.upsert(this.events, r.event, 'event_id');
        m.open = false;
        this.say('Đã mở chắn ' + this.gateName(m.gate) + '. Chắn tự hạ khi cảm biến báo xe đã qua.');
      } catch (e) {
        m.error = e.message + (e.status === 0 ? ' Lệnh chưa được gửi, hãy kiểm tra rồi bấm lại.' : '');
        if (e.status === 409) this.loadGates();
      }
      m.busy = false;
    },

    /* ---------- xóa lịch sử (admin) ---------- */
    get isAdmin() { return !!(this.user && this.user.role === 'admin'); },
    get canDelete() { return !!this.user && !this.cloud; },   // admin và nhân viên trực đều xóa được lịch sử (16/12/2026), chỉ trên web tại cổng
    isSel(id) { return this.sel.includes(id); },
    toggleSel(id) { this.sel = this.isSel(id) ? this.sel.filter(x => x !== id) : this.sel.concat(id); },
    get allSel() { return this.hist.items.length > 0 && this.hist.items.every(e => this.sel.includes(e.event_id)); },
    toggleAll() { this.sel = this.allSel ? [] : this.hist.items.map(e => e.event_id); },
    delBody(dry) {
      const d = this.del, b = { dry_run: dry };
      if (d.mode === 'ids') b.event_ids = d.ids;
      else if (d.range === 'all') b.all = true;
      else b.from = new Date(Date.now() - DEL_RANGES.find(r => r.k === d.range).ms).toISOString().replace(/\.\d+Z$/, 'Z');
      return b;
    },
    openDelete(ids) {
      this.del = { open: true, mode: ids ? 'ids' : 'range', range: '1h', ids: ids || [], preview: null, loading: false, busy: false, error: '' };
      this.previewDelete();
    },
    async previewDelete() {
      const d = this.del; d.loading = true; d.error = ''; d.preview = null;
      try { d.preview = await api.request('POST', '/events/delete', { body: this.delBody(true) }); }
      catch (e) { d.error = e.message; }
      d.loading = false;
    },
    get delRangeText() { const r = DEL_RANGES.find(x => x.k === this.del.range); return r ? r.t.toLowerCase() : ''; },
    mb(b) { return b >= 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB'; },
    async confirmDelete() {
      const d = this.del; if (d.busy || !d.preview || !d.preview.deleted_events) return;
      d.busy = true; d.error = '';
      try {
        const r = await api.request('POST', '/events/delete', { body: this.delBody(false) });
        this.dropEvents(r.deleted_ids);
        d.open = false;
        this.say('Đã xóa ' + r.deleted_events + ' lượt' + (r.deleted_in_lot ? ', gỡ ' + r.deleted_in_lot + ' xe khỏi bãi' : '') + (r.freed_bytes ? ', giải phóng ' + this.mb(r.freed_bytes) + ' ảnh' : '') + '.' + (r.kept_hold ? ' Giữ lại ' + r.kept_hold + ' lượt đang chờ duyệt.' : ''));
      } catch (e) { d.error = e.message; }
      d.busy = false;
    },
    dropEvents(ids) {
      if (!ids.length) return;
      const gone = new Set(ids), keep = e => !gone.has(e.event_id);
      this.events = this.events.filter(keep);
      this.hist.items = this.hist.items.filter(keep);
      this.sel = this.sel.filter(id => !gone.has(id));
      if (this.detail && gone.has(this.detail.event_id)) this.detail = null;
      this.loadSessions(); this.loadStats(); this.loadAlerts();
    },

    /* ---------- người dùng (admin) ---------- */
    async addUser() {
      const n = this.newUser; n.error = ''; n.busy = true;
      try {
        await api.request('POST', '/users', { body: { username: n.username, display_name: n.display_name, role: n.role, password: n.password } });
        Object.assign(n, { username: '', display_name: '', role: 'staff', password: '' });
        this.say('Đã tạo tài khoản. Người dùng sẽ phải đổi mật khẩu khi đăng nhập lần đầu.'); this.loadUsers();
      } catch (e) { n.error = e.message; }
      n.busy = false;
    },
    async setRole(u, role) {
      try { await api.request('PATCH', '/users/' + u.id, { body: { role } }); this.say('Đã đổi vai trò.'); }
      catch (e) { this.say(e.message, 'err'); }
      this.loadUsers();
    },

    /* ---------- tiện ích ---------- */
    say(msg, kind) {
      this.toast = { msg, kind: kind || 'ok' }; clearTimeout(this.toastT);
      this.toastT = setTimeout(() => { this.toast = null; }, 5000);
    },
    toggleSound() {
      this.sound = !this.sound;
      try { localStorage.setItem('gv_sound', this.sound ? '1' : '0'); } catch (_) {}
      if (this.sound) this.beep();
    },
    beep() {
      if (!this.sound) return;
      try {
        const A = window.AudioContext || window.webkitAudioContext; if (!A) return;
        this.audio = this.audio || new A();
        [0, 0.28].forEach(t => {
          const o = this.audio.createOscillator(), g = this.audio.createGain();
          o.frequency.value = 880; g.gain.setValueAtTime(0.08, this.audio.currentTime + t);
          g.gain.exponentialRampToValueAtTime(0.001, this.audio.currentTime + t + 0.22);
          o.connect(g); g.connect(this.audio.destination); o.start(this.audio.currentTime + t); o.stop(this.audio.currentTime + t + 0.24);
        });
      } catch (_) {}
    },
    async sim(kind) {
      const err = await api.sim(kind);
      if (err) this.say(err, 'err');
      if (kind === 'reset' && !cfg.USE_MOCK) location.reload();
    }
  };
}
