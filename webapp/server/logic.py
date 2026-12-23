"""Nghiệp vụ cổng: xử lý một lượt chụp, giữ/hết hạn, người trực xử lý (override).
Nguyên tắc (nhóm chốt 01/12/2026): lỗi NHẬN DẠNG thì giữ chắn hạ (HOLD), người trực kiểm tra rồi mới mở; HOLD hết hạn
thì thành EXPIRED, cổng KHÔNG tự mở. Lỗi HẠ TẦNG (mất điện, mất mạng, chương trình dừng) thì chắn mở - phần đó do lớp biên
`server/edge` lo, không nằm ở đây."""
import asyncio
import re
from datetime import timedelta

from . import config, db
from .hub import hub


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


CONFUSABLE = {"0": "O", "O": "0", "1": "I", "I": "1", "8": "B", "B": "8", "5": "S", "S": "5"}


def norm(p) -> str:
    return re.sub(r"[\s.\-]", "", str(p or "").upper())


# Dòng trên = 2 số tỉnh + seri; dòng dưới = 4-5 số. Seri: 2 ký tự (59-P1, 51-AB) hoặc 3 ký tự kiểu
# 2 chữ + 1 số của xe máy điện (29-MĐ1); 1 chữ là dạng ô tô (51A). Chữ Đ hợp lệ (OCR chưa đọc được Đ,
# nhưng người trực phải nhập tay được).
_L = "A-ZĐ"
_PLATE_RE = (                                            # thử theo thứ tự khi không có dấu cách
    (re.compile(rf"(\d{{2}})([{_L}][{_L}0-9])(\d{{4,5}})"), True),   # 59-P1 664.80, 51-AB 1234
    (re.compile(rf"(\d{{2}})([{_L}]{{2}}\d)(\d{{4,5}})"), True),     # 29-MĐ1 000.20
    (re.compile(rf"(\d{{2}})([{_L}])(\d{{4,5}})"), False),           # ô tô: 51A 123.45
)
_TOP_RE = re.compile(rf"(\d{{2}})([{_L}][{_L}0-9]?\d?)")


def _join(a, b, c, moto):
    bot = c[:3] + "." + c[3:] if len(c) == 5 else c
    return f"{a}-{b} {bot}" if moto else f"{a}{b} {bot}"


def fmt_plate(p):
    """Đưa biển về đúng dạng module AI trả (plate_ocr.format_plate): dòng trên, dấu cách, dòng dưới.
    Người gõ có dấu cách giữa hai dòng thì giữ đúng chỗ tách ("29-MĐ1 000.20"); gõ liền thì đoán theo
    _PLATE_RE. Dạng cũ "59X1-12345" thành "59-X1 123.45". Không nhận ra khuôn thì giữ nguyên (viết hoa)."""
    if not p:
        return p
    raw = " ".join(str(p).strip().upper().split())
    n = norm(raw)
    if n.startswith("UNKNOWN"):
        return raw
    parts = raw.split(" ")
    if len(parts) == 2:
        t, c = _TOP_RE.fullmatch(norm(parts[0])), norm(parts[1])
        if t and re.fullmatch(r"\d{4,5}", c):
            return _join(t.group(1), t.group(2), c, len(t.group(2)) > 1)
    for rx, moto in _PLATE_RE:
        m = rx.fullmatch(n)
        if m:
            return _join(*m.groups(), moto)
    return raw


def valid_plate(p) -> bool:
    return bool(re.fullmatch(r"[0-9A-ZĐ]{6,10}", norm(p)))


# ---------- chuyển hàng DB thành JSON theo hợp đồng ----------
def event_out(r) -> dict:
    import json
    return {
        "event_id": r["event_id"], "time": r["time"], "gate": r["gate"], "device_id": r["device_id"],
        "plate": r["plate"], "confidence": r["confidence"], "decision": r["decision"], "status": r["status"],
        "image_url": r["image_url"], "plate_image_url": r["plate_image_url"], "session_id": r["session_id"],
        "fuzzy_candidates": json.loads(r["fuzzy"]), "resolution": json.loads(r["resolution"]) if r["resolution"] else None,
        "hold_expires_at": r["hold_expires_at"],
    }


