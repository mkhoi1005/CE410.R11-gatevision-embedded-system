/**
 * config.h - Cấu hình nút làn CỔNG RA (OUT) của GATE VISION.
 *
 * KHÁC bản cổng VÀO đúng 3 dòng: DEVICE_ID, GATE, WIFI_HOSTNAME.
 *
 * Mọi thông số khớp với server trên nhánh `dev`:
 *   - Wi-Fi / địa chỉ Pi: README.md, mục "Cấu hình Wi-Fi cho ESP32-CAM"
 *   - Endpoint, tên trường form, header mã thiết bị: webapp/server/edge/routes.py
 *   - Cách gửi lại, số khung: webapp/server/edge/tools/sim_node.py, edge/config.py
 *   - Tên trạng thái gửi trong heartbeat: webapp/web/API_CONTRACT_WEB.md
 */
#pragma once

// ============================================================ Mạng
#define WIFI_SSID        "GateVision_AP"
#define WIFI_PASS        "12345678"
#define SERVER_URL       "http://192.168.50.1:8000"   // Pi 4; endpoint nối thêm /esp32/...
#define WIFI_HOSTNAME    "gatevision-out"

// Dải IP Pi cấp cho các nút (chỉ để in cảnh báo nếu IP nằm ngoài dải).
#define EXPECT_IP_PREFIX "192.168.50."
#define EXPECT_IP_MIN    10
#define EXPECT_IP_MAX    50

// Mã thiết bị gửi trong header X-Node-Token. Phải trùng biến GV_NODE_TOKEN trên Pi.
// Pi không đặt GV_NODE_TOKEN thì để chuỗi rỗng.
#define NODE_TOKEN       ""

// ============================================================ Định danh làn
#define DEVICE_ID        "cam-b"      // server mặc định cam-a = cổng vào, cam-b = cổng ra
#define GATE             "OUT"

// ============================================================ Cảm biến C1 (trước thanh chắn)
// 1 = HC-SR04 siêu âm (đo cm), 0 = cảm biến hồng ngoại số (E18-D80NK...) ở chân PIN_C1_DIGITAL
#define C1_ULTRASONIC        1
#define C1_ENTER_CM          40.0f    // vào vùng: khoảng cách <= 40 cm
#define C1_EXIT_CM           50.0f    // rời vùng: khoảng cách >= 50 cm (vùng trễ 40-50 cm)
#define C1_STABLE_MS         250      // phải ở trong vùng liên tục 250 ms mới tính là có xe
#define C1_CLEAR_MS          350      // phải trống liên tục 350 ms mới tính là xe đã rời
#define C1_SAMPLE_MS         60       // chu kỳ đo HC-SR04 (>= 60 ms để tránh dội âm)

// ============================================================ Sự kiện "xe đã qua" (C2)
// Mỗi làn CHỈ CÓ MỘT cảm biến (nhóm chốt 16/12/2026), và không còn thanh chắn.
// "Xe đã qua" suy ra từ chính HC-SR04 ở trên: xe rời vạch dừng là coi như đã qua.
// Không còn cảm biến thứ hai nên không còn C2_ACTIVE_LOW và C2_DEBOUNCE_MS.
#define C2_CLEAR_MS          300      // chờ thêm sau khi C1 báo hết xe, cho chắc

// ============================================================ Ảnh
#define FRAMES_PER_PASS      3        // khớp GV_MAX_FRAMES = 3 của server
#define FRAME_GAP_MS         120      // khoảng cách giữa hai khung chụp
#define CAM_FRAMESIZE        FRAMESIZE_SVGA   // 800x600, ~30-60 KB/khung
#define CAM_JPEG_QUALITY     12       // 0-63, càng nhỏ càng nét (và càng nặng)

// ============================================================ HTTP và thời gian chờ
#define HTTP_TIMEOUT_MS      8000     // chờ server trả lời một yêu cầu
#define CAPTURE_RETRIES      3        // gửi ảnh tối đa 3 lần (bước 2 của báo cáo)
#define EVENT_RETRIES        3        // gửi C2_PASSED tối đa 3 lần
#define CAPTURE_ROUNDS       2        // gửi hỏng cả 3 lần: chụp lại và thử thêm vòng nữa
#define ERROR_BACKOFF_MS     3000     // nghỉ giữa hai vòng chụp-gửi

#define POLL_MS              300      // hỏi /esp32/command khi đang chờ quyết định / chờ C2
#define POLL_HOLD_MS         700      // hỏi /esp32/command khi đang HOLD
#define DECISION_TIMEOUT_MS  10000    // nhận 200 rồi mà 10 s chắn chưa mở -> coi là HOLD
#define CLOSE_WAIT_MS        5000     // đã báo C2, chờ Pi hạ chắn tối đa 5 s
#define COOLDOWN_MS          1500     // nghỉ tối thiểu giữa hai lượt
#define HEARTBEAT_MS         10000    // server coi mất kết nối sau 30 s không có heartbeat

// ============================================================ Wi-Fi
#define WIFI_RETRY_MS        5000     // mất Wi-Fi: thử nối lại mỗi 5 s
#define WIFI_RESTART_MS      30000    // 30 s chưa được: tắt hẳn rồi bật lại Wi-Fi
#define WIFI_REBOOT_MS       300000   // 5 phút vẫn mất (và đang rảnh): khởi động lại ESP32

// ============================================================ Chỉnh ảnh cho AI đọc biển
// Xem 1 ảnh trên web: chữ trên biển bị NGƯỢC như soi gương -> CAM_HMIRROR 1;
// ảnh bị LỘN NGƯỢC trên-dưới -> CAM_VFLIP 1; xoay 180 độ -> cả hai = 1.
// AI KHÔNG đọc được ảnh bị gương / lật (đã thử: 0/8 biển).
// 22/12/2026: bo gan XOAY 180 do (hai cong USB-C quay xuong duoi) ->
// bat ca VFLIP va HMIRROR. Rieng mot trong hai se lam chu bi nguoc nhu guong.
#define CAM_VFLIP            1
#define CAM_HMIRROR          1
#define CAM_BRIGHTNESS       0       // -2..2  ảnh tối thì tăng, biển bị chói trắng thì giảm
#define CAM_CONTRAST         1       // -2..2  tăng nhẹ cho chữ đen trên nền trắng rõ hơn
#define CAM_AE_LEVEL         0       // -2..2  bù phơi sáng; biển phản quang bị cháy sáng thì đặt -1
#define CAM_WARMUP_FRAMES    10      // bỏ 10 khung đầu sau khi bật để camera tự cân sáng xong
