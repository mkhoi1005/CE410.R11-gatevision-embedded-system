# GATE VISION — Hướng dẫn kỹ thuật (nhánh `dev`)

Tài liệu cho người phát triển: cấu trúc mã nguồn, cách chạy web + AI trên Raspberry Pi 4, kiểm thử, xoá dữ liệu, cấu hình Wi-Fi cho ESP32. Giới thiệu đề tài xem [`README.md`](README.md).

## Cấu trúc mã nguồn trên nhánh `dev`

- [`webapp/`](webapp/) — Phần mềm trung tâm đã tích hợp đầy đủ:
  - Giao diện người trực & API FastAPI (`webapp/web/`, `webapp/server/`)
  - Lớp biên điều khiển phần cứng & pipeline AI trên Raspberry Pi 4 ([`webapp/server/edge/README_EDGE.md`](webapp/server/edge/README_EDGE.md))
  - Model AI đã tích hợp sẵn (`webapp/server/models/`: `plate_ncnn_model`, `plate.onnx`, `plate_ocr.onnx`) và [`webapp/plate_ocr.py`](webapp/plate_ocr.py)
  - Bộ thư viện cài đặt cho Raspberry Pi 4 ([`webapp/requirements-pi.txt`](webapp/requirements-pi.txt)) và kiểm thử ([`webapp/requirements-dev.txt`](webapp/requirements-dev.txt))
- [`tests_web_ai/`](tests_web_ai/) — Bộ ảnh mẫu kiểm thử 4 nhóm xe, script testcase tự động và báo cáo kết quả:
  - Hướng dẫn chạy test: [`tests_web_ai/README.md`](tests_web_ai/README.md)
  - **Báo cáo kết quả mới nhất (92 testcase, vào/ra 38 xe, timing từng chặng):** [`tests_web_ai/results/BAO_CAO_TEST_WEB_AI.md`](tests_web_ai/results/BAO_CAO_TEST_WEB_AI.md)
- [`firmware/`](firmware/) — Firmware nút làn ESP32-S3 CAM (Arduino), mỗi làn một HC-SR04, không còn thanh chắn:
  - Đọc trước khi nạp: [`firmware/README.md`](firmware/README.md) (cài Arduino IDE, chọn board, khác nhau giữa 2 làn)
  - Làn VÀO: [`firmware/gatevision_node_in/`](firmware/gatevision_node_in/), làn RA: [`firmware/gatevision_node_out/`](firmware/gatevision_node_out/)
- [`so_do_dau_noi/`](so_do_dau_noi/) — Sơ đồ đấu nối (TRIG IO14, ECHO IO47 qua chia áp 1k/2k): [`so_do_dau_noi/BANG_DAU_NOI.md`](so_do_dau_noi/BANG_DAU_NOI.md)

## Chạy web + AI trên Raspberry Pi 4

Yêu cầu: Raspberry Pi 4 (64-bit, `uname -m` ra `aarch64`), Python 3.10 trở lên, thẻ nhớ còn trống từ 5 GB.

### 1. Lấy code mới nhất nhánh `dev`

Lần đầu:
```bash
cd ~ && git clone -b dev https://github.com/mkhoi1005/CE410.R11-gatevision-embedded-system.git
```
Những lần sau (cập nhật code, model AI mới):
```bash
cd ~/CE410.R11-gatevision-embedded-system
git stash            # cất tạm các chỗ đã sửa tay trên Pi (nếu có), không xoá gì
git checkout dev
git pull origin dev
```

### 2. Chạy web

```bash
cd ~/CE410.R11-gatevision-embedded-system
bash webapp/chay_web.sh
```

Script [`webapp/chay_web.sh`](webapp/chay_web.sh) tự làm mọi việc:
- `webapp/.venv` đã đủ thư viện (`fastapi, uvicorn, multipart, ultralytics, ncnn, onnxruntime, cv2`) thì **chạy web ngay, không tải gì**.
- Thiếu thì tự cài (chỉ lần đầu, 10–30 phút): tạo `.venv`, cài qua thư mục tạm `~/pip_tmp` với `--no-cache-dir` (tránh lỗi `No space left on device`), cài `torch`/`torchvision` bản CPU rồi `requirements-pi.txt`.
- Chạy server ở `0.0.0.0:8000` với các biến mặc định `GV_DEV=1 GV_GPIO=mock GV_C2_SOURCE=http GV_TIMING_CSV=server/data/timing_pi.csv`.

