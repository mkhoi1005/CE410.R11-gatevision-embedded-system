# Server GATE VISION (phần phục vụ web)

Làm gì: phục vụ web tĩnh, API cho người trực (`web/API_CONTRACT_WEB.md`), WebSocket `/ws/events`, ảnh `/media/...`, dữ liệu SQLite.
CHƯA làm: khóa chéo hai cổng (Q5), `audit_log` (Q9). Phần nhận ảnh từ ESP32 (v2 mục 6.1: capture, heartbeat, command), module AI đọc biển và lệnh mở thanh chắn làm ở nhánh `edge-pi4` (Khoa), đã ghép vào `web-interface` ngày 02/12/2026, nằm trong `server/edge/` — xem `server/edge/README_EDGE.md`. Lớp biên gọi `logic.process_capture(...)` cho mỗi lượt chụp.

## Cách nhanh nhất
Windows: bấm đúp `chay_web.bat` (ở thư mục `gatevision`). Linux/Mac/Pi: `bash chay_web.sh`. Script tự cài thư viện ở lần đầu, bật chế độ thử, rồi mở trình duyệt (bản Windows).

## Chạy thủ công (máy cá nhân, Python 3.10 trở lên)

```bash
cd gatevision                 # thư mục chứa cả web/ và server/
python3 -m pip install -r server/requirements.txt
GV_DEV=1 python3 -m uvicorn server.main:app --port 8000      # Windows PowerShell (dùng py nếu máy bạn gõ py):  $env:GV_DEV="1"; py -m uvicorn server.main:app --port 8000
```
Mở http://localhost:8000. Với `GV_DEV=1`: có dữ liệu mẫu, tài khoản `truc1`/`truc1234` và `admin`/`admin123` (buộc đổi mật khẩu), và mục "Công cụ thử" trên trang Giám sát. Web tự dùng server thật (server đưa `js/config.js` với `USE_MOCK:false`), không cần sửa file nào.

Chạy thật (không có `GV_DEV`): không có dữ liệu mẫu, không có công cụ thử; tài khoản `admin` có mật khẩu ngẫu nhiên in ra **một lần** ở màn hình lần chạy đầu.
Chạy trên Raspberry Pi để máy khác trong mạng LAN truy cập: thêm `--host 0.0.0.0`. Hiện chỉ có HTTP (không mã hóa); chỉ dùng trong mạng LAN riêng.

## Biến môi trường
| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `GV_DEV` | tắt | `1` = dữ liệu mẫu + công cụ thử. Không bật khi chạy thật |
| `GV_DATA_DIR` | `server/data` | nơi lưu `gatevision.db` và `media/` |
| `GV_HOLD_MAX_S` | 120 | giây giữ tối đa trước khi hết hạn (ĐỀ XUẤT, Q10) |
| `GV_WEB_DIR` | `../web` | thư mục web |
| `GV_EDGE_AUTOSTART` | `1` | bật lớp biên (thanh chắn, hàng đợi, model) lúc server khởi động. `0` thì web báo thanh chắn "Không rõ" và từ chối mở tay |
| `GV_DEV_C2_DELAY_S` | 3 | chỉ chế độ thử: giả lập cảm biến C2 báo xe qua sau bấy nhiêu giây kể từ lúc chắn mở |

## Kiểm thử
```bash
python3 -m pip install pytest httpx
python3 -m pytest server/tests -q
```

## Hành vi an toàn đã làm
- Lượt `HOLD` hết hạn thành `EXPIRED`, cổng không tự mở; kể cả khi server tắt rồi bật lại giữa chừng, lượt quá hạn bị đánh dấu hết hạn ngay lúc khởi động.
- Lệnh xử lý chỉ có tác dụng với đúng `event_id` đang `HOLD` ở đúng cổng, dùng một lần.
- Mật khẩu băm scrypt; cookie `HttpOnly`, `SameSite=Lax`; sai 5 lần/5 phút thì khóa tạm theo IP; tài khoản bị buộc đổi mật khẩu thì mọi API khác trả 403 cho đến khi đổi.
- Ảnh cần đăng nhập, chặn `../`; WebSocket cần đăng nhập và kiểm tra `Origin`.

