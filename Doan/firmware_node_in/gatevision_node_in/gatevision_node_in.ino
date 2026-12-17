/**
 * GATE VISION - Firmware nút làn CỔNG VÀO (IN), ESP32-CAM / ESP32-S3 CAM, Arduino.
 *
 * Vai trò của nút (khớp webapp/server/edge trên nhánh dev):
 *   - Đọc cảm biến C1 (trước thanh chắn) để biết có xe tới.
 *   - Chụp 3 khung JPEG, gửi lên Pi:      POST /esp32/capture
 *   - Báo sự kiện cảm biến:                POST /esp32/event   type=C1_TRIGGER | C2_PASSED
 *   - Báo còn sống mỗi 10 s:               POST /esp32/heartbeat
 *   - Hỏi trạng thái thanh chắn:           GET  /esp32/command?device_id=cam-a
 *
 * Nút KHÔNG tự điều khiển thanh chắn và KHÔNG nhận "OPEN/HOLD" trong câu trả lời của
 * /esp32/capture: server trả 200 ngay khi ảnh đã ghi xuống đĩa, nhận dạng chạy sau.
 * Thanh chắn do Pi giữ (servo nối GPIO của Pi). Nút biết kết quả bằng cách hỏi
 * /esp32/command: "barrier_open": true nghĩa là Pi đã cho xe qua.
 *
 * Mở bằng Arduino IDE: File > Open > gatevision_node_in.ino (giữ nguyên tên thư mục).
 */
#include <WiFi.h>
#include <HTTPClient.h>
#include "esp_camera.h"
#include "config.h"
#include "pins.h"

// =================================================================== trạng thái
// Tên trạng thái trùng danh sách trong API_CONTRACT_WEB.md để web hiển thị đúng.
enum NodeState {
  ST_IDLE,            // chờ xe tới C1
  ST_DETECTED,        // C1 đã thấy xe ổn định, báo C1_TRIGGER, đợi chắn của lượt trước hạ hẳn
  ST_CAPTURING,       // chụp 3 khung và gửi /esp32/capture (gửi lại tối đa 3 lần)
  ST_WAITING_SERVER,  // server đã nhận ảnh (200), chờ Pi quyết định -> hỏi /esp32/command
  ST_HOLD,            // không mở (không đọc được / trùng biển / gửi ảnh thất bại): chờ người trực
  ST_GATE_OPEN,       // thanh chắn đã mở, chờ xe qua C2 rồi báo C2_PASSED
  ST_GATE_CLOSING,    // đã báo C2, chờ Pi hạ chắn xong
  ST_COOLDOWN,        // nghỉ, đợi xe rời hẳn vùng C1 để không chụp lặp cùng một xe
  ST_ERROR_RETRY      // gửi ảnh hỏng cả 3 lần, nghỉ rồi chụp-gửi lại
};

static const char *STATE_NAME[] = {
  "IDLE", "DETECTED", "CAPTURING", "WAITING_SERVER", "HOLD",
  "GATE_OPEN", "GATE_CLOSING", "COOLDOWN", "ERROR_RETRY"
};

static NodeState state = ST_IDLE;
static uint32_t stateSince = 0;     // millis() lúc vào trạng thái hiện tại
static uint32_t lastPoll = 0;       // lần hỏi /esp32/command gần nhất
static uint8_t captureRound = 0;    // vòng chụp-gửi thứ mấy của lượt xe hiện tại
static double passTs = 0;           // mốc thời gian (epoch) lúc C1 báo có xe
static bool c2Pending = false;      // C2 đã báo xe qua nhưng chưa gửi được lên server
static uint32_t c2LastTry = 0;
static bool barrierWasOpen = false; // trong DETECTED: chắn của lượt trước còn mở

static void enterState(NodeState s);

// =================================================================== tiện ích
static inline uint32_t since(uint32_t t) { return millis() - t; }

