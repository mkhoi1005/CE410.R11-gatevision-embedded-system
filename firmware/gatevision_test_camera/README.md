# Sketch TEST camera cổng vào (gửi ảnh định kỳ 5 s)

Kiểm tra **ảnh từ ESP32-CAM có lên web không**. Không cần cảm biến, không xử lý thanh chắn.
Nạp bản này thay cho `gatevision_node_in` khi chạy thử.

| Việc | Chi tiết |
|---|---|
| Gửi ảnh định kỳ | Cứ **5 s** chụp 1 ảnh, `POST /esp32/capture` (gate `IN`, `cam-a`). Pi đọc biển và tạo một lượt xe có ảnh. |
| Video trực tiếp | `http://<IP ESP32>:81/stream`, ảnh tĩnh `http://<IP ESP32>:81/capture` |
| Heartbeat | Mỗi 10 s, để web thấy `cam-a` đang kết nối |
| Tự báo C2 | Pi đọc được biển và mở chắn thì 2 s sau sketch gửi `C2_PASSED` để Pi hạ chắn |

Serial Monitor 115200: gõ `c` để gửi 1 ảnh ngay, `p` để tạm dừng / tiếp tục.
Đổi chu kỳ trong `config.h`: `SEND_INTERVAL_MS` (5000 = 5 s).

Khi chắn không mở (không đọc được biển, biển đã có trong bãi), sketch chờ tối đa 4 s xem Pi có mở không
rồi gửi ảnh tiếp; nhịp vẫn khoảng 5 s.

Các bước chạy và cách xử lý lỗi giống hướng dẫn trước (Pi chạy `chay_web.sh`, chọn board, Upload,
xem Serial Monitor, mở `http://192.168.50.1:8000`).

Bản chụp thủ công bằng nút nhấn được giữ riêng ở thư mục `../gatevision_test_button/`.

## Khi Pi không đọc được biển số

Đã thử AI của Pi trên 8 ảnh biển mẫu, đặt vào khung 800x600 như ESP32 gửi:

| Điều kiện ảnh | Đọc đúng |
|---|---|
| Biển rộng ≥ ~70 px trong ảnh (phần xe chiếm ≥ 60% bề ngang) | 8/8 |
| Biển rộng ~50 px (xe chiếm 40%) | 5/8 |
| Biển rộng ~30 px (xe chiếm 25%) | 0/8 |
| Ảnh bị gương (chữ ngược) | 0/8 |
| Ảnh lật trên-dưới / xoay 180 độ | 0/8 |
| Mờ nhẹ, tối | 8/8 |
| Chói sáng mạnh | 7/8 |

Kiểm tra theo thứ tự:

1. **Ảnh có bị gương / lật không?** Mở ảnh lượt xe trên web. Chữ ngược → `CAM_HMIRROR 1`; lộn ngược → `CAM_VFLIP 1`
   (trong `config.h`). Nhiều board ESP32-S3 CAM xuất ảnh lật sẵn.
2. **Biển có đủ to không?** Biển xe máy rộng 19 cm. Với ống kính OV2640 thường, biển cần cách camera
   **khoảng 0,4–1 m** và nằm gần giữa khung. Xa hơn ~1,5 m là AI không tìm thấy biển. Tăng độ phân giải
   không giúp được, vì Pi luôn thu ảnh về 480x320 trước khi tìm biển.
3. **Nét không?** OV2640 lấy nét cố định; nếu ảnh mờ ở 0,5 m thì vặn nhẹ ống kính (nếu ống kính vặn được).
4. **Sáng:** biển phản quang bị cháy trắng → `CAM_AE_LEVEL -1` hoặc `CAM_BRIGHTNESS -1`; ảnh tối → tăng lên 1.
   Tránh ngược sáng (đèn/cửa sổ phía sau xe).
5. **Xem lý do trên Pi:** cửa sổ chạy `chay_web.sh` in một dòng cho mỗi ảnh, ví dụ
   `[edge:IN] không đọc được (...): ... | các lần đọc: [...]`. Dòng này cho biết AI có thấy biển không và đọc ra chữ gì.

Ngưỡng AI phía Pi (chỉ nới khi đã làm hết các bước trên, vì nới ngưỡng làm tăng đọc sai):
`GV_READ_MIN_AGREE=2` (mặc định 3 lần đọc giống nhau), `GV_OCR_MIN_CONF=0.5` (mặc định 0.6),
`GV_DET_CONF=0.5` (mặc định 0.6). Đặt trước lệnh: `GV_READ_MIN_AGREE=2 bash webapp/chay_web.sh`.
