"""Phía web public (GV_ROLE=cloud): nhận bản sao dữ liệu do Pi đẩy lên, chuyển lệnh duyệt về Pi.

Web public KHÔNG tự quyết định gì: "Cho qua"/"Từ chối" được gửi về Pi, Pi kiểm tra rồi mới ghi, và kết quả
quay lại đây. Pi mất liên lạc thì trang vẫn xem được dữ liệu cũ nhưng không duyệt được.
Tài khoản đăng nhập ở đây là tài khoản riêng, không chép mật khẩu từ Pi.
"""
import asyncio
import hashlib
import hmac
import os
import re
import secrets
import shutil
import time
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import config, db, logic
from .hub import hub
from .logic import ApiError, alert_out, device_out, event_out

COLS = {
    "events": ("event_id", "time", "gate", "device_id", "plate", "plate_norm", "confidence", "decision", "status", "image_url",
               "plate_image_url", "session_id", "fuzzy", "resolution", "hold_expires_at"),
    "lot_sessions": ("id", "plate", "plate_norm", "time_in", "image_in_url", "confidence_in", "time_out", "image_out_url",
                     "confidence_out", "status", "flagged"),
    "alerts": ("id", "type", "event_id", "device_id", "time", "status", "message"),
    "devices": ("device_id", "gate", "ip", "rssi", "state", "online", "last_seen", "boot_at", "stream_url"),
}
URL_COLS = {"image_url", "plate_image_url", "image_in_url", "image_out_url"}
MEDIA_NAME = re.compile(r"[0-9]{1,12}/(full|plate)\.(jpg|svg)")
MAX_MEDIA = 2 * 1024 * 1024
MAX_PUSH = 4 * 1024 * 1024
OFFLINE_AFTER_S = 40        # Pi báo 15 giây một lần
COMMAND_TIMEOUT_S = 12
RECENT_S = 120              # lượt cũ hơn (gửi bù sau khi mất mạng) thì không kêu chuông

SCHEMA = """
CREATE TABLE IF NOT EXISTS sync_meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sync_media(path TEXT PRIMARY KEY, sha TEXT NOT NULL);
"""


class Link:
    def __init__(self):
        self.reset()

    def reset(self):
        self.seen = 0.0             # time.monotonic() lần cuối Pi gọi tới
        self.last_sync = None
        self.approve = False
        self.gates = {}
        self.queue = []             # lệnh chưa ai lấy
        self.waiting = {}           # id -> Future chờ kết quả
        self.new = None             # asyncio.Event báo có lệnh mới
        self.was_online = False
        self.task = None

    @property
    def online(self) -> bool:
        return bool(self.seen) and time.monotonic() - self.seen < OFFLINE_AFTER_S


link = Link()
router = APIRouter(prefix="/sync", include_in_schema=False)


# ---------------------------------------------------------------- khởi động
def check_config():
    if len(config.sync_token()) < 32:
        raise RuntimeError("GV_ROLE=cloud cần GV_SYNC_TOKEN dài ít nhất 32 ký tự (cùng giá trị với Pi).")


def install(app):
    app.include_router(router)


def start():
    db.conn.executescript(SCHEMA)
    if not meta("cloud_id"):
        set_meta("cloud_id", secrets.token_hex(8))
    link.reset()
    link.last_sync = meta("last_sync")
    link.new = asyncio.Event()
    link.task = asyncio.create_task(_watch())


async def stop():
    if link.task:
        link.task.cancel()


def meta(k):
    r = db.one("SELECT v FROM sync_meta WHERE k=?", (k,))
    return r["v"] if r else None


def set_meta(k, v):
    with db.conn:
        db.conn.execute("INSERT OR REPLACE INTO sync_meta(k, v) VALUES (?, ?)", (k, v))


def gate_only(message: str):
    """Việc chỉ được làm tại cổng: chặn khi đang chạy web public."""
    if config.cloud():
        raise ApiError(403, "GATE_ONLY", message)


# ---------------------------------------------------------------- trạng thái liên kết
def link_out() -> dict:
    return {"role": "cloud", "enabled": True, "online": link.online, "last_sync": link.last_sync, "pending": 0,
            "approve": link.approve, "error": None, "url": None}


def device_view(r) -> dict:
    d = device_out(r)
    if not link.online:
        d.update(online=False, state="OFFLINE", uptime=0)
    return d


