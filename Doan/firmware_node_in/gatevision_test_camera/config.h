/**
 * config.h - Sketch TEST camera cổng vào: chỉ chụp/gửi ảnh và phát video, không lo thanh chắn.
 */
#pragma once

// ============================================================ Mạng (giống firmware chính)
#define WIFI_SSID        "GateVision_AP"
#define WIFI_PASS        "12345678"
#define SERVER_URL       "http://192.168.50.1:8000"
#define WIFI_HOSTNAME    "gatevision-in-test"
#define NODE_TOKEN       ""          // trùng GV_NODE_TOKEN trên Pi, Pi không đặt thì để rỗng

#define DEVICE_ID        "cam-a"     // cổng vào
#define GATE             "IN"

// ============================================================ Gửi ảnh định kỳ
// Mỗi lần gửi = 1 lượt xe trên web (có ảnh, có kết quả đọc biển).
#define SEND_INTERVAL_MS     5000    // 5 giây gửi 1 ảnh. Muốn thưa hơn thì tăng lên (10000 = 10 s)
#define SEND_ON_BOOT         1       // 1 = gửi 1 ảnh ngay khi nối mạng xong
#define FRAMES_PER_SEND      1       // số khung mỗi lần gửi (server nhận tối đa 3)

// Pi đọc được biển và mở chắn thì Pi sẽ GIỮ chắn mở chờ cảm biến C2 (tối đa 20 s rồi báo
// động C2_TIMEOUT). Sketch test không có C2 nên tự báo C2_PASSED sau khi thấy chắn mở,
// để Pi hạ chắn và không sinh cảnh báo. Đặt 0 nếu muốn tự kiểm tra cảnh báo C2_TIMEOUT.
#define AUTO_C2_PASSED       1
#define AUTO_C2_DELAY_MS     2000    // thấy chắn mở bao lâu thì báo C2_PASSED
#define WAIT_OPEN_MS         4000    // chờ tối đa 4 s xem Pi có mở chắn không (để kịp chu kỳ 5 s)
                                     // Pi đọc chậm hơn 4 s thì lượt sau sẽ thấy chắn mở và báo C2 giúp

// ============================================================ Video trực tiếp (MJPEG)
// Xem bằng trình duyệt: http://<IP của ESP32>:81/stream   ảnh tĩnh: http://<IP>:81/capture
#define STREAM_ENABLE        1
#define STREAM_PORT          81
#define STREAM_FRAME_MS      200     // ~5 khung/giây, đủ xem mà không nghẽn Wi-Fi

// ============================================================ Camera
#define CAM_FRAMESIZE        FRAMESIZE_SVGA   // 800x600
#define CAM_JPEG_QUALITY     12

#define HTTP_TIMEOUT_MS      8000
#define HEARTBEAT_MS         10000

// ============================================================ Chỉnh ảnh cho AI đọc biển
// Xem 1 ảnh trên web: chữ trên biển bị NGƯỢC như soi gương -> CAM_HMIRROR 1;
// ảnh bị LỘN NGƯỢC trên-dưới -> CAM_VFLIP 1; xoay 180 độ -> cả hai = 1.
// AI KHÔNG đọc được ảnh bị gương / lật (đã thử: 0/8 biển).
#define CAM_VFLIP            0
#define CAM_HMIRROR          0
#define CAM_BRIGHTNESS       0       // -2..2  ảnh tối thì tăng, biển bị chói trắng thì giảm
#define CAM_CONTRAST         1       // -2..2  tăng nhẹ cho chữ đen trên nền trắng rõ hơn
#define CAM_AE_LEVEL         0       // -2..2  bù phơi sáng; biển phản quang bị cháy sáng thì đặt -1
#define CAM_WARMUP_FRAMES    10      // bỏ 10 khung đầu sau khi bật để camera tự cân sáng xong
