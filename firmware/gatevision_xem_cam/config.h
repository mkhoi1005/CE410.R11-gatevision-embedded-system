/**
 * config.h - Cấu hình sketch XEM CAMERA của GATE VISION.
 *
 * Sketch này chỉ để NGẮM: xem camera đang chiếu vào đâu, căn góc, chỉnh sáng tối,
 * rồi chép mấy dòng #define ra để dán vào config.h của nút làn. Nó KHÔNG gửi gì
 * lên Pi và KHÔNG đọc cảm biến.
 */
#pragma once

// ============================================================ Mạng
// AP_MODE 1: bo TỰ PHÁT Wi-Fi. Máy tính nối vào mạng này rồi vào http://192.168.4.1
//            Dùng được ngay cả khi Pi chưa bật chế độ phát Wi-Fi.
// AP_MODE 0: bo nối vào Wi-Fi có sẵn (điền STA_SSID / STA_PASS, chỉ băng 2,4 GHz).
//            Địa chỉ để mở trình duyệt sẽ được in ra cổng Serial.
#define AP_MODE          1

#define AP_SSID          "GateVision-Cam"
#define AP_PASS          "12345678"        // tối thiểu 8 ký tự

#define STA_SSID         "GateVision_AP"   // chỉ dùng khi AP_MODE 0
#define STA_PASS         "12345678"

// ============================================================ Thông số ảnh ban đầu
// Để ĐÚNG BẰNG config.h của nút làn, để cái nhìn thấy ở đây giống cái Pi nhận được.
#define CAM_FRAMESIZE        FRAMESIZE_SVGA   // 800x600
#define CAM_JPEG_QUALITY     12               // 0-63, càng nhỏ càng nét (và càng nặng)
// 22/12/2026: bo gan XOAY 180 do (hai cong USB-C quay xuong duoi) ->
// bat ca VFLIP va HMIRROR. Rieng mot trong hai se lam chu bi nguoc nhu guong.
#define CAM_VFLIP            1                // ảnh lộn ngược trên-dưới thì đặt 1
#define CAM_HMIRROR          1                // chữ bị ngược như soi gương thì đặt 1
#define CAM_BRIGHTNESS       0                // -2..2
#define CAM_CONTRAST         1                // -2..2
#define CAM_AE_LEVEL         0                // -2..2, biển phản quang bị cháy sáng thì -1

// ============================================================ Cổng web
#define PORT_UI          80      // trang xem + các nút
#define PORT_STREAM      81      // luồng video, để riêng cổng thì bấm nút không bị treo