def session_out(r) -> dict:
    return {k: r[k] for k in ("id", "plate", "time_in", "image_in_url", "confidence_in", "time_out", "image_out_url", "confidence_out", "status")} | {"flagged": bool(r["flagged"])}


def alert_out(r) -> dict:
    return {k: r[k] for k in ("id", "type", "event_id", "device_id", "time", "status", "message")}


def device_out(r) -> dict:
    import time
    up = int(time.time() - r["boot_at"]) if r["online"] else 0
    return {"device_id": r["device_id"], "gate": r["gate"], "ip": r["ip"], "rssi": r["rssi"], "uptime": up, "state": r["state"],
            "last_seen": r["last_seen"], "online": bool(r["online"]), "stream_url": r["stream_url"]}


def get_event(eid):
    r = db.one("SELECT * FROM events WHERE event_id=?", (eid,))
    return event_out(r) if r else None


# ---------- thiết bị và cảnh báo ----------
def set_state(device_id: str, state: str, reset_after: float = None):
    with db.conn:
        db.conn.execute("UPDATE devices SET state=? WHERE device_id=?", (state, device_id))
    hub.emit({"type": "device_status", "data": device_out(db.one("SELECT * FROM devices WHERE device_id=?", (device_id,)))})
    if reset_after:
        def back():
            r = db.one("SELECT state, online FROM devices WHERE device_id=?", (device_id,))
            if r and r["state"] == state and r["online"]:
                set_state(device_id, "IDLE")
        try:
            asyncio.get_running_loop().call_later(reset_after, back)
        except RuntimeError:
            pass


def create_alert(type_: str, message: str, event_id=None, device_id=None) -> dict:
    with db.conn:
        cur = db.conn.execute("INSERT INTO alerts(type,event_id,device_id,time,status,message) VALUES (?,?,?,?, 'OPEN',?)",
                              (type_, event_id, device_id, db.iso(db.now_utc()), message))
    a = alert_out(db.one("SELECT * FROM alerts WHERE id=?", (cur.lastrowid,)))
    hub.emit({"type": "alert", "data": a})
    return a


def resolve_alerts(where: str, args: tuple):
    rows = db.all_(f"SELECT id FROM alerts WHERE status='OPEN' AND {where}", args)
    for r in rows:
        with db.conn:
            db.conn.execute("UPDATE alerts SET status='RESOLVED' WHERE id=?", (r["id"],))
        hub.emit({"type": "alert", "data": alert_out(db.one("SELECT * FROM alerts WHERE id=?", (r["id"],)))})


# ---------- phiên trong bãi ----------
def in_lot(plate):
    return db.one("SELECT * FROM lot_sessions WHERE status='IN' AND plate_norm=?", (norm(plate),))


def fuzzy_match(read: str):
    r = norm(read)
    out = []
    for s in db.all_("SELECT * FROM lot_sessions WHERE status='IN'"):
        p = s["plate_norm"]
        if len(p) != len(r) or p == r:
            continue
        diff, ok = 0, True
        for a, b in zip(p, r):
            if a != b:
                diff += 1
                if CONFUSABLE.get(a) != b:
                    ok = False
        if diff == 1 and ok:
            out.append(s)
    return out


def _open_session(plate, time_, image, conf, flagged=False) -> int:
    cur = db.conn.execute("INSERT INTO lot_sessions(plate,plate_norm,time_in,image_in_url,confidence_in,status,flagged) VALUES (?,?,?,?,?,'IN',?)",
                          (plate, norm(plate), time_, image, conf, int(flagged)))
    return cur.lastrowid


def _close_session(sid, time_, image, conf):
    db.conn.execute("UPDATE lot_sessions SET status='OUT', time_out=?, image_out_url=?, confidence_out=? WHERE id=?", (time_, image, conf, sid))