Đợi tới khi thấy `[ai] đã nạp model trong ...s` và `Uvicorn running on http://0.0.0.0:8000`, rồi mở `http://<IP_CUA_PI>:8000` trên máy tính (xem IP bằng `hostname -I`), đăng nhập `truc1` / `truc1234`.

Tuỳ chọn:
| Lệnh | Tác dụng |
|---|---|
| `CHI_CAI=1 bash webapp/chay_web.sh` | Chỉ cài/kiểm tra thư viện, in `ALL LIBS OK`, không chạy web |
| `CAI_LAI=1 bash webapp/chay_web.sh` | Xoá `.venv` và cài lại từ đầu (khi cài dở bị lỗi) |
| `GV_DEV=0 GV_GPIO=pigpio bash webapp/chay_web.sh` | Chạy thật với servo/cảm biến (cần `sudo pigpiod`) |
| `PORT=8080 bash webapp/chay_web.sh` | Đổi cổng web |

Nếu báo thiếu chỗ trống: `rm -rf ~/.cache/pip /tmp/pip-* ~/pip_tmp`; nếu `df -h /` chỉ hiện 4–8G thì chạy `sudo raspi-config --expand-rootfs && sudo reboot`.

Trên Windows (thử trước trên PC): bấm đúp [`webapp/chay_web.bat`](webapp/chay_web.bat), cùng cơ chế "đủ thư viện thì chạy, thiếu thì cài".

### 3. Kiểm thử

Bắn thử 1 ảnh ngay trên Pi (mở cửa sổ SSH thứ 2):
```bash
cd ~/CE410.R11-gatevision-embedded-system/webapp && source .venv/bin/activate
python -m server.edge.tools.sim_node --gate IN --image ../tests_web_ai/images/01_xe_may_greenparking/0013_05647_b.jpg --wait-ai 3.0
```
Chạy toàn bộ 92 testcase từ máy Windows bắn sang Pi:
```powershell
cd D:\KTHTMT\CE410.R11-gatevision-web-moi\webapp
python -u -m server.edge.tools.test_web_cases --base http://<IP_CUA_PI>:8000
```
Xem timing và nhiệt độ CPU Pi: `cat webapp/server/data/timing_pi.csv`, `vcgencmd measure_temp`, `vcgencmd get_throttled`.

### 4. Xoá bớt dữ liệu cũ (trước khi test lại)

Mỗi lần chạy test ảnh hoặc chạy thật, server lưu thêm lượt xe ra/vào và ảnh vào `webapp/server/data/`. Script [`webapp/xoa_du_lieu.py`](webapp/xoa_du_lieu.py) xoá bớt phần này. Script chỉ dùng thư viện có sẵn của Python, không cần bật `.venv`, chạy được cả trên Pi và PC.

1. **Tắt server trước** (Ctrl+C ở cửa sổ đang chạy `chay_web.sh`). Nếu server còn chạy ở cổng 8000, script sẽ cảnh báo.
2. Chạy script trong thư mục `webapp`:
   ```bash
   cd ~/CE410.R11-gatevision-embedded-system/webapp
   python3 xoa_du_lieu.py
   ```
   Trên PC: `cd D:\KTHTMT\CE410.R11-gatevision-web-moi\webapp` rồi `python xoa_du_lieu.py`.
3. Script in thống kê (số lượt xe, số xe đang trong bãi, dung lượng ảnh) rồi cho chọn:
   - `1` — **Xoá tất cả** lượt xe, phiên gửi xe, cảnh báo, ảnh và hàng đợi ảnh. Có hỏi thêm có xoá các file `timing*.csv` không.
   - `2` — **Chỉ xoá dữ liệu cũ hơn N ngày**. Xe còn trong bãi luôn được giữ để cổng RA vẫn khớp được.
   - `0` — Thoát, không xoá gì.