// Đồng hồ: lấy giờ của Pi từ "server_time" trong câu trả lời heartbeat/command.
static bool timeKnown = false;
static double epochAtBoot = 0;      // epoch (giây) tương ứng millis() = 0

static double nowEpoch() { return epochAtBoot + millis() / 1000.0; }

// "2026-12-14T14:35:53Z" -> giây kể từ 1970 (UTC)
static bool parseIsoUtc(const String &s, double &out) {
  int Y, M, D, h, m, sec;
  if (sscanf(s.c_str(), "%d-%d-%dT%d:%d:%d", &Y, &M, &D, &h, &m, &sec) != 6) return false;
  // đổi ngày dương lịch -> số ngày kể từ 1970-01-01 (thuật toán days_from_civil)
  Y -= M <= 2;
  long era = (Y >= 0 ? Y : Y - 399) / 400;
  long yoe = Y - era * 400;
  long doy = (153 * (M + (M > 2 ? -3 : 9)) + 2) / 5 + D - 1;
  long doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
  long days = era * 146097 + doe - 719468;
  out = days * 86400.0 + h * 3600.0 + m * 60.0 + sec;
  return true;
}

// Đọc giá trị JSON đơn giản theo khoá (server trả JSON phẳng, không cần thư viện).
static int jsonFind(const String &body, const char *key) {
  String k = String("\"") + key + "\"";
  int i = body.indexOf(k);
  if (i < 0) return -1;
  i = body.indexOf(':', i + k.length());
  if (i < 0) return -1;
  i++;
  while (i < (int)body.length() && body[i] == ' ') i++;
  return i;
}

static bool jsonBool(const String &body, const char *key, bool &out) {
  int i = jsonFind(body, key);
  if (i < 0) return false;
  if (body.startsWith("true", i)) { out = true; return true; }
  if (body.startsWith("false", i)) { out = false; return true; }
  return false;
}

static String jsonStr(const String &body, const char *key) {
  int i = jsonFind(body, key);
  if (i < 0 || body[i] != '"') return "";
  int j = body.indexOf('"', i + 1);
  return j < 0 ? "" : body.substring(i + 1, j);
}

static void syncClock(const String &body) {
  double e;
  String st = jsonStr(body, "server_time");
  if (st.length() && parseIsoUtc(st, e)) {
    epochAtBoot = e - millis() / 1000.0;
    if (!timeKnown) Serial.printf("[TIME] Đồng bộ giờ theo Pi: %s\n", st.c_str());
    timeKnown = true;
  }
}

// =================================================================== Wi-Fi
static uint32_t wifiLostAt = 0;
static uint32_t wifiLastTry = 0;
static bool wifiRestarted = false;
static volatile bool wifiGotIp = false;

static void printIp() {
  IPAddress ip = WiFi.localIP();
  Serial.println("==============================================");
  Serial.printf("[WIFI] Đã kết nối \"%s\"  RSSI %d dBm\n", WIFI_SSID, WiFi.RSSI());
  Serial.printf("[WIFI] IP được cấp: %s\n", ip.toString().c_str());
  Serial.printf("[WIFI] Server     : %s\n", SERVER_URL);
  bool inRange = ip.toString().startsWith(EXPECT_IP_PREFIX) &&
                 ip[3] >= EXPECT_IP_MIN && ip[3] <= EXPECT_IP_MAX;
  if (inRange) {
    Serial.printf("[WIFI] OK: IP nằm trong dải %s%d - %s%d\n",
                  EXPECT_IP_PREFIX, EXPECT_IP_MIN, EXPECT_IP_PREFIX, EXPECT_IP_MAX);
  } else {
    Serial.printf("[WIFI] CẢNH BÁO: IP ngoài dải %s%d - %s%d, kiểm tra lại mạng của Pi!\n",
                  EXPECT_IP_PREFIX, EXPECT_IP_MIN, EXPECT_IP_PREFIX, EXPECT_IP_MAX);
  }
  Serial.println("==============================================");
}

