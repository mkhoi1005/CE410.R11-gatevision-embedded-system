# Báo cáo Kiểm thử Web + AI + Lớp biên (GATE VISION)

- **Môi trường test:** `http://127.0.0.1:8766` (`GV_GPIO=mock`, `GV_C2_SOURCE=http`)
- **Tổng số testcase:** **76** (`PASS: 70` | `SAFE-HOLD (chặn an toàn): 6` | `FAIL (cần khắc phục): 0`)
- **Tổng hợp 4 nhóm xe (30 xe × 2 lượt VÀO/RA = 60 lượt):**
  1. Xe máy VN chuẩn (`01_xe_may_greenparking`): **8/8** đọc đúng biển ở cả VÀO & RA, đóng phiên chính xác.
  2. Xe hơi VN (`02_xe_hoi_vietnam` — ngoài phạm vi): **8/8** bị chặn an toàn (`HOLD / UNREADABLE`) cả VÀO & RA.
  3. Xe nước khác (`03_xe_nuoc_khac` — ngoài phạm vi): **8/8** bị chặn an toàn (`HOLD / UNREADABLE`) cả VÀO & RA.
  4. Xe máy VN điều kiện khác (`04_xe_may_vn_khac` — ánh sáng/góc nghiêng/xe điện): **3/6** tự mở đúng biển thật, **3/6** chặn an toàn (`SAFE-HOLD`), **0/6** bị False Accept (tự mở với biển sai).

## 1. Thống kê Timing từng chặng

> Ghi chú: `tong_tren_pi_ms` là thời gian khối trung tâm xử lý (chưa gồm thời gian chụp/Wi-Fi của ESP32). Lượt đầu tiên (`VEH-01-IN`) tách riêng vì vừa hoàn tất nạp model nền.

## 2. Phân tích chi tiết Nhóm 4 (`04_xe_may_vn_khac` — Điều kiện sáng/góc nghiêng/xe điện)

| Tệp ảnh | Biển thật (Ground Truth) | Điều kiện ảnh | Server trả về | Tin cậy / Đồng thuận | Timing VÀO (det/ocr/tổng ms) | Đánh giá |
|---|---|---|---|---|---|---|
| `1.jpg` | `60-B8 888.88` | Ngoài trời sáng, bóng râm nhẹ (chữ số 8 lặp nhiều) | OPEN (`60-B8 888.88`) | — | — | **PASS** — Đọc đúng & khớp VÀO–RA |
| `2.jpg` | `59-D2 420.69` | Trong nhà xe, góc hơi nghiêng nhẹ | OPEN (`59-D2 420.69`) | — | — | **PASS** — Đọc đúng & khớp VÀO–RA |
| `3.jpg` | `18-L1 116.54` | Chụp rất cận từ trên xuống, hơi chéo | HOLD (`HOLD`) | — | — | **SAFE-HOLD** — Chặn an toàn (chờ người trực nhập '18-L1 116.54') — Chụp rất cận từ trên xuống, hơi chéo |
| `4.jpg` | `29-MĐ1 000.20` | Biển xe máy điện có ký tự 'Đ' (5 ký tự dòng trên) | HOLD (`HOLD`) | — | — | **SAFE-HOLD** — Chặn an toàn (chờ người trực nhập '29-MĐ1 000.20') — Biển xe máy điện có ký tự 'Đ' (5 ký tự dòng trên) |
| `goc_nghieg.jpg` | `30-T4 1975` | Chụp quá cận và nghiêng góc lớn (~15 độ) | HOLD (`HOLD`) | — | — | **SAFE-HOLD** — Chặn an toàn (chờ người trực nhập '30-T4 1975') — Chụp quá cận và nghiêng góc lớn (~15 độ) |
| `xe_thieu_sang.jpg` | `29-L1 438.83` | Ban đêm thiếu sáng, nghiêng, có cờ đỏ bên trái | OPEN (`29-L1 438.83`) | — | — | **PASS** — Đọc đúng & khớp VÀO–RA |

## 3. Bảng đối chiếu Vào – Ra cho tất cả 30 xe mẫu

