/**
 * GATE VISION - Sketch TEST camera cổng vào (IN).
 *
 * Mục đích: kiểm tra ảnh từ ESP32-CAM có lên được web hay không, KHÔNG cần cảm biến,
 * KHÔNG xử lý thanh chắn. Nạp sketch này thay cho gatevision_node_in khi chạy thử.
 *
 * Làm 3 việc:
 *   1. Cứ SEND_INTERVAL_MS (mặc định 5 s) chụp 1 ảnh, POST /esp32/capture.
 *      Pi đọc biển rồi tạo một lượt xe -> ảnh hiện ở "Lịch sử" / "Bàn xử lý" trên web.
 *   2. Phát video MJPEG ở http://<IP>:81/stream (ảnh tĩnh: /capture) để xem trực tiếp.
 *   3. Heartbeat mỗi 10 s để web thấy cam-a "đang kết nối".
 *
 * Serial Monitor 115200, gõ:  c = gửi 1 ảnh ngay   p = tạm dừng/tiếp tục gửi định kỳ
 */
#include <WiFi.h>
#include <HTTPClient.h>
#include "esp_camera.h"
#include "esp_http_server.h"
#include "freertos/semphr.h"
#include "config.h"
#include "pins.h"

static SemaphoreHandle_t camLock;    // vòng gửi ảnh và luồng video dùng chung camera
static uint32_t lastSend = 0, lastHeartbeat = 0;
static bool paused = false;
static uint32_t sentOk = 0, sentFail = 0;

static inline uint32_t since(uint32_t t) { return millis() - t; }

// =================================================================== camera
// Áp các thông số chỉnh ảnh trong config.h (lật, gương, sáng, tương phản) rồi cho camera cân sáng.
static void cameraTune() {
  sensor_t *s = esp_camera_sensor_get();
  if (!s) return;
  s->set_vflip(s, CAM_VFLIP);
  s->set_hmirror(s, CAM_HMIRROR);
  s->set_brightness(s, CAM_BRIGHTNESS);
  s->set_contrast(s, CAM_CONTRAST);
  s->set_whitebal(s, 1);
  s->set_awb_gain(s, 1);
  s->set_exposure_ctrl(s, 1);
  s->set_aec2(s, 1);
  s->set_ae_level(s, CAM_AE_LEVEL);
  s->set_gain_ctrl(s, 1);
  s->set_lenc(s, 1);
  for (int i = 0; i < CAM_WARMUP_FRAMES; i++) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (fb) esp_camera_fb_return(fb);
  }
  Serial.printf("[CAM] vflip=%d hmirror=%d sáng=%d tương phản=%d ae=%d\n",
                CAM_VFLIP, CAM_HMIRROR, CAM_BRIGHTNESS, CAM_CONTRAST, CAM_AE_LEVEL);
}

static bool cameraInit() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = Y2_GPIO_NUM;  c.pin_d1 = Y3_GPIO_NUM;  c.pin_d2 = Y4_GPIO_NUM;  c.pin_d3 = Y5_GPIO_NUM;
  c.pin_d4 = Y6_GPIO_NUM;  c.pin_d5 = Y7_GPIO_NUM;  c.pin_d6 = Y8_GPIO_NUM;  c.pin_d7 = Y9_GPIO_NUM;
  c.pin_xclk = XCLK_GPIO_NUM;
  c.pin_pclk = PCLK_GPIO_NUM;
  c.pin_vsync = VSYNC_GPIO_NUM;
  c.pin_href = HREF_GPIO_NUM;
  c.pin_sccb_sda = SIOD_GPIO_NUM;
  c.pin_sccb_scl = SIOC_GPIO_NUM;
  c.pin_pwdn = PWDN_GPIO_NUM;
  c.pin_reset = RESET_GPIO_NUM;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  if (psramFound()) {
    c.frame_size = CAM_FRAMESIZE;
    c.jpeg_quality = CAM_JPEG_QUALITY;
    c.fb_count = 2;
    c.fb_location = CAMERA_FB_IN_PSRAM;
    c.grab_mode = CAMERA_GRAB_LATEST;
  } else {
    Serial.println("[CAM] Không thấy PSRAM, hạ xuống VGA");
    c.frame_size = FRAMESIZE_VGA;
    c.jpeg_quality = 14;
    c.fb_count = 1;
    c.fb_location = CAMERA_FB_IN_DRAM;
    c.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  }
  esp_err_t err = esp_camera_init(&c);
  if (err != ESP_OK) {
    Serial.printf("[CAM] Khởi tạo camera lỗi 0x%x\n", err);
    return false;
  }
  cameraTune();
  Serial.println("[CAM] Camera sẵn sàng");
  return true;
}

