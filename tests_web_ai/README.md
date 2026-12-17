# Bộ kiểm thử Web + AI + Lớp biên (`tests_web_ai`)

Thư mục này chứa bộ ảnh mẫu và kết quả kiểm chứng toàn bộ quy trình **VÀO / RA** qua server Web + AI (`YOLO26n NCNN` + `CRNN ONNX`) + lớp biên `server/edge/`.

## 1. Cấu trúc thư mục
- [`images/01_xe_may_greenparking/`](images/01_xe_may_greenparking/) — 8 ảnh xe máy Việt Nam (trong phạm vi đề tài, kỳ vọng tự động đọc biển & mở cổng cả lượt VÀO và RA).
- [`images/02_xe_hoi_vietnam/`](images/02_xe_hoi_vietnam/) — 8 ảnh xe hơi Việt Nam từ `CarTGMT` (ngoài phạm vi đề tài, kỳ vọng hệ thống chặn an toàn ở `HOLD / UNREADABLE`).
- [`images/03_xe_nuoc_khac/`](images/03_xe_nuoc_khac/) — 8 ảnh xe nước ngoài (`xe_ando`, `xe_anh`, `xe_indo`, `xe_malaysia`, `xe_My`, `xe_nhat`, `xe_SUV`, `xe_trung` — ngoài phạm vi, kỳ vọng chặn an toàn ở `HOLD / UNREADABLE`).
- [`images/04_xe_may_vn_khac/`](images/04_xe_may_vn_khac/) — 14 ảnh xe máy Việt Nam ở điều kiện khác (ánh sáng yếu, góc nghiêng, cự ly quá cận, chói, biển rời chụp cận, biển xe máy điện `MĐ1`, seri 2 chữ `AA`) kèm Ground Truth để kiểm tra độ bền AI và các trường hợp PASS / SAFE-HOLD / FAIL.
- [`results/BAO_CAO_TEST_WEB_AI.md`](results/BAO_CAO_TEST_WEB_AI.md) — Báo cáo tổng hợp PASS/FAIL, bảng vào–ra từng xe và thống kê timing từng chặng.
- [`results/ket_qua_testcase.csv`](results/ket_qua_testcase.csv) — Bảng kết quả chi tiết từng testcase.
- [`results/timing_chi_tiet.csv`](results/timing_chi_tiet.csv) — Số đo chi tiết từng chặng (`detect_ms`, `ocr_ms`, `nghiep_vu_ms`, `tong_tren_pi_ms`, độ tin cậy, đồng thuận).

## 2. Cách chạy lại toàn bộ bộ test

> Muốn xoá bớt lượt xe/ảnh cũ đã lưu trước khi test lại: tắt server rồi chạy `python xoa_du_lieu.py` trong thư mục `webapp` (xem mục *Xoá bớt dữ liệu cũ* trong [README_DEV.md](../README_DEV.md)).

### Chạy tự động hoàn toàn (tự bật server tạm, không đụng DB chính):
```bash
cd webapp
python -u -m server.edge.tools.test_web_cases --start-server
```

### Chạy từ máy tính bắn sang Raspberry Pi 4 (đo timing thật trên Pi 4):
Trên Raspberry Pi 4:
```bash
cd webapp
source .venv/bin/activate
export GV_DEV=1 GV_GPIO=mock GV_C2_SOURCE=http GV_DEV_C2_DELAY_S=9999 GV_TIMING_CSV=server/data/timing_pi.csv
python -m uvicorn server.main:app --host 0.0.0.0 --port 8000
```
Trên máy tính Windows (hoặc chạy thẳng trên Pi):
```powershell
cd webapp
python -u -m server.edge.tools.test_web_cases --base http://<IP_CUA_PI>:8000
```
*(Nếu chạy cùng máy hoặc copy `timing_pi.csv` về, có thể truyền thêm `--timing-csv <đường-dẫn-file-csv>` để gộp số đo từng chặng vào báo cáo.)*
