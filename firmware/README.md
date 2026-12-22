# Firmware nút làn ESP32-S3 CAM — GATE VISION

| Thư mục | Dùng để |
|---|---|
| [`gatevision_node_in/`](gatevision_node_in/) | **Làn VÀO** (`cam-a`, gate `IN`) — bản chạy thật |
| [`gatevision_node_out/`](gatevision_node_out/) | **Làn RA** (`cam-b`, gate `OUT`) — bản chạy thật |
| [`gatevision_xem_cam/`](gatevision_xem_cam/) | **Xem camera trên máy tính**: bo tự phát Wi-Fi, mở trình duyệt là thấy video trực tiếp. Dùng để căn góc và chỉnh hướng ảnh |
| [`gatevision_test_camera/`](gatevision_test_camera/) | Thử camera: gửi ảnh định kỳ lên Pi, không cần cảm biến |
| [`tham_khao/`](tham_khao/) | Bản cũ / ví dụ, không dùng khi chạy thật (xem `tham_khao/README.md`) |

Sơ đồ đấu dây: [`../so_do_dau_noi/BANG_DAU_NOI.md`](../so_do_dau_noi/BANG_DAU_NOI.md).

## Hai bản firmware nút làn

Dựa trên `gatevision_node_in` của Khôi (nhánh `KHOI_DO_AN`), sửa cho khớp hai
quyết định của nhóm ngày 15–16/12/2026.

## Khác nhau giữa hai thư mục: ĐÚNG BA DÒNG trong `config.h`

| | `gatevision_node_in` | `gatevision_node_out` |
|---|---|---|
| `DEVICE_ID` | `cam-a` | `cam-b` |
| `GATE` | `IN` | `OUT` |
| `WIFI_HOSTNAME` | `gatevision-in` | `gatevision-out` |

Server phân biệt hai làn **chỉ bằng `device_id` và `gate`** gửi kèm mọi request,
không nhìn IP hay MAC. Nạp nhầm là mọi lượt xe RA bị ghi thành lượt VÀO.

Phần còn lại — `pins.h` và toàn bộ logic — giống hệt nhau.

## Đã sửa gì so với bản trên nhánh KHOI_DO_AN

### 1. Mỗi làn chỉ còn MỘT cảm biến

Bản gốc đọc cảm biến thứ hai bằng `digitalRead(PIN_C2)` (chân 47 / chân 14 trên
AI-Thinker), tức là cần thêm một E18-D80NK sau thanh chắn. Nhóm đã chốt mỗi làn
một HC-SR04 — và chính [`so_do_dau_noi/BANG_DAU_NOI.md`](../so_do_dau_noi/BANG_DAU_NOI.md) của Khôi cũng chỉ vẽ một
cảm biến, ghi rõ "Không dùng E18-D80NK".

Nay "xe đã qua" suy ra từ **chính cảm biến ở vạch dừng**:

- khoảng cách giảm dưới 40 cm, giữ 250 ms → `C1_TRIGGER`, chụp ảnh
- khoảng cách trở lại trên 50 cm, giữ 350 ms → `c1Present` hạ xuống
- chờ thêm `C2_CLEAR_MS` = 300 ms → gửi `C2_PASSED`

Vùng trễ 40–50 cm và hai mốc thời gian là của `c1Tick()` sẵn có, không phải viết
thêm bộ lọc. Chờ thêm 300 ms để xe nhích lên rồi lùi lại không bị tính là đã qua.

Đã xoá: `PIN_C2` (cả hai loại board), `C2_ACTIVE_LOW`, `C2_DEBOUNCE_MS`,
`pinMode(PIN_C2, ...)`, và bộ chống dội riêng của C2.

### 2. Không còn servo

README bản gốc còn ghi "servo nối GPIO của Pi (`GV_PIN_IN=18`)". Nhóm đã bỏ servo;
nhánh `edge-bo-servo` xoá hẳn biến đó khỏi lớp biên.