| STT | Nhóm xe | Tệp ảnh | Biển VÀO | Biển RA | Khớp / Chặn | Timing VÀO (det/ocr/tổng ms) | Timing RA (det/ocr/tổng ms) | Kết quả |
|---|---|---|---|---|---|---|---|---|
| 1 | Xe máy VN (GreenParking) | `0013_05647_b.jpg` | `59-F1 167.11` | `59-F1 167.11` | Đóng phiên OUT | e2e 221 | e2e 162 | **PASS** |
| 2 | Xe máy VN (GreenParking) | `0105_01594_b.jpg` | `59-F1 492.71` | `59-F1 492.71` | Đóng phiên OUT | e2e 152 | e2e 151 | **PASS** |
| 3 | Xe máy VN (GreenParking) | `0110_00060_b.jpg` | `59-P1 332.02` | `59-P1 332.02` | Đóng phiên OUT | e2e 151 | e2e 153 | **PASS** |
| 4 | Xe máy VN (GreenParking) | `0124_00806_b.jpg` | `59-E1 641.41` | `59-E1 641.41` | Đóng phiên OUT | e2e 168 | e2e 151 | **PASS** |
| 5 | Xe máy VN (GreenParking) | `0207_00521_b.jpg` | `54-T1 2473` | `54-T1 2473` | Đóng phiên OUT | e2e 164 | e2e 167 | **PASS** |
| 6 | Xe máy VN (GreenParking) | `0218_00868_b.jpg` | `59-L1 163.92` | `59-L1 163.92` | Đóng phiên OUT | e2e 130 | e2e 136 | **PASS** |
| 7 | Xe máy VN (GreenParking) | `0233_02235_b.jpg` | `63-B1 409.91` | `63-B1 409.91` | Đóng phiên OUT | e2e 151 | e2e 163 | **PASS** |
| 8 | Xe máy VN (GreenParking) | `0453_06799_b.jpg` | `54-P4 8871` | `54-P4 8871` | Đóng phiên OUT | e2e 152 | e2e 152 | **PASS** |
| 9 | Xe hơi VN (ngoài phạm vi) | `AQUA2_00084_checkin_2020-10-26-10-0MoJoBpGu0I.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 132 | e2e 116 | **PASS** |
| 10 | Xe hơi VN (ngoài phạm vi) | `AQUA2_9986_checkin_2020-10-31-10-466RGaQRMDJW.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 117 | e2e 116 | **PASS** |
| 11 | Xe hơi VN (ngoài phạm vi) | `AQUA5_36A04104_checkin_2020-10-26-7-36IUGGGAc99_.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 116 | e2e 118 | **PASS** |
| 12 | Xe hơi VN (ngoài phạm vi) | `AQUA5_4253_checkin_2020-10-19-10-15xqmboLUNp4.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 118 | e2e 117 | **PASS** |
| 13 | Xe hơi VN (ngoài phạm vi) | `AQUA5_62043_checkin_2020-10-29-10-0GtLNmj9gOe.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 118 | e2e 120 | **PASS** |
| 14 | Xe hơi VN (ngoài phạm vi) | `AQUA5_96308_checkin_2020-10-26-7-53Il4xrDtMMx.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 117 | e2e 119 | **PASS** |
| 15 | Xe hơi VN (ngoài phạm vi) | `AQUA7_09132_checkin_2020-10-24-9-49mnhyyjGDAv.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 118 | e2e 118 | **PASS** |
| 16 | Xe hơi VN (ngoài phạm vi) | `AQUA7_12327_checkin_2020-10-30-8-42nGbznL7VE0.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 117 | e2e 121 | **PASS** |
| 17 | Xe nước khác (ngoài phạm vi) | `xe_ando.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 119 | e2e 118 | **PASS** |
| 18 | Xe nước khác (ngoài phạm vi) | `xe_anh.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 117 | e2e 117 | **PASS** |
| 19 | Xe nước khác (ngoài phạm vi) | `xe_indo.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 117 | e2e 116 | **PASS** |
| 20 | Xe nước khác (ngoài phạm vi) | `xe_malaysia.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 222 | e2e 237 | **PASS** |
| 21 | Xe nước khác (ngoài phạm vi) | `xe_My.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 138 | e2e 118 | **PASS** |
| 22 | Xe nước khác (ngoài phạm vi) | `xe_nhat.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 117 | e2e 117 | **PASS** |
| 23 | Xe nước khác (ngoài phạm vi) | `xe_SUV.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 117 | e2e 119 | **PASS** |
| 24 | Xe nước khác (ngoài phạm vi) | `xe_trung.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 117 | e2e 117 | **PASS** |
| 25 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `1.jpg` | `60-B8 888.88` | `60-B8 888.88` | Đóng phiên OUT | e2e 139 | e2e 151 | **PASS** |
| 26 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `2.jpg` | `59-D2 420.69` | `59-D2 420.69` | Đóng phiên OUT | e2e 135 | e2e 139 | **PASS** |
| 27 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `3.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 151 | e2e 221 | **SAFE-HOLD** |
| 28 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `4.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 377 | e2e 361 | **SAFE-HOLD** |
| 29 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `goc_nghieg.jpg` | `HOLD` | `HOLD` | Chặn HOLD cả 2 chiều | e2e 165 | e2e 116 | **SAFE-HOLD** |
| 30 | Xe máy VN điều kiện khác (ánh sáng/góc nghiêng) | `xe_thieu_sang.jpg` | `29-L1 438.83` | `29-L1 438.83` | Đóng phiên OUT | e2e 221 | e2e 149 | **PASS** |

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
| TC-13 | Nhóm 4 (Góc nghiêng) | goc_nghieg.jpg vào/ra đều HOLD -> nhập tay vào & chọn phiên đóng ra | `30-T4 1975` | Vào mở '30-T4 1975', ra chọn phiên đóng OUT | c1=200, c2=200, closed=True | **PASS** |
| TC-14 | Nhóm 4 (Đa khung) | 3 khung của 3 xe khác nhau [thiếu sáng, góc nghiêng, 2.jpg] | `—` | HOLD (không đồng thuận), hoặc OPEN đúng biển thật | HOLD / None | **PASS** |
| TC-15 | Nhóm 4 (Đa khung) | 3 khung 1.jpg (1 khung agree=0.67 bị giữ -> đa khung đồng thuận cứu) | `60-B8 888.88` | OPEN / '60-B8 888.88' | OPEN / 60-B8 888.88 | **PASS** |
| TC-16 | Nhóm 4 (Edge-case) | 3 khung xe_thieu_sang.jpg (kiểm tra bỏ phiếu đa khung có lặp lỗi 29->79 không) | `29-L1 438.83` | HOLD hoặc đúng '29-L1 438.83' (không tự mở '79-L1 438.83') | OPEN / 29-L1 438.83 | **PASS** |

