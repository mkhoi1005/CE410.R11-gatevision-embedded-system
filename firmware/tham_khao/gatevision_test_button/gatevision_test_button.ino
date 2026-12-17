/**
 * GATE VISION - Sketch TEST cổng vào (IN): CHỤP THỦ CÔNG bằng nút nhấn.
 *
 * Thay cảm biến siêu âm C1 bằng một nút nhấn: người đứng ở cổng bấm nút khi xe đã vào đúng
 * chỗ, ESP32 mới chụp. Quy trình bắt tay với Pi giữ nguyên như firmware chính:
 *
 *   bấm nút -> POST /esp32/event C1_TRIGGER -> chụp 3 khung -> POST /esp32/capture
 *   -> Pi nhận dạng biển, đọc ký tự -> lượt xe CHỜ NGƯỜI TRỰC DUYỆT (need_confirm=1)
 *   -> người trực bấm "Cho qua" trên web -> Pi mở chắn -> ESP32 thấy barrier_open
 *   -> báo C2_PASSED (tự động, vì bản test không có cảm biến C2) -> Pi hạ chắn
 *
 * Ngoài ra: video MJPEG ở http://<IP>:81/stream, heartbeat mỗi 10 s.
 * Serial Monitor 115200: gõ  c = chụp như bấm nút   x = huỷ chờ duyệt
 */
#include <WiFi.h>
#include <HTTPClient.h>
#include "esp_camera.h"
#include "esp_http_server.h"
#include "freertos/semphr.h"
#include "config.h"
#include "pins.h"

// =================================================================== trạng thái
enum NodeState { ST_IDLE, ST_CAPTURING, ST_HOLD, ST_GATE_OPEN, ST_GATE_CLOSING };
static const char *STATE_NAME[] = { "IDLE", "CAPTURING", "HOLD", "GATE_OPEN", "GATE_CLOSING" };

static NodeState state = ST_IDLE;
static uint32_t stateSince = 0, lastPoll = 0, lastHeartbeat = 0, lastPeriodic = 0;
static SemaphoreHandle_t camLock;    // vòng chụp và luồng video dùng chung camera

static inline uint32_t since(uint32_t t) { return millis() - t; }
static void sendHeartbeat();

static void enterState(NodeState s) {
  if (s == state) return;
  Serial.printf("[STATE] %s -> %s\n", STATE_NAME[state], STATE_NAME[s]);
  state = s;
  stateSince = millis();
  lastPoll = 0;
  sendHeartbeat();
}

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

// Lấy 1 khung, chép ra bộ nhớ riêng (trả bộ đệm camera ngay cho luồng video).
static uint8_t *grabCopy(size_t &len, bool dropStale) {
  len = 0;
  uint8_t *copy = nullptr;
  if (xSemaphoreTake(camLock, pdMS_TO_TICKS(2000)) != pdTRUE) return nullptr;
  camera_fb_t *fb;
  if (dropStale) {                    // bỏ 1 khung có thể đã cũ
    fb = esp_camera_fb_get();
    if (fb) esp_camera_fb_return(fb);
  }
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
  http.setConnectTimeout(2000);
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
  String form = "device_id=" DEVICE_ID "&gate=" GATE "&state=" + String(STATE_NAME[state]) +
                "&rssi=" + String(WiFi.RSSI());
  int code = postForm("/esp32/heartbeat", form, resp);
  if (code != 200) Serial.printf("[HB] heartbeat lỗi %d %s\n", code, resp.c_str());
}

static int sendEvent(const char *type) {
  String resp;
  int code = 0;
  for (int n = 1; n <= 3; n++) {
    code = postForm("/esp32/event", String("gate=" GATE "&type=") + type + "&device_id=" DEVICE_ID, resp);
    Serial.printf("[EVT] %s -> %d %s\n", type, code, resp.c_str());
    if (code == 200 || code == 401 || code == 422) break;
    delay(300 * n);
  }
  return code;
}

