# Báo cáo Kiểm thử Web + AI + Lớp biên (GATE VISION)

- **Môi trường test:** Server cục bộ trên Windows (`GV_DEV=1`, `GV_GPIO=mock`, `GV_C2_SOURCE=http`)
- **Quy ước đánh giá:**
  - `PASS`: Hệ thống xử lý đúng kỳ vọng (tự mở & đóng phiên chuẩn đối với xe hợp lệ, hoặc chặn đúng kịch bản lỗi/ngoài phạm vi).
  - `SAFE-HOLD`: AI không chắc chắn trên ảnh điều kiện khó nên **chặn an toàn ở trạng thái `HOLD`** (thanh chắn đóng, chuyển người trực xác nhận — không mở nhầm).
  - `FAIL`: Lọt nhận dạng sai (`False Accept`) hoặc khoảng trống logic cần khắc phục.
- **Tổng số testcase:** **76** (`PASS: 65` | `SAFE-HOLD (chặn an toàn): 8` | `FAIL (cần khắc phục): 3`)
- **Tổng hợp 4 nhóm xe (30 xe × 2 lượt VÀO/RA = 60 lượt):**
  1. Xe máy VN chuẩn (`01_xe_may_greenparking`): **8/8** đọc đúng biển ở cả VÀO & RA, đóng phiên chính xác.
  2. Xe hơi VN (`02_xe_hoi_vietnam` — ngoài phạm vi): **8/8** bị chặn an toàn (`HOLD / UNREADABLE`) cả VÀO & RA.
  3. Xe nước khác (`03_xe_nuoc_khac` — ngoài phạm vi): **8/8** bị chặn an toàn (`HOLD / UNREADABLE`) cả VÀO & RA.
  4. Xe máy VN điều kiện khác (`04_xe_may_vn_khac` — ánh sáng/góc nghiêng/xe điện): **1/6** tự mở đúng biển thật, **4/6** chặn an toàn (`SAFE-HOLD`), **1/6** bị False Accept (`4.jpg` biển xe điện `29-MĐ1 000.20` đọc nhầm thành `29-F1 000.20`).

## 1. Thống kê Timing từng chặng

> Ghi chú: `tong_tren_pi_ms` là thời gian khối trung tâm xử lý (chưa gồm thời gian chụp/Wi-Fi của ESP32). Lượt đầu tiên (`VEH-01-IN`) tách riêng vì vừa hoàn tất nạp model nền.

- **Lượt đầu tiên (`VEH-01-IN`):** `detect=46.0 ms`, `ocr=16.3 ms`, `nghiep_vu=6.7 ms`, `tong_xu_ly=5453.2 ms` (e2e API `5501 ms`).

### A. Nhóm Xe máy VN chuẩn — các lượt ổn định (15 lượt VÀO/RA sau lượt đầu)

| Chặng | Min (ms) | Trung bình (ms) | Trung vị (ms) | P95 (ms) | Max (ms) | Mục tiêu thiết kế |
|---|---|---|---|---|---|---|
| Phát hiện biển (`detect_ms`) | 26.6 | 30.1 | 28.6 | 51.3 | 51.3 | ≤ 1000 ms |
| Đọc ký tự (`ocr_ms`) | 11.8 | 13.9 | 13.3 | 21.8 | 21.8 | ≤ 700 ms |
| Nghiệp vụ + DB (`nghiep_vu_ms`) | 3.9 | 5.3 | 5.0 | 9.2 | 9.2 | — |
| Tổng trên server/Pi (`tong_tren_pi_ms`) | 53.3 | 60.0 | 57.8 | 90.5 | 90.5 | ≤ 2000 ms (cả chu trình ≤ 3000 ms) |
| Tổng E2E qua HTTP API (`e2e_api_ms`) | 119.0 | 141.3 | 137.0 | 162.0 | 162.0 | — |

### B. Nhóm Xe máy VN điều kiện khác (`04_xe_may_vn_khac` — 12 lượt VÀO/RA)

| Chặng | Min (ms) | Trung bình (ms) | Trung vị (ms) | P95 (ms) | Max (ms) |
|---|---|---|---|---|---|
| Phát hiện biển (`detect_ms`) | 26.8 | 34.4 | 36.0 | 40.6 | 40.6 |
| Đọc ký tự (`ocr_ms`) | 0.0 | 12.2 | 16.6 | 21.5 | 21.5 |
| Tổng trên server/Pi (`tong_tren_pi_ms`) | 42.1 | 67.2 | 71.2 | 86.8 | 86.8 |

