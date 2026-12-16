#!/usr/bin/env python3
"""Xoá bớt dữ liệu lượt xe ra/vào đã lưu trên server GATE VISION (chạy được trên Raspberry Pi và PC).

Dữ liệu bị xoá:
  - Bảng events (lịch sử chụp/đọc biển), lot_sessions (phiên gửi xe), alerts (cảnh báo).
  - Ảnh của các lượt đó trong data/media/events/<id>/.
  - (chỉ khi xoá tất cả) hàng đợi ảnh chưa xử lý data/spool/ và, nếu có --xoa-timing, các file timing*.csv.
Dữ liệu GIỮ NGUYÊN: tài khoản (users), phiên đăng nhập, danh sách thiết bị ESP32.

Trước khi xoá, script sao lưu file DB sang data/sao_luu/ (tắt bằng --khong-sao-luu) và hỏi xác nhận.
Nên TẮT server web trước khi chạy để server không ghi tiếp trong lúc xoá.

Cách dùng (đứng trong thư mục webapp):
  python xoa_du_lieu.py                       # xem thống kê rồi chọn trong menu
  python xoa_du_lieu.py --tat-ca              # xoá mọi lượt xe, ảnh, hàng đợi (có hỏi lại)
  python xoa_du_lieu.py --cu-hon 7            # chỉ xoá lượt xe cũ hơn 7 ngày, giữ xe còn trong bãi
  python xoa_du_lieu.py --tat-ca --dong-y     # không hỏi lại (dùng trong script khác)
  python xoa_du_lieu.py --data-dir /duong/dan # nếu server chạy với GV_DATA_DIR khác
Chỉ dùng thư viện chuẩn của Python, không cần bật .venv.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import socket
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_DATA = Path(os.environ.get("GV_DATA_DIR", HERE / "server" / "data"))
TABLES = ("events", "lot_sessions", "alerts")
MEDIA_ID_RE = re.compile(r"/media/events/(\d+)/")

if hasattr(sys.stdout, "reconfigure"):          # tránh lỗi in tiếng Việt trên console Windows
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


# ------------------------------------------------------------------ tiện ích
def kich_thuoc(path: Path) -> tuple[int, int]:
    """(số file, tổng byte) trong một thư mục."""
    n = b = 0
    if path.is_dir():
        for p in path.rglob("*"):
            if p.is_file():
                n += 1
                b += p.stat().st_size
    return n, b


def mb(b: int) -> str:
    return f"{b / 1024 / 1024:.1f} MB"


def server_dang_chay(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")       # cùng dạng server lưu: 2026-12-14T13:48:10Z


def thong_ke(conn, data: Path) -> None:
    print(f"Thư mục dữ liệu: {data}")
    for t in TABLES:
        n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"  - {t:13}: {n} dòng")
    n_in = conn.execute("SELECT COUNT(*) FROM lot_sessions WHERE status='IN'").fetchone()[0]
    print(f"    (trong đó {n_in} xe đang ở trong bãi)")
    row = conn.execute("SELECT MIN(time), MAX(time) FROM events").fetchone()
    if row[0]:
        print(f"  - lượt xe từ {row[0]} đến {row[1]} (giờ UTC)")
    n, b = kich_thuoc(data / "media" / "events")
    print(f"  - ảnh lượt xe  : {n} file, {mb(b)}")
    n, b = kich_thuoc(data / "spool")
    print(f"  - hàng đợi ảnh : {n} file, {mb(b)}")
    db_b = sum(p.stat().st_size for p in data.glob("gatevision.db*") if p.is_file())
    print(f"  - file DB      : {mb(db_b)}")


def sao_luu(conn, data: Path) -> Path:
    d = data / "sao_luu"
    d.mkdir(parents=True, exist_ok=True)
    dst = d / f"gatevision_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
    bk = sqlite3.connect(dst)
    conn.backup(bk)                                 # sao lưu an toàn kể cả khi có file -wal
    bk.close()
    return dst


def id_anh_con_dung(conn) -> set[int]:
    """Các thư mục media/events/<id> vẫn được dòng nào đó còn lại trỏ tới."""
    ids: set[int] = set()
    q = ("SELECT image_url, plate_image_url FROM events "
         "UNION ALL SELECT image_in_url, image_out_url FROM lot_sessions")
    for row in conn.execute(q):
        for url in row:
            m = MEDIA_ID_RE.search(url or "")
            if m:
                ids.add(int(m.group(1)))
    return ids


def don_anh(conn, data: Path) -> tuple[int, int]:
    """Xoá thư mục ảnh không còn dòng nào trỏ tới. Trả (số thư mục, byte)."""
    root = data / "media" / "events"
    if not root.is_dir():
        return 0, 0
    keep = id_anh_con_dung(conn)
    n = b = 0
    for d in root.iterdir():
        if d.is_dir() and d.name.isdigit() and int(d.name) not in keep:
            b += kich_thuoc(d)[1]
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    return n, b


# ------------------------------------------------------------------ hai kiểu xoá
def xoa_tat_ca(conn, data: Path, xoa_timing: bool) -> None:
    with conn:
        for t in TABLES:
            conn.execute(f"DELETE FROM {t}")
        # đánh số lại từ 1 (an toàn vì ảnh cũ cũng bị xoá hết)
        conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('events','lot_sessions','alerts')")
    n, b = don_anh(conn, data)
    print(f"Đã xoá toàn bộ lượt xe và {n} thư mục ảnh ({mb(b)}).")
    sp = data / "spool"
    if sp.is_dir():
        n, b = kich_thuoc(sp)
        for d in sp.iterdir():
            shutil.rmtree(d, ignore_errors=True) if d.is_dir() else d.unlink(missing_ok=True)
        print(f"Đã dọn hàng đợi ảnh: {n} file ({mb(b)}).")
    if xoa_timing:
        for p in data.glob("timing*.csv"):
            p.unlink(missing_ok=True)
            print(f"Đã xoá {p.name}.")


def xoa_cu_hon(conn, data: Path, ngay: float) -> None:
    moc = iso(datetime.now(timezone.utc) - timedelta(days=ngay))
    with conn:
        n_ev = conn.execute("DELETE FROM events WHERE time < ?", (moc,)).rowcount
        # chỉ xoá phiên đã RA; xe còn trong bãi (status='IN') luôn được giữ để cổng RA vẫn khớp được
        n_ss = conn.execute("DELETE FROM lot_sessions WHERE status='OUT' AND COALESCE(time_out, time_in) < ?",
                            (moc,)).rowcount
        n_al = conn.execute("DELETE FROM alerts WHERE time < ?", (moc,)).rowcount
    n, b = don_anh(conn, data)
    print(f"Mốc xoá: trước {moc} (UTC).")
    print(f"Đã xoá {n_ev} lượt chụp, {n_ss} phiên đã ra, {n_al} cảnh báo, {n} thư mục ảnh ({mb(b)}).")


# ------------------------------------------------------------------ chương trình chính
def hoi(cau: str) -> str:
    try:
        return input(cau).strip().lower()
    except EOFError:
        return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Xoá bớt dữ liệu lượt xe ra/vào đã lưu của GATE VISION.")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--tat-ca", action="store_true", help="xoá mọi lượt xe, phiên gửi xe, cảnh báo, ảnh và hàng đợi")
    g.add_argument("--cu-hon", type=float, metavar="NGAY", help="chỉ xoá dữ liệu cũ hơn NGAY ngày (giữ xe còn trong bãi)")
    ap.add_argument("--data-dir", default=str(DEFAULT_DATA), help=f"thư mục dữ liệu (mặc định {DEFAULT_DATA})")
    ap.add_argument("--xoa-timing", action="store_true", help="cùng với --tat-ca: xoá luôn các file timing*.csv")
    ap.add_argument("--dong-y", action="store_true", help="không hỏi xác nhận")
    ap.add_argument("--khong-sao-luu", action="store_true", help="không sao lưu DB trước khi xoá")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")),
                    help="cổng server web, để cảnh báo nếu server đang chạy (mặc định 8000)")
    a = ap.parse_args(argv)

    data = Path(a.data_dir).expanduser().resolve()
    db_path = data / "gatevision.db"
    if not db_path.exists():
        print(f"Không thấy {db_path}. Kiểm tra lại --data-dir.")
        return 2

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA busy_timeout=5000")
    thong_ke(conn, data)
    print()

    if server_dang_chay(a.port):
        print(f"CẢNH BÁO: có chương trình đang chạy ở cổng {a.port} (có thể là server web).")
        print("  Nên tắt server (Ctrl+C) rồi chạy lại script, để server không ghi tiếp trong lúc xoá.")
        if not a.dong_y and hoi("  Vẫn tiếp tục? (co/khong): ") not in ("co", "có", "y", "yes"):
            print("Đã huỷ, chưa xoá gì.")
            return 1

    che_do, ngay = ("tat_ca", None) if a.tat_ca else (("cu_hon", a.cu_hon) if a.cu_hon is not None else (None, None))
    if che_do is None:
        print("Chọn kiểu xoá:")
        print("  1) Xoá TẤT CẢ lượt xe, ảnh và hàng đợi (giữ tài khoản, thiết bị)")
        print("  2) Chỉ xoá dữ liệu cũ hơn N ngày (giữ xe còn trong bãi)")
        print("  0) Thoát")
        c = hoi("Lựa chọn: ")
        if c == "1":
            che_do = "tat_ca"
            a.xoa_timing = a.xoa_timing or hoi("Xoá luôn các file timing*.csv? (co/khong): ") in ("co", "có", "y", "yes")
        elif c == "2":
            try:
                ngay = float(hoi("Xoá dữ liệu cũ hơn bao nhiêu ngày? "))
            except ValueError:
                print("Số ngày không hợp lệ. Đã huỷ.")
                return 1
            che_do = "cu_hon"
        else:
            print("Đã thoát, chưa xoá gì.")
            return 0

    mo_ta = "TOÀN BỘ lượt xe, ảnh và hàng đợi" if che_do == "tat_ca" else f"dữ liệu cũ hơn {ngay:g} ngày"
    if not a.dong_y and hoi(f"Xác nhận xoá {mo_ta}? Gõ 'co' để xoá: ") not in ("co", "có"):
        print("Đã huỷ, chưa xoá gì.")
        return 1

    if not a.khong_sao_luu:
        print(f"Đã sao lưu DB vào {sao_luu(conn, data)}")

    if che_do == "tat_ca":
        xoa_tat_ca(conn, data, a.xoa_timing)
    else:
        xoa_cu_hon(conn, data, ngay)

    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute("VACUUM")                          # thu nhỏ file DB sau khi xoá
    print()
    thong_ke(conn, data)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