# ---------- một lượt chụp ----------
def process_capture(gate: str, plate, conf, *, make_images, when=None, silent=False, hold_s=None) -> dict:
    """Quyết định cho một lượt chụp. Sau này endpoint nhận ảnh từ ESP32 (v2 mục 6.1) gọi hàm này với plate/conf do module AI đọc."""
    when = when or db.now_utc()
    t = db.iso(when)
    dev = db.one("SELECT * FROM devices WHERE gate=?", (gate,))
    # Không đọc được biển (rỗng, chuỗi sai khuôn, độ tin cậy thấp) -> HOLD, KHÔNG cho qua.
    readable = bool(plate) and valid_plate(plate) and conf is not None and conf >= config.MIN_CONF
    read = fmt_plate(plate) if readable else None
    status, decision, msg, sid, fuzzy = "OK", "OPEN", "", None, []
    with db.conn:
        eid = db.conn.execute("INSERT INTO events(time,gate,device_id,decision,status) VALUES (?,?,?,'OPEN','OK')", (t, gate, dev["device_id"])).lastrowid
        img, pimg = make_images(eid, read)
        c = round(conf, 2) if readable else None
        if not readable:
            status, decision, msg = "UNREADABLE", "HOLD", "Không đọc được biển số"
        elif gate == "IN":
            if in_lot(read):
                status, decision, msg = "DUPLICATE_IN", "HOLD", "Biển này đã có trong bãi"
            else:
                sid = _open_session(read, t, img, c)
        else:
            m = in_lot(read)
            if m:
                _close_session(m["id"], t, img, c)
                sid = m["id"]
            else:
                f = fuzzy_match(read)
                if f:
                    status, decision, msg = "FUZZY", "HOLD", "Biển gần giống xe trong bãi, cần xác nhận"
                    fuzzy = [{"session_id": s["id"], "plate": s["plate"]} for s in f]
                else:
                    status, decision, msg = "MISMATCH", "HOLD", "Biển ra không khớp phiên nào đang mở"
        hold_exp = db.iso(db.now_utc() + timedelta(seconds=hold_s or config.hold_max_s())) if decision == "HOLD" else None
        db.conn.execute("UPDATE events SET plate=?, plate_norm=?, confidence=?, decision=?, status=?, image_url=?, plate_image_url=?, session_id=?, fuzzy=?, hold_expires_at=? WHERE event_id=?",
                        (read, norm(read) if read else None, c, decision, status, img, pimg, sid, db.dumps(fuzzy), hold_exp, eid))
    ev = get_event(eid)
    if not silent:
        hub.emit({"type": "event_created", "data": ev})
        if decision == "HOLD":
            create_alert(status, msg, event_id=eid, device_id=dev["device_id"])
            set_state(dev["device_id"], "HOLD")
        else:
            set_state(dev["device_id"], "GATE_OPEN", 4)
    return ev


# ---------- hết hạn giữ ----------
def expire_event(eid: int):
    r = db.one("SELECT * FROM events WHERE event_id=?", (eid,))
    if not r or r["resolution"] or r["decision"] != "HOLD":
        return
    res = {"action": "EXPIRED", "operator_id": None, "operator_name": None, "time": db.iso(db.now_utc()), "manual_plate": None}
    with db.conn:
        db.conn.execute("UPDATE events SET resolution=?, hold_expires_at=NULL WHERE event_id=?", (db.dumps(res), eid))
    resolve_alerts("event_id=?", (eid,))
    hub.emit({"type": "event_updated", "data": get_event(eid)})
    set_state(r["device_id"], "IDLE")


def expire_due():
    now = db.iso(db.now_utc())
    for r in db.all_("SELECT event_id FROM events WHERE decision='HOLD' AND resolution IS NULL AND hold_expires_at IS NOT NULL AND hold_expires_at<=?", (now,)):
        expire_event(r["event_id"])


