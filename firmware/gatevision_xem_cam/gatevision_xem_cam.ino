/**
 * gatevision_xem_cam - XEM CAMERA ESP32-S3-CAM TRÊN MÁY TÍNH
 *
 * Trả lời đúng một câu hỏi: CAMERA ĐANG CHIẾU VÀO ĐÂU, và đặt thế nào thì đọc
 * được biển số. Nạp sketch này, nối máy tính vào Wi-Fi của bo, mở trình duyệt
 * là thấy video trực tiếp.
 *
 * KHÔNG đụng gì tới gatevision_node_in / gatevision_node_out. Căn xong thì nạp
 * lại bản chính, nhớ chép mấy dòng #define ở nút "Chép cấu hình" sang config.h.
 *
 *   http://192.168.4.1        trang xem + các nút chỉnh
 *   http://192.168.4.1/jpg    chụp một tấm (chuột phải -> lưu về máy)
 *   http://192.168.4.1/cfg    mấy dòng #define để dán vào config.h nút làn
 *   http://192.168.4.1:81/stream   luồng MJPEG thô
 *
 * CÀI ĐẶT TRONG ARDUINO IDE (sai một mục là không chạy)
 *   Board            : ESP32S3 Dev Module
 *   PSRAM            : OPI PSRAM            <-- bắt buộc, bản N16R8 dùng PSRAM Octal
 *   Flash Size       : 16MB (128Mb)
 *   Partition Scheme : 16M Flash (3MB APP/9.9MB FATFS)
 *   USB CDC On Boot  : Enabled              <-- không bật thì Serial không in gì
 *
 * Nạp xong mà Serial im: nhấn giữ nút BOOT, nhấn nháy RESET, thả BOOT.
 */
#include <WiFi.h>
#include <esp_camera.h>
#include "esp_http_server.h"

#include "config.h"
#include "pins.h"

static httpd_handle_t uiServer = NULL;
static httpd_handle_t streamServer = NULL;

#define BOUNDARY "gvframe"
static const char *STREAM_TYPE = "multipart/x-mixed-replace;boundary=" BOUNDARY;