// Chụp FRAMES_PER_SEND khung, khung nặng nhất (nét nhất) đứng đầu, POST /esp32/capture.
static int captureAndSend(bool needConfirm) {
  uint8_t *img[3] = {nullptr, nullptr, nullptr};
  size_t len[3] = {0, 0, 0};
  int n = 0;
  for (int i = 0; i < FRAMES_PER_SEND && i < 3; i++) {
    if (i) delay(FRAME_GAP_MS);
    img[n] = grabCopy(len[n], i == 0);
    if (img[n]) n++;
  }
  if (!n) { Serial.println("[CAM] Không chụp được ảnh"); return 0; }
  for (int i = 0; i < n; i++)
    for (int j = i + 1; j < n; j++)
      if (len[j] > len[i]) { uint8_t *t = img[i]; img[i] = img[j]; img[j] = t; size_t l = len[i]; len[i] = len[j]; len[j] = l; }

  const String bnd = "----gvtest" + String((uint32_t)esp_random(), HEX);
  String head = "--" + bnd + "\r\nContent-Disposition: form-data; name=\"gate\"\r\n\r\n" GATE "\r\n" +
                "--" + bnd + "\r\nContent-Disposition: form-data; name=\"device_id\"\r\n\r\n" DEVICE_ID "\r\n";
  if (needConfirm)
    head += "--" + bnd + "\r\nContent-Disposition: form-data; name=\"need_confirm\"\r\n\r\n1\r\n";
  String part = "--" + bnd + "\r\nContent-Disposition: form-data; name=\"image\"; filename=\"in.jpg\"\r\n"
                "Content-Type: image/jpeg\r\n\r\n";
  String tail = "--" + bnd + "--\r\n";
  size_t total = head.length() + tail.length();
  for (int i = 0; i < n; i++) total += part.length() + len[i] + 2;

  uint8_t *body = (uint8_t *)(psramFound() ? ps_malloc(total) : malloc(total));
  if (!body) { Serial.println("[NET] Hết bộ nhớ"); for (int i = 0; i < n; i++) free(img[i]); return 0; }
  size_t p = 0;
  memcpy(body + p, head.c_str(), head.length()); p += head.length();
  for (int i = 0; i < n; i++) {
    memcpy(body + p, part.c_str(), part.length()); p += part.length();
    memcpy(body + p, img[i], len[i]); p += len[i];
    body[p++] = '\r'; body[p++] = '\n';
    free(img[i]);
  }
  memcpy(body + p, tail.c_str(), tail.length()); p += tail.length();

  int code = 0;
  String resp;
  for (int t = 1; t <= CAPTURE_RETRIES; t++) {
    WiFiClient client;
    HTTPClient http;
    http.setConnectTimeout(HTTP_TIMEOUT_MS);
    http.setTimeout(HTTP_TIMEOUT_MS);
    uint32_t t0 = millis();
    if (http.begin(client, String(SERVER_URL) + "/esp32/capture")) {
      http.addHeader("Content-Type", "multipart/form-data; boundary=" + bnd);
      if (strlen(NODE_TOKEN)) http.addHeader("X-Node-Token", NODE_TOKEN);
      code = http.POST(body, p);
      resp = code > 0 ? http.getString() : "";
      http.end();
    }
    Serial.printf("[NET] POST /esp32/capture %d khung %u B -> %d (%lu ms) %s\n",
                  n, (unsigned)p, code, (unsigned long)since(t0), resp.c_str());
    if (code == 200 || code == 401 || code == 413 || code == 422) break;
    if (t < CAPTURE_RETRIES) delay(500 * t);
  }
  free(body);
  // Server bản cũ bỏ qua trường need_confirm mà không báo lỗi -> đọc được biển là TỰ MỞ chắn.
  if (code == 200 && needConfirm && resp.indexOf("\"need_confirm\":true") < 0)
    Serial.println("[NET] CẢNH BÁO: server trên Pi chưa có chế độ chờ duyệt, chắn có thể TỰ MỞ. Cập nhật code web!");
  return code;
}

// =================================================================== nút nhấn
static bool btnStable = false, btnRaw = false;
static uint32_t btnChange = 0;

static bool buttonPressed() {        // true đúng 1 lần mỗi lần bấm (đã chống dội)
  bool raw = digitalRead(PIN_BUTTON) == LOW;
  if (raw != btnRaw) { btnRaw = raw; btnChange = millis(); }
  if (raw != btnStable && since(btnChange) >= BUTTON_DEBOUNCE_MS) {
    btnStable = raw;
    return btnStable;                 // chỉ báo lúc NHẤN xuống
  }
  return false;
}