static void onWifiEvent(WiFiEvent_t event) {
  if (event == ARDUINO_EVENT_WIFI_STA_GOT_IP) wifiGotIp = true;   // in ở loop(), không in trong callback
}

static void wifiBegin() {
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(WIFI_HOSTNAME);
  WiFi.setSleep(false);              // tắt tiết kiệm điện để gửi ảnh nhanh, không trễ
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
}

static bool wifiUp() { return WiFi.status() == WL_CONNECTED; }

// Gọi mỗi vòng loop(). Không chặn: tự nối lại theo từng nấc.
static void wifiTick() {
  if (wifiGotIp) {
    wifiGotIp = false;
    printIp();
  }
  if (wifiUp()) {
    if (wifiLostAt) Serial.printf("[WIFI] Đã nối lại sau %lu ms\n", (unsigned long)since(wifiLostAt));
    wifiLostAt = 0;
    wifiRestarted = false;
    return;
  }
  if (wifiLostAt == 0) {
    wifiLostAt = millis();
    wifiLastTry = millis();
    Serial.println("[WIFI] Mất kết nối, đang thử nối lại...");
    return;
  }
  // Nấc 3: mất quá lâu mà nút đang rảnh -> khởi động lại cả ESP32
  if (since(wifiLostAt) > WIFI_REBOOT_MS && state == ST_IDLE) {
    Serial.println("[WIFI] Mất mạng quá 5 phút, khởi động lại ESP32");
    delay(200);
    ESP.restart();
  }
  // Nấc 2: tắt hẳn Wi-Fi rồi bật lại
  if (since(wifiLostAt) > WIFI_RESTART_MS && !wifiRestarted) {
    Serial.println("[WIFI] Tắt/bật lại Wi-Fi");
    WiFi.disconnect(true);
    delay(100);
    wifiBegin();
    wifiRestarted = true;
    wifiLastTry = millis();
    return;
  }
  // Nấc 1: gọi reconnect định kỳ
  if (since(wifiLastTry) > WIFI_RETRY_MS) {
    wifiLastTry = millis();
    Serial.println("[WIFI] reconnect()");
    WiFi.reconnect();
  }
}

// =================================================================== HTTP
static String urlEncode(const String &s) {
  String o;
  const char *hex = "0123456789ABCDEF";
  for (size_t i = 0; i < s.length(); i++) {
    char c = s[i];
    if (isalnum((unsigned char)c) || c == '-' || c == '_' || c == '.' || c == '~') o += c;
    else { o += '%'; o += hex[(c >> 4) & 0xF]; o += hex[c & 0xF]; }
  }
  return o;
}

// POST dạng form (application/x-www-form-urlencoded) - FastAPI Form(...) nhận được.
static int httpPostForm(const char *path, const String &form, String &resp, uint16_t timeoutMs) {
  if (!wifiUp()) return 0;
  WiFiClient client;
  HTTPClient http;
  http.setConnectTimeout(timeoutMs);
  http.setTimeout(timeoutMs);
  if (!http.begin(client, String(SERVER_URL) + path)) return 0;
  http.addHeader("Content-Type", "application/x-www-form-urlencoded");
  if (strlen(NODE_TOKEN)) http.addHeader("X-Node-Token", NODE_TOKEN);
  int code = http.POST(form);
  resp = code > 0 ? http.getString() : "";
  http.end();
  return code > 0 ? code : 0;       // 0 = không nối được / hết thời gian
}

static int httpGet(const String &pathAndQuery, String &resp, uint16_t timeoutMs) {
  if (!wifiUp()) return 0;
  WiFiClient client;
  HTTPClient http;
  http.setConnectTimeout(timeoutMs);
  http.setTimeout(timeoutMs);
  if (!http.begin(client, String(SERVER_URL) + pathAndQuery)) return 0;
  if (strlen(NODE_TOKEN)) http.addHeader("X-Node-Token", NODE_TOKEN);
  int code = http.GET();
  resp = code > 0 ? http.getString() : "";
  http.end();
  return code > 0 ? code : 0;
}

