"""Cầu nối thanh chắn (lớp biên server/edge) với web: trạng thái, đẩy WebSocket, mở chắn bằng tay.

Phần web chỉ ĐỌC trạng thái và gọi đúng một hàm mở của lớp biên (pipeline._open_and_wait), giống hệt lượt
"Cho qua" - nên quy tắc chờ C2 rồi mới hạ, giữ mở khi C2 quá hạn, hỏng-thì-mở đều do lớp biên giữ.
"""
import asyncio
from datetime import datetime, timezone

from . import config, db, logic
from .hub import hub

_dev_skip_c2 = set()      # chế độ thử: cổng nào sẽ "quên" báo C2 ở lần mở tới (để thử giữ mở)


def _edge():
    try:
        from .edge import barrier
        from .edge.pipeline import pipeline
        return barrier, pipeline
    except Exception as e:     # máy chưa cài phụ thuộc của lớp biên
        print(f"[gates] không nạp được lớp biên: {type(e).__name__}: {e}")
        return None, None


def running() -> bool:
    barrier, p = _edge()
    return bool(p and p.started and p.loop and not p.loop.is_closed())


def snapshot(gate: str) -> dict:
    barrier, _ = _edge()
    if not running():
        return {"gate": gate, "barrier": "UNKNOWN", "mode": None, "since": None}
    b = barrier.get(gate)
    since = db.iso(datetime.fromtimestamp(b.since, timezone.utc)) if b.since else None
    return {"gate": gate, "barrier": b.state, "mode": b.mode, "since": since}


def all_() -> list:
    return [snapshot("IN"), snapshot("OUT")]


def _on_change(b):
    """Người nghe đăng ký vào barrier.listeners: chạy trong vòng lặp sự kiện của server."""
    st = snapshot(b.gate)
    hub.emit({"type": "gate_status", "data": st})
    if st["barrier"] == "CLOSED":
        # chắn đã hạ (C2 báo, kể cả báo muộn) -> cảnh báo giữ mở của cổng này hết hiệu lực
        logic.resolve_alerts("type='C2_TIMEOUT' AND event_id IN (SELECT event_id FROM events WHERE gate=?)", (b.gate,))
    elif st["barrier"] == "OPEN" and config.dev():
        if b.gate in _dev_skip_c2:
            _dev_skip_c2.discard(b.gate)
        else:
            # không có cảm biến thật: giả lập xe đi qua sau vài giây
            asyncio.get_running_loop().call_later(config.dev_c2_delay_s(), b.c2_passed)


def install():
    barrier, _ = _edge()
    if barrier and _on_change not in barrier.listeners:
        barrier.listeners.append(_on_change)


async def start():
    """Bật lớp biên lúc server khởi động (GV_EDGE_AUTOSTART=1)."""
    install()
    _, p = _edge()
    if p is None:
        print("[gates] web sẽ báo thanh chắn UNKNOWN")
        return
    await p.start()
    for g in ("IN", "OUT"):
        hub.emit({"type": "gate_status", "data": snapshot(g)})


async def stop():
    _, p = _edge()
    if p is not None and p.started:
        await p.stop()       # nhả servo: hỏng-thì-mở theo chính sách nhóm


def open_for(gate: str, event_id: int, device_id: str):
    """Mở chắn cho một lượt đã ghi (dùng cho mở tay). Gọi từ endpoint async."""
    _, p = _edge()
    p.loop.create_task(p._open_and_wait(gate, event_id, device_id))


def dev_skip_next_c2(gate: str):
    _dev_skip_c2.add(gate)


def dev_c2(gate: str):
    barrier, _ = _edge()
    if running():
        barrier.get(gate).c2_passed()


def dev_open(gate: str, event_id: int, device_id: str):
    """Chế độ thử: lượt OPEN do công cụ thử tạo cũng mở chắn như lượt thật từ ESP32."""
    if running():
        open_for(gate, event_id, device_id)

