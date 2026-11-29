#include <Arduino.h>
#include <WiFi.h>
#include "esp_camera.h"
#include "esp_http_server.h"

#include "pins.h"
#include "secrets.h"

namespace {

constexpr const char* STREAM_CONTENT_TYPE = "multipart/x-mixed-replace;boundary=porsukframe";
constexpr const char* STREAM_BOUNDARY     = "\r\n--porsukframe\r\n";
constexpr const char* STREAM_PART         = "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n";

httpd_handle_t g_webServer    = nullptr;
httpd_handle_t g_streamServer = nullptr;

volatile float    g_streamFps       = 0.0f;
volatile uint32_t g_totalFrames     = 0;
volatile size_t   g_lastFrameBytes  = 0;
volatile bool     g_streamConnected = false;

uint16_t g_sensorPid = 0;

constexpr const char INDEX_HTML[] PROGMEM = R"HTML(<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>PorsukRobot - Adim 2 Kamera Testi</title>
  <style>
    body { font-family: system-ui, sans-serif; background: #111827; color: #f3f4f6; margin: 0; padding: 20px; text-align: center; }
    .card { max-width: 520px; margin: 0 auto; background: #1f2937; border-radius: 12px; padding: 18px; box-shadow: 0 8px 24px rgba(0,0,0,.35); }
    h1 { font-size: 1.2rem; margin: 0 0 12px; color: #60a5fa; }
    img { width: 100%; max-width: 480px; aspect-ratio: 4 / 3; object-fit: contain; background: #000; border-radius: 8px; border: 1px solid #374151; }
    .stats { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; margin-top: 14px; text-align: left; font-size: 0.9rem; }
    .stat { background: #111827; padding: 8px 10px; border-radius: 8px; }
    .label { color: #9ca3af; font-size: 0.75rem; display: block; }
    .val { font-weight: 600; color: #e5e7eb; }
    .ok { color: #34d399; }
  </style>
</head>
<body>
  <div class="card">
    <h1>PorsukRobot — OV2640 (320x240 QVGA) Testi</h1>
    <img id="stream" alt="Canli kamera akisi">
    <div class="stats">
      <div class="stat"><span class="label">PSRAM (Toplam / Bos)</span><span id="psram" class="val ok">...</span></div>
      <div class="stat"><span class="label">Canli FPS / Kare Boyutu</span><span id="fps" class="val">...</span></div>
      <div class="stat"><span class="label">Wi-Fi RSSI</span><span id="rssi" class="val">...</span></div>
      <div class="stat"><span class="label">Sensor / Cozunurluk</span><span id="sensor" class="val">...</span></div>
    </div>
  </div>
  <script>
    document.getElementById('stream').src = `http://${window.location.hostname}:81/stream`;
    async function pollStatus() {
      try {
        const r = await fetch('/status');
        const d = await r.json();
        document.getElementById('psram').textContent = `${(d.psram_total / 1048576).toFixed(2)} MB / ${(d.psram_free / 1048576).toFixed(2)} MB`;
        document.getElementById('fps').textContent = `${d.fps.toFixed(1)} FPS / ${(d.frame_bytes / 1024).toFixed(1)} KB`;
        document.getElementById('rssi').textContent = `${d.rssi} dBm`;
        document.getElementById('sensor').textContent = `0x${d.sensor_pid.toString(16).toUpperCase()} / 320x240`;
      } catch (e) {}
    }
    pollStatus();
    setInterval(pollStatus, 1000);
  </script>
</body>
</html>)HTML";

esp_err_t indexHandler(httpd_req_t* req) {
  httpd_resp_set_type(req, "text/html; charset=utf-8");
  return httpd_resp_send(req, INDEX_HTML, HTTPD_RESP_USE_STRLEN);
}

esp_err_t statusHandler(httpd_req_t* req) {
  char json[256];
  int len = snprintf(
      json,
      sizeof(json),
      "{\"psram_ok\":%s,\"psram_total\":%u,\"psram_free\":%u,"
      "\"fps\":%.2f,\"frames\":%u,\"frame_bytes\":%u,"
      "\"rssi\":%d,\"sensor_pid\":%u,\"uptime_s\":%lu}",
      psramFound() ? "true" : "false",
      static_cast<unsigned>(ESP.getPsramSize()),
      static_cast<unsigned>(ESP.getFreePsram()),
      static_cast<double>(g_streamFps),
      static_cast<unsigned>(g_totalFrames),
      static_cast<unsigned>(g_lastFrameBytes),
      WiFi.RSSI(),
      static_cast<unsigned>(g_sensorPid),
      static_cast<unsigned long>(millis() / 1000UL));

  httpd_resp_set_type(req, "application/json");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  return httpd_resp_send(req, json, len);
}

esp_err_t streamHandler(httpd_req_t* req) {
  esp_err_t res = httpd_resp_set_type(req, STREAM_CONTENT_TYPE);
  if (res != ESP_OK) {
    return res;
  }
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  httpd_resp_set_hdr(req, "Cache-Control", "no-store");

  g_streamConnected = true;
  uint32_t windowFrames = 0;
  uint32_t windowStartMs = millis();
  char partHeader[96];

  while (true) {
    camera_fb_t* fb = esp_camera_fb_get();
    if (!fb) {
      Serial.println("[CAM] Kare yakalama hatasi (esp_camera_fb_get == NULL)");
      res = ESP_FAIL;
      break;
    }

    g_lastFrameBytes = fb->len;
    g_totalFrames++;
    windowFrames++;

    int headerLen = snprintf(partHeader, sizeof(partHeader), STREAM_PART, static_cast<unsigned>(fb->len));
    res = httpd_resp_send_chunk(req, STREAM_BOUNDARY, strlen(STREAM_BOUNDARY));
    if (res == ESP_OK) {
      res = httpd_resp_send_chunk(req, partHeader, headerLen);
    }
    if (res == ESP_OK) {
      res = httpd_resp_send_chunk(req, reinterpret_cast<const char*>(fb->buf), fb->len);
    }

    esp_camera_fb_return(fb);

    if (res != ESP_OK) {
      break;
    }

    uint32_t now = millis();
    if (now - windowStartMs >= 1000UL) {
      g_streamFps = (windowFrames * 1000.0f) / static_cast<float>(now - windowStartMs);
      windowFrames = 0;
      windowStartMs = now;
    }
  }

  g_streamConnected = false;
  g_streamFps = 0.0f;
  return res;
}

bool initCamera() {
  camera_config_t config = {};
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer   = LEDC_TIMER_0;
  config.pin_d0       = Pins::CAM_Y2;
  config.pin_d1       = Pins::CAM_Y3;
  config.pin_d2       = Pins::CAM_Y4;
  config.pin_d3       = Pins::CAM_Y5;
  config.pin_d4       = Pins::CAM_Y6;
  config.pin_d5       = Pins::CAM_Y7;
  config.pin_d6       = Pins::CAM_Y8;
  config.pin_d7       = Pins::CAM_Y9;
  config.pin_xclk     = Pins::CAM_XCLK;
  config.pin_pclk     = Pins::CAM_PCLK;
  config.pin_vsync    = Pins::CAM_VSYNC;
  config.pin_href     = Pins::CAM_HREF;
  config.pin_sccb_sda = Pins::CAM_SIOD;
  config.pin_sccb_scl = Pins::CAM_SIOC;
  config.pin_pwdn     = Pins::CAM_PWDN;
  config.pin_reset    = Pins::CAM_RESET;

  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size   = FRAMESIZE_QVGA;  // 320x240
  config.jpeg_quality = 12;
  config.fb_count     = 2;
  config.fb_location  = CAMERA_FB_IN_PSRAM;
  config.grab_mode    = CAMERA_GRAB_LATEST;

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("[HATA] esp_camera_init basarisiz: 0x%x\n", static_cast<unsigned>(err));
    return false;
  }

  sensor_t* sensor = esp_camera_sensor_get();
  if (sensor) {
    g_sensorPid = sensor->id.PID;
    Serial.printf("[CAM] Sensor algilandi, PID=0x%02X (OV2640=0x26), Cozunurluk=320x240 (QVGA)\n", g_sensorPid);
  }

  // Tek test karesi yakalayip donanim yolunu dogrula
  camera_fb_t* testFb = esp_camera_fb_get();
  if (!testFb) {
    Serial.println("[HATA] Ilk test karesi yakalanamadi!");
    return false;
  }
  Serial.printf("[CAM] Ilk test karesi OK: %u bayt (%dx%d)\n",
                static_cast<unsigned>(testFb->len),
                testFb->width,
                testFb->height);
  esp_camera_fb_return(testFb);
  return true;
}

bool startHttpServers() {
  httpd_config_t webCfg = HTTPD_DEFAULT_CONFIG();
  webCfg.server_port    = 80;
  webCfg.ctrl_port      = 32768;

  if (httpd_start(&g_webServer, &webCfg) != ESP_OK) {
    Serial.println("[HATA] Port 80 web sunucusu baslatilamadi");
    return false;
  }

  httpd_uri_t indexUri = {"/", HTTP_GET, indexHandler, nullptr};
  httpd_uri_t statusUri = {"/status", HTTP_GET, statusHandler, nullptr};
  httpd_register_uri_handler(g_webServer, &indexUri);
  httpd_register_uri_handler(g_webServer, &statusUri);

  httpd_config_t streamCfg = HTTPD_DEFAULT_CONFIG();
  streamCfg.server_port    = 81;
  streamCfg.ctrl_port      = 32769;

  if (httpd_start(&g_streamServer, &streamCfg) != ESP_OK) {
    Serial.println("[HATA] Port 81 MJPEG akis sunucusu baslatilamadi");
    return false;
  }

  httpd_uri_t streamUri = {"/stream", HTTP_GET, streamHandler, nullptr};
  httpd_register_uri_handler(g_streamServer, &streamUri);
  return true;
}

bool connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // Dusuk gecikmeli MJPEG akisi icin modem uykusunu kapat
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  Serial.printf("[WIFI] '%s' agina baglaniliyor", WIFI_SSID);
  uint32_t startMs = millis();
  while (WiFi.status() != WL_CONNECTED && (millis() - startMs) < 20000UL) {
    delay(500);
    Serial.print('.');
  }
  Serial.println();

  if (WiFi.status() != WL_CONNECTED) {
    Serial.printf("[HATA] Wi-Fi baglantisi kurulamadi (status=%d)\n", static_cast<int>(WiFi.status()));
    return false;
  }

  Serial.printf("[WIFI] Baglandi! IP: %s | RSSI: %d dBm\n",
                WiFi.localIP().toString().c_str(),
                WiFi.RSSI());
  return true;
}

}  // namespace

void setup() {
  Serial.begin(115200);
  delay(600);

  Serial.println();
  Serial.println("====================================================");
  Serial.println(" PorsukRobot - Adim 2: OPI PSRAM + OV2640 QVGA Test ");
  Serial.println("====================================================");

  if (!psramFound()) {
    Serial.println("[KRITIK HATA] OPI PSRAM algilanamadi! platformio.ini ayarlarini kontrol edin.");
    while (true) {
      delay(1000);
    }
  }

  Serial.printf("[PSRAM] OK: Toplam = %u bayt (%.2f MB) | Bos = %u bayt (%.2f MB)\n",
                static_cast<unsigned>(ESP.getPsramSize()),
                ESP.getPsramSize() / 1048576.0f,
                static_cast<unsigned>(ESP.getFreePsram()),
                ESP.getFreePsram() / 1048576.0f);

  if (!initCamera()) {
    Serial.println("[KRITIK HATA] Kamera baslatilamadi! FPC serit kablo baglantisini kontrol edin.");
    while (true) {
      delay(1000);
    }
  }

  if (!connectWifi()) {
    Serial.println("[HATA] Wi-Fi basarisiz. 5 saniye icinde yeniden baslatiliyor...");
    delay(5000);
    ESP.restart();
  }

  if (!startHttpServers()) {
    Serial.println("[KRITIK HATA] HTTP sunuculari baslatilamadi.");
    while (true) {
      delay(1000);
    }
  }

  Serial.println("----------------------------------------------------");
  Serial.printf(" Tarayicida ac:  http://%s/\n", WiFi.localIP().toString().c_str());
  Serial.printf(" Ham MJPEG akis: http://%s:81/stream\n", WiFi.localIP().toString().c_str());
  Serial.println("----------------------------------------------------");
}

void loop() {
  static uint32_t lastLogMs = 0;

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WIFI] Baglanti koptu, yeniden baglaniliyor...");
    WiFi.reconnect();
    delay(3000);
    return;
  }

  uint32_t now = millis();
  if (now - lastLogMs >= 5000UL) {
    lastLogMs = now;
    Serial.printf("[DURUM] IP=%s | RSSI=%d dBm | Akis=%s | FPS=%.1f | Bos PSRAM=%.2f MB\n",
                  WiFi.localIP().toString().c_str(),
                  WiFi.RSSI(),
                  g_streamConnected ? "AKTIF" : "BEKLEMEDE",
                  static_cast<double>(g_streamFps),
                  ESP.getFreePsram() / 1048576.0f);
  }

  delay(50);
}