// --- heartbeat: báo còn sống + trạng thái hiện tại để web hiển thị
static uint32_t lastHeartbeat = 0;

static void sendHeartbeat() {
  lastHeartbeat = millis();
  if (!wifiUp()) return;
  String form = "device_id=" + urlEncode(DEVICE_ID) + "&gate=" + GATE +
                "&state=" + STATE_NAME[state] + "&rssi=" + String(WiFi.RSSI());
  String resp;
  int code = httpPostForm("/esp32/heartbeat", form, resp, 2000);
  if (code == 200) syncClock(resp);
  else Serial.printf("[HB] heartbeat lỗi, mã %d %s\n", code, resp.c_str());
}

static void heartbeatTick() {
  if (since(lastHeartbeat) >= HEARTBEAT_MS) sendHeartbeat();
}

// --- sự kiện cảm biến
static int sendEvent(const char *type, int retries) {
  String form = String("gate=") + GATE + "&type=" + type + "&device_id=" + urlEncode(DEVICE_ID);
  int code = 0;
  for (int n = 1; n <= retries; n++) {
    String resp;
    code = httpPostForm("/esp32/event", form, resp, 3000);
    Serial.printf("[EVT] %s -> %d %s\n", type, code, resp.c_str());
    if (code == 200 || code == 401 || code == 422) return code;   // 401/422: gửi lại cũng vô ích
    if (n < retries) delay(300 * n);
  }
  return code;
}

// --- hỏi trạng thái thanh chắn. Trả về: 1 = đang mở, 0 = đang hạ, -1 = không hỏi được
static int pollBarrier() {
  String resp;
  int code = httpGet(String("/esp32/command?device_id=") + urlEncode(DEVICE_ID), resp, 2000);
  if (code != 200) {
    Serial.printf("[CMD] /esp32/command lỗi, mã %d %s\n", code, resp.c_str());
    return -1;
  }
  syncClock(resp);
  bool open;
  if (!jsonBool(resp, "barrier_open", open)) return -1;
  return open ? 1 : 0;
}

// =================================================================== camera
struct Frame { uint8_t *buf; size_t len; };
static Frame frames[FRAMES_PER_PASS];
static int frameCount = 0;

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
    c.grab_mode = CAMERA_GRAB_LATEST;   // luôn lấy khung mới nhất, không lấy khung cũ trong hàng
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

static void freeFrames() {
  for (int i = 0; i < frameCount; i++) free(frames[i].buf);
  frameCount = 0;
}

// Chụp FRAMES_PER_PASS khung, chép ra bộ nhớ riêng rồi trả bộ đệm cho camera.
// Sắp xếp khung nặng nhất lên đầu: JPEG nặng hơn = nhiều chi tiết hơn = thường nét hơn
// (khung bị nhoè do xe đang chạy nén nhỏ hơn). Server đọc khung đầu trước.
static bool captureFrames() {
  freeFrames();
  camera_fb_t *fb = esp_camera_fb_get();          // bỏ khung đầu: có thể đã cũ
  if (fb) esp_camera_fb_return(fb);

  for (int i = 0; i < FRAMES_PER_PASS; i++) {
    if (i) delay(FRAME_GAP_MS);
    fb = esp_camera_fb_get();
    if (!fb) { Serial.println("[CAM] fb_get() lỗi"); continue; }
    uint8_t *copy = (uint8_t *)(psramFound() ? ps_malloc(fb->len) : malloc(fb->len));
    if (copy) {
      memcpy(copy, fb->buf, fb->len);
      frames[frameCount++] = { copy, fb->len };
    }
    esp_camera_fb_return(fb);
  }
  // sắp xếp giảm dần theo kích thước (chỉ 3 phần tử)
  for (int i = 0; i < frameCount; i++)
    for (int j = i + 1; j < frameCount; j++)
      if (frames[j].len > frames[i].len) { Frame t = frames[i]; frames[i] = frames[j]; frames[j] = t; }

  Serial.printf("[CAM] Chụp được %d khung:", frameCount);
  for (int i = 0; i < frameCount; i++) Serial.printf(" %u B", (unsigned)frames[i].len);
  Serial.println();
  return frameCount > 0;
}