def gates_view() -> list:
    none = lambda g: {"gate": g, "barrier": "UNKNOWN", "mode": None, "since": None}
    return [link.gates.get(g, none(g)) if link.online else none(g) for g in ("IN", "OUT")]


def _emit_link():
    link.was_online = link.online
    hub.emit({"type": "link_status", "data": link_out()})
    for r in db.all_("SELECT * FROM devices"):
        hub.emit({"type": "device_status", "data": device_view(r)})
    for g in gates_view():
        hub.emit({"type": "gate_status", "data": g})


async def _watch():
    while True:
        await asyncio.sleep(2)
        if link.online != link.was_online:
            _emit_link()


# ---------------------------------------------------------------- Pi gọi vào
async def pi_ok(request: Request):
    got = request.headers.get("authorization", "")
    if not hmac.compare_digest(got.encode(), f"Bearer {config.sync_token()}".encode()):
        raise ApiError(401, "UNAUTHORIZED", "Mã đồng bộ không đúng.")


async def _body(request: Request, limit: int) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise ApiError(413, "TOO_LARGE", "Dữ liệu gửi lên quá lớn.")
    return bytes(data)


def _source_ok(source_id):
    have = meta("source_id")
    if have and source_id != have:
        raise ApiError(409, "SOURCE_MISMATCH", "Web public đang nhận dữ liệu từ một máy cổng khác. "
                       "Pi mới thay Pi hỏng: chạy python3 khoi_phuc_du_lieu.py. Muốn bắt đầu lại từ dữ liệu của máy này: "
                       "chạy một lần với GV_SYNC_TAKEOVER=1.")


class PushIn(BaseModel):
    source_id: str
    cloud_id: str = ""
    takeover: bool = False
    approve: bool = False
    rows: dict[str, list[dict]] = {}
    deleted: dict[str, list[str]] = {}
    gates: list[dict] = []
    more: bool = False


def _clean(table: str, row: dict) -> tuple:
    out = []
    for c in COLS[table]:
        v = row.get(c)
        if v is not None and not isinstance(v, (str, int, float)):
            raise ApiError(422, "INVALID", "Dữ liệu đồng bộ không hợp lệ.")
        if c in URL_COLS and v is not None and not (isinstance(v, str) and v.startswith("/media/events/") and MEDIA_NAME.fullmatch(v[14:])):
            v = None
        if c == "stream_url":
            v = None                # luồng camera nằm trong mạng nội bộ, từ Internet không xem được
        out.append(v)
    return tuple(out)


@router.post("/push")
async def push(request: Request, _=Depends(pi_ok)):
    try:
        p = PushIn.model_validate_json(await _body(request, MAX_PUSH))
    except ValueError:
        raise ApiError(422, "INVALID", "Dữ liệu đồng bộ không hợp lệ.")
    if meta("source_id") != p.source_id:
        if meta("source_id") and p.takeover:
            wipe()
        _source_ok(p.source_id)
        set_meta("source_id", p.source_id)
    cid = meta("cloud_id")
    if p.cloud_id == cid:           # khác thì Pi sẽ gửi lại toàn bộ, chưa nhận gì ở lượt này
        try:
            _apply(p)
        except (KeyError, db.sqlite3.Error) as e:
            print(f"[cloud] từ chối dữ liệu đồng bộ: {type(e).__name__}: {e}", flush=True)
            raise ApiError(422, "INVALID", "Dữ liệu đồng bộ không hợp lệ.")
    link.seen, link.last_sync, link.approve = time.monotonic(), db.iso(db.now_utc()), p.approve
    set_meta("last_sync", link.last_sync)
    for g in p.gates:
        if g.get("gate") in ("IN", "OUT") and link.gates.get(g["gate"]) != g:
            link.gates[g["gate"]] = g
            hub.emit({"type": "gate_status", "data": g})
    if not link.was_online:
        _emit_link()
    return {"cloud_id": cid}


