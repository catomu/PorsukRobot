#include <Arduino.h>
#include <WiFi.h>

#include "camera_module.h"
#include "config.h"
#include "robot_state.h"
#include "secrets.h"
#include "ws_protocol.h"

namespace {

CameraModule g_camera;
RobotState   g_state;
WsProtocol   g_ws;

uint32_t g_lastFrameMs     = 0;
uint32_t g_lastTelemetryMs = 0;
uint32_t g_lastLogMs       = 0;

uint32_t g_fpsWindowStartMs = 0;
uint32_t g_fpsWindowFrames  = 0;
float    g_currentFps       = 0.0f;

bool connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // Dusuk gecikmeli WebSocket ve MJPEG akisi icin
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
  Serial.println("======================================================");
  Serial.println(" PorsukRobot - Yazilim Adim 1: WebSocket Robot Node   ");
  Serial.println("======================================================");

  if (!g_camera.begin()) {
    Serial.println("[KRITIK HATA] Kamera veya PSRAM baslatilamadi. Sistem durduruldu.");
    while (true) {
      delay(1000);
    }
  }

  g_state.begin();

  if (!connectWifi()) {
    Serial.println("[HATA] Wi-Fi basarisiz, 5 sn sonra yeniden baslatiliyor...");
    delay(5000);
    ESP.restart();
  }

  g_ws.begin(&g_state);
  g_fpsWindowStartMs = millis();
}

void loop() {
  uint32_t now = millis();

  if (WiFi.status() != WL_CONNECTED) {
    g_state.emergencyStop("Wi-Fi baglantisi koptu");
    Serial.println("[WIFI] Baglanti koptu, yeniden baglaniliyor...");
    WiFi.reconnect();
    delay(2000);
    return;
  }

  // 1) WebSocket olaylarini ve yerel fail-safe zaman asimini isle
  g_ws.loop();
  g_state.update(now);

  // 2) Dengeli FPS (FRAME_INTERVAL_MS) ile ikili JPEG karesi gonder
  if (g_ws.isConnected() && (now - g_lastFrameMs) >= RobotConfig::FRAME_INTERVAL_MS) {
    g_lastFrameMs = now;
    camera_fb_t* fb = g_camera.capture();
    if (fb) {
      if (g_ws.sendFrame(fb->buf, fb->len)) {
        g_fpsWindowFrames++;
      }
      g_camera.release(fb);
    }
  }

  // 1 saniyelik pencere FPS hesabi
  if ((now - g_fpsWindowStartMs) >= 1000UL) {
    g_currentFps = (g_fpsWindowFrames * 1000.0f) / static_cast<float>(now - g_fpsWindowStartMs);
    g_fpsWindowFrames = 0;
    g_fpsWindowStartMs = now;
  }

  // 3) Periyodik JSON telemetri gonder
  if (g_ws.isConnected() && (now - g_lastTelemetryMs) >= RobotConfig::TELEMETRY_INTERVAL_MS) {
    g_lastTelemetryMs = now;
    g_ws.sendTelemetry(g_currentFps);
  }

  // 4) Periyodik Serial durum ozeti
  if ((now - g_lastLogMs) >= RobotConfig::STATUS_LOG_INTERVAL_MS) {
    g_lastLogMs = now;
    Serial.printf("[DURUM] WS=%s | RSSI=%d dBm | FPS=%.1f | Pan=%d Tilt=%d | Bos PSRAM=%.2f MB\n",
                  g_ws.isConnected() ? "BAGLI" : "BEKLIYOR",
                  WiFi.RSSI(),
                  static_cast<double>(g_currentFps),
                  g_state.panAngle(),
                  g_state.tiltAngle(),
                  ESP.getFreePsram() / 1048576.0f);
  }
}
