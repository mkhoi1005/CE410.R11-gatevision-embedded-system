# Firmware nút làn CỔNG VÀO (IN) – GATE VISION

Firmware Arduino cho ESP32-S3-N16R8 CAM (mặc định) hoặc ESP32-CAM AI-Thinker, đặt ở làn vào.
Viết khớp đúng giao thức của server trên nhánh `dev` (`webapp/server/edge/routes.py`,
`pipeline.py`, `barrier.py`, `tools/sim_node.py`).

```
gatevision_node_in/
  gatevision_node_in.ino   máy trạng thái, Wi-Fi, HTTP, camera, cảm biến
  config.h                 Wi-Fi, địa chỉ Pi, mã thiết bị, ngưỡng cảm biến, thời gian chờ
  pins.h                   chân camera + chân C1/C2 cho 2 loại board
```

## 1. Nạp code

1. Arduino IDE 2, cài **esp32 by Espressif** (đã có bản 4.0.0 trên máy). Không cần thư viện ngoài.
2. Mở `gatevision_node_in/gatevision_node_in.ino`.
3. Chọn board:
   - ESP32-S3-N16R8 CAM: **ESP32S3 Dev Module**, PSRAM = **OPI PSRAM**, Flash Size = **16MB**,
     Partition = *16M Flash (3MB APP/9.9MB FATFS)*, USB CDC On Boot = *Enabled*.
   - AI-Thinker: **AI Thinker ESP32-CAM**, rồi bỏ chú thích `#define BOARD_AI_THINKER` trong `pins.h`.
4. Upload, mở Serial Monitor **115200**. Phải thấy:
   ```
   [WIFI] IP được cấp: 192.168.50.xx
   [WIFI] OK: IP nằm trong dải 192.168.50.10 - 192.168.50.50
   ```

Đã biên dịch thử bằng arduino-cli 1.6.0 + esp32 core 4.0.0: ESP32-S3 dùng 34% flash, AI-Thinker 36%, không có cảnh báo.

## 2. Đấu dây

| Tín hiệu | ESP32-S3 CAM | AI-Thinker | Ghi chú |
|---|---|---|---|
| C1 HC-SR04 TRIG | GPIO 14 | GPIO 12 | |
| C1 HC-SR04 ECHO | GPIO 21 | GPIO 13 | ECHO ra 5 V → **cầu chia áp 1k/2k** về 3.3 V |
| C2 E18-D80NK (đen) | GPIO 47 | GPIO 14 | NPN cực thu hở, dùng pull-up trong; có vật = mức thấp |

Các chân này là đề xuất, cần đối chiếu lại với mạch thật. Thanh chắn **không** nối vào ESP32:
servo nối GPIO của Pi (`GV_PIN_IN=18`), Pi tự mở/hạ.

## 3. Giao thức với server (đọc từ nhánh `dev`)

| Khi nào | Request | Nội dung |
|---|---|---|
| Khởi động, mỗi 10 s, mỗi lần đổi trạng thái | `POST /esp32/heartbeat` | `device_id=cam-a, gate=IN, state=<tên trạng thái>, rssi` |
| C1 thấy xe | `POST /esp32/event` | `gate=IN, type=C1_TRIGGER, device_id=cam-a` |
| Chụp xong | `POST /esp32/capture` (multipart) | `gate, device_id, ts` + **3 phần cùng tên `image`**, khung nét nhất trước |
| Chờ kết quả / chờ hạ chắn | `GET /esp32/command?device_id=cam-a` | đọc `barrier_open` |
| C2 báo xe qua hẳn | `POST /esp32/event` | `gate=IN, type=C2_PASSED, device_id=cam-a` |

Header `X-Node-Token` chỉ gửi khi `NODE_TOKEN` trong `config.h` khác rỗng (phải trùng `GV_NODE_TOKEN` trên Pi).

**Điểm quan trọng:** `/esp32/capture` trả 200 ngay khi ảnh đã ghi xuống đĩa, **không** trả OPEN/HOLD.
Pi nhận dạng xong mới tự quyết và tự mở chắn. Vì vậy nút biết kết quả bằng cách hỏi `/esp32/command`:

- `barrier_open: true` → Pi quyết **OPEN** (hoặc người trực bấm "Cho qua").
- Sau 10 s vẫn `false` → coi là **HOLD** (không đọc được biển, biển đã có trong bãi…).

## 4. Máy trạng thái

