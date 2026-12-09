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

## Chạy nhanh trên Raspberry Pi 4

```bash
git clone -b dev https://github.com/mkhoi1005/CE410.R11-gatevision-embedded-system.git
cd CE410.R11-gatevision-embedded-system/webapp
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-pi.txt
GV_DEV=1 GV_GPIO=mock python -m uvicorn server.main:app --host 0.0.0.0 --port 8000
```
