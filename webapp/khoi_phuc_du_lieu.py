#!/usr/bin/env python3
"""GATE VISION - lấy dữ liệu từ web public về máy ở cổng (Pi mới, thẻ nhớ mới, hoặc dữ liệu trên Pi bị hỏng).

    cd webapp
    python3 khoi_phuc_du_lieu.py            # hỏi xác nhận rồi mới làm
    python3 khoi_phuc_du_lieu.py --xem      # chỉ xem trên web public đang có gì

Cần: file cloud.env (GV_CLOUD_URL, GV_SYNC_TOKEN), có Internet, và server ở cổng ĐANG TẮT.
Lấy về: lượt xe, phiên gửi xe, cảnh báo, thiết bị, ảnh. KHÔNG có tài khoản đăng nhập (web public không giữ mật khẩu của Pi).
Dữ liệu đang có trên máy này được cất vào server/data/sao_luu/ trước, không bị xóa.
Chỉ dùng thư viện có sẵn của Python, không cần .venv.
"""
import argparse
import os
import shutil
import socket
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
KEYS = ("GV_CLOUD_URL", "GV_SYNC_TOKEN")


def load_env():
    f = HERE / "cloud.env"
    if f.is_file():
        for line in f.read_text(encoding="utf-8-sig").splitlines():
            k, _, v = line.strip().partition("=")
            if k in KEYS and k not in os.environ:
                os.environ[k] = v.strip()


def server_running(port) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Lấy dữ liệu từ web public về máy ở cổng.")
    ap.add_argument("--xem", action="store_true", help="chỉ xem, không ghi gì")
    ap.add_argument("--dong-y", action="store_true", help="không hỏi lại")
    a = ap.parse_args()
    load_env()
    from server import config, db, sync_out

    try:
        if len(config.sync_token()) < 32:
            raise ValueError("Thiếu GV_SYNC_TOKEN. Hãy tạo file cloud.env (xem cloud.env.example).")
        web = sync_out.Http(config.cloud_url(), config.sync_token())
        info = web.call("GET", "/sync/info")
    except Exception as e:
        print(f"[LỖI] Không đọc được web public: {e or type(e).__name__}")
        return 1
    n = info["counts"]
    print(f"Web public {config.cloud_url()} đang có: {n['events']} lượt xe, {n['lot_sessions']} phiên gửi xe, {n['alerts']} cảnh báo.")
    print(f"Đồng bộ lần cuối (giờ UTC): {info['last_sync'] or 'chưa bao giờ'}")
    if a.xem:
        return 0
    if not info["source_id"] or not (n["events"] or n["lot_sessions"]):
        print("Không có gì để lấy về.")
        return 1
    if info["online"]:
        print("[LỖI] Đang có một máy cổng nối với web public. Hãy tắt server ở máy đó, đợi 1 phút rồi chạy lại.")
        return 1
    if server_running(int(os.environ.get("PORT", "8000"))):
        print("[LỖI] Server trên máy này đang chạy. Hãy tắt nó (Ctrl+C) rồi chạy lại.")
        return 1

    data = config.data_dir()
    dbf = data / "gatevision.db"
    print(f"\nDữ liệu trên máy này ({data}) sẽ được THAY bằng dữ liệu của web public.")
    print("Dữ liệu đang có được cất vào thư mục sao_luu, tài khoản đăng nhập giữ nguyên.")
    if not a.dong_y and input("Gõ co để làm: ").strip().lower() not in ("co", "có"):
        print("Đã thôi, chưa thay đổi gì.")
        return 1

    # 1. tải hết về chỗ tạm; hỏng giữa chừng thì dữ liệu trên máy còn nguyên
    data.mkdir(parents=True, exist_ok=True)
    tmp = data / "khoi_phuc_tam"
    shutil.rmtree(tmp, ignore_errors=True)
    rows = {}
    try:
        for t in sync_out.TABLES:
            rows[t] = []
            while True:
                part = web.call("GET", f"/sync/export/{t}?offset={len(rows[t])}")["items"]
                rows[t] += part
                if not part:
                    break
            if len(rows[t]) != n[t]:
                raise RuntimeError(f"bảng {t} tải được {len(rows[t])}/{n[t]} dòng, hãy chạy lại")
        names, missing = sorted(sync_out.media_of(rows)), 0
        for i, name in enumerate(names, 1):
            try:
                img = web.call("GET", f"/sync/media/{name}", raw=True, timeout=60)
            except sync_out.SyncError as e:
                if e.status != 404:
                    raise
                missing += 1
                continue
            f = tmp / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(img)
            if i % 50 == 0 or i == len(names):
                print(f"  ảnh {i}/{len(names)}")
    except Exception as e:
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"[LỖI] Tải dở dang, dữ liệu trên máy này chưa thay đổi: {e or type(e).__name__}")
        return 1

    # 2. cất dữ liệu đang có
    keep = data / "sao_luu" / ("truoc_khoi_phuc_" + time.strftime("%Y%m%d-%H%M%S"))
    db.init(dbf)
    sync_out.prepare()
    keep.mkdir(parents=True, exist_ok=True)
    bak = db.sqlite3.connect(str(keep / "gatevision.db"))
    db.conn.backup(bak)
    bak.close()

    # 3. thay dữ liệu trong một giao dịch, rồi mới đổi thư mục ảnh
    with db.conn:
        for t in sync_out.TABLES:
            db.conn.execute(f"DELETE FROM {t}")
            for r in rows[t]:
                db.conn.execute(f"INSERT INTO {t}({','.join(r)}) VALUES ({','.join('?' * len(r))})", tuple(r.values()))
        db.conn.execute("DELETE FROM sync_dirty")       # hai bên đang giống nhau, không cần gửi lại
        for k in ("source_id", "cloud_id"):             # nhận lại vai máy cổng cũ, không cần GV_SYNC_TAKEOVER
            db.conn.execute("INSERT OR REPLACE INTO sync_meta(k, v) VALUES (?, ?)", (k, info[k]))
    media = data / "media" / "events"
    media.parent.mkdir(parents=True, exist_ok=True)
    if media.is_dir():
        shutil.move(str(media), str(keep / "events"))
    if tmp.is_dir():
        shutil.move(str(tmp), str(media))
    db.conn.close()
    inside = sum(r["status"] == "IN" for r in rows["lot_sessions"])
    print(f"\nXONG: {len(rows['events'])} lượt xe, {inside} xe đang trong bãi, {len(names) - missing} ảnh"
          + (f" ({missing} ảnh không có trên web public)" if missing else "") + ".")
    print(f"Dữ liệu cũ của máy này: {keep}")
    print("Bây giờ chạy server như bình thường: bash chay_web.sh")
    return 0


if __name__ == "__main__":
    sys.exit(main())