4. Gõ `co` để xác nhận. Trước khi xoá, script tự sao lưu DB vào `webapp/server/data/sao_luu/` (muốn khôi phục thì tắt server, chép file sao lưu đè lên `server/data/gatevision.db`, xoá `gatevision.db-wal` và `gatevision.db-shm`).
5. Bật lại server: `bash webapp/chay_web.sh` (nhớ giữ `GV_GPIO=mock` khi chỉ test, chưa gắn servo).

**Luôn được giữ:** tài khoản đăng nhập, danh sách thiết bị ESP32.

Chạy không cần menu (dùng trong script khác):
| Lệnh | Tác dụng |
|---|---|
| `python3 xoa_du_lieu.py --tat-ca` | Xoá tất cả (vẫn hỏi `co`) |
| `python3 xoa_du_lieu.py --tat-ca --xoa-timing` | Xoá tất cả kèm `timing*.csv` |
| `python3 xoa_du_lieu.py --cu-hon 7` | Xoá dữ liệu cũ hơn 7 ngày |
| `python3 xoa_du_lieu.py --tat-ca --dong-y` | Không hỏi lại |
| `python3 xoa_du_lieu.py --khong-sao-luu` | Không sao lưu DB trước khi xoá |
| `python3 xoa_du_lieu.py --data-dir <thu-muc>` | Khi server chạy với `GV_DATA_DIR` khác |

Ghi chú: `test_web_cases --start-server` chạy trên server tạm nên không ghi vào dữ liệu chính. Khi bắn test sang server đang chạy với `GV_DEV=1`, bộ test tự gọi `/dev/sim/reset` trước khi chạy; script này dùng cho dữ liệu tích luỹ từ các lần chạy thật hoặc chạy với `GV_DEV=0`.

### 5. Web public (xem và duyệt từ Internet)

Pi có thể đẩy bản sao dữ liệu lên một web đặt trên máy ảo, cần đăng nhập. Mặc định tắt; bật bằng file `webapp/cloud.env`. Hướng dẫn: [`webapp/deploy/HUONG_DAN_WEB_PUBLIC.md`](webapp/deploy/HUONG_DAN_WEB_PUBLIC.md).

### Cơ chế nhận dạng

- Ảnh biển số được **nắn thẳng** trước khi OCR ([`webapp/server/edge/deskew.py`](webapp/server/edge/deskew.py)).
- Mỗi xe được **đọc 3–5 lần** (nhiều khung / nhiều cách xử lý ảnh), chỉ mở chắn khi ≥ 3 lần cùng ra một biển hợp lệ và chiếm quá nửa. Chỉnh bằng `GV_READS_MIN`, `GV_READS_MAX`, `GV_READ_MIN_AGREE`.
- **Biển quá sát camera:** khi ảnh gốc không tìm thấy biển, hệ thống thu nhỏ ảnh ×2 rồi ×4 (đặt ảnh vào nền xám lớn hơn) và tìm lại, mỗi khung tối đa một lần. Xe có biển bình thường không chậm thêm. Tắt bằng `GV_DET_ZOOM_OUT=0`.
- **Không đọc được biển thì không cho qua**: chắn giữ hạ (`HOLD / UNREADABLE`), người trực kiểm tra trên web.

## Cấu hình Wi-Fi cho ESP32-CAM

Trong code Arduino / ESP-IDF của các node ESP32-CAM (cổng vào `IN` và cổng ra `OUT`), khai báo đúng thông tin mạng nội bộ của Pi 4:

| Thông số | Giá trị |
|---|---|
| SSID | `GateVision_AP` |
| Password | `12345678` |
| Server URL (địa chỉ Pi 4) | `http://192.168.50.1:8000` |

Ví dụ (Arduino):
```cpp
const char* WIFI_SSID  = "GateVision_AP";
const char* WIFI_PASS  = "12345678";
const char* SERVER_URL = "http://192.168.50.1:8000";   // node gửi ảnh tới SERVER_URL + "/esp32/capture"
```

**Kiểm tra:** sau khi nạp code và cấp nguồn cho ESP32-CAM, Serial Monitor phải in ra địa chỉ IP được cấp thuộc dải `192.168.50.10` – `192.168.50.50`.