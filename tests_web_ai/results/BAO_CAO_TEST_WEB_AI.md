# Báo cáo Kiểm thử Web + AI + Lớp biên (GATE VISION)

- **Môi trường test:** `http://127.0.0.1:63214` (`GV_GPIO=mock`, `GV_C2_SOURCE=http`)
- **Tổng số testcase:** **92** (`PASS: 86` | `SAFE-HOLD (chặn an toàn): 6` | `FAIL (cần khắc phục): 0`)
- **Tổng hợp 4 nhóm xe (38 xe × 2 lượt VÀO/RA = 76 lượt):**
  1. Xe máy VN chuẩn (`01_xe_may_greenparking`): **8/8** đọc đúng biển ở cả VÀO & RA, đóng phiên chính xác.
  2. Xe hơi VN (`02_xe_hoi_vietnam` — ngoài phạm vi): **8/8** bị chặn an toàn (`HOLD / UNREADABLE`) cả VÀO & RA.
  3. Xe nước khác (`03_xe_nuoc_khac` — ngoài phạm vi): **8/8** bị chặn an toàn (`HOLD / UNREADABLE`) cả VÀO & RA.
  4. Xe máy VN điều kiện khác (`04_xe_may_vn_khac` — ánh sáng/góc nghiêng/xe điện): **11/14** tự mở đúng biển thật, **3/14** chặn an toàn (`SAFE-HOLD`), **0/14** bị False Accept (tự mở với biển sai).

## 1. Thống kê Timing từng chặng

> Ghi chú: `tong_tren_pi_ms` là thời gian khối trung tâm xử lý (chưa gồm thời gian chụp/Wi-Fi của ESP32). Lượt đầu tiên (`VEH-01-IN`) tách riêng vì vừa hoàn tất nạp model nền.

- **Lượt đầu tiên (`VEH-01-IN`):** `detect=58.4 ms`, `ocr=87.9 ms`, `nghiep_vu=8.4 ms`, `tong_xu_ly=7519.4 ms` (e2e API `7569 ms`).

### A. Nhóm Xe máy VN chuẩn — các lượt ổn định (15 lượt VÀO/RA sau lượt đầu)

| Chặng | Min (ms) | Trung bình (ms) | Trung vị (ms) | P95 (ms) | Max (ms) | Mục tiêu thiết kế |
|---|---|---|---|---|---|---|
| Phát hiện biển (`detect_ms`) | 27.9 | 30.1 | 29.4 | 37.6 | 37.6 | ≤ 1000 ms |
| Đọc ký tự (`ocr_ms`) | 40.1 | 57.7 | 58.5 | 87.9 | 87.9 | ≤ 700 ms |
| Nghiệp vụ + DB (`nghiep_vu_ms`) | 5.1 | 6.6 | 6.6 | 7.5 | 7.5 | — |
| Tổng trên server/Pi (`tong_tren_pi_ms`) | 85.4 | 106.6 | 106.3 | 140.1 | 140.1 | ≤ 2000 ms (cả chu trình ≤ 3000 ms) |
| Tổng E2E qua HTTP API (`e2e_api_ms`) | 129.0 | 155.7 | 148.0 | 222.0 | 222.0 | — |

### B. Nhóm Xe máy VN điều kiện khác (`04_xe_may_vn_khac` — 28 lượt VÀO/RA)

| Chặng | Min (ms) | Trung bình (ms) | Trung vị (ms) | P95 (ms) | Max (ms) |
|---|---|---|---|---|---|
| Phát hiện biển (`detect_ms`) | 27.6 | 69.0 | 75.8 | 115.9 | 116.0 |
| Đọc ký tự (`ocr_ms`) | 46.8 | 87.7 | 78.8 | 227.5 | 242.0 |
| Tổng trên server/Pi (`tong_tren_pi_ms`) | 99.6 | 179.3 | 188.7 | 302.1 | 303.2 |