// Ghép multipart/form-data: gate, device_id, ts và NHIỀU phần cùng tên "image".
static int postCaptureOnce(String &resp) {
  if (!wifiUp()) return 0;
  const String bnd = "----gvnode" + String((uint32_t)esp_random(), HEX);
  String head;
  head += "--" + bnd + "\r\nContent-Disposition: form-data; name=\"gate\"\r\n\r\n" GATE "\r\n";
  head += "--" + bnd + "\r\nContent-Disposition: form-data; name=\"device_id\"\r\n\r\n" DEVICE_ID "\r\n";
  if (timeKnown && passTs > 0)
    head += "--" + bnd + "\r\nContent-Disposition: form-data; name=\"ts\"\r\n\r\n" + String(passTs, 3) + "\r\n";

  String partHead[FRAMES_PER_PASS];
  size_t total = head.length();
  for (int i = 0; i < frameCount; i++) {
    partHead[i] = "--" + bnd + "\r\nContent-Disposition: form-data; name=\"image\"; filename=\"in_" +
                  String(i) + ".jpg\"\r\nContent-Type: image/jpeg\r\n\r\n";
    total += partHead[i].length() + frames[i].len + 2;   // +2 cho \r\n sau ảnh
  }
  const String tail = "--" + bnd + "--\r\n";
  total += tail.length();

  uint8_t *body = (uint8_t *)(psramFound() ? ps_malloc(total) : malloc(total));
  if (!body) { Serial.println("[NET] Hết bộ nhớ khi ghép ảnh"); return 0; }
  size_t p = 0;
  memcpy(body + p, head.c_str(), head.length()); p += head.length();
  for (int i = 0; i < frameCount; i++) {
    memcpy(body + p, partHead[i].c_str(), partHead[i].length()); p += partHead[i].length();
    memcpy(body + p, frames[i].buf, frames[i].len); p += frames[i].len;
    body[p++] = '\r'; body[p++] = '\n';
  }
  memcpy(body + p, tail.c_str(), tail.length()); p += tail.length();

  WiFiClient client;
  HTTPClient http;
  http.setConnectTimeout(HTTP_TIMEOUT_MS);
  http.setTimeout(HTTP_TIMEOUT_MS);
  int code = 0;
  if (http.begin(client, String(SERVER_URL) + "/esp32/capture")) {
    http.addHeader("Content-Type", "multipart/form-data; boundary=" + bnd);
    if (strlen(NODE_TOKEN)) http.addHeader("X-Node-Token", NODE_TOKEN);
    uint32_t t0 = millis();
    code = http.POST(body, p);
    resp = code > 0 ? http.getString() : "";
    Serial.printf("[NET] POST /esp32/capture %u B -> %d trong %lu ms\n",
                  (unsigned)p, code, (unsigned long)since(t0));
    http.end();
  }
  free(body);
  return code > 0 ? code : 0;
}

// Gửi ảnh, tự gửi lại tối đa CAPTURE_RETRIES lần (như sim_node.Node.capture).
// 200 = ảnh đã an toàn trên đĩa của Pi.  401/413/422 = lỗi cấu hình, gửi lại cũng vô ích.
static int postCapture() {
  int code = 0;
  for (int n = 1; n <= CAPTURE_RETRIES; n++) {
    String resp;
    code = postCaptureOnce(resp);
    if (code == 200) { Serial.printf("[NET] Server đã nhận ảnh: %s\n", resp.c_str()); return code; }
    if (code == 401 || code == 413 || code == 422) {
      Serial.printf("[NET] Server từ chối (%d): %s\n", code, resp.c_str());
      return code;
    }
    if (n < CAPTURE_RETRIES) {
      Serial.printf("[NET] Chưa có mã xác nhận (%d), gửi lại lần %d/%d\n", code, n + 1, CAPTURE_RETRIES);
      delay(500 * n);
    }
  }
  return code;
}