// Lấy 1 khung, chép ra bộ nhớ riêng (để trả bộ đệm camera ngay cho luồng video).
static uint8_t *grabCopy(size_t &len) {
  len = 0;
  uint8_t *copy = nullptr;
  if (xSemaphoreTake(camLock, pdMS_TO_TICKS(2000)) != pdTRUE) return nullptr;
  camera_fb_t *fb = esp_camera_fb_get();        // bỏ 1 khung có thể đã cũ
  if (fb) esp_camera_fb_return(fb);
  fb = esp_camera_fb_get();
  if (fb) {
    copy = (uint8_t *)(psramFound() ? ps_malloc(fb->len) : malloc(fb->len));
    if (copy) { memcpy(copy, fb->buf, fb->len); len = fb->len; }
    esp_camera_fb_return(fb);
  }
  xSemaphoreGive(camLock);
  return copy;
}

// =================================================================== HTTP tới Pi
static int postForm(const char *path, const String &form, String &resp) {
  if (WiFi.status() != WL_CONNECTED) return 0;
  WiFiClient client;
  HTTPClient http;
  http.setConnectTimeout(3000);
  http.setTimeout(3000);
  if (!http.begin(client, String(SERVER_URL) + path)) return 0;
  http.addHeader("Content-Type", "application/x-www-form-urlencoded");
  if (strlen(NODE_TOKEN)) http.addHeader("X-Node-Token", NODE_TOKEN);
  int code = http.POST(form);
  resp = code > 0 ? http.getString() : "";
  http.end();
  return code > 0 ? code : 0;
}

static int barrierOpen() {           // 1 mở, 0 hạ, -1 không hỏi được
  if (WiFi.status() != WL_CONNECTED) return -1;
  WiFiClient client;
  HTTPClient http;
  http.setTimeout(2000);
  if (!http.begin(client, String(SERVER_URL) + "/esp32/command?device_id=" DEVICE_ID)) return -1;
  if (strlen(NODE_TOKEN)) http.addHeader("X-Node-Token", NODE_TOKEN);
  int code = http.GET();
  String b = code == 200 ? http.getString() : "";
  http.end();
  if (code != 200) return -1;
  int i = b.indexOf("\"barrier_open\":");
  if (i < 0) return -1;
  return b.startsWith("true", i + 15) ? 1 : 0;
}

static void sendHeartbeat() {
  lastHeartbeat = millis();
  String resp;
  String form = "device_id=" DEVICE_ID "&gate=" GATE "&state=" + String(paused ? "IDLE" : "CAPTURING") +
                "&rssi=" + String(WiFi.RSSI());
  int code = postForm("/esp32/heartbeat", form, resp);
  if (code != 200) Serial.printf("[HB] heartbeat lỗi %d %s\n", code, resp.c_str());
}