### C. Nhóm Xe ngoài phạm vi (Xe hơi VN + Xe nước khác — 32 lượt VÀO/RA)

| Chặng | Min (ms) | Trung bình (ms) | Trung vị (ms) | P95 (ms) | Max (ms) |
|---|---|---|---|---|---|
| Phát hiện biển (`detect_ms`) | 28.2 | 37.8 | 37.5 | 42.5 | 47.4 |
| Đọc ký tự (`ocr_ms`) | 0.0 | 6.1 | 0.0 | 22.8 | 26.4 |
| Tổng trên server/Pi (`tong_tren_pi_ms`) | 43.9 | 65.2 | 58.2 | 87.5 | 89.3 |

## 2. Phân tích chi tiết Nhóm 4 (`04_xe_may_vn_khac` — Điều kiện sáng/góc nghiêng/xe điện)

| Tệp ảnh | Biển thật (Ground Truth) | Điều kiện ảnh | Server trả về | Tin cậy / Đồng thuận | Timing VÀO (det/ocr/tổng ms) | Đánh giá |
|---|---|---|---|---|---|---|
| `1.jpg` | `60-B8 888.88` | Ngoài trời sáng, bóng râm nhẹ (chữ số 8 lặp nhiều) | HOLD (`HOLD`) | det=0.916, ocr=0.937, agree=0.67 | 36.3 / 19.2 / 74.7 | **SAFE-HOLD** — Chặn an toàn do `agree=0.67` (chờ người trực nhập `60-B8 888.88`) |
| `2.jpg` | `59-D2 420.69` | Trong nhà xe, góc hơi nghiêng nhẹ | OPEN (`59-D2 420.69`) | det=0.901, ocr=0.979, agree=1.00 | 38.8 / 19.4 / 82.9 | **PASS** — Đọc đúng & khớp VÀO–RA |
| `3.jpg` | `18-L1 116.54` | Chụp rất cận từ trên xuống, hơi chéo | HOLD (`HOLD`) | det=0.000, ocr=0.000, agree=0.00 | 27.9 / 0.0 / 48.5 | **SAFE-HOLD** — Detector bỏ sót ở góc cận (chờ người trực nhập `18-L1 116.54`) |
| `4.jpg` | `29-MĐ1 000.20` | Biển xe máy điện có ký tự 'Đ' (5 ký tự dòng trên) | OPEN (`29-F1 000.20`) | det=0.892, ocr=0.990, agree=1.00 | 35.7 / 16.2 / 74.1 | **FAIL** — False Accept: đọc nhầm `29-MĐ1` thành `29-F1` và tự mở cổng |
| `goc_nghieg.jpg` | `30-T4 1975` | Chụp quá cận và nghiêng góc lớn (~15 độ) | HOLD (`HOLD`) | det=0.000, ocr=0.000, agree=0.00 | 26.8 / 0.0 / 42.1 | **SAFE-HOLD** — Detector bỏ sót ở góc nghiêng mạnh (chờ người trực nhập `30-T4 1975`) |
| `xe_thieu_sang.jpg` | `29-L1 438.83` | Ban đêm thiếu sáng, nghiêng, có cờ đỏ bên trái | HOLD (`HOLD`) | det=0.758, ocr=0.991, agree=0.67 | 36.4 / 19.7 / 76.9 | **SAFE-HOLD** — Chốt `agree=0.67` kịp chặn chuỗi nhầm `79-L1 438.83` |

## 3. Bảng đối chiếu Vào – Ra cho tất cả 30 xe mẫu