## Sao lưu và khôi phục

Toàn bộ dữ liệu (cơ sở dữ liệu SQLite và ảnh) nằm trong thư mục `data/` cạnh `server/` (đổi bằng biến môi trường `GV_DATA_DIR`).
- Sao lưu: tắt server (Ctrl+C), chép cả thư mục `data/` sang nơi khác (USB, ổ khác). Khôi phục: chép lại đúng chỗ rồi chạy lại.
- Xuất bảng lịch sử để mở bằng Excel: trang Lịch sử, nút "Tải CSV (theo bộ lọc)" (tối đa 5000 dòng mỗi lần, UTF-8 có BOM nên Excel đọc đúng tiếng Việt).

## Chạy cho máy khác trong mạng LAN

Windows: bấm đúp `chay_web_LAN.bat` (hiện địa chỉ IPv4 của máy). Linux/Pi: `HOST=0.0.0.0 bash chay_web.sh`. Trên máy khác mở `http://<IPv4>:8000`. Đã thử: đăng nhập, WebSocket và từ chối Origin lạ đều đúng khi truy cập bằng IP. Windows có thể hỏi Firewall, chọn cho phép mạng riêng. Chỉ dùng trong mạng riêng (HTTP, không mã hóa).

## Lớp biên trên Raspberry Pi 4 (`server/edge/`)

Thêm ở nhánh `edge-pi4`. Gắn vào server bằng hai dòng trong `main.py`; **không viết lại luật
nghiệp vụ** — vẫn gọi `logic.process_capture(...)` đúng như README này yêu cầu.

Thêm vào: `POST /esp32/capture` (1–3 khung JPEG, ghi xuống đĩa rồi mới trả mã xác nhận),
`POST /esp32/event` (C1/C2), `POST /esp32/heartbeat`, `GET /esp32/command`,
`GET /esp32/status`. Không đụng tới endpoint của web (v2 mục 6.3).

Chạy thử không cần Pi, không cần servo, không cần model AI:

```bash
cd webapp
python3 server/edge/tools/smoke_edge.py          # 18 nhóm kịch bản, phủ 8/10 kịch bản Bảng 9
python3 -m server.edge.tools.sim_node --help     # giả lập nút ESP32-CAM
```

Chi tiết cấu hình, sơ đồ luồng một lượt xe và các chỗ hồ sơ W3-4 cần sửa: `server/edge/README_EDGE.md`.

### Nối thanh chắn với web (`server/gates.py`, 02/12/2026)

- `gates.py` đăng ký một người nghe vào `edge.barrier.listeners` (móc chỉ-đọc thêm vào `barrier.py`, không đổi cách điều khiển servo), đẩy WebSocket `gate_status` mỗi khi chắn mở/hạ/giữ mở, và tự đóng cảnh báo `C2_TIMEOUT` của cổng khi chắn hạ.
- `GET /api/v1/gates` trả trạng thái hai thanh chắn; `POST /api/v1/gate/{gate}/manual-open` (lý do bắt buộc) ghi một lượt `MANUAL` rồi mở chắn bằng đúng hàm `pipeline._open_and_wait()` mà lượt tự động và "Cho qua" dùng, nên quy tắc chờ C2 / giữ mở / hỏng-thì-mở vẫn do lớp biên giữ.
- `barrier.bind_loop()` tạo lại khoá và cờ C2 khi đổi vòng lặp sự kiện (server khởi động lại trong cùng tiến trình, ví dụ pytest).
- Chế độ thử: lượt hợp lệ do "Công cụ thử" tạo cũng mở chắn (servo giả lập) và giả lập C2 sau `GV_DEV_C2_DELAY_S`; kịch bản `c2_timeout_in/out` "quên" báo C2 để thử giữ mở, `c2_in/out` báo C2 muộn.