// Chụp FRAMES_PER_SEND khung và POST /esp32/capture (multipart, các phần cùng tên "image").
static void sendCapture() {
  lastSend = millis();
  if (WiFi.status() != WL_CONNECTED) { Serial.println("[SEND] Chưa có Wi-Fi, bỏ lượt này"); return; }

  uint8_t *img[3] = {nullptr, nullptr, nullptr};
  size_t len[3] = {0, 0, 0};
  int n = 0;
  for (int i = 0; i < FRAMES_PER_SEND && i < 3; i++) {
    if (i) delay(150);
    img[n] = grabCopy(len[n]);
    if (img[n]) n++;
  }
  if (!n) { Serial.println("[SEND] Không chụp được ảnh"); sentFail++; return; }

  const String bnd = "----gvtest" + String((uint32_t)esp_random(), HEX);
  String head = "--" + bnd + "\r\nContent-Disposition: form-data; name=\"gate\"\r\n\r\n" GATE "\r\n" +
                "--" + bnd + "\r\nContent-Disposition: form-data; name=\"device_id\"\r\n\r\n" DEVICE_ID "\r\n";
  String part = "--" + bnd + "\r\nContent-Disposition: form-data; name=\"image\"; filename=\"test.jpg\"\r\n"
                "Content-Type: image/jpeg\r\n\r\n";
  String tail = "--" + bnd + "--\r\n";
  size_t total = head.length() + tail.length();
  for (int i = 0; i < n; i++) total += part.length() + len[i] + 2;

  uint8_t *body = (uint8_t *)(psramFound() ? ps_malloc(total) : malloc(total));
  if (!body) { Serial.println("[SEND] Hết bộ nhớ"); for (int i = 0; i < n; i++) free(img[i]); sentFail++; return; }
  size_t p = 0;
  memcpy(body + p, head.c_str(), head.length()); p += head.length();
  for (int i = 0; i < n; i++) {
    memcpy(body + p, part.c_str(), part.length()); p += part.length();
    memcpy(body + p, img[i], len[i]); p += len[i];
    body[p++] = '\r'; body[p++] = '\n';
    free(img[i]);
  }
  memcpy(body + p, tail.c_str(), tail.length()); p += tail.length();

  WiFiClient client;
  HTTPClient http;
  http.setConnectTimeout(HTTP_TIMEOUT_MS);
  http.setTimeout(HTTP_TIMEOUT_MS);
  int code = 0;
  String resp;
  uint32_t t0 = millis();
  if (http.begin(client, String(SERVER_URL) + "/esp32/capture")) {
    http.addHeader("Content-Type", "multipart/form-data; boundary=" + bnd);
    if (strlen(NODE_TOKEN)) http.addHeader("X-Node-Token", NODE_TOKEN);
    code = http.POST(body, p);
    resp = code > 0 ? http.getString() : "";
    http.end();
  }
  free(body);

  if (code == 200) sentOk++; else sentFail++;
  Serial.printf("[SEND] %d khung, %u B -> HTTP %d trong %lu ms | thành công %lu, lỗi %lu\n",
                n, (unsigned)p, code, (unsigned long)since(t0),
                (unsigned long)sentOk, (unsigned long)sentFail);
  if (resp.length()) Serial.printf("[SEND] Server: %s\n", resp.c_str());
  if (code != 200) return;

  // Pi đọc biển xong mà cho qua thì sẽ mở chắn và chờ C2. Sketch test không có C2,
  // nên tự báo C2_PASSED để Pi hạ chắn, tránh cảnh báo C2_TIMEOUT.
  uint32_t w = millis();
  while (since(w) < WAIT_OPEN_MS) {
    int b = barrierOpen();
    if (b == 1) {
      Serial.println("[SEND] Pi đọc được biển và MỞ chắn");
#if AUTO_C2_PASSED
      delay(AUTO_C2_DELAY_MS);
      String r;
      int c = postForm("/esp32/event", "gate=" GATE "&type=C2_PASSED&device_id=" DEVICE_ID, r);
      Serial.printf("[SEND] Tự báo C2_PASSED -> %d (Pi sẽ hạ chắn)\n", c);
#endif
      return;
    }
    delay(500);
  }
  Serial.println("[SEND] Chắn không mở (HOLD: không đọc được biển hoặc biển đã có trong bãi). Xem ảnh trên web.");
}

// =================================================================== video MJPEG
#if STREAM_ENABLE
#define PART_BOUNDARY "gvframe"
static const char *STREAM_CT = "multipart/x-mixed-replace;boundary=" PART_BOUNDARY;
static const char *STREAM_SEP = "\r\n--" PART_BOUNDARY "\r\n";

static esp_err_t streamHandler(httpd_req_t *req) {
  httpd_resp_set_type(req, STREAM_CT);
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  char hdr[80];
  esp_err_t res = ESP_OK;
  Serial.println("[STREAM] Có người xem video");
  while (res == ESP_OK) {
    if (xSemaphoreTake(camLock, pdMS_TO_TICKS(1000)) != pdTRUE) continue;
    camera_fb_t *fb = esp_camera_fb_get();
    if (!fb) { xSemaphoreGive(camLock); res = ESP_FAIL; break; }
    int h = snprintf(hdr, sizeof(hdr), "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n", (unsigned)fb->len);
    res = httpd_resp_send_chunk(req, STREAM_SEP, strlen(STREAM_SEP));
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, hdr, h);
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, (const char *)fb->buf, fb->len);
    esp_camera_fb_return(fb);
    xSemaphoreGive(camLock);
    vTaskDelay(pdMS_TO_TICKS(STREAM_FRAME_MS));   // giới hạn số khung/giây
  }
  Serial.println("[STREAM] Người xem đã đóng video");
  return res;
}