| STT | Nhóm xe | Tệp ảnh | Biển VÀO | Biển RA | Khớp / Chặn | Timing VÀO (det/ocr/tổng ms) | Timing RA (det/ocr/tổng ms) | Kết quả |
|---|---|---|---|---|---|---|---|---|
| 1 | Xe máy VN (GreenParking) | `0013_05647_b.jpg` | `59-F1 167.11` | `59-F1 167.11` | Đóng phiên OUT | 46.0 / 16.3 / 5453.2 | 28.7 / 14.9 / 61.3 | **PASS** |
| 2 | Xe máy VN (GreenParking) | `0105_01594_b.jpg` | `59-F1 492.71` | `59-F1 492.71` | Đóng phiên OUT | 32.6 / 15.3 / 63.5 | 28.8 / 12.2 / 53.9 | **PASS** |
| 3 | Xe máy VN (GreenParking) | `0110_00060_b.jpg` | `59-P1 332.02` | `59-P1 332.02` | Đóng phiên OUT | 28.6 / 13.7 / 57.8 | 28.0 / 12.6 / 56.2 | **PASS** |
| 4 | Xe máy VN (GreenParking) | `0124_00806_b.jpg` | `59-E1 641.41` | `59-E1 641.41` | Đóng phiên OUT | 28.3 / 13.2 / 55.9 | 51.3 / 21.8 / 90.5 | **PASS** |
| 5 | Xe máy VN (GreenParking) | `0207_00521_b.jpg` | `54-T1 2473` | `54-T1 2473` | Đóng phiên OUT | 26.9 / 11.8 / 53.3 | 28.3 / 13.3 / 55.4 | **PASS** |
| 6 | Xe máy VN (GreenParking) | `0218_00868_b.jpg` | `59-L1 163.92` | `59-L1 163.92` | Đóng phiên OUT | 27.2 / 12.6 / 57.8 | 29.0 / 14.8 / 63.7 | **PASS** |
| 7 | Xe máy VN (GreenParking) | `0233_02235_b.jpg` | `63-B1 409.91` | `63-B1 409.91` | Đóng phiên OUT | 26.6 / 13.7 / 56.4 | 29.7 / 13.8 / 60.1 | **PASS** |
| 8 | Xe máy VN (GreenParking) | `0453_06799_b.jpg` | `54-P4 8871` | `54-P4 8871` | Đóng phiên OUT | 27.5 / 12.8 / 53.6 | 30.3 / 12.4 / 60.2 | **PASS** |
| 9 | Xe hơi VN (ngoài phạm vi) | `AQUA2_00084_checkin_2020-10-26-10-0MoJoBpGu0I.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 28.2 / 0.0 / 43.9 | 32.6 / 0.0 / 52.8 | **PASS** |
| 10 | Xe hơi VN (ngoài phạm vi) | `AQUA2_9986_checkin_2020-10-31-10-466RGaQRMDJW.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 38.7 / 0.0 / 57.9 | 36.9 / 0.0 / 57.6 | **PASS** |
| 11 | Xe hơi VN (ngoài phạm vi) | `AQUA5_36A04104_checkin_2020-10-26-7-36IUGGGAc99_.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 36.1 / 19.0 / 78.8 | 37.3 / 15.0 / 73.0 | **PASS** |
| 12 | Xe hơi VN (ngoài phạm vi) | `AQUA5_4253_checkin_2020-10-19-10-15xqmboLUNp4.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 40.5 / 17.6 / 80.9 | 38.2 / 19.9 / 83.0 | **PASS** |
| 13 | Xe hơi VN (ngoài phạm vi) | `AQUA5_62043_checkin_2020-10-29-10-0GtLNmj9gOe.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 37.7 / 0.0 / 57.6 | 35.3 / 0.0 / 57.4 | **PASS** |
| 14 | Xe hơi VN (ngoài phạm vi) | `AQUA5_96308_checkin_2020-10-26-7-53Il4xrDtMMx.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 35.7 / 0.0 / 58.1 | 34.5 / 0.0 / 55.7 | **PASS** |
| 15 | Xe hơi VN (ngoài phạm vi) | `AQUA7_09132_checkin_2020-10-24-9-49mnhyyjGDAv.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 35.7 / 0.0 / 54.6 | 38.6 / 0.0 / 57.9 | **PASS** |
| 16 | Xe hơi VN (ngoài phạm vi) | `AQUA7_12327_checkin_2020-10-30-8-42nGbznL7VE0.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 35.6 / 14.7 / 72.1 | 42.5 / 22.8 / 86.9 | **PASS** |
| 17 | Xe nước khác (ngoài phạm vi) | `xe_ando.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 47.4 / 0.0 / 71.8 | 39.3 / 0.0 / 62.9 | **PASS** |
| 18 | Xe nước khác (ngoài phạm vi) | `xe_anh.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 36.7 / 0.0 / 59.7 | 35.8 / 0.0 / 57.1 | **PASS** |
| 19 | Xe nước khác (ngoài phạm vi) | `xe_indo.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 37.1 / 0.0 / 58.4 | 35.6 / 0.0 / 55.4 | **PASS** |
| 20 | Xe nước khác (ngoài phạm vi) | `xe_malaysia.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 37.7 / 26.4 / 87.5 | 41.1 / 20.5 / 89.3 | **PASS** |
| 21 | Xe nước khác (ngoài phạm vi) | `xe_My.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 40.3 / 20.2 / 81.8 | 42.1 / 19.0 / 83.2 | **PASS** |
| 22 | Xe nước khác (ngoài phạm vi) | `xe_nhat.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 37.2 / 0.0 / 56.4 | 40.2 / 0.0 / 57.3 | **PASS** |
| 23 | Xe nước khác (ngoài phạm vi) | `xe_SUV.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 38.3 / 0.0 / 58.9 | 39.3 / 0.0 / 58.0 | **PASS** |
| 24 | Xe nước khác (ngoài phạm vi) | `xe_trung.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 39.6 / 0.0 / 62.5 | 37.4 / 0.0 / 57.7 | **PASS** |
| 25 | Xe máy VN điều kiện khác | `1.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 36.3 / 19.2 / 74.7 | 38.6 / 20.7 / 80.3 | **SAFE-HOLD** |
| 26 | Xe máy VN điều kiện khác | `2.jpg` | `59-D2 420.69` | `59-D2 420.69` | Đóng phiên OUT | 38.8 / 19.4 / 82.9 | 29.3 / 13.1 / 59.4 | **PASS** |
| 27 | Xe máy VN điều kiện khác | `3.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 27.9 / 0.0 / 48.5 | 37.3 / 0.0 / 57.6 | **SAFE-HOLD** |
| 28 | Xe máy VN điều kiện khác | `4.jpg` | `29-F1 000.20` | `29-F1 000.20` | False Accept | 35.7 / 16.2 / 74.1 | 31.0 / 17.0 / 68.3 | **FAIL** |
| 29 | Xe máy VN điều kiện khác | `goc_nghieg.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 26.8 / 0.0 / 42.1 | 34.5 / 0.0 / 55.4 | **SAFE-HOLD** |
| 30 | Xe máy VN điều kiện khác | `xe_thieu_sang.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 36.4 / 19.7 / 76.9 | 40.6 / 21.5 / 86.8 | **SAFE-HOLD** |

