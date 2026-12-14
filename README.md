# CE410.R11 — GateVision Embedded System

Hệ thống bãi đỗ xe thông minh nhận dạng biển số xe máy tại cổng bãi xe sử dụng công nghệ nhúng (Raspberry Pi 4 Model B + ESP32-S3-N16R8 CAM + AI).

## Cấu trúc mã nguồn trên nhánh `dev`

- [`webapp/`](webapp/) — Phần mềm trung tâm đã tích hợp đầy đủ:
  - Giao diện người trực & API FastAPI (`webapp/web/`, `webapp/server/`)
  - Lớp biên điều khiển phần cứng & pipeline AI trên Raspberry Pi 4 ([`webapp/server/edge/README_EDGE.md`](webapp/server/edge/README_EDGE.md))
  - Model AI đã tích hợp sẵn (`webapp/server/models/`: `plate_ncnn_model`, `plate.onnx`, `plate_ocr.onnx`) và [`webapp/plate_ocr.py`](webapp/plate_ocr.py)
  - Bộ thư viện cài đặt cho Raspberry Pi 4 ([`webapp/requirements-pi.txt`](webapp/requirements-pi.txt)) và kiểm thử ([`webapp/requirements-dev.txt`](webapp/requirements-dev.txt))
- [`tests_web_ai/`](tests_web_ai/) — Bộ ảnh mẫu kiểm thử 4 nhóm xe, script testcase tự động và báo cáo kết quả:
  - Hướng dẫn chạy test: [`tests_web_ai/README.md`](tests_web_ai/README.md)
  - **Báo cáo kết quả mới nhất (76 testcase, vào/ra 30 xe, timing từng chặng):** [`tests_web_ai/results/BAO_CAO_TEST_WEB_AI.md`](tests_web_ai/results/BAO_CAO_TEST_WEB_AI.md)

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
Chạy toàn bộ 76 testcase từ máy Windows bắn sang Pi:
```powershell
cd D:\KTHTMT\CE410.R11-gatevision-web-moi\webapp
python -u -m server.edge.tools.test_web_cases --base http://<IP_CUA_PI>:8000
```
Xem timing và nhiệt độ CPU Pi: `cat webapp/server/data/timing_pi.csv`, `vcgencmd measure_temp`, `vcgencmd get_throttled`.

### Cơ chế nhận dạng

- Ảnh biển số được **nắn thẳng** trước khi OCR ([`webapp/server/edge/deskew.py`](webapp/server/edge/deskew.py)).
- Mỗi xe được **đọc 3–5 lần** (nhiều khung / nhiều cách xử lý ảnh), chỉ mở chắn khi ≥ 3 lần cùng ra một biển hợp lệ và chiếm quá nửa. Chỉnh bằng `GV_READS_MIN`, `GV_READS_MAX`, `GV_READ_MIN_AGREE`.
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