def _apply(p: PushIn):
    """Ghi một lô vào bản sao rồi báo cho các trình duyệt đang mở."""
    fresh_after = db.iso(db.now_utc() - db.timedelta(seconds=RECENT_S))
    msgs, resync = [], False
    old = {}
    with db.conn:
        for t, rows in p.rows.items():
            cols, pk = COLS[t], COLS[t][0]
            for row in rows:
                key = row.get(pk)
                if key is None:
                    raise ApiError(422, "INVALID", "Dữ liệu đồng bộ không hợp lệ.")
                old[t, key] = db.one(f"SELECT 1 FROM {t} WHERE {pk}=?", (key,)) is not None
                db.conn.execute(f"INSERT OR REPLACE INTO {t}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", _clean(t, row))
        for t, keys in p.deleted.items():
            db.conn.executemany(f"DELETE FROM {t} WHERE {COLS[t][0]}=?", [(k,) for k in keys])
    for (t, key), existed in old.items():
        r = db.one(f"SELECT * FROM {t} WHERE {COLS[t][0]}=?", (key,))
        if t == "devices":
            msgs.append({"type": "device_status", "data": device_out(r)})
        elif t in ("events", "alerts"):
            if not existed and r["time"] < fresh_after:
                resync = True
            elif t == "events":
                msgs.append({"type": "event_updated" if existed else "event_created", "data": event_out(r)})
            else:
                msgs.append({"type": "alert", "data": alert_out(r)})
    gone = [int(k) for k in p.deleted.get("events", ()) if str(k).isdigit()]
    if gone:
        msgs.append({"type": "events_deleted", "data": {"ids": gone}})
    if any(p.deleted.values()):
        _gc_media(gone)
        resync = True
    link.need_resync = getattr(link, "need_resync", False) or resync
    if link.need_resync and not p.more:      # gửi bù nhiều lô thì chỉ báo tải lại một lần ở lô cuối
        link.need_resync = False
        msgs.append({"type": "resync", "data": {}})
    for m in msgs:
        hub.emit(m)


def _media_root():
    return config.data_dir() / "media" / "events"


def _gc_media(ids):
    """Xóa ảnh không còn lượt/phiên nào dùng. Ảnh vừa tới (dữ liệu chưa tới) thì chừa lại."""
    used, root = logic._media_ids_in_use(), _media_root()
    if not root.is_dir():
        return
    for d in root.iterdir():
        if d.name.isdigit() and int(d.name) not in used and (int(d.name) in ids or time.time() - d.stat().st_mtime > 600):
            shutil.rmtree(d, ignore_errors=True)
            with db.conn:
                db.conn.execute("DELETE FROM sync_media WHERE path LIKE ?", (d.name + "/%",))


def _archive():
    """Cất bản sao cũ vào data/luu_tru/<thời điểm>/ (CSDL + ảnh) trước khi nhận máy cổng khác. Không kèm tài khoản."""
    if not db.one("SELECT 1 FROM events LIMIT 1") and not db.one("SELECT 1 FROM lot_sessions LIMIT 1"):
        return
    d = config.data_dir() / "luu_tru" / time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    d.mkdir(parents=True)
    dst = db.sqlite3.connect(str(d / "gatevision.db"))
    try:
        db.conn.backup(dst)
        with dst:
            dst.execute("DELETE FROM auth_sessions")
            dst.execute("DELETE FROM users")
    finally:
        dst.close()
    if _media_root().is_dir():
        shutil.move(str(_media_root()), str(d / "events"))
    print(f"[cloud] đã cất bản sao của máy cổng cũ vào {d}", flush=True)


def wipe():
    """Đổi sang máy cổng khác: cất bản sao cũ rồi bắt đầu bản mới. Giữ tài khoản đăng nhập."""
    _archive()                      # lỗi khi cất thì dừng ở đây, không xóa gì
    with db.conn:
        for t in (*COLS, "sync_media"):
            db.conn.execute(f"DELETE FROM {t}")
        db.conn.execute("DELETE FROM sync_meta WHERE k='source_id'")
    set_meta("cloud_id", secrets.token_hex(8))
    shutil.rmtree(_media_root(), ignore_errors=True)
    link.gates = {}


class NeedIn(BaseModel):
    files: dict[str, str]


@router.post("/media/need")
async def media_need(body: NeedIn, _=Depends(pi_ok)):
    out = []
    for path, sha in body.files.items():
        if not MEDIA_NAME.fullmatch(path):
            continue
        r = db.one("SELECT sha FROM sync_media WHERE path=?", (path,))
        if not r or r["sha"] != sha or not (_media_root() / path).is_file():
            out.append(path)
    return {"need": out}


@router.put("/media/{eid}/{name}")
async def media_put(eid: str, name: str, request: Request, _=Depends(pi_ok)):
    path = f"{eid}/{name}"
    if not MEDIA_NAME.fullmatch(path):
        raise ApiError(422, "INVALID", "Tên ảnh không hợp lệ.")
    data = await _body(request, MAX_MEDIA)
    sha = hashlib.sha256(data).hexdigest()
    if sha != request.headers.get("x-sha256"):
        raise ApiError(422, "BAD_CHECKSUM", "Ảnh bị hỏng trên đường truyền.")
    f = _media_root() / path
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f".{name}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, f)
    with db.conn:
        db.conn.execute("INSERT OR REPLACE INTO sync_media(path, sha) VALUES (?, ?)", (path, sha))
    return {}


