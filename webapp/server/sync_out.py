"""Phía Pi: đẩy bản sao dữ liệu lên web public và nhận lệnh duyệt từ xa.

Pi luôn là bên chủ động gọi ra (HTTPS), nên không phải mở cổng nào trên mạng ở bãi xe.
Mất Internet thì cổng vẫn chạy như thường: thay đổi nằm chờ trong bảng sync_dirty, có mạng lại thì gửi tiếp.

- Trigger của SQLite ghi lại dòng nào vừa thêm/sửa/xóa (mỗi dòng một mục, không phình to).
- Vòng đẩy: ảnh trước, dữ liệu sau, để web public không bao giờ hiện một lượt mà ảnh chưa tới.
- Vòng lệnh: hỏi web public có lệnh "Cho qua"/"Từ chối" không, rồi gọi đúng logic.override như bấm tại cổng.
  Pi tự kiểm tra lại mọi điều kiện (còn hạn, chưa ai xử lý...), web public không ghi thẳng được vào đây.
"""
import asyncio
import hashlib
import http.client
import json
import secrets
import threading
import time
from urllib.parse import urlsplit

from . import config, db, logic
from .hub import hub

TABLES = {"events": "event_id", "lot_sessions": "id", "alerts": "id", "devices": "device_id"}
MEDIA_COLS = {"events": ("image_url", "plate_image_url"), "lot_sessions": ("image_in_url", "image_out_url")}
BATCH = 50
HEARTBEAT_S = 15
RETRY_S = (2, 5, 10, 30, 60)
POLL_WAIT_S = 25

_log = print
_state = {"online": False, "last_ok": None, "error": None}
_tasks: list = []
_wake = None


# ---------------------------------------------------------------- ghi nhận thay đổi
def prepare():
    """Tạo bảng chờ và trigger. Luôn bật, để lúc chưa đẩy (hoặc khi xoa_du_lieu.py chạy riêng) vẫn không sót."""
    db.conn.executescript("""
CREATE TABLE IF NOT EXISTS sync_dirty(seq INTEGER PRIMARY KEY AUTOINCREMENT, tbl TEXT NOT NULL, pk TEXT NOT NULL, UNIQUE(tbl, pk));
CREATE TABLE IF NOT EXISTS sync_meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
""")
    for t, pk in TABLES.items():
        for op, ref in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
            db.conn.execute(f"CREATE TRIGGER IF NOT EXISTS sync_{t}_{op.lower()} AFTER {op} ON {t} BEGIN "
                            f"INSERT OR REPLACE INTO sync_dirty(tbl, pk) VALUES ('{t}', {ref}.{pk}); END")
    db.conn.commit()
    if not meta("source_id"):
        set_meta("source_id", secrets.token_hex(8))


def meta(k):
    r = db.one("SELECT v FROM sync_meta WHERE k=?", (k,))
    return r["v"] if r else None


def set_meta(k, v):
    with db.conn:
        db.conn.execute("INSERT OR REPLACE INTO sync_meta(k, v) VALUES (?, ?)", (k, v))


def mark_all():
    """Web public còn trống (mới cài hoặc cài lại): gửi lại toàn bộ."""
    with db.conn:
        for t in ("devices", "lot_sessions", "events", "alerts"):
            db.conn.execute(f"INSERT OR REPLACE INTO sync_dirty(tbl, pk) SELECT '{t}', {TABLES[t]} FROM {t} ORDER BY {TABLES[t]}")


def pending() -> int:
    return db.one("SELECT COUNT(*) FROM sync_dirty")[0]


def take_batch():
    """(các seq, dòng cần ghi, khóa cần xóa). Đọc giá trị MỚI NHẤT của dòng nên gửi lại nhiều lần vẫn đúng."""
    marks = db.all_("SELECT * FROM sync_dirty ORDER BY seq LIMIT ?", (BATCH,))
    rows, deleted = {}, {}
    for m in marks:
        r = db.one(f"SELECT * FROM {m['tbl']} WHERE {TABLES[m['tbl']]}=?", (m["pk"],))
        if r is None:
            deleted.setdefault(m["tbl"], []).append(m["pk"])
        else:
            rows.setdefault(m["tbl"], []).append(dict(r))
    return [m["seq"] for m in marks], rows, deleted


def media_of(rows) -> set:
    out = set()
    for t, cols in MEDIA_COLS.items():
        for r in rows.get(t, ()):
            for c in cols:
                if (r[c] or "").startswith("/media/events/"):
                    out.add(r[c][len("/media/events/"):])
    return out


# ---------------------------------------------------------------- gọi HTTPS (chỉ dùng thư viện chuẩn)
class SyncError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code = status, code