```
            C1 có xe ổn định 250 ms
   IDLE ───────────────────────────► DETECTED ──(xe lùi ra)──► IDLE
    ▲                                   │ chắn lượt trước đã hạ + có Wi-Fi
    │                                   ▼
    │                              CAPTURING  chụp 3 khung, POST /capture (gửi lại ≤3 lần)
    │                       200 ┌───────┴────────┐ hỏng cả 3 lần / 401 / 413 / 422
    │                           ▼                ▼
    │                   WAITING_SERVER      ERROR_RETRY ── nghỉ 3 s ──► CAPTURING (vòng 2)
    │       barrier_open ┌──┴──┐ 10 s chưa mở      │ hết 2 vòng
    │                    │     ▼                   ▼
    │                    │    HOLD ◄───────────────┘
    │                    │     │ barrier_open (người trực cho qua)
    │                    ▼     ▼
    │                   GATE_OPEN   chờ C2: bị che rồi trống 300 ms → POST C2_PASSED
    │                        │ (Pi tự hạ vì C2 nối GPIO Pi → sang thẳng COOLDOWN)
    │                        ▼
    │                   GATE_CLOSING  chờ barrier_open = false (tối đa 5 s)
    │                        ▼
    └──── C1 trống ───── COOLDOWN  ≥ 1.5 s và xe đã rời C1
            HOLD: xe rời C1 (bị từ chối / quay đầu) ──► COOLDOWN
```

| Trạng thái | Làm gì | Thoát khi |
|---|---|---|
| `IDLE` | đo C1 mỗi 60 ms | C1 "có xe" → `DETECTED` |
| `DETECTED` | gửi `C1_TRIGGER`; hỏi `/command` | chắn đang hạ → `CAPTURING`; xe lùi ra → `IDLE`; chắn lượt trước còn mở hoặc mất Wi-Fi → đứng chờ |
| `CAPTURING` | bỏ 1 khung cũ, chụp 3 khung cách 120 ms, xếp khung nặng nhất lên đầu, gửi | 200 → `WAITING_SERVER`; lỗi → `ERROR_RETRY` |
| `WAITING_SERVER` | hỏi `/command` mỗi 300 ms | `barrier_open` → `GATE_OPEN`; 10 s chưa mở → `HOLD` |
| `HOLD` | chắn hạ, hỏi `/command` mỗi 700 ms | người trực cho qua → `GATE_OPEN`; xe rời C1 → `COOLDOWN` |
| `GATE_OPEN` | theo dõi C2; **không bao giờ hạ theo đồng hồ** | gửi được `C2_PASSED` → `GATE_CLOSING`; Pi tự hạ → `COOLDOWN` |
| `GATE_CLOSING` | hỏi `/command` | chắn hạ hoặc quá 5 s → `COOLDOWN` |
| `COOLDOWN` | nghỉ | ≥1.5 s và C1 trống → `IDLE` |
| `ERROR_RETRY` | nghỉ 3 s | còn vòng → `CAPTURING`; hết vòng → `HOLD`; xe đi mất → `IDLE` |

Tên trạng thái trùng danh sách trong `webapp/web/API_CONTRACT_WEB.md`, nên web hiển thị đúng.

## 5. Xử lý lỗi

- **Gửi ảnh:** 3 lần, nghỉ 0.5 s rồi 1 s (giống `sim_node.py`). 503 (hàng đợi Pi đầy) và lỗi mạng đều được gửi lại;
  401/413/422 là lỗi cấu hình nên không gửi lại. Hỏng hết thì chụp lại thêm 1 vòng, vẫn hỏng thì `HOLD` để người trực mở tay.
- **C2_PASSED:** 3 lần mỗi đợt, thất bại thì cứ 1 s thử lại cho tới khi được. Trong lúc đó Pi vẫn giữ chắn **mở**
  (an toàn: không hạ trúng xe).
- **Wi-Fi:** không chặn vòng lặp. Mất mạng → mỗi 5 s `WiFi.reconnect()`; quá 30 s → tắt/bật lại Wi-Fi;
  quá 5 phút và đang `IDLE` → `ESP.restart()`. Có IP mới là in lại IP và kiểm tra dải.
- **Camera:** khởi tạo hỏng 3 lần thì khởi động lại ESP32.
- **Giờ:** lấy `server_time` từ heartbeat/command để gửi `ts` đúng lúc C1 thấy xe (server chỉ nhận nếu lệch ≤ 5 phút).

## 6. Đã kiểm tra

Chạy server `dev` trên PC (`GV_GPIO=mock`) và gửi đúng các request của firmware:

- Xe mới: capture 200 (3 khung) → AI đọc `59-F1 167.11` 3/3 → `barrier_open` true sau 0.3 s → `C2_PASSED` → chắn hạ sau 0.6 s.
- Cùng xe vào lần 2: server ra `DUPLICATE_IN/HOLD`, chắn không mở trong 10 s → firmware vào `HOLD`.

Chưa thử trên phần cứng thật: cần đo lại khoảng cách C1, chân GPIO và thời gian AI trên Pi.