# ---------------------------------------------------------------- lấy bản sao về (khoi_phuc_du_lieu.py)
@router.get("/info")
async def info(_=Depends(pi_ok)):
    return {"source_id": meta("source_id"), "cloud_id": meta("cloud_id"), "last_sync": link.last_sync, "online": link.online,
            "counts": {t: db.one(f"SELECT COUNT(*) FROM {t}")[0] for t in COLS}}


@router.get("/export/{table}")
async def export(table: str, offset: int = 0, limit: int = 500, _=Depends(pi_ok)):
    if table not in COLS:
        raise ApiError(404, "NOT_FOUND", "Không có bảng này.")
    rows = db.all_(f"SELECT {','.join(COLS[table])} FROM {table} ORDER BY {COLS[table][0]} LIMIT ? OFFSET ?",
                   (max(1, min(limit, 1000)), max(0, offset)))
    return {"items": [dict(r) for r in rows]}


@router.get("/media/{eid}/{name}")
async def media_get(eid: str, name: str, _=Depends(pi_ok)):
    f = _media_root() / eid / name
    if not MEDIA_NAME.fullmatch(f"{eid}/{name}") or not f.is_file():
        raise ApiError(404, "NOT_FOUND", "Không có ảnh này.")
    return FileResponse(f)


# ---------------------------------------------------------------- lệnh duyệt từ xa
@router.get("/commands")
async def commands(request: Request, source_id: str, wait: float = 25, _=Depends(pi_ok)):
    """Pi hỏi lệnh (giữ kết nối tới khi có lệnh hoặc hết giờ). Mỗi lệnh chỉ giao đúng một lần."""
    _source_ok(source_id)
    end = time.monotonic() + max(0, min(wait, 25))
    while not link.queue and (left := end - time.monotonic()) > 0:
        link.new.clear()
        try:
            await asyncio.wait_for(link.new.wait(), min(left, 1))
        except asyncio.TimeoutError:
            pass
        if await request.is_disconnected():     # Pi đã rời đi: để lệnh lại cho lần hỏi sau, đừng giao vào kết nối chết
            return {"items": []}
    items, link.queue = link.queue, []
    return {"items": items}


class ResultIn(BaseModel):
    id: str
    body: Optional[dict] = None
    error: Optional[dict] = None


@router.post("/result")
async def result(r: ResultIn, _=Depends(pi_ok)):
    fut = link.waiting.get(r.id)
    if fut and not fut.done():
        fut.set_result(r)
    return {}


async def forward_override(gate: str, args: dict, user) -> dict:
    if not link.online:
        raise ApiError(503, "GATE_OFFLINE", "Cổng đang mất kết nối với web này. Lệnh chưa được gửi, hãy duyệt tại cổng.")
    if not link.approve:
        raise ApiError(403, "REMOTE_DISABLED", "Cổng không cho duyệt từ xa.")
    cmd = {"id": secrets.token_hex(8), "kind": "override", "args": {"gate": gate, **args}, "operator": user["display_name"]}
    fut = asyncio.get_running_loop().create_future()
    link.waiting[cmd["id"]] = fut
    link.queue.append(cmd)
    link.new.set()
    try:
        r = await asyncio.wait_for(fut, COMMAND_TIMEOUT_S)
    except asyncio.TimeoutError:
        if cmd in link.queue:       # Pi chưa lấy: rút lại, chắc chắn không chạy muộn
            link.queue.remove(cmd)
            raise ApiError(504, "GATE_TIMEOUT", "Cổng không trả lời. Lệnh đã được hủy, xe vẫn đang giữ.")
        raise ApiError(504, "GATE_TIMEOUT", "Cổng đã nhận lệnh nhưng chưa báo kết quả. Hãy xem lại trạng thái lượt xe trước khi bấm lại.")
    finally:
        link.waiting.pop(cmd["id"], None)
    if r.error:
        raise ApiError(int(r.error.get("status", 500)), str(r.error.get("code", "ERROR")), str(r.error.get("message", "Có lỗi xảy ra.")))
    return r.body or {}