## 4. Các kịch bản nghiệp vụ PASS & FAIL (`TC-01` → `TC-16`)

| Mã | Nhóm | Kịch bản | Biển | Kỳ vọng | Thực tế | Kết quả |
|---|---|---|---|---|---|---|
| TC-01 | Nghiệp vụ chuẩn | Vào rồi Ra khớp phiên cùng biển xe máy | `59-F1 167.11` | IN=OPEN, OUT=OPEN, phiên đóng OUT | IN=OPEN, OUT=OPEN, closed=True | **PASS** |
| TC-02 | Chặn lỗi nghiệp vụ | Biển đang trong bãi lại vào cổng IN (DUPLICATE_IN) | `59-F1 492.71` | Lượt 2 giữ HOLD / DUPLICATE_IN, chắn CLOSED | HOLD / DUPLICATE_IN (chắn=CLOSED) | **PASS** |
| TC-03 | Chặn lỗi nghiệp vụ | Xe chưa vào bãi đi ra cổng OUT (MISMATCH) | `59-P1 332.02` | HOLD / MISMATCH, chắn CLOSED | HOLD / MISMATCH (chắn=CLOSED) | **PASS** |
| TC-04 | Xử lý thủ công | Xe hơi VN (HOLD) -> nhập tay '59X1-88888' và Cho qua | `59-X1 888.88` | HTTP 200, chuẩn hóa '59-X1 888.88', mở rồi hạ chắn | HTTP 200, plate=59-X1 888.88 | **PASS** |
| TC-05 | Xử lý thủ công | Xe nước khác (HOLD) -> Cho qua để trống biển (UNKNOWN) | `UNKNOWN-15` | HTTP 200, tạo phiên UNKNOWN-<id> có cờ flagged=True | HTTP 200, session=UNKNOWN-15 | **PASS** |
| TC-06 | Test lỗi (Negative) | Nhập tay biển sai định dạng 'ABC' khi Cho qua | `—` | Bị từ chối HTTP 422 INVALID_PLATE, chắn vẫn CLOSED | HTTP 422 INVALID_PLATE (chắn=CLOSED) | **PASS** |
| TC-07 | Đa khung hình | Gửi 3 khung [xe nước ngoài, xe máy rõ, xe máy rõ] | `59-E1 641.41` | Khung 2 cứu lượt -> OPEN / OK | OPEN / OK (59-E1 641.41) | **PASS** |
| TC-08 | Đa khung hình | Gửi 3 khung toàn ảnh xe nước khác | `—` | HOLD / UNREADABLE (không ghép nhầm) | HOLD / UNREADABLE | **PASS** |
| TC-09 | Mở chắn bằng tay | Từ chối khi thiếu lý do (422) & Cho mở khi hợp lệ (không ghi xe) | `—` | 422 rồi 200 MANUAL, inside_now giữ nguyên | bad=422, ok=200, inside=9->9 | **PASS** |
| TC-10 | Bảo mật & Đầu vào lỗi | Chặn chưa đăng nhập (401), sai mã cổng (422), ảnh rỗng (422) | `—` | 401, 422, 422 | 401, 422, 422 | **PASS** |
| TC-11 | An toàn C2_TIMEOUT | C2 không báo -> giữ mở HELD_OPEN + cảnh báo -> C2 báo muộn -> tự hạ | `—` | HELD_OPEN + alert OPEN -> CLOSED + alert RESOLVED | held=True, passed=True | **PASS** |
| TC-12 | Nhóm 4 (Thiếu sáng) | xe_thieu_sang.jpg -> AI chặn HOLD -> người trực sửa đúng '29-L1 438.83' | `29-L1 438.83` | HOLD chặn chuỗi nhầm, sau override -> '29-L1 438.83' | AI=HOLD, sau sửa=29-L1 438.83 | **PASS** |
| TC-13 | Nhóm 4 (Góc nghiêng) | goc_nghieg.jpg vào/ra đều HOLD -> nhập tay vào & chọn phiên đóng ra | `30-T4 1975` | Vào mở '30-T4 1975', ra chọn phiên đóng OUT | c1=200, c2=200, closed=True | **PASS** |
| TC-14 | Nhóm 4 (Đa khung) | 3 khung [thiếu sáng, góc nghiêng, 2.jpg] -> khung 3 cứu lượt | `59-D2 420.69` | OPEN / '59-D2 420.69' | OPEN / 59-D2 420.69 | **PASS** |
| TC-15 | Nhóm 4 (Đa khung) | 3 khung 1.jpg (1 khung agree=0.67 bị giữ -> đa khung đồng thuận cứu) | `60-B8 888.88` | OPEN / '60-B8 888.88' | OPEN / 60-B8 888.88 | **PASS** |
| TC-16 | Nhóm 4 (Edge-case) | 3 khung xe_thieu_sang.jpg (kiểm tra bỏ phiếu đa khung có lặp lỗi 29->79 không) | `79-L1 438.83` | HOLD hoặc đúng '29-L1 438.83' (không tự mở '79-L1 438.83') | OPEN / 79-L1 438.83 | **FAIL** |

