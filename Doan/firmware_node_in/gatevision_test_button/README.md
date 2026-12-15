# Sketch TEST cổng vào: chụp thủ công bằng nút nhấn, người trực duyệt rồi mới qua

Thay cảm biến siêu âm C1 bằng **một nút nhấn**. Xe vào đúng chỗ thì bấm nút, ESP32 mới chụp.
Quy trình bắt tay với Pi giữ nguyên như firmware chính, chỉ thêm một điều kiện: **lượt chụp tay luôn
chờ người trực bấm "Cho qua" trên web**, kể cả khi AI đọc được biển và đúng luật.

## Quy trình một lượt

```
bấm nút ──► POST /esp32/event C1_TRIGGER
        ──► chụp 3 khung (nét nhất trước) ──► POST /esp32/capture  need_confirm=1
        ──► Pi: YOLO tìm biển, OCR đọc ký tự (3-5 lần, lấy đa số)
        ──► lượt xe "Chụp tay, chờ duyệt" hiện ở Bàn xử lý (ảnh + biển đọc được)
               │
     người trực bấm "Cho qua"            người trực bấm "Từ chối" / để hết hạn 120 s
               │                                        │
        Pi ghi xe vào bãi, MỞ chắn               chắn vẫn HẠ, xe không vào bãi
        ESP32 thấy barrier_open = true           ESP32 hết chờ sau 130 s (hoặc bấm nút để huỷ)
        3 s sau tự báo C2_PASSED                 quay về IDLE
        Pi HẠ chắn ──► IDLE
```

Trạng thái của ESP32 (in ở Serial Monitor và hiện trên trang Thiết bị):

| Trạng thái | Ý nghĩa | Thoát khi |
|---|---|---|
| `IDLE` | chờ bấm nút | bấm nút / gõ `c` → chụp |
| `CAPTURING` | chụp và gửi ảnh, gửi lại tối đa 3 lần | gửi được → `HOLD`; hỏng → `IDLE` |
| `HOLD` | chờ người trực, hỏi `/esp32/command` mỗi 0,7 s | chắn mở → `GATE_OPEN`; quá 130 s hoặc bấm nút / gõ `x` → `IDLE` |
| `GATE_OPEN` | chắn đang mở | sau 3 s báo `C2_PASSED` → `GATE_CLOSING` |
| `GATE_CLOSING` | chờ Pi hạ chắn | chắn hạ → `IDLE` |

## Nối nút nhấn

Nút nhấn 2 chân (nút bấm nhả, thường mở). Không cần điện trở: code bật điện trở kéo lên bên trong.

| Board | Một chân nút | Chân còn lại |
|---|---|---|
| ESP32-S3 CAM | **GPIO 1** | GND |
| AI-Thinker | **GPIO 15** | GND |

ESP32-S3 không muốn đấu dây: đặt `#define PIN_BUTTON 0` trong `pins.h` để dùng luôn nút **BOOT** có sẵn trên board
(đừng giữ nút này lúc cắm điện, sẽ vào chế độ nạp code).

## Cần cập nhật server trên Pi

Điều kiện "người trực duyệt rồi mới qua" nằm ở server (trường `need_confirm`), nằm ở nhánh
`feature/chup-thu-cong-cho-duyet`. Pi chạy code cũ thì server bỏ qua trường này và **đọc được biển là tự mở chắn**;
Serial Monitor sẽ in `CẢNH BÁO: server trên Pi chưa có chế độ chờ duyệt`.

Firmware chính (`gatevision_node_in`) không gửi `need_confirm`, nên vẫn chạy tự động như cũ.

## Các bước chạy

1. Pi: cập nhật code có `need_confirm`, chạy `bash webapp/chay_web.sh`.
2. Arduino IDE: mở `gatevision_test_camera.ino`, chọn board (như bản trước), Upload.
3. Serial Monitor 115200, phải thấy `[WIFI] IP được cấp: 192.168.50.xx` và `bấm nút (GPIO 1) để chụp`.
4. Đưa biển số vào trước camera, **bấm nút**. Serial in `POST /esp32/capture ... -> 200`, rồi `[STATE] CAPTURING -> HOLD`.
5. Web (`http://192.168.50.1:8000`, máy nối `GateVision_AP`): Bàn xử lý có lượt **"Chụp tay, chờ duyệt"**, kèm ảnh và biển đọc được.
6. Bấm **Cho qua**: Serial in `Người trực đã CHO QUA -> chắn MỞ`, 3 s sau `Pi đã HẠ chắn`. Xe xuất hiện ở "Xe đang trong bãi".
   Bấm **Từ chối**: chắn không mở, xe không vào bãi; bấm nút trên ESP32 để huỷ chờ và chụp xe khác.

Video trực tiếp vẫn xem được ở `http://192.168.50.xx:81/stream`.
Muốn gửi ảnh định kỳ như bản trước: đặt `SEND_INTERVAL_MS` trong `config.h` (vd 30000).