# ---------- người trực xử lý ----------
def override(gate: str, event_id: int, action: str, manual_plate, session_id, user) -> dict:
    r = db.one("SELECT * FROM events WHERE event_id=? AND gate=?", (event_id, gate))
    if not r:
        raise ApiError(404, "EVENT_NOT_FOUND", "Không tìm thấy lượt xe này ở cổng này.")
    if r["decision"] != "HOLD":
        raise ApiError(409, "ALREADY_RESOLVED", "Lượt này không ở trạng thái giữ.")
    if not r["resolution"] and r["hold_expires_at"] and r["hold_expires_at"] <= db.iso(db.now_utc()):
        expire_event(event_id)
        r = db.one("SELECT * FROM events WHERE event_id=?", (event_id,))
    if r["resolution"]:
        import json
        expired = json.loads(r["resolution"])["action"] == "EXPIRED"
        raise ApiError(409, "EXPIRED" if expired else "ALREADY_RESOLVED", "Lượt giữ đã hết hạn." if expired else "Lượt này đã được xử lý.")
    if action not in ("PASS", "DENY"):
        raise ApiError(422, "INVALID", "Hành động không hợp lệ.")
    mp = fmt_plate((manual_plate or "").strip()) or None
    plate_set = None
    with db.conn:
        if action == "PASS":
            if gate == "IN" and r["status"] == "UNREADABLE":
                if mp and not valid_plate(mp):
                    raise ApiError(422, "INVALID_PLATE", "Biển số nhập tay chưa đúng định dạng.")
                if mp and in_lot(mp):
                    raise ApiError(409, "DUPLICATE_IN", "Biển này đã có trong bãi.")
                plate = mp or f"UNKNOWN-{event_id}"
                sid = _open_session(plate, r["time"], r["image_url"], r["confidence"], flagged=not mp)
                db.conn.execute("UPDATE events SET session_id=? WHERE event_id=?", (sid, event_id))
                if mp:
                    plate_set = plate
            if gate == "OUT":
                import json
                cands = json.loads(r["fuzzy"])
                if r["status"] == "FUZZY" and not session_id:
                    raise ApiError(422, "CHOOSE_SESSION", "Hãy chọn xe trong bãi tương ứng.")
                if session_id:
                    s = db.one("SELECT * FROM lot_sessions WHERE id=? AND status='IN'", (session_id,))
                    if not s:
                        raise ApiError(422, "INVALID_SESSION", "Phiên không còn trong bãi.")
                    if r["status"] == "FUZZY" and not any(c["session_id"] == s["id"] for c in cands):
                        raise ApiError(422, "INVALID_SESSION", "Phiên không nằm trong các xe gần giống.")
                    _close_session(s["id"], r["time"], r["image_url"], r["confidence"])
                    db.conn.execute("UPDATE events SET session_id=? WHERE event_id=?", (s["id"], event_id))
        res = {"action": action, "operator_id": user["id"], "operator_name": user["display_name"], "time": db.iso(db.now_utc()), "manual_plate": mp}
        db.conn.execute("UPDATE events SET resolution=?, hold_expires_at=NULL WHERE event_id=?", (db.dumps(res), event_id))
        if plate_set:
            db.conn.execute("UPDATE events SET plate=?, plate_norm=? WHERE event_id=?", (plate_set, norm(plate_set), event_id))
    resolve_alerts("event_id=?", (event_id,))
    ev = get_event(event_id)
    hub.emit({"type": "event_updated", "data": ev})
    if action == "PASS":
        set_state(r["device_id"], "GATE_OPEN", 4)
    else:
        set_state(r["device_id"], "IDLE")
    return ev