Firmware **không phải sửa gì thêm** cho việc này: nó hỏi `/esp32/command` để đọc
`barrier_open`, mà trường đó vẫn còn — nay mang nghĩa "Pi đang cho qua lượt này"
thay vì "thanh chắn đang mở".

## Đã kiểm chứng

Trích nguyên văn hai hàm `c1Tick()` / `c2Tick()` từ `.ino` ra một bộ thử C++, giả lập
cảm biến bằng thời gian và khoảng cách:

| Kịch bản | Mong đợi | Kết quả |
|---|---|---|
| Một lượt xe bình thường | báo C2 đúng 1 lần | đạt — báo sau khi xe rời 680 ms |
| Xe nhích lên rồi lùi lại 200 ms | KHÔNG báo sớm | đạt — chỉ báo khi xe đi hẳn |
| Chưa `armC2()` (Pi chưa cho qua) | tuyệt đối không báo | đạt — 0 lần |

Đã nạp lên bo thật ngày 16/12/2026: camera khởi tạo được, HC-SR04 báo có xe, node gửi
được lên Pi. Khi lắp ngoài làn cần đo lại `C1_ENTER_CM` / `C1_EXIT_CM` theo bề ngang
làn thật, và `C2_CLEAR_MS` theo tốc độ xe rời vạch.

## Chân cảm biến — đã đổi theo bo thật (16/12/2026)

Đế domino của bo ESP32-S3-CAM chỉ đưa ra: `EN TXD RXD IO19 IO20 IO0 GND 3V3`
(trái) và `IO41 IO40 IO39 IO38 IO47 IO14 GND 5V` (phải). **Không có IO21** như
bản gốc dùng.

| Tín hiệu | Chân | Vì sao |
|---|---|---|
| TRIG | **IO14** | có trên domino, không trùng chân camera |
| ECHO | **IO47** | nằm ngay cạnh IO14, đi dây gọn — **phải qua chia áp 1k/2k** |

## Hướng ảnh

Bo hiện gắn **xoay 180°** (hai cổng USB-C quay xuống dưới), nên cả hai bản đặt:

```c
#define CAM_VFLIP            1
#define CAM_HMIRROR          1
```

Xoay 180° = lật dọc **cộng** lật ngang. Chỉ bật một trong hai thì ảnh dựng lên
được nhưng chữ bị ngược như soi gương, và AI không đọc nổi biển (đã thử: 0/8 biển).

Nếu sau này lắp xoay bo lại thì phải sửa hai dòng này. Dùng `gatevision_xem_cam`
để xem trực tiếp rồi bấm nút "Chép cấu hình" là ra đúng mấy dòng cần dán vào đây.

## Nạp

Bo của nhóm là bản **4 MB flash**. Arduino IDE 2, board **ESP32S3 Dev Module**, và:

| Mục trong Tools | Chọn |
|---|---|
| Flash Size | **4MB (32Mb)** |
| Partition Scheme | **Huge APP (3MB No OTA/1MB SPIFFS)** |
| USB CDC On Boot | **Disabled** |
| PSRAM | **OPI PSRAM** (nếu báo không thấy PSRAM thì đổi **QSPI PSRAM**) |
| Flash Mode | QIO 80MHz |

Chọn nhầm Flash Size 16MB là bo boot lặp vô hạn, Serial in mãi
`partition 3 invalid - offset 0x310000 ... exceeds flash chip size 0x400000`.
Gặp lỗi đó thì bật **Erase All Flash Before Sketch Upload** một lần rồi nạp lại.

`USB CDC On Boot: Enabled` đẩy Serial ra cổng USB gốc của ESP32 chứ không ra chip
nạp, nên Serial Monitor im lặng dù chương trình vẫn chạy bình thường.

Nạp xong Serial 115200 phải in đúng tên cổng, rồi **dán nhãn lên bo ngay**.