### C. Nhóm Xe ngoài phạm vi (Xe hơi VN + Xe nước khác — 32 lượt VÀO/RA)

| Chặng | Min (ms) | Trung bình (ms) | Trung vị (ms) | P95 (ms) | Max (ms) |
|---|---|---|---|---|---|
| Phát hiện biển (`detect_ms`) | 35.6 | 97.6 | 111.5 | 133.3 | 165.0 |
| Đọc ký tự (`ocr_ms`) | 0.0 | 46.8 | 28.4 | 123.9 | 147.8 |
| Tổng trên server/Pi (`tong_tren_pi_ms`) | 132.6 | 168.5 | 144.2 | 254.8 | 299.8 |

## 2. Phân tích chi tiết Nhóm 4 (`04_xe_may_vn_khac` — Điều kiện sáng/góc nghiêng/xe điện)

| Tệp ảnh | Biển thật (Ground Truth) | Điều kiện ảnh | Server trả về | Tin cậy / Đồng thuận | Timing VÀO (det/ocr/tổng ms) | Đánh giá |
|---|---|---|---|---|---|---|
| `1.jpg` | `60-B8 888.88` | Ngoài trời sáng, bóng râm nhẹ (chữ số 8 lặp nhiều) | OPEN (`60-B8 888.88`) | det=0.915, ocr=0.989, agree=1.00 | 36.5 / 68.1 / 123.5 | **PASS** — Đọc đúng & khớp VÀO–RA |
| `2.jpg` | `59-D2 420.69` | Trong nhà xe, góc hơi nghiêng nhẹ | OPEN (`59-D2 420.69`) | det=0.919, ocr=0.999, agree=1.00 | 32.8 / 55.9 / 106.3 | **PASS** — Đọc đúng & khớp VÀO–RA |
| `3.jpg` | `18-L1 116.54` | Chụp rất cận từ trên xuống, hơi chéo | HOLD (`HOLD`) | det=0.726, ocr=0.753, agree=0.33 | 30.3 / 75.1 / 127.9 | **SAFE-HOLD** — Chặn an toàn (chờ người trực nhập '18-L1 116.54') — Chụp rất cận từ trên xuống, hơi chéo |
| `4.jpg` | `29-MĐ1 000.20` | Biển xe máy điện có ký tự 'Đ' (5 ký tự dòng trên) | HOLD (`HOLD`) | det=0.915, ocr=0.994, agree=1.00 | 40.2 / 227.5 / 302.1 | **SAFE-HOLD** — Chặn an toàn (chờ người trực nhập '29-MĐ1 000.20') — Biển xe máy điện có ký tự 'Đ' (5 ký tự dòng trên) |
| `Bien_5.jpg` | `30-T4 1975` | Biển rời cận cảnh, chính diện (cùng biển với goc_nghieg.jpg) | OPEN (`30-T4 1975`) | det=0.857, ocr=0.984, agree=1.00 | 115.9 / 88.3 / 232.6 | **PASS** — Đọc đúng & khớp VÀO–RA |
| `Bien_6.jpg` | `51-T3 2000` | Biển rời cận, biển chiếm ~85% khung hình | OPEN (`51-T3 2000`) | det=0.889, ocr=0.991, agree=1.00 | 97.8 / 85.1 / 203.0 | **PASS** — Đọc đúng & khớp VÀO–RA |
| `bien_choi.jpg` | `59-T1 555.55` | Biển cận, hơi chói, có logo watermark | OPEN (`59-T1 555.55`) | det=0.829, ocr=0.994, agree=1.00 | 92.3 / 79.1 / 190.8 | **PASS** — Đọc đúng & khớp VÀO–RA |
| `Bien_choi_2.jpg` | `59-V1 793.79` | Biển cận, có vệt chói/phản sáng nhẹ | OPEN (`59-V1 793.79`) | det=0.901, ocr=0.974, agree=1.00 | 92.2 / 62.8 / 173.6 | **PASS** — Đọc đúng & khớp VÀO–RA |
| `Bien_moi_1.jpg` | `86-AA 081.99` | Biển mới seri 2 chữ (AA), còn bọc nilon, chụp cận | OPEN (`86-AA 081.99`) | det=0.827, ocr=0.980, agree=1.00 | 96.1 / 79.7 / 200.2 | **PASS** — Đọc đúng & khớp VÀO–RA |
| `Bien_sang.jpg` | `29-T8 2843` | Biển rời cận, nền xanh, sáng đều | HOLD (`HOLD`) | det=0.885, ocr=0.963, agree=0.67 | 91.6 / 100.5 / 214.0 | **SAFE-HOLD** — Chặn an toàn (chờ người trực nhập '29-T8 2843') — Biển rời cận, nền xanh, sáng đều |
| `Bien_sang_2.jpg` | `29-C1 999.99` | Biển rời trong túi nilon trên bàn gỗ, còn lề rộng | OPEN (`29-C1 999.99`) | det=0.714, ocr=0.988, agree=1.00 | 116.0 / 83.8 / 223.1 | **PASS** — Đọc đúng & khớp VÀO–RA |
| `Bien_sang_3.jpg` | `54-L1 9999` | Biển gắn trên xe, chụp từ phía sau (giống cảnh cổng thật) | OPEN (`54-L1 9999`) | det=0.916, ocr=0.998, agree=1.00 | 60.1 / 77.6 / 157.9 | **PASS** — Đọc đúng & khớp VÀO–RA |
| `goc_nghieg.jpg` | `30-T4 1975` | Chụp quá cận và nghiêng góc lớn (~15 độ) | OPEN (`30-T4 1975`) | det=0.920, ocr=0.995, agree=1.00 | 57.6 / 103.6 / 181.9 | **PASS** — Đọc đúng & khớp VÀO–RA |
| `xe_thieu_sang.jpg` | `29-L1 438.83` | Ban đêm thiếu sáng, nghiêng, có cờ đỏ bên trái | OPEN (`29-L1 438.83`) | det=0.900, ocr=0.996, agree=1.00 | 29.0 / 63.6 / 112.8 | **PASS** — Đọc đúng & khớp VÀO–RA |