// =================================================================== cảm biến C1
// Lọc có vùng trễ + chống dội, giống LaneTracker ở nhánh C1/C2-logic:
//   chưa có xe -> có xe : khoảng cách <= C1_ENTER_CM liên tục C1_STABLE_MS
//   có xe -> hết xe     : khoảng cách >= C1_EXIT_CM  liên tục C1_CLEAR_MS
static bool c1Present = false;
static float c1Cm = 999;
static uint32_t c1Since = 0;        // thời điểm bắt đầu điều kiện đổi trạng thái
static bool c1Pending = false;
static uint32_t c1LastSample = 0;
static uint8_t c1Misses = 0;
static uint32_t c1ClearedAt = 0;    // lúc c1Present vừa hạ xuống false (dùng cho C2)

static float readUltrasonicCm() {
  digitalWrite(PIN_C1_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_C1_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_C1_TRIG, LOW);
  unsigned long us = pulseIn(PIN_C1_ECHO, HIGH, 25000);   // tối đa ~4 m
  if (us == 0) return -1;                                  // không có tiếng vọng
  return us * 0.0343f / 2.0f;
}

static void c1Tick() {
  if (since(c1LastSample) < C1_SAMPLE_MS) return;
  c1LastSample = millis();
  bool inZone, outZone;
#if C1_ULTRASONIC
  float cm = readUltrasonicCm();
  if (cm < 0) {                     // bỏ qua tối đa 3 lần mất tiếng vọng liên tiếp
    if (++c1Misses <= 3) return;
    cm = 999;
  } else {
    c1Misses = 0;
  }
  c1Cm = cm;
  inZone = cm <= C1_ENTER_CM;
  outZone = cm >= C1_EXIT_CM;
#else
  bool active = digitalRead(PIN_C1_DIGITAL) == LOW;        // IR NPN: có vật = mức thấp
  inZone = active;
  outZone = !active;
#endif
  bool wantChange = c1Present ? outZone : inZone;
  if (!wantChange) { c1Pending = false; return; }
  if (!c1Pending) { c1Pending = true; c1Since = millis(); return; }
  if (since(c1Since) >= (c1Present ? C1_CLEAR_MS : C1_STABLE_MS)) {
    c1Present = !c1Present;
    c1Pending = false;
    if (!c1Present) c1ClearedAt = millis();
    Serial.printf("[C1] %s (%.0f cm)\n", c1Present ? "CÓ XE" : "hết xe", c1Cm);
  }
}

// =================================================================== sự kiện C2
// MỖI LÀN CHỈ CÓ MỘT CẢM BIẾN (nhóm chốt 16/12/2026). Không có cảm biến thứ hai sau
// thanh chắn - vì cũng không còn thanh chắn nào. Nên "xe đã qua" được suy ra từ CHÍNH
// cảm biến HC-SR04 ở vạch dừng: xe còn đứng đó thì c1Present = true; xe đi khỏi thì
// c1Tick() hạ cờ xuống sau khi đã thấy trống liên tục C1_CLEAR_MS.
//
// c1Tick() đã lọc vùng trễ và chống dội sẵn, nên ở đây không lọc lại; chỉ chờ thêm
// C2_CLEAR_MS cho chắc là xe đi thật chứ không phải nhích lên rồi lùi lại.
static bool c2Armed = false;        // chỉ đếm khi Pi đã cho qua lượt này
static bool c2SawVehicle = false;
static bool c2Passed = false;       // một lần: xe đã rời vạch dừng

static void c2Tick() {
  if (!c2Armed) return;
  if (c1Present) { c2SawVehicle = true; return; }
  if (!c2SawVehicle) return;                       // chưa từng thấy xe thì chưa tính
  if (since(c1ClearedAt) < C2_CLEAR_MS) return;
  c2Passed = true;
  c2Armed = false;
  c2SawVehicle = false;
  Serial.println("[C2] Xe đã rời vạch dừng -> báo xe đã qua");
}

