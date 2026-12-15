/**
 * config.h - Sketch TEST camera cổng vào: CHỤP THỦ CÔNG bằng nút nhấn, người trực duyệt rồi mới qua.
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

// ============================================================ Nút chụp thủ công
// Nút nhấn nối giữa PIN_BUTTON (xem pins.h) và GND, dùng điện trở kéo lên bên trong.
#define BUTTON_DEBOUNCE_MS   50
#define FRAMES_PER_SEND      3       // số khung mỗi lần chụp (server nhận tối đa 3, nét nhất trước)
#define FRAME_GAP_MS         120

// 1 = mọi lượt chụp bằng nút đều phải chờ người trực bấm "Cho qua" trên web, kể cả khi
//     AI đọc được biển và đúng luật (server cần bản có need_confirm). 0 = tự mở như bình thường.
#define NEED_CONFIRM         1
// Chờ người trực tối đa bao lâu. Server tự hết hạn lượt giữ sau 120 s (GV_HOLD_MAX_S).
#define WAIT_APPROVAL_MS     130000
#define POLL_MS              700     // hỏi /esp32/command khi đang chờ duyệt

// Gửi ảnh định kỳ như bản test trước. 0 = TẮT (chỉ chụp khi bấm nút).
#define SEND_INTERVAL_MS     0

// Sketch test không có cảm biến C2 nên tự báo "xe đã qua" sau khi chắn mở, để Pi hạ chắn.
#define AUTO_C2_PASSED       1
#define AUTO_C2_DELAY_MS     3000    // chắn mở bao lâu thì báo C2_PASSED
#define CLOSE_WAIT_MS        5000

// ============================================================ Video trực tiếp (MJPEG)
// Xem bằng trình duyệt: http://<IP của ESP32>:81/stream   ảnh tĩnh: http://<IP>:81/capture
#define STREAM_ENABLE        1
#define STREAM_PORT          81
#define STREAM_FRAME_MS      200     // ~5 khung/giây

// ============================================================ Camera
#define CAM_FRAMESIZE        FRAMESIZE_SVGA   // 800x600
#define CAM_JPEG_QUALITY     12

#define HTTP_TIMEOUT_MS      8000
#define CAPTURE_RETRIES      3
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