// ===================================================================== trang web
static const char PAGE[] PROGMEM = R"HTML(<!doctype html><html lang="vi"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>GATE VISION - xem camera</title>
<style>
 :root{--bg:#15171a;--pane:#1f2328;--btn:#2f3540;--btnh:#3c4350;--ink:#e9e6df;--mut:#9aa3ad}
 body{margin:0;background:var(--bg);color:var(--ink);font:15px system-ui,Segoe UI,sans-serif}
 header{padding:12px 16px;background:var(--pane);font-weight:600;
   display:flex;justify-content:space-between;align-items:center;gap:12px}
 header span{font-weight:400;color:var(--mut);font-size:13px}
 .wrap{padding:16px;max-width:1040px;margin:auto}
 .view{position:relative;line-height:0}
 img{width:100%;border-radius:10px;background:#000;display:block}
 .grid{position:absolute;inset:0;pointer-events:none;display:none}
 .grid.on{display:block}
 .grid i{position:absolute;background:rgba(255,255,255,.35)}
 .grid i.v{top:0;bottom:0;width:1px}.grid i.h{left:0;right:0;height:1px}
 .grid b{position:absolute;left:50%;top:50%;width:46px;height:46px;margin:-23px 0 0 -23px;
   border:1px solid rgba(255,80,80,.9);border-radius:50%}
 fieldset{border:1px solid #333a42;border-radius:10px;margin:14px 0 0;padding:10px 14px 14px}
 legend{color:var(--mut);font-size:13px;padding:0 6px}
 .row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
 button,a.btn{background:var(--btn);color:var(--ink);border:0;padding:9px 14px;border-radius:8px;
   font:inherit;cursor:pointer;text-decoration:none}
 button:hover,a.btn:hover{background:var(--btnh)}
 button.on{background:#2d6a4f}
 .tip{background:#22262c;border-left:4px solid #c8871b;padding:10px 14px;
   border-radius:0 8px 8px 0;line-height:1.55;margin-top:14px;font-size:14px}
 code,pre{background:#2f3540;border-radius:6px}
 code{padding:1px 6px}
 pre{padding:12px 14px;overflow:auto;font-size:13px;line-height:1.5;white-space:pre}
 #cfg{display:none;margin-top:14px}
</style>
<header>
  <div>GATE VISION &middot; xem camera ESP32-S3</div>
  <span id="st">dang noi...</span>
</header>
<div class="wrap">

 <div class="view">
  <img id="v" alt="video">
  <div class="grid" id="gr">
    <i class="v" style="left:33.3%"></i><i class="v" style="left:66.6%"></i>
    <i class="h" style="top:33.3%"></i><i class="h" style="top:66.6%"></i><b></b>
  </div>
 </div>

 <fieldset><legend>Độ phân giải</legend><div class="row">
  <button onclick="size('VGA')">640&times;480</button>
  <button onclick="size('SVGA')">800&times;600 &mdash; đúng firmware</button>
  <button onclick="size('XGA')">1024&times;768</button>
  <button onclick="size('UXGA')">1600&times;1200</button>
 </div></fieldset>

 <fieldset><legend>Hướng ảnh &mdash; AI không đọc được ảnh bị gương hoặc lộn ngược</legend>
 <div class="row">
  <button id="b_vflip"  onclick="tog('vflip')">Lật trên &harr; dưới</button>
  <button id="b_hmirror" onclick="tog('hmirror')">Lật trái &harr; phải (gương)</button>
  <button id="b_gr" onclick="grid()">Lưới căn khung</button>
 </div></fieldset>

 <fieldset><legend>Sáng tối</legend><div class="row">
  <button onclick="step('brightness',-1)">Tối hơn</button>
  <button onclick="step('brightness',1)">Sáng hơn</button>
  <button onclick="step('contrast',-1)">Giảm tương phản</button>
  <button onclick="step('contrast',1)">Tăng tương phản</button>
  <button onclick="step('ae_level',-1)">Bù sáng &minus;</button>
  <button onclick="step('ae_level',1)">Bù sáng +</button>
  <button onclick="lock(1)">Khoá phơi sáng</button>
  <button onclick="lock(0)">Tự động lại</button>
 </div></fieldset>

 <fieldset><legend>Lấy kết quả</legend><div class="row">
  <a class="btn" href="/jpg" target="_blank">Chụp một tấm</a>
  <button onclick="showCfg()">Chép cấu hình sang nút làn</button>
 </div>
 <div id="cfg"><pre id="cfgtxt"></pre></div>
 </fieldset>

 <div class="tip">
  <b>Căn thế nào là đạt:</b> đặt camera đúng khoảng cách thật tới vạch dừng
  (<code>0,4 &ndash; 1,0 m</code>), cho một biển số vào ô giữa của lưới, bấm
  <b>Chụp một tấm</b> rồi phóng to ảnh. <b>Chiều cao một ký tự phải trên 20 điểm
  ảnh</b> thì mô hình đọc ký tự mới đọc nổi &mdash; thấp hơn thì kéo camera lại gần.
  Chữ trên biển phải đọc xuôi, không bị gương.<br>
  Chỉnh xong bấm <b>Chép cấu hình</b>, dán mấy dòng đó vào <code>config.h</code> của
  <code>gatevision_node_in</code> và <code>gatevision_node_out</code>, rồi nạp lại bản chính.
 </div>
</div>

<script>
const S = {};
const q = (u) => fetch(u).then(r => r.text());

function streamUrl(){ return 'http://' + location.hostname + ':81/stream?t=' + Date.now(); }
function restart(){ document.getElementById('v').src = streamUrl(); }

function size(v){ q('/size?v=' + v).then(() => setTimeout(restart, 300)); }

function tog(name){
  S[name] = S[name] ? 0 : 1;
  document.getElementById('b_' + name).classList.toggle('on', !!S[name]);
  q('/ctl?var=' + name + '&val=' + S[name]);
}
function step(name, d){
  S[name] = Math.max(-2, Math.min(2, (S[name] || 0) + d));
  q('/ctl?var=' + name + '&val=' + S[name]);
  document.getElementById('st').textContent = name + ' = ' + S[name];
}
function lock(on){ q('/ctl?var=lock&val=' + on); }
function grid(){
  const g = document.getElementById('gr');
  g.classList.toggle('on');
  document.getElementById('b_gr').classList.toggle('on', g.classList.contains('on'));
}
function showCfg(){
  q('/cfg').then(t => {
    document.getElementById('cfgtxt').textContent = t;
    document.getElementById('cfg').style.display = 'block';
  });
}

// doc trang thai hien tai cua camera de nut bam khop voi thuc te
q('/state').then(t => {
  t.split('\n').forEach(l => {
    const [k, v] = l.split('=');
    if (k) S[k.trim()] = parseInt(v);
  });
  ['vflip','hmirror'].forEach(n => {
    const b = document.getElementById('b_' + n);
    if (b) b.classList.toggle('on', !!S[n]);
  });
  document.getElementById('st').textContent = 'san sang';
});

restart();
</script>
</html>)HTML";

// ===================================================================== tiện ích
static const char *frameName(framesize_t f) {
    switch (f) {
    case FRAMESIZE_VGA:  return "FRAMESIZE_VGA";
    case FRAMESIZE_SVGA: return "FRAMESIZE_SVGA";
    case FRAMESIZE_XGA:  return "FRAMESIZE_XGA";
    case FRAMESIZE_HD:   return "FRAMESIZE_HD";
    case FRAMESIZE_SXGA: return "FRAMESIZE_SXGA";
    case FRAMESIZE_UXGA: return "FRAMESIZE_UXGA";
    default:             return "FRAMESIZE_SVGA";
    }
}

// ===================================================================== handler
static esp_err_t index_handler(httpd_req_t *req) {
    httpd_resp_set_type(req, "text/html");
    return httpd_resp_send(req, PAGE, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t jpg_handler(httpd_req_t *req) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (!fb) return httpd_resp_send_500(req);
    httpd_resp_set_type(req, "image/jpeg");
    httpd_resp_set_hdr(req, "Content-Disposition", "inline; filename=gatevision.jpg");
    esp_err_t r = httpd_resp_send(req, (const char *)fb->buf, fb->len);
    Serial.printf("[chup] %u x %u, %u byte\n", fb->width, fb->height, (unsigned)fb->len);
    esp_camera_fb_return(fb);
    return r;
}

static esp_err_t stream_handler(httpd_req_t *req) {
    httpd_resp_set_type(req, STREAM_TYPE);
    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
    char head[96];
    uint32_t n = 0, t0 = millis();
    while (true) {
        camera_fb_t *fb = esp_camera_fb_get();
        if (!fb) break;
        int len = snprintf(head, sizeof(head),
                           "\r\n--" BOUNDARY "\r\nContent-Type: image/jpeg\r\n"
                           "Content-Length: %u\r\n\r\n", (unsigned)fb->len);
        esp_err_t ok = httpd_resp_send_chunk(req, head, len);
        if (ok == ESP_OK)
            ok = httpd_resp_send_chunk(req, (const char *)fb->buf, fb->len);
        esp_camera_fb_return(fb);
        if (ok != ESP_OK) break;            // trình duyệt đóng tab
        if (++n % 30 == 0) {
            Serial.printf("[stream] %.1f khung/giay\n", 30000.0 / (millis() - t0));
            t0 = millis();
        }
    }
    return ESP_OK;
}

static esp_err_t size_handler(httpd_req_t *req) {
    char q[48] = {0}, v[12] = {0};
    httpd_req_get_url_query_str(req, q, sizeof(q));
    httpd_query_key_value(q, "v", v, sizeof(v));
    framesize_t fs = FRAMESIZE_SVGA;
    if (!strcmp(v, "VGA")) fs = FRAMESIZE_VGA;
    else if (!strcmp(v, "XGA")) fs = FRAMESIZE_XGA;
    else if (!strcmp(v, "UXGA")) fs = FRAMESIZE_UXGA;
    sensor_t *s = esp_camera_sensor_get();
    if (s) s->set_framesize(s, fs);
    Serial.printf("[do phan giai] %s\n", v);
    return httpd_resp_send(req, "ok", 2);
}

static esp_err_t ctl_handler(httpd_req_t *req) {
    char q[64] = {0}, var[16] = {0}, val[12] = {0};
    httpd_req_get_url_query_str(req, q, sizeof(q));
    httpd_query_key_value(q, "var", var, sizeof(var));
    httpd_query_key_value(q, "val", val, sizeof(val));
    int v = atoi(val);
    sensor_t *s = esp_camera_sensor_get();
    if (!s) return httpd_resp_send_500(req);

    if      (!strcmp(var, "vflip"))      s->set_vflip(s, v);
    else if (!strcmp(var, "hmirror"))    s->set_hmirror(s, v);
    else if (!strcmp(var, "brightness")) s->set_brightness(s, v);
    else if (!strcmp(var, "contrast"))   s->set_contrast(s, v);
    else if (!strcmp(var, "ae_level"))   s->set_ae_level(s, v);
    else if (!strcmp(var, "quality"))    s->set_quality(s, v);
    else if (!strcmp(var, "lock")) {
        s->set_gain_ctrl(s, v ? 0 : 1);
        s->set_exposure_ctrl(s, v ? 0 : 1);
        s->set_whitebal(s, v ? 0 : 1);
        s->set_awb_gain(s, v ? 0 : 1);
    }
    Serial.printf("[chinh] %s = %d\n", var, v);
    return httpd_resp_send(req, "ok", 2);
}

// trạng thái hiện tại, để trang web bật sáng đúng các nút
static esp_err_t state_handler(httpd_req_t *req) {
    sensor_t *s = esp_camera_sensor_get();
    if (!s) return httpd_resp_send_500(req);
    char out[192];
    int n = snprintf(out, sizeof(out),
                     "vflip=%d\nhmirror=%d\nbrightness=%d\ncontrast=%d\nae_level=%d\nquality=%d\n",
                     s->status.vflip, s->status.hmirror, s->status.brightness,
                     s->status.contrast, s->status.ae_level, s->status.quality);
    httpd_resp_set_type(req, "text/plain");
    return httpd_resp_send(req, out, n);
}

// mấy dòng #define để dán thẳng vào config.h của nút làn
static esp_err_t cfg_handler(httpd_req_t *req) {
    sensor_t *s = esp_camera_sensor_get();
    if (!s) return httpd_resp_send_500(req);
    char out[512];
    int n = snprintf(out, sizeof(out),
        "// Chep vao config.h cua gatevision_node_in VA gatevision_node_out\n"
        "#define CAM_FRAMESIZE        %s\n"
        "#define CAM_JPEG_QUALITY     %d\n"
        "#define CAM_VFLIP            %d\n"
        "#define CAM_HMIRROR          %d\n"
        "#define CAM_BRIGHTNESS       %d\n"
        "#define CAM_CONTRAST         %d\n"
        "#define CAM_AE_LEVEL         %d\n",
        frameName((framesize_t)s->status.framesize), s->status.quality,
        s->status.vflip, s->status.hmirror, s->status.brightness,
        s->status.contrast, s->status.ae_level);
    httpd_resp_set_type(req, "text/plain; charset=utf-8");
    return httpd_resp_send(req, out, n);
}

// ===================================================================== server
static void startServers() {
    httpd_config_t a = HTTPD_DEFAULT_CONFIG();
    a.server_port = PORT_UI;
    a.ctrl_port = 32768;
    a.max_uri_handlers = 10;
    a.stack_size = 8192;
    if (httpd_start(&uiServer, &a) == ESP_OK) {
        httpd_uri_t u;
        u = {"/",      HTTP_GET, index_handler, NULL}; httpd_register_uri_handler(uiServer, &u);
        u = {"/jpg",   HTTP_GET, jpg_handler,   NULL}; httpd_register_uri_handler(uiServer, &u);
        u = {"/size",  HTTP_GET, size_handler,  NULL}; httpd_register_uri_handler(uiServer, &u);
        u = {"/ctl",   HTTP_GET, ctl_handler,   NULL}; httpd_register_uri_handler(uiServer, &u);
        u = {"/state", HTTP_GET, state_handler, NULL}; httpd_register_uri_handler(uiServer, &u);
        u = {"/cfg",   HTTP_GET, cfg_handler,   NULL}; httpd_register_uri_handler(uiServer, &u);
    } else {
        Serial.println("[LOI] khong mo duoc trang web");
    }

    // Luồng video chạy ở server RIÊNG, cổng 81. Nếu để chung một server thì lúc đang
    // phát video nó bận vòng lặp, bấm nút nào cũng đứng im cho tới khi đóng tab.
    httpd_config_t b = HTTPD_DEFAULT_CONFIG();
    b.server_port = PORT_STREAM;
    b.ctrl_port = 32769;
    b.max_uri_handlers = 2;
    b.stack_size = 8192;
    if (httpd_start(&streamServer, &b) == ESP_OK) {
        httpd_uri_t u = {"/stream", HTTP_GET, stream_handler, NULL};
        httpd_register_uri_handler(streamServer, &u);
    } else {
        Serial.println("[LOI] khong mo duoc luong video");
    }
}

// ===================================================================== setup
static bool cameraInit() {
    camera_config_t c = {};
    c.ledc_channel = LEDC_CHANNEL_0;
    c.ledc_timer   = LEDC_TIMER_0;
    c.pin_d0 = Y2_GPIO_NUM;  c.pin_d1 = Y3_GPIO_NUM;
    c.pin_d2 = Y4_GPIO_NUM;  c.pin_d3 = Y5_GPIO_NUM;
    c.pin_d4 = Y6_GPIO_NUM;  c.pin_d5 = Y7_GPIO_NUM;
    c.pin_d6 = Y8_GPIO_NUM;  c.pin_d7 = Y9_GPIO_NUM;
    c.pin_xclk = XCLK_GPIO_NUM;     c.pin_pclk  = PCLK_GPIO_NUM;
    c.pin_vsync = VSYNC_GPIO_NUM;   c.pin_href  = HREF_GPIO_NUM;
    c.pin_sccb_sda = SIOD_GPIO_NUM; c.pin_sccb_scl = SIOC_GPIO_NUM;
    c.pin_pwdn = PWDN_GPIO_NUM;     c.pin_reset = RESET_GPIO_NUM;
    c.xclk_freq_hz = 20000000;
    c.pixel_format = PIXFORMAT_JPEG;
    c.frame_size   = CAM_FRAMESIZE;
    c.jpeg_quality = CAM_JPEG_QUALITY;
    c.fb_count     = 1;
    c.fb_location  = CAMERA_FB_IN_PSRAM;
    c.grab_mode    = CAMERA_GRAB_WHEN_EMPTY;

    if (psramFound()) {
        Serial.println("[ok] tim thay PSRAM");
        c.fb_count  = 2;
        c.grab_mode = CAMERA_GRAB_LATEST;
    } else {
        Serial.println("[CANH BAO] KHONG thay PSRAM!");
        Serial.println("           Trong Arduino IDE: Tools -> PSRAM -> OPI PSRAM, roi nap lai.");
        Serial.println("           Tam ha xuong VGA de chay duoc.");
        c.frame_size  = FRAMESIZE_VGA;
        c.jpeg_quality = 14;
        c.fb_location = CAMERA_FB_IN_DRAM;
    }

    esp_err_t err = esp_camera_init(&c);
    if (err != ESP_OK) {
        Serial.printf("[LOI] khong khoi tao duoc camera: 0x%x\n", err);
        Serial.println("      -> sai so do chan, thieu nguon, hoac cap camera chua cam chat");
        return false;
    }

    sensor_t *s = esp_camera_sensor_get();
    if (s) {
        s->set_vflip(s, CAM_VFLIP);
        s->set_hmirror(s, CAM_HMIRROR);
        s->set_brightness(s, CAM_BRIGHTNESS);
        s->set_contrast(s, CAM_CONTRAST);
        s->set_ae_level(s, CAM_AE_LEVEL);
        s->set_whitebal(s, 1);
        s->set_awb_gain(s, 1);
        s->set_exposure_ctrl(s, 1);
        s->set_aec2(s, 1);
        s->set_gain_ctrl(s, 1);
        s->set_lenc(s, 1);
    }
    // bỏ vài khung đầu cho camera cân sáng xong
    for (int i = 0; i < 8; i++) {
        camera_fb_t *fb = esp_camera_fb_get();
        if (fb) esp_camera_fb_return(fb);
    }
    Serial.println("[ok] camera da chay");
    return true;
}

void setup() {
    Serial.begin(115200);
    delay(1200);
    Serial.println("\n\n=== GATE VISION - xem camera ===");

    if (!cameraInit()) {
        Serial.println("Dung lai. Sua xong thi nhan nut RESET tren bo.");
        while (true) delay(1000);
    }

#if AP_MODE
    WiFi.mode(WIFI_AP);
    WiFi.softAP(AP_SSID, AP_PASS);
    delay(300);
    Serial.println("----------------------------------------------------------");
    Serial.printf("  1. Tren may tinh, noi vao Wi-Fi:  %s   (mat khau %s)\n", AP_SSID, AP_PASS);
    Serial.printf("  2. Mo trinh duyet vao:            http://%s\n",
                  WiFi.softAPIP().toString().c_str());
    Serial.println("----------------------------------------------------------");
#else
    WiFi.mode(WIFI_STA);
    WiFi.begin(STA_SSID, STA_PASS);
    Serial.printf("[wifi] dang noi toi %s", STA_SSID);
    for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) { delay(500); Serial.print("."); }
    Serial.println();
    if (WiFi.status() == WL_CONNECTED) {
        Serial.println("----------------------------------------------------------");
        Serial.printf("  May tinh phai cung mang %s, roi mo:  http://%s\n",
                      STA_SSID, WiFi.localIP().toString().c_str());
        Serial.println("----------------------------------------------------------");
    } else {
        Serial.println("[wifi] khong noi duoc - kiem tra ten mang (chi 2,4 GHz) va mat khau");
        Serial.println("       hoac dat AP_MODE 1 trong config.h de bo tu phat Wi-Fi");
    }
#endif

    startServers();
    Serial.println("[ok] san sang");
}

void loop() {
    delay(1000);
}
