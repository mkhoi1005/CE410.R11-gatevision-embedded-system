"""Cấu hình đọc từ biến môi trường (đọc lúc dùng, để dễ thử nghiệm).
Không có cấu hình nào ở đây là bí mật; mật khẩu không bao giờ để trong file này."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def dev() -> bool:
    """GV_DEV=1: bật dữ liệu mẫu, tài khoản thử và công cụ mô phỏng. KHÔNG bật khi chạy thật.
    Web public không bao giờ chạy chế độ thử (tài khoản mẫu có mật khẩu ai cũng biết)."""
    return os.environ.get("GV_DEV") == "1" and not cloud()


# ---------- web public (xem deploy/HUONG_DAN_WEB_PUBLIC.md) ----------
def cloud() -> bool:
    """GV_ROLE=cloud: chạy như web public. Chỉ giữ bản sao dữ liệu do Pi đẩy lên và chuyển lệnh duyệt về Pi;
    không có lớp biên, không nhận ảnh từ ESP32. Mặc định (không đặt) là server tại cổng."""
    return os.environ.get("GV_ROLE", "") == "cloud"


def cloud_url() -> str:
    """Phía Pi: địa chỉ web public để đẩy dữ liệu lên, ví dụ https://ten.duckdns.org. Để trống = không đẩy."""
    return os.environ.get("GV_CLOUD_URL", "").strip().rstrip("/")


def sync_token() -> str:
    """Mã bí mật chung giữa Pi và web public."""
    return os.environ.get("GV_SYNC_TOKEN", "").strip()


def cloud_approve() -> bool:
    """Phía Pi: GV_CLOUD_APPROVE=0 thì web public chỉ xem, không duyệt được từ xa."""
    return os.environ.get("GV_CLOUD_APPROVE", "1") == "1"


def sync_takeover() -> bool:
    """Phía Pi: cho máy này thay máy cổng cũ trên web public, bắt đầu lại từ dữ liệu của
    máy này (bản sao cũ được cất vào luu_tru/ ở đó). Pi mới thay Pi hỏng thì dùng khoi_phuc_du_lieu.py, đừng dùng cờ này."""
    return os.environ.get("GV_SYNC_TAKEOVER") == "1"


def cookie_secure() -> bool:
    """Web public chạy HTTPS nên cookie đăng nhập chỉ được gửi qua HTTPS."""
    return os.environ.get("GV_COOKIE_SECURE", "1" if cloud() else "0") == "1"


def web_dir() -> Path:
    return Path(os.environ.get("GV_WEB_DIR", ROOT.parent / "web"))


def data_dir() -> Path:
    return Path(os.environ.get("GV_DATA_DIR", ROOT / "data"))


def hold_max_s() -> int:
    return int(os.environ.get("GV_HOLD_MAX_S", "120"))  # ĐỀ XUẤT - CẦN XÁC NHẬN (Q10)


def edge_autostart() -> bool:
    """GV_EDGE_AUTOSTART=1 (mặc định): bật lớp biên (thanh chắn, hàng đợi, model) ngay lúc server khởi động,
    để nút "Cho qua"/"Mở chắn bằng tay" mở được chắn kể cả khi chưa có lượt chụp nào. Đặt 0 khi chạy pytest."""
    return os.environ.get("GV_EDGE_AUTOSTART", "1") == "1" and not cloud()


def dev_c2_delay_s() -> float:
    """Chỉ ở chế độ thử: giả lập cảm biến C2 báo xe đã qua sau bấy nhiêu giây kể từ lúc chắn mở."""
    return float(os.environ.get("GV_DEV_C2_DELAY_S", "3"))


MIN_CONF = 0.6              # dưới ngưỡng này coi như không đọc được biển. ĐỀ XUẤT - CẦN XÁC NHẬN
SESSION_TTL_S = 12 * 3600   # cookie đăng nhập sống 12 giờ. ĐỀ XUẤT
LOGIN_MAX_FAILS = 5         # sai quá 5 lần trong LOGIN_WINDOW_S thì khóa tạm. ĐỀ XUẤT
LOGIN_WINDOW_S = 300
OFFLINE_AFTER_S = 30        # không có heartbeat quá lâu thì coi thiết bị mất kết nối. ĐỀ XUẤT
COOKIE_NAME = "gv_session"