# ---------- mở chắn bằng tay ----------
def manual_open(gate: str, reason: str, plate, session_id, track_vehicle: bool, user) -> dict:
    """Người trực đã kiểm tra bằng mắt và mở chắn khi không có lượt HOLD để "Cho qua".
    Ghi một Event MANUAL rồi mới mở chắn (qua server/gates.py). Lớp biên không chạy thì từ chối, KHÔNG ghi lượt."""
    from . import gates
    if gate not in ("IN", "OUT"):
        raise ApiError(404, "NOT_FOUND", "Không có cổng này.")
    reason = (reason or "").strip()
    if not 3 <= len(reason) <= 200:
        raise ApiError(422, "INVALID", "Hãy ghi lý do mở chắn (3-200 ký tự).")
    st = gates.snapshot(gate)
    if st["barrier"] == "UNKNOWN":
        raise ApiError(503, "BARRIER_UNAVAILABLE", "Không điều khiển được thanh chắn (lớp biên chưa chạy). Chắn chưa mở.")
    if st["barrier"] != "CLOSED":
        raise ApiError(409, "BARRIER_NOT_CLOSED", "Thanh chắn đang mở, chưa cần mở thêm.")
    mp = fmt_plate((plate or "").strip()) or None
    dev = db.one("SELECT * FROM devices WHERE gate=?", (gate,))
    t = db.iso(db.now_utc())
    with db.conn:
        eid = db.conn.execute("INSERT INTO events(time,gate,device_id,decision,status) VALUES (?,?,?,'OPEN','MANUAL')", (t, gate, dev["device_id"])).lastrowid
        sid, ev_plate = None, None
        if track_vehicle and gate == "IN":
            if mp and not valid_plate(mp):
                raise ApiError(422, "INVALID_PLATE", "Biển số nhập tay chưa đúng định dạng.")
            if mp and in_lot(mp):
                raise ApiError(409, "DUPLICATE_IN", "Biển này đã có trong bãi.")
            ev_plate = mp
            sid = _open_session(mp or f"UNKNOWN-{eid}", t, None, None, flagged=not mp)
        elif track_vehicle and gate == "OUT" and session_id:
            s = db.one("SELECT * FROM lot_sessions WHERE id=? AND status='IN'", (session_id,))
            if not s:
                raise ApiError(422, "INVALID_SESSION", "Phiên không còn trong bãi.")
            _close_session(s["id"], t, None, None)
            sid, ev_plate = s["id"], s["plate"]
        res = {"action": "MANUAL_OPEN", "operator_id": user["id"], "operator_name": user["display_name"], "time": t,
               "manual_plate": mp, "reason": reason}
        db.conn.execute("UPDATE events SET plate=?, plate_norm=?, session_id=?, resolution=? WHERE event_id=?",
                        (ev_plate, norm(ev_plate) if ev_plate else None, sid, db.dumps(res), eid))
    ev = get_event(eid)
    hub.emit({"type": "event_created", "data": ev})
    gates.open_for(gate, eid, dev["device_id"])
    return ev


# ---------- xóa lịch sử (admin, 16/12/2026) ----------
_MEDIA_ID = re.compile(r"/media/events/(\d+)/")


def _media_ids_in_use(skip_events=(), skip_sessions=()) -> set:
    """Thư mục media/events/<id> còn được lượt hoặc phiên nào đó trỏ tới (bỏ qua các dòng sắp xóa)."""
    used = set()
    pe = ",".join("?" * len(skip_events)) or "NULL"
    ps = ",".join("?" * len(skip_sessions)) or "NULL"
    q = (f"SELECT image_url, plate_image_url FROM events WHERE event_id NOT IN ({pe}) "
         f"UNION ALL SELECT image_in_url, image_out_url FROM lot_sessions WHERE id NOT IN ({ps})")
    for row in db.conn.execute(q, (*skip_events, *skip_sessions)):
        for url in row:
            m = _MEDIA_ID.search(url or "")
            if m:
                used.add(int(m.group(1)))
    return used


def _dir_size(d) -> int:
    return sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) if d.is_dir() else 0