## 5. Ghi chú về cơ chế nhận dạng (bản 12/2026: model train lại + nắn thẳng + đọc 3-5 lần)
- **Đọc 3-5 lần cho mỗi xe:** mỗi lượt đọc biển ít nhất 3 lần (khung khác nhau hoặc cách xử lý ảnh khác nhau: nắn thẳng / ảnh gốc / nới vùng cắt / tăng tương phản), chỉ mở chắn khi >= 3 lần cùng ra một biển hợp lệ, chiếm quá nửa, không có biển đối thủ >= 2 phiếu. Khung trùng nhau chỉ tính một phiếu (sửa lỗi cũ `TC-16`).
- **Không đọc được thì không cho qua:** không đạt đồng thuận -> `HOLD / UNREADABLE`, chắn hạ, chờ người trực.
- **Biển xe máy điện `29-MĐ1 000.20` (`4.jpg`):** bộ từ vựng OCR không có chữ `Đ` nên không thể đọc đúng; nhờ bỏ phiếu nhiều lần, các lần đọc ra `29-M1` / `29-H1` không đồng thuận -> HOLD thay vì tự mở nhầm như bản cũ.
- **Góc chụp quá cận / nghiêng mạnh (`3.jpg`, `goc_nghieg.jpg`):** detector có thể bỏ sót biển; hệ thống vẫn giữ `HOLD` để người trực nhập tay.

## 6. Tệp dữ liệu chi tiết đi kèm
- [`ket_qua_testcase.csv`](ket_qua_testcase.csv) — Toàn bộ kết quả từng testcase.
- [`timing_chi_tiet.csv`](timing_chi_tiet.csv) — Số đo chi tiết từng lượt xe (`detect_ms`, `ocr_ms`, `nghiep_vu_ms`, `tong_tren_pi_ms`, `det_conf`, `ocr_conf`, `agree`).