static void armC2() {
  c2Armed = true;
  c2SawVehicle = c1Present;         // lúc Pi cho qua, xe thường vẫn còn ở vạch dừng
  c2Passed = false;
}

// =================================================================== máy trạng thái
static void enterState(NodeState s) {
  if (s == state) return;
  Serial.printf("[STATE] %s -> %s\n", STATE_NAME[state], STATE_NAME[s]);
  state = s;
  stateSince = millis();
  lastPoll = 0;
  sendHeartbeat();                  // báo ngay để web cập nhật
}

static void stepStateMachine() {
  switch (state) {

  // ------------------------------------------------------------ chờ xe
  case ST_IDLE:
    if (c1Present) {
      passTs = timeKnown ? nowEpoch() : 0;
      captureRound = 0;
      barrierWasOpen = false;
      enterState(ST_DETECTED);
      sendEvent("C1_TRIGGER", 1);   // chỉ để ghi nhận, hỏng cũng không sao
    }
    break;

  // ------------------------------------------------------------ có xe, chuẩn bị chụp
  case ST_DETECTED: {
    if (!c1Present) { Serial.println("[PASS] Xe lùi ra trước khi chụp"); enterState(ST_IDLE); break; }
    if (!wifiUp()) break;            // mất mạng: đứng chờ, có mạng lại thì làm tiếp
    if (since(lastPoll) < POLL_MS) break;
    lastPoll = millis();
    // Chắn của lượt trước còn mở thì chưa chụp: nếu không, ở WAITING_SERVER sẽ tưởng
    // "chắn mở" là kết quả của lượt này.
    int b = pollBarrier();
    if (b == 1) {
      if (!barrierWasOpen) Serial.println("[PASS] Chắn của lượt trước chưa hạ, chờ...");
      barrierWasOpen = true;
      break;
    }
    if (b == 0) enterState(ST_CAPTURING);
    break;
  }

  // ------------------------------------------------------------ chụp + gửi
  case ST_CAPTURING: {
    captureRound++;
    if (!captureFrames()) { enterState(ST_ERROR_RETRY); break; }
    int code = postCapture();
    freeFrames();
    if (code == 200) enterState(ST_WAITING_SERVER);
    else enterState(ST_ERROR_RETRY);
    break;
  }

  // ------------------------------------------------------------ chờ Pi quyết định
  case ST_WAITING_SERVER: {
    if (since(stateSince) > DECISION_TIMEOUT_MS) {
      Serial.println("[PASS] Hết thời gian chờ mà chắn không mở -> HOLD (chờ người trực)");
      enterState(ST_HOLD);
      break;
    }
    if (since(lastPoll) < POLL_MS) break;
    lastPoll = millis();
    if (pollBarrier() == 1) {
      Serial.printf("[PASS] Pi đã MỞ chắn sau %lu ms\n", (unsigned long)since(stateSince));
      armC2();
      enterState(ST_GATE_OPEN);
    }
    break;
  }

  // ------------------------------------------------------------ giữ, chờ người trực
  case ST_HOLD: {
    if (!c1Present) {
      Serial.println("[PASS] Xe đã rời khỏi C1 khi đang HOLD (người trực từ chối / xe quay đầu)");
      enterState(ST_COOLDOWN);
      break;
    }
    if (since(lastPoll) < POLL_HOLD_MS) break;
    lastPoll = millis();
    if (pollBarrier() == 1) {
      Serial.println("[PASS] Người trực cho qua -> chắn MỞ");
      armC2();
      enterState(ST_GATE_OPEN);
    }
    break;
  }

  // ------------------------------------------------------------ chắn mở, chờ xe qua C2
  case ST_GATE_OPEN: {
    if (c2Passed) { c2Passed = false; c2Pending = true; c2LastTry = 0; }
    if (c2Pending && since(c2LastTry) >= 1000) {
      c2LastTry = millis();
      int code = sendEvent("C2_PASSED", EVENT_RETRIES);
      if (code == 200) { c2Pending = false; enterState(ST_GATE_CLOSING); break; }
      Serial.println("[PASS] Chưa báo được C2, Pi vẫn giữ chắn mở; thử lại sau 1 s");
      break;
    }
    // Không hạ theo đồng hồ. Chỉ theo dõi: nếu Pi tự hạ (C2 nối thẳng GPIO của Pi) thì xong lượt.
    if (since(lastPoll) < POLL_MS * 2) break;
    lastPoll = millis();
    if (pollBarrier() == 0) {
      Serial.println("[PASS] Pi đã hạ chắn (C2 đọc ở phía Pi)");
      c2Armed = false;
      enterState(ST_COOLDOWN);
    }
    break;
  }

  // ------------------------------------------------------------ chờ Pi hạ chắn
  case ST_GATE_CLOSING: {
    if (since(stateSince) > CLOSE_WAIT_MS) {
      Serial.println("[PASS] Pi chưa báo hạ xong, vẫn sang COOLDOWN");
      enterState(ST_COOLDOWN);
      break;
    }
    if (since(lastPoll) < POLL_MS) break;
    lastPoll = millis();
    if (pollBarrier() == 0) enterState(ST_COOLDOWN);
    break;
  }

  // ------------------------------------------------------------ nghỉ giữa hai lượt
  case ST_COOLDOWN:
    if (since(stateSince) >= COOLDOWN_MS && !c1Present) {
      Serial.println("[PASS] Xong lượt, sẵn sàng đón xe tiếp theo");
      enterState(ST_IDLE);
    }
    break;

  // ------------------------------------------------------------ gửi ảnh hỏng
  case ST_ERROR_RETRY:
    if (since(stateSince) < ERROR_BACKOFF_MS) break;
    if (!c1Present) { enterState(ST_IDLE); break; }
    if (captureRound < CAPTURE_ROUNDS) {
      if (!wifiUp()) break;          // chờ có mạng rồi mới chụp lại
      Serial.printf("[PASS] Chụp-gửi lại, vòng %d/%d\n", captureRound + 1, CAPTURE_ROUNDS);
      enterState(ST_CAPTURING);
    } else {
      Serial.println("[PASS] Gửi ảnh thất bại hết các vòng -> HOLD, người trực mở tay trên web");
      enterState(ST_HOLD);
    }
    break;
  }
}