## 3. Bảng đối chiếu Vào – Ra cho tất cả 30 xe mẫu

| STT | Nhóm xe | Tệp ảnh | Biển VÀO | Biển RA | Khớp / Chặn | Timing VÀO (det/ocr/tổng ms) | Timing RA (det/ocr/tổng ms) | Kết quả |
|---|---|---|---|---|---|---|---|---|
| 1 | Xe máy VN (GreenParking) | `0013_05647_b.jpg` | `59-F1 167.11` | `59-F1 167.11` | Đóng phiên OUT | 58.4 / 87.9 / 7519.4 | 34.3 / 87.9 / 139.8 | **PASS** |
| 2 | Xe máy VN (GreenParking) | `0105_01594_b.jpg` | `59-F1 492.71` | `59-F1 492.71` | Đóng phiên OUT | 29.8 / 46.4 / 91.5 | 30.6 / 64.8 / 110.4 | **PASS** |
| 3 | Xe máy VN (GreenParking) | `0110_00060_b.jpg` | `59-P1 332.02` | `59-P1 332.02` | Đóng phiên OUT | 37.6 / 84.2 / 140.1 | 27.9 / 63.2 / 113.7 | **PASS** |
| 4 | Xe máy VN (GreenParking) | `0124_00806_b.jpg` | `59-E1 641.41` | `59-E1 641.41` | Đóng phiên OUT | 28.8 / 64.9 / 112.8 | 28.4 / 68.5 / 117.5 | **PASS** |
| 5 | Xe máy VN (GreenParking) | `0207_00521_b.jpg` | `54-T1 2473` | `54-T1 2473` | Đóng phiên OUT | 29.8 / 63.8 / 109.1 | 28.1 / 58.5 / 106.3 | **PASS** |
| 6 | Xe máy VN (GreenParking) | `0218_00868_b.jpg` | `59-L1 163.92` | `59-L1 163.92` | Đóng phiên OUT | 29.4 / 45.8 / 99.1 | 28.1 / 44.7 / 93.8 | **PASS** |
| 7 | Xe máy VN (GreenParking) | `0233_02235_b.jpg` | `63-B1 409.91` | `63-B1 409.91` | Đóng phiên OUT | 29.1 / 45.0 / 94.4 | 30.6 / 45.1 / 94.7 | **PASS** |
| 8 | Xe máy VN (GreenParking) | `0453_06799_b.jpg` | `54-P4 8871` | `54-P4 8871` | Đóng phiên OUT | 30.3 / 40.1 / 85.4 | 28.2 / 43.2 / 90.5 | **PASS** |
| 9 | Xe hơi VN (ngoài phạm vi) | `AQUA2_00084_checkin_2020-10-26-10-0MoJoBpGu0I.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 58.0 / 56.9 / 137.3 | 74.4 / 66.3 / 164.0 | **PASS** |
| 10 | Xe hơi VN (ngoài phạm vi) | `AQUA2_9986_checkin_2020-10-31-10-466RGaQRMDJW.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 110.3 / 0.0 / 139.8 | 111.9 / 0.0 / 137.0 | **PASS** |
| 11 | Xe hơi VN (ngoài phạm vi) | `AQUA5_36A04104_checkin_2020-10-26-7-36IUGGGAc99_.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 70.8 / 69.6 / 166.5 | 72.9 / 69.6 / 164.6 | **PASS** |
| 12 | Xe hơi VN (ngoài phạm vi) | `AQUA5_4253_checkin_2020-10-19-10-15xqmboLUNp4.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 111.1 / 0.0 / 132.6 | 113.3 / 0.0 / 134.7 | **PASS** |
| 13 | Xe hơi VN (ngoài phạm vi) | `AQUA5_62043_checkin_2020-10-29-10-0GtLNmj9gOe.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 75.9 / 94.0 / 192.8 | 73.5 / 86.1 / 185.9 | **PASS** |
| 14 | Xe hơi VN (ngoài phạm vi) | `AQUA5_96308_checkin_2020-10-26-7-53Il4xrDtMMx.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 113.3 / 0.0 / 134.5 | 117.7 / 0.0 / 140.6 | **PASS** |
| 15 | Xe hơi VN (ngoài phạm vi) | `AQUA7_09132_checkin_2020-10-24-9-49mnhyyjGDAv.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 113.3 / 0.0 / 136.2 | 117.0 / 0.0 / 139.6 | **PASS** |
| 16 | Xe hơi VN (ngoài phạm vi) | `AQUA7_12327_checkin_2020-10-30-8-42nGbznL7VE0.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 119.5 / 0.0 / 141.4 | 119.2 / 0.0 / 140.0 | **PASS** |
| 17 | Xe nước khác (ngoài phạm vi) | `xe_ando.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 115.6 / 101.7 / 245.9 | 165.0 / 99.2 / 299.8 | **PASS** |
| 18 | Xe nước khác (ngoài phạm vi) | `xe_anh.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 118.1 / 0.0 / 142.7 | 133.3 / 0.0 / 168.1 | **PASS** |
| 19 | Xe nước khác (ngoài phạm vi) | `xe_indo.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 81.0 / 102.2 / 204.7 | 81.4 / 105.0 / 207.0 | **PASS** |
| 20 | Xe nước khác (ngoài phạm vi) | `xe_malaysia.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 39.0 / 82.9 / 144.4 | 35.6 / 84.3 / 144.0 | **PASS** |
| 21 | Xe nước khác (ngoài phạm vi) | `xe_My.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 75.3 / 103.5 / 206.9 | 74.5 / 104.3 / 195.6 | **PASS** |
| 22 | Xe nước khác (ngoài phạm vi) | `xe_nhat.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 115.7 / 0.0 / 136.1 | 117.2 / 0.0 / 135.3 | **PASS** |
| 23 | Xe nước khác (ngoài phạm vi) | `xe_SUV.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 124.8 / 0.0 / 151.2 | 119.0 / 0.0 / 140.6 | **PASS** |
| 24 | Xe nước khác (ngoài phạm vi) | `xe_trung.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 83.2 / 147.8 / 254.8 | 72.9 / 123.9 / 228.5 | **PASS** |
| 25 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `1.jpg` | `60-B8 888.88` | `60-B8 888.88` | Đóng phiên OUT | 36.5 / 68.1 / 123.5 | 28.2 / 48.2 / 99.6 | **PASS** |
| 26 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `2.jpg` | `59-D2 420.69` | `59-D2 420.69` | Đóng phiên OUT | 32.8 / 55.9 / 106.3 | 30.3 / 46.8 / 100.9 | **PASS** |
| 27 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `3.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 30.3 / 75.1 / 127.9 | 35.3 / 84.5 / 143.2 | **SAFE-HOLD** |
| 28 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `4.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 40.2 / 227.5 / 302.1 | 32.7 / 242.0 / 303.2 | **SAFE-HOLD** |
| 29 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `Bien_5.jpg` | `30-T4 1975` | `30-T4 1975` | Đóng phiên OUT | 115.9 / 88.3 / 232.6 | 93.0 / 81.4 / 199.8 | **PASS** |
| 30 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `Bien_6.jpg` | `51-T3 2000` | `51-T3 2000` | Đóng phiên OUT | 97.8 / 85.1 / 203.0 | 92.1 / 78.2 / 192.4 | **PASS** |
| 31 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `bien_choi.jpg` | `59-T1 555.55` | `59-T1 555.55` | Đóng phiên OUT | 92.3 / 79.1 / 190.8 | 95.1 / 74.7 / 189.3 | **PASS** |
| 32 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `Bien_choi_2.jpg` | `59-V1 793.79` | `59-V1 793.79` | Đóng phiên OUT | 92.2 / 62.8 / 173.6 | 95.3 / 62.0 / 178.3 | **PASS** |
| 33 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `Bien_moi_1.jpg` | `86-AA 081.99` | `86-AA 081.99` | Đóng phiên OUT | 96.1 / 79.7 / 200.2 | 94.7 / 78.5 / 191.4 | **PASS** |
| 34 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `Bien_sang.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | 91.6 / 100.5 / 214.0 | 110.6 / 85.7 / 219.8 | **SAFE-HOLD** |
| 35 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `Bien_sang_2.jpg` | `29-C1 999.99` | `29-C1 999.99` | Đóng phiên OUT | 116.0 / 83.8 / 223.1 | 91.6 / 79.9 / 197.1 | **PASS** |
| 36 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `Bien_sang_3.jpg` | `54-L1 9999` | `54-L1 9999` | Đóng phiên OUT | 60.1 / 77.6 / 157.9 | 60.1 / 77.0 / 156.8 | **PASS** |
| 37 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `goc_nghieg.jpg` | `30-T4 1975` | `30-T4 1975` | Đóng phiên OUT | 57.6 / 103.6 / 181.9 | 58.0 / 103.0 / 188.0 | **PASS** |
| 38 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `xe_thieu_sang.jpg` | `29-L1 438.83` | `29-L1 438.83` | Đóng phiên OUT | 29.0 / 63.6 / 112.8 | 27.6 / 62.6 / 109.8 | **PASS** |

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
| TC-12 | Nhóm 4 (Thiếu sáng) | xe_thieu_sang.jpg -> AI đọc đúng, hoặc HOLD rồi người trực sửa '29-L1 438.83' | `29-L1 438.83` | Không mở nhầm; kết quả cuối '29-L1 438.83' | AI=OPEN, biển cuối=29-L1 438.83 | **PASS** |
| TC-13 | Nhóm 4 (Chụp rất cận) | 3.jpg vào/ra HOLD -> nhập tay vào & chọn phiên đóng ra | `18-L1 116.54` | Vào mở '18-L1 116.54', ra đóng đúng phiên OUT | AI vào=HOLD, AI ra=HOLD, c1=200, c2=200, closed=True | **PASS** |
| TC-14 | Nhóm 4 (Đa khung) | 3 khung của 3 xe khác nhau [thiếu sáng, góc nghiêng, 2.jpg] | `—` | HOLD (không đồng thuận), hoặc OPEN đúng biển thật | HOLD / None | **PASS** |
| TC-15 | Nhóm 4 (Đa khung) | 3 khung 1.jpg (1 khung agree=0.67 bị giữ -> đa khung đồng thuận cứu) | `60-B8 888.88` | OPEN / '60-B8 888.88' | OPEN / 60-B8 888.88 | **PASS** |
| TC-16 | Nhóm 4 (Edge-case) | 3 khung xe_thieu_sang.jpg (kiểm tra bỏ phiếu đa khung có lặp lỗi 29->79 không) | `29-L1 438.83` | HOLD hoặc đúng '29-L1 438.83' (không tự mở '79-L1 438.83') | OPEN / 29-L1 438.83 | **PASS** |

## 5. Ghi chú về cơ chế nhận dạng (bản 12/2026: model train lại + nắn thẳng + đọc 3-5 lần)
- **Đọc 3-5 lần cho mỗi xe:** mỗi lượt đọc biển ít nhất 3 lần (khung khác nhau hoặc cách xử lý ảnh khác nhau: nắn thẳng / ảnh gốc / nới vùng cắt / tăng tương phản), chỉ mở chắn khi >= 3 lần cùng ra một biển hợp lệ, chiếm quá nửa, không có biển đối thủ >= 2 phiếu. Khung trùng nhau chỉ tính một phiếu (sửa lỗi cũ `TC-16`).
- **Không đọc được thì không cho qua:** không đạt đồng thuận -> `HOLD / UNREADABLE`, chắn hạ, chờ người trực.
- **Biển xe máy điện `29-MĐ1 000.20` (`4.jpg`):** bộ từ vựng OCR không có chữ `Đ` nên không thể đọc đúng; nhờ bỏ phiếu nhiều lần, các lần đọc ra `29-M1` / `29-H1` không đồng thuận -> HOLD thay vì tự mở nhầm như bản cũ.
- **Biển quá sát camera (biển chiếm 50-90% khung, các ảnh `Bien_*.jpg`, `goc_nghieg.jpg`):** detector chỉ quen biển nhỏ (~3% khung) nên ở ảnh gốc không thấy biển. Bước **thu nhỏ ảnh dự phòng** (`GV_DET_ZOOM_OUT`, mặc định `2,4`; đặt `0` để tắt) chỉ chạy khi lần phát hiện đầu không ra box nào: đặt ảnh vào giữa nền xám to gấp 2 rồi 4 lần và phát hiện lại, dừng ở mức đầu tiên thấy biển. Xe có biển bình thường không tốn thêm; khung không có biển tốn thêm tối đa 2 lần phát hiện.
- **Chụp rất cận và chéo (`3.jpg`):** OCR còn đọc nhầm nên không đồng thuận -> `HOLD` để người trực nhập tay (`TC-13`).

## 6. Tệp dữ liệu chi tiết đi kèm
- [`ket_qua_testcase.csv`](ket_qua_testcase.csv) — Toàn bộ kết quả từng testcase.
- [`timing_chi_tiet.csv`](timing_chi_tiet.csv) — Số đo chi tiết từng lượt xe (`detect_ms`, `ocr_ms`, `nghiep_vu_ms`, `tong_tren_pi_ms`, `det_conf`, `ocr_conf`, `agree`).
