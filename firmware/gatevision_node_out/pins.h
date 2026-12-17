/**
 * pins.h - Chân camera và chân cảm biến.
 *
 * Mặc định là board ESP32-S3-N16R8 CAM của nhóm (sơ đồ chân camera giống ESP32-S3-EYE /
 * Freenove ESP32-S3-WROOM CAM, cũng là sơ đồ đã dùng ở nhánh firmware_node_b).
 * Dùng board ESP32-CAM AI-Thinker thì bỏ chú thích dòng BOARD_AI_THINKER bên dưới.
 *
 * KIỂM TRA LẠI chân cảm biến với mạch thật trước khi cấp điện.
 */
#pragma once

// #define BOARD_AI_THINKER

#if defined(BOARD_AI_THINKER)
// ---------------------------------------------------- ESP32-CAM AI-Thinker
#define PWDN_GPIO_NUM   32
#define RESET_GPIO_NUM  -1
#define XCLK_GPIO_NUM    0
#define SIOD_GPIO_NUM   26
#define SIOC_GPIO_NUM   27
#define Y9_GPIO_NUM     35
#define Y8_GPIO_NUM     34
#define Y7_GPIO_NUM     39
#define Y6_GPIO_NUM     36
#define Y5_GPIO_NUM     21
#define Y4_GPIO_NUM     19
#define Y3_GPIO_NUM     18
#define Y2_GPIO_NUM      5
#define VSYNC_GPIO_NUM  25
#define HREF_GPIO_NUM   23
#define PCLK_GPIO_NUM   22

// AI-Thinker còn rất ít chân trống (không dùng thẻ SD).
// GPIO12 là chân strapping: KHÔNG được bị kéo lên lúc khởi động, nên chỉ dùng làm ngõ RA (TRIG).
#define PIN_C1_TRIG     12
#define PIN_C1_ECHO     13   // ECHO của HC-SR04 là 5 V -> qua cầu chia áp (1k/2k) về 3.3 V
#define PIN_C1_DIGITAL  13   // dùng khi C1_ULTRASONIC = 0
// Không còn PIN_C2: mỗi làn chỉ một cảm biến, "xe đã qua" suy ra từ chính cảm biến trên.

#else
// ---------------------------------------------------- ESP32-S3-N16R8 CAM (mặc định)
#define PWDN_GPIO_NUM   -1
#define RESET_GPIO_NUM  -1
#define XCLK_GPIO_NUM   15
#define SIOD_GPIO_NUM    4
#define SIOC_GPIO_NUM    5
#define Y9_GPIO_NUM     16
#define Y8_GPIO_NUM     17
#define Y7_GPIO_NUM     18
#define Y6_GPIO_NUM     12
#define Y5_GPIO_NUM     10
#define Y4_GPIO_NUM      8
#define Y3_GPIO_NUM      9
#define Y2_GPIO_NUM     11
#define VSYNC_GPIO_NUM   6
#define HREF_GPIO_NUM    7
#define PCLK_GPIO_NUM   13

// Tránh chân camera (4-18), chân PSRAM Octal (35-37), USB (19-20) và UART0 (43-44).
// Bo ESP32-S3-CAM trên đế domino của nhóm CHỈ đưa ra các chân:
//   trái: EN, TXD, RXD, IO19, IO20, IO0, GND, 3V3
//   phải: IO41, IO40, IO39, IO38, IO47, IO14, GND, 5V
// Không có IO21. Chọn IO14 (TRIG) và IO47 (ECHO) vì hai chân này nằm cạnh nhau
// ở hàng domino bên phải, và đều không trùng chân camera / PSRAM / USB / UART0.
#define PIN_C1_TRIG     14
#define PIN_C1_ECHO     47   // ECHO của HC-SR04 là 5 V -> qua cầu chia áp (1k/2k) về 3.3 V
#define PIN_C1_DIGITAL  47   // dùng khi C1_ULTRASONIC = 0
// Không còn PIN_C2: mỗi làn chỉ một cảm biến, "xe đã qua" suy ra từ chính cảm biến trên.
#endif