def delete_events(event_ids=None, t_from=None, t_to=None, all_=False, dry_run=False) -> dict:
    """Xóa lịch sử như "xóa lịch sử duyệt web", cả lượt VÀO lẫn lượt RA. Chỉ giữ lượt đang chờ duyệt
    (chắn đang đợi người trực). Xóa kèm cảnh báo của lượt, mọi phiên (kể cả xe còn trong bãi) không
    còn lượt nào trỏ tới, và ảnh không còn dùng. Xe trong bãi bị xóa phiên thì khi ra, cổng RA báo
    không khớp và giữ chắn hạ (người trực mở tay) - nhóm chốt 16/12/2026."""
    import shutil
    modes = [event_ids is not None, bool(t_from or t_to), bool(all_)]
    if sum(modes) != 1:
        raise ApiError(422, "INVALID", "Hãy chọn đúng một cách xóa: theo lượt đã chọn, theo khoảng thời gian hoặc toàn bộ.")
    if event_ids is not None:
        ids = sorted({int(i) for i in event_ids})
        if not ids or len(ids) > 1000:
            raise ApiError(422, "INVALID", "Chọn từ 1 đến 1000 lượt để xóa.")
        where, args = f"e.event_id IN ({','.join('?' * len(ids))})", tuple(ids)
    elif all_:
        where, args = "1=1", ()
    else:
        if t_from and t_to and t_from > t_to:
            raise ApiError(422, "INVALID", "Khoảng thời gian không hợp lệ.")
        conds, args = [], []
        if t_from:
            conds.append("e.time >= ?"); args.append(t_from)
        if t_to:
            conds.append("e.time <= ?"); args.append(t_to)
        where, args = " AND ".join(conds), tuple(args)
    rows = db.conn.execute(
        f"SELECT e.event_id, e.decision, e.resolution, s.status AS sstatus FROM events e "
        f"LEFT JOIN lot_sessions s ON s.id = e.session_id WHERE {where}", args).fetchall()
    kept_hold = [r["event_id"] for r in rows if r["decision"] == "HOLD" and not r["resolution"]]
    keep = set(kept_hold)
    ids = [r["event_id"] for r in rows if r["event_id"] not in keep]
    ph = ",".join("?" * len(ids)) or "NULL"
    n_alerts = db.conn.execute(f"SELECT COUNT(*) FROM alerts WHERE event_id IN ({ph})", ids).fetchone()[0]
    range_alert_sql = None
    if event_ids is None:     # theo thời gian / toàn bộ: cảnh báo đã đóng không gắn lượt nào trong khoảng
        conds, a2 = ["status='RESOLVED'", "event_id IS NULL"], []
        if t_from:
            conds.append("time >= ?"); a2.append(t_from)
        if t_to:
            conds.append("time <= ?"); a2.append(t_to)
        range_alert_sql = (" AND ".join(conds), tuple(a2))
        n_alerts += db.conn.execute(f"SELECT COUNT(*) FROM alerts WHERE {range_alert_sql[0]}", range_alert_sql[1]).fetchone()[0]
    if all_:      # toàn bộ: mọi phiên, kể cả phiên không còn lượt nào (dữ liệu cũ)
        sess = [r[0] for r in db.conn.execute("SELECT id FROM lot_sessions")]
    else:
        sess = [r[0] for r in db.conn.execute(
            f"SELECT DISTINCT session_id FROM events WHERE event_id IN ({ph}) AND session_id IS NOT NULL", ids)]
    root = config.data_dir() / "media" / "events"
    res = {"dry_run": bool(dry_run), "deleted_events": len(ids), "deleted_sessions": 0, "deleted_alerts": n_alerts,
           "deleted_in_lot": 0, "kept_hold": len(kept_hold), "freed_bytes": 0, "deleted_ids": ids}
    # phiên (đã RA hoặc còn trong bãi) mà mọi lượt trỏ tới nó đều nằm trong danh sách xóa
    gone_sess, in_lot = [], 0
    for sid in sess:
        st = db.one("SELECT status FROM lot_sessions WHERE id=?", (sid,))
        others = db.conn.execute(f"SELECT COUNT(*) FROM events WHERE session_id=? AND event_id NOT IN ({ph})",
                                 (sid, *ids)).fetchone()[0]
        if st and others == 0:
            gone_sess.append(sid)
            in_lot += st["status"] == "IN"
    res["deleted_sessions"], res["deleted_in_lot"] = len(gone_sess), in_lot
    if dry_run:
        used = _media_ids_in_use(ids, gone_sess)
        res["freed_bytes"] = sum(_dir_size(root / str(i)) for i in ids if i not in used)
        return res
    with db.conn:
        if ids:
            db.conn.execute(f"DELETE FROM alerts WHERE event_id IN ({ph})", ids)
            db.conn.execute(f"DELETE FROM events WHERE event_id IN ({ph})", ids)
        if range_alert_sql:
            db.conn.execute(f"DELETE FROM alerts WHERE {range_alert_sql[0]}", range_alert_sql[1])
        if gone_sess:
            db.conn.execute(f"DELETE FROM lot_sessions WHERE id IN ({','.join('?' * len(gone_sess))})", gone_sess)
    used = _media_ids_in_use()
    for i in ids:
        d = root / str(i)
        if i not in used and d.is_dir():
            res["freed_bytes"] += _dir_size(d)
            shutil.rmtree(d, ignore_errors=True)
    if ids or gone_sess:
        hub.emit({"type": "events_deleted", "data": {"ids": ids}})
    return res