class Http:
    """Một kết nối giữ sẵn, dùng tuần tự."""

    def __init__(self, url, token):
        u = urlsplit(url)
        if not u.hostname or u.scheme not in ("http", "https"):
            raise ValueError("GV_CLOUD_URL phải có dạng https://ten-mien")
        if u.scheme == "http" and u.hostname not in ("localhost", "127.0.0.1"):
            raise ValueError("GV_CLOUD_URL phải là https:// (http:// sẽ làm lộ mã đồng bộ)")
        self.u, self.token, self.conn = u, token, None

    def _open(self, timeout):
        cls = http.client.HTTPSConnection if self.u.scheme == "https" else http.client.HTTPConnection
        self.conn = cls(self.u.hostname, self.u.port, timeout=timeout)

    def close(self):
        if self.conn:
            self.conn.close()
        self.conn = None

    def call(self, method, path, body=None, headers=None, timeout=20, raw=False):
        h = {"Authorization": f"Bearer {self.token}", **(headers or {})}
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
            h["Content-Type"] = "application/json"
        reused = self.conn is not None
        for attempt in (0, 1):
            if self.conn is None:
                self._open(timeout)
            try:
                if self.conn.sock:
                    self.conn.sock.settimeout(timeout)
                self.conn.request(method, path, body=body, headers=h)
                r = self.conn.getresponse()
                data = r.read()
                break
            except (http.client.RemoteDisconnected, http.client.CannotSendRequest, BrokenPipeError, ConnectionResetError):
                self.close()          # kết nối giữ sẵn đã bị đóng: nối lại đúng một lần
                if attempt or not reused:
                    raise
            except Exception:
                self.close()
                raise
        if raw and r.status < 400:
            return data
        try:
            j = json.loads(data) if data else {}
        except ValueError:
            j = {}
        if r.status >= 400:
            e = j.get("error", {}) if isinstance(j, dict) else {}
            raise SyncError(r.status, e.get("code", "HTTP"), e.get("message") or f"Web public trả lỗi HTTP {r.status}")
        return j


async def _bg(fn, *a, **kw):
    """Chạy hàm chặn trong luồng daemon: tắt server thì không phải đợi mạng."""
    loop = asyncio.get_running_loop()
    fut = loop.create_future()

    def done(ok, v):
        if not fut.done():
            fut.set_result(v) if ok else fut.set_exception(v)

    def run():
        try:
            res = (True, fn(*a, **kw))
        except Exception as e:
            res = (False, e)
        try:
            loop.call_soon_threadsafe(done, *res)
        except RuntimeError:
            pass                      # vòng lặp đã đóng
    threading.Thread(target=run, daemon=True).start()
    return await fut


# ---------------------------------------------------------------- đẩy dữ liệu
def _send_media(http_, root, names):
    """Gửi những ảnh web public chưa có (so theo SHA-256). Chạy trong luồng riêng, không đụng tới DB."""
    files = {}
    for n in sorted(names):
        f = root / n
        if f.is_file():
            files[n] = hashlib.sha256(f.read_bytes()).hexdigest()
    if not files:
        return
    for n in http_.call("POST", "/sync/media/need", {"files": files})["need"]:
        data = (root / n).read_bytes()
        http_.call("PUT", f"/sync/media/{n}", data, {"X-SHA256": hashlib.sha256(data).hexdigest(),
                                                    "Content-Type": "application/octet-stream"}, timeout=60)


async def push_once(http_) -> bool:
    """Gửi một lô (có thể rỗng = báo còn sống). Trả True nếu còn dữ liệu chờ."""
    from . import gates
    seqs, rows, deleted = take_batch()
    known = meta("cloud_id") or ""
    if not known:                     # lần đầu: chào hỏi trước, chưa gửi gì
        seqs, rows, deleted = [], {}, {}
    if rows:
        await _bg(_send_media, http_, config.data_dir() / "media" / "events", media_of(rows))
    r = await _bg(http_.call, "POST", "/sync/push", {
        "source_id": meta("source_id"), "cloud_id": known, "takeover": config.sync_takeover(),
        "approve": config.cloud_approve(), "rows": rows, "deleted": deleted, "gates": gates.all_(),
        "more": pending() > len(seqs)})
    if r["cloud_id"] != known:
        set_meta("cloud_id", r["cloud_id"])
        mark_all()
        return True
    if seqs:
        with db.conn:                 # dòng vừa đổi trong lúc gửi đã có seq mới nên không bị xóa nhầm
            db.conn.execute(f"DELETE FROM sync_dirty WHERE seq IN ({','.join('?' * len(seqs))})", seqs)
    return pending() > 0