## 5. Các vấn đề thực tế phát hiện qua bộ test (quan trọng cho báo cáo)
- **Biển xe máy điện `29-MĐ1 000.20` (`4.jpg`):** Bị nhận dạng nhầm thành `29-F1 000.20` (`conf=0.99`, `agree=1.00`) và tự mở cổng — do bộ từ vựng OCR chỉ có `A-Z` (không có chữ `Đ`) và regex kiểm tra định dạng chỉ khớp 4 ký tự dòng trên.
- **Đa khung hình với ảnh thiếu sáng (`TC-16`):** Ở 1 khung đơn `xe_thieu_sang.jpg`, chốt chặn `agree=0.67` đã kịp giữ cổng `HOLD` dù OCR đọc nhầm `29->79` với `conf=0.99`. Nhưng khi gửi 3 khung giống nhau qua `read_frames()`, phần bỏ phiếu đa khung chỉ kiểm tra `valid` + `conf` mà chưa kiểm tra `agree`, nên lặp lại lỗi nhận nhầm `79-L1 438.83`.
- **Góc chụp quá cận / nghiêng mạnh (`3.jpg`, `goc_nghieg.jpg`):** Detector YOLO26n (chỉ mới train trên GreenParking cố định) bỏ sót khung biển (`det=0.00`), nhưng hệ thống vẫn fail-safe ở `HOLD` để người trực nhập tay.

## 6. Tệp dữ liệu chi tiết đi kèm
- [`ket_qua_testcase.csv`](ket_qua_testcase.csv) — Toàn bộ kết quả từng testcase.
- [`timing_chi_tiet.csv`](timing_chi_tiet.csv) — Số đo chi tiết từng lượt xe (`detect_ms`, `ocr_ms`, `nghiep_vu_ms`, `tong_tren_pi_ms`, `det_conf`, `ocr_conf`, `agree`).