// =================================================================== setup / loop
void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println();
  Serial.println("GATE VISION - nút làn CỔNG VÀO (" DEVICE_ID ", gate=" GATE ")");

#if C1_ULTRASONIC
  pinMode(PIN_C1_TRIG, OUTPUT);
  digitalWrite(PIN_C1_TRIG, LOW);
  pinMode(PIN_C1_ECHO, INPUT);
#else
  pinMode(PIN_C1_DIGITAL, INPUT_PULLUP);
#endif

  bool camOk = false;
  for (int i = 0; i < 3 && !camOk; i++) {
    camOk = cameraInit();
    if (!camOk) delay(1000);
  }
  if (!camOk) {
    Serial.println("[CAM] Không khởi tạo được camera, khởi động lại sau 3 s");
    delay(3000);
    ESP.restart();
  }

  WiFi.onEvent(onWifiEvent);
  wifiBegin();
  Serial.printf("[WIFI] Đang kết nối \"%s\"", WIFI_SSID);
  uint32_t t0 = millis();
  while (!wifiUp() && since(t0) < 15000) { delay(500); Serial.print("."); }
  Serial.println();
  if (!wifiUp()) Serial.println("[WIFI] Chưa kết nối được, sẽ tự thử lại trong lúc chạy");

  stateSince = millis();
  sendHeartbeat();
}

void loop() {
  wifiTick();
  c1Tick();
  c2Tick();
  heartbeatTick();
  stepStateMachine();
  delay(5);
}