def _set_state(online, error=None):
    if online:
        _state["last_ok"] = db.iso(db.now_utc())
    if online != _state["online"] or error != _state["error"]:
        _log("[sync] đã nối web public" if online else f"[sync] chưa đẩy được lên web public: {error}")
    _state.update(online=online, error=error)


async def _push_loop():
    http_ = Http(config.cloud_url(), config.sync_token())
    fails = 0
    while True:
        _wake.clear()
        try:
            more = await push_once(http_)
            fails = 0
            _set_state(True)
            if more:
                continue
            wait = HEARTBEAT_S
        except Exception as e:
            http_.close()
            wait = 60 if isinstance(e, SyncError) and e.status in (401, 409) else RETRY_S[min(fails, len(RETRY_S) - 1)]
            fails += 1
            _set_state(False, str(e) or type(e).__name__)
            await asyncio.sleep(wait)     # đang lỗi thì không để thay đổi mới đánh thức liên tục
            continue
        try:
            await asyncio.wait_for(_wake.wait(), wait)
            await asyncio.sleep(0.05)     # gom các thay đổi của cùng một lượt xe
        except asyncio.TimeoutError:
            pass


# ---------------------------------------------------------------- lệnh duyệt từ xa
def run_command(cmd: dict) -> dict:
    """Thực hiện một lệnh. Chỉ nhận đúng loại 'override' (Cho qua / Từ chối một lượt đang giữ)."""
    try:
        if cmd.get("kind") != "override" or not config.cloud_approve():
            raise logic.ApiError(403, "REMOTE_DISABLED", "Cổng không cho duyệt từ xa.")
        a = cmd["args"]
        name = str(cmd.get("operator") or "?")[:60]
        ev = logic.override(str(a["gate"]), int(a["event_id"]), str(a["action"]), a.get("manual_plate"),
                            a.get("session_id"), {"id": None, "display_name": f"{name} (từ xa)"})
        _log(f"[sync] {name} {a['action']} từ xa lượt #{a['event_id']}")
        return {"id": cmd["id"], "body": {"event": ev}}
    except logic.ApiError as e:
        return {"id": cmd["id"], "error": {"status": e.status, "code": e.code, "message": e.message}}
    except Exception as e:
        _log(f"[sync] lệnh từ xa lỗi: {type(e).__name__}: {e}")
        return {"id": cmd.get("id"), "error": {"status": 500, "code": "ERROR", "message": "Cổng gặp lỗi khi thực hiện lệnh."}}


async def _command_loop():
    http_ = Http(config.cloud_url(), config.sync_token())
    while True:
        if not _state["online"]:          # vòng đẩy chưa thông thì chưa nhận lệnh
            await asyncio.sleep(1)
            continue
        try:
            path = f"/sync/commands?wait={POLL_WAIT_S}&source_id={meta('source_id')}"
            r = await _bg(http_.call, "GET", path, timeout=POLL_WAIT_S + 15)
            for cmd in r["items"]:
                await _bg(http_.call, "POST", "/sync/result", run_command(cmd))
        except Exception as e:
            http_.close()
            _log(f"[sync] kênh lệnh gián đoạn: {e or type(e).__name__}")
            await asyncio.sleep(3)


# ---------------------------------------------------------------- bật/tắt
def enabled() -> bool:
    return bool(config.cloud_url())


def start():
    global _wake
    if not enabled():
        return
    try:
        if len(config.sync_token()) < 32:
            raise ValueError("thiếu GV_SYNC_TOKEN (ít nhất 32 ký tự)")
        Http(config.cloud_url(), config.sync_token())
    except ValueError as e:
        _state.update(online=False, error=str(e))
        _log(f"[sync] KHÔNG đẩy lên web public: {e}")      # cổng vẫn chạy bình thường
        return
    _wake = asyncio.Event()
    hub.listeners.append(_on_emit)
    _tasks[:] = [asyncio.create_task(_push_loop()), asyncio.create_task(_command_loop())]
    _log(f"[sync] đẩy dữ liệu lên {config.cloud_url()}, duyệt từ xa: {'bật' if config.cloud_approve() else 'tắt'}")


def _on_emit(_msg):
    if _wake:
        _wake.set()


async def stop():
    if _on_emit in hub.listeners:
        hub.listeners.remove(_on_emit)
    for t in _tasks:
        t.cancel()
    _tasks.clear()
    _state.update(online=False, error=None)


def link_out() -> dict:
    return {"role": "gate", "enabled": enabled(), "online": _state["online"], "last_sync": _state["last_ok"],
            "pending": pending(), "approve": config.cloud_approve(), "error": _state["error"], "url": config.cloud_url() or None}