static esp_err_t captureHandler(httpd_req_t *req) {
  size_t len;
  uint8_t *img = grabCopy(len);
  if (!img) { httpd_resp_send_500(req); return ESP_FAIL; }
  httpd_resp_set_type(req, "image/jpeg");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  esp_err_t r = httpd_resp_send(req, (const char *)img, len);
  free(img);
  return r;
}

static void startStreamServer() {
  httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
  cfg.server_port = STREAM_PORT;
  cfg.ctrl_port = 32769;
  httpd_handle_t h = nullptr;
  if (httpd_start(&h, &cfg) != ESP_OK) { Serial.println("[STREAM] Không mở được cổng video"); return; }
  httpd_uri_t s = { "/stream", HTTP_GET, streamHandler, nullptr };
  httpd_uri_t c = { "/capture", HTTP_GET, captureHandler, nullptr };
  httpd_register_uri_handler(h, &s);
  httpd_register_uri_handler(h, &c);
}
#endif

// =================================================================== Wi-Fi
static bool wasUp = false;
static uint32_t lastReconnect = 0;

static void wifiTick() {
  bool up = WiFi.status() == WL_CONNECTED;
  if (up && !wasUp) {
    Serial.println("==============================================");
    Serial.printf("[WIFI] IP được cấp: %s  (RSSI %d dBm)\n", WiFi.localIP().toString().c_str(), WiFi.RSSI());
#if STREAM_ENABLE
    Serial.printf("[WIFI] Xem video : http://%s:%d/stream\n", WiFi.localIP().toString().c_str(), STREAM_PORT);
    Serial.printf("[WIFI] Ảnh tĩnh  : http://%s:%d/capture\n", WiFi.localIP().toString().c_str(), STREAM_PORT);
#endif
    Serial.printf("[WIFI] Gửi ảnh tới %s/esp32/capture mỗi %lu s\n", SERVER_URL, (unsigned long)(SEND_INTERVAL_MS / 1000));
    Serial.println("==============================================");
    sendHeartbeat();
#if SEND_ON_BOOT
    lastSend = millis() - SEND_INTERVAL_MS;   // gửi ngay
#endif
  }
  if (!up && wasUp) Serial.println("[WIFI] Mất kết nối, đang nối lại...");
  if (!up && since(lastReconnect) > 5000) { lastReconnect = millis(); WiFi.reconnect(); }
  wasUp = up;
}

// =================================================================== setup / loop
void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\nGATE VISION - TEST CAMERA cổng vào (" DEVICE_ID ")");
  camLock = xSemaphoreCreateMutex();

  bool ok = false;
  for (int i = 0; i < 3 && !ok; i++) { ok = cameraInit(); if (!ok) delay(1000); }
  if (!ok) { Serial.println("[CAM] Lỗi camera, khởi động lại"); delay(3000); ESP.restart(); }

  WiFi.mode(WIFI_STA);
  WiFi.setHostname(WIFI_HOSTNAME);
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.printf("[WIFI] Đang kết nối \"%s\"\n", WIFI_SSID);
#if STREAM_ENABLE
  startStreamServer();
#endif
  lastSend = millis();
}

void loop() {
  wifiTick();
  if (Serial.available()) {
    char ch = Serial.read();
    if (ch == 'c') { Serial.println("[CMD] Gửi 1 ảnh ngay"); sendCapture(); }
    if (ch == 'p') { paused = !paused; Serial.printf("[CMD] Gửi định kỳ: %s\n", paused ? "TẠM DỪNG" : "TIẾP TỤC"); }
  }
  if (WiFi.status() == WL_CONNECTED) {
    if (!paused && since(lastSend) >= SEND_INTERVAL_MS) sendCapture();
    if (since(lastHeartbeat) >= HEARTBEAT_MS) sendHeartbeat();
  }
  delay(20);
}