// =================================================================== máy trạng thái
static void startPass(const char *why) {
  if (WiFi.status() != WL_CONNECTED) { Serial.println("[PASS] Chưa có Wi-Fi, chưa chụp được"); return; }
  if (barrierOpen() == 1) { Serial.println("[PASS] Chắn đang mở (lượt trước chưa xong), bấm lại sau"); return; }
  Serial.printf("\n[PASS] ===== Lượt mới: %s =====\n", why);
  enterState(ST_CAPTURING);
  sendEvent("C1_TRIGGER");
  int code = captureAndSend(NEED_CONFIRM);
  if (code != 200) {
    Serial.printf("[PASS] Gửi ảnh thất bại (%d), quay về chờ. Bấm nút để thử lại.\n", code);
    enterState(ST_IDLE);
    return;
  }
  Serial.println("[PASS] Pi đang đọc biển. Mở web > Bàn xử lý để xem ảnh và bấm Cho qua / Từ chối.");
  enterState(ST_HOLD);
}

static void stepStateMachine(bool pressed, char cmd) {
  switch (state) {
  case ST_IDLE:
    if (pressed) startPass("bấm nút");
    else if (cmd == 'c') startPass("lệnh c từ Serial");
#if SEND_INTERVAL_MS > 0
    else if (since(lastPeriodic) >= SEND_INTERVAL_MS) { lastPeriodic = millis(); startPass("định kỳ"); }
#endif
    break;

  case ST_CAPTURING:                  // startPass() chạy trọn trong một lần gọi
    break;

  case ST_HOLD:                       // chờ người trực "Cho qua"
    if (pressed || cmd == 'x') {
      Serial.println("[PASS] Huỷ chờ duyệt (lượt trên web vẫn còn, người trực xử lý hoặc để hết hạn)");
      enterState(ST_IDLE);
      break;
    }
    if (since(stateSince) > WAIT_APPROVAL_MS) {
      Serial.println("[PASS] Hết thời gian chờ: người trực từ chối hoặc lượt đã hết hạn. Chắn vẫn hạ.");
      enterState(ST_IDLE);
      break;
    }
    if (since(lastPoll) < POLL_MS) break;
    lastPoll = millis();
    if (barrierOpen() == 1) {
      Serial.printf("[PASS] Người trực đã CHO QUA sau %lu s -> chắn MỞ\n", (unsigned long)(since(stateSince) / 1000));
      enterState(ST_GATE_OPEN);
    }
    break;

  case ST_GATE_OPEN:
#if AUTO_C2_PASSED
    if (since(stateSince) >= AUTO_C2_DELAY_MS) {
      if (sendEvent("C2_PASSED") == 200) enterState(ST_GATE_CLOSING);
      else stateSince = millis();     // lỗi mạng: chắn vẫn mở (an toàn), thử lại sau
    }
#endif
    break;

  case ST_GATE_CLOSING:
    if (since(stateSince) > CLOSE_WAIT_MS) { enterState(ST_IDLE); break; }
    if (since(lastPoll) < POLL_MS) break;
    lastPoll = millis();
    if (barrierOpen() == 0) {
      Serial.println("[PASS] Pi đã HẠ chắn. Xong lượt, bấm nút cho xe tiếp theo.");
      enterState(ST_IDLE);
    }
    break;
  }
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
    vTaskDelay(pdMS_TO_TICKS(STREAM_FRAME_MS));
  }
  return res;
}

static esp_err_t captureHandler(httpd_req_t *req) {
  size_t len;
  uint8_t *img = grabCopy(len, true);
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
#endif
    Serial.printf("[WIFI] Server    : %s  | bấm nút (GPIO %d) để chụp\n", SERVER_URL, PIN_BUTTON);
    Serial.println("==============================================");
    sendHeartbeat();
  }
  if (!up && wasUp) Serial.println("[WIFI] Mất kết nối, đang nối lại...");
  if (!up && since(lastReconnect) > 5000) { lastReconnect = millis(); WiFi.reconnect(); }
  wasUp = up;
}

// =================================================================== setup / loop
void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\nGATE VISION - TEST cổng vào, CHỤP THỦ CÔNG (" DEVICE_ID ")");
  pinMode(PIN_BUTTON, INPUT_PULLUP);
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
  lastPeriodic = millis();
}

void loop() {
  wifiTick();
  char cmd = Serial.available() ? Serial.read() : 0;
  bool pressed = buttonPressed();
  stepStateMachine(pressed, cmd);
  if (WiFi.status() == WL_CONNECTED && since(lastHeartbeat) >= HEARTBEAT_MS) sendHeartbeat();
  delay(10);
}
