# GATE VISION – Bảng đấu nối phần cứng (2 làn, không servo)

Sơ đồ: `so_do_dau_noi.png` (vẽ lại bằng `python ve_so_do.py` → `so_do_dau_noi.svg`).
Sơ đồ đấu một nút làn theo đúng hàng domino của bo ESP32-S3-CAM (IO14 → TRIG, IO47 → ECHO qua chia áp 1 kΩ / 2 kΩ, 5V, GND): [`dau_noi_mot_nut_lan_domino.png`](dau_noi_mot_nut_lan_domino.png). Hai làn đấu y hệt nhau.

![Đấu nối một nút làn theo hàng domino](dau_noi_mot_nut_lan_domino.png)
Mỗi làn có 1 ESP32-S3-N16R8 CAM và 1 cảm biến phát hiện xe. Chân GPIO theo [`firmware/gatevision_node_in/pins.h`](../firmware/gatevision_node_in/pins.h).

## Làn VÀO (`cam-a`, gate IN): C1 = HC-SR04

| Linh kiện | Chân | Nối tới | Ghi chú |
|---|---|---|---|
| Adapter 5 V ≥ 2 A | USB-C | USB-C của ESP32 | |
| HC-SR04 | VCC | 5V của ESP32 | |
| | GND | GND | |
| | TRIG | GPIO 14 | |
| | ECHO | GPIO 47 **qua chia áp** | ECHO → 1 kΩ → GPIO 47; GPIO 47 → 2 kΩ → GND |
| Camera OV2640 | – | gắn sẵn | hướng vào biển, cách 0,4–1 m |

Luồng: C1 thấy xe (< 40 cm) → ESP32 chụp biển số → gửi ảnh lên Pi → Pi đọc biển, ghi xe VÀO.

## Làn RA (`cam-b`, gate OUT): C2 = HC-SR04

| Linh kiện | Chân | Nối tới | Ghi chú |
|---|---|---|---|
| Adapter 5 V ≥ 2 A | USB-C | USB-C của ESP32 | |
| HC-SR04 | VCC | 5V của ESP32 | |
| | GND | GND | |
| | TRIG | GPIO 14 | |
| | ECHO | GPIO 47 **qua chia áp** | ECHO → 1 kΩ → GPIO 47; GPIO 47 → 2 kΩ → GND |
| Camera OV2640 | – | gắn sẵn | hướng vào biển, cách 0,4–1 m |

Luồng: C2 thấy xe (< 40 cm) → ESP32 chụp biển số → gửi ảnh lên Pi → Pi đọc biển, ghi xe RA.

Hai làn nối giống hệt nhau. Không dùng E18-D80NK.

Đế domino của bo ESP32-S3-CAM chỉ đưa ra `EN TXD RXD IO19 IO20 IO0 GND 3V3` (trái)
và `IO41 IO40 IO39 IO38 IO47 IO14 GND 5V` (phải) — **không có IO21**, nên ECHO đi IO47.

Board AI-Thinker: TRIG → GPIO 12, ECHO → GPIO 13 (vẫn chia áp).

## Raspberry Pi 4

| Thành phần | Nối tới | Ghi chú |
|---|---|---|
| Adapter 5 V 3 A | USB-C của Pi | |
| Wi-Fi | phát `GateVision_AP` / `12345678`, IP 192.168.50.1 | ESP32 nhận IP 192.168.50.10–50 |
| GPIO | **không nối gì** | không có servo/thanh chắn; chạy `GV_GPIO=mock bash webapp/chay_web.sh` |

## Kết nối không dây

| Từ | Tới | Nội dung |
|---|---|---|
| ESP32 làn vào / làn ra | Pi `http://192.168.50.1:8000` | `/esp32/capture`, `/esp32/event`, `/esp32/heartbeat`, `/esp32/command` |
| Điện thoại / laptop người trực | Pi | mở web `http://192.168.50.1:8000` |
