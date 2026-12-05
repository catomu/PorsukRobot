#include <Arduino.h>
#include <WiFi.h>

#include "camera_module.h"
#include "config.h"
#include "robot_state.h"
#include "secrets.h"
#include "softap_server.h"
#include "ws_protocol.h"

namespace {

CameraModule g_camera;
RobotState   g_state;
WsProtocol   g_ws;
SoftApServer g_softAp;

bool     g_softApMode       = false;
uint32_t g_lastFrameMs      = 0;
uint32_t g_lastTelemetryMs  = 0;
uint32_t g_lastLogMs        = 0;
uint32_t g_lastWifiRetryMs  = 0;

uint32_t g_fpsWindowStartMs = 0;
uint32_t g_fpsWindowFrames  = 0;
float    g_currentFps       = 0.0f;

bool connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // Dusuk gecikmeli WebSocket ve MJPEG akisi icin
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  Serial.printf("[WIFI] '%s' agina baglaniliyor (en fazla %lu sn)",
                WIFI_SSID,
                static_cast<unsigned long>(RobotConfig::WIFI_CONNECT_TIMEOUT_MS / 1000UL));
  uint32_t startMs = millis();
  while (WiFi.status() != WL_CONNECTED &&
         (millis() - startMs) < RobotConfig::WIFI_CONNECT_TIMEOUT_MS) {
    delay(400);
    Serial.print('.');
  }
  Serial.println();

  if (WiFi.status() != WL_CONNECTED) {
    Serial.printf("[WIFI] Baglanamadi (status=%d) -> Mod 0 SoftAP'a geciliyor.\n",
                  static_cast<int>(WiFi.status()));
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

  pinMode(0, INPUT_PULLUP);  // Acilista BOOT (GPIO 0) tusuna basiliysa direkt Mod 0 SoftAP

  Serial.println();
  Serial.println("======================================================");
  Serial.println(" PorsukRobot (ROB-24) - Adim 5 Tam Donanim Firmware   ");
  Serial.println("======================================================");

  // 1) Kamera once baslatilir (LEDC_TIMER_0 / CHANNEL_0)
  if (!g_camera.begin()) {
    Serial.println("[KRITIK HATA] Kamera veya OPI PSRAM baslatilamadi. Sistem durduruldu.");
    while (true) {
      delay(1000);
    }
  }

  // 2) Motor (Timer 1), Servo (Timer 2), ISR Ultrasonik ve ADC1 baslatilir
  g_state.begin();

  // 3) BOOT tusu basiliysa veya ev Wi-Fi yoksa -> Mod 0 (SoftAP 192.168.4.1)
  bool forceSoftAp = (digitalRead(0) == LOW);
  if (forceSoftAp) {
    Serial.println("[MOD 0] BOOT tusu algilandi -> Direkt SoftAP modu baslatiliyor.");
  }

  if (forceSoftAp || !connectWifi()) {
    g_softApMode = g_softAp.begin(&g_camera, &g_state);
    if (!g_softApMode) {
      Serial.println("[HATA] SoftAP baslatilamadi, 5 sn sonra yeniden baslatiliyor...");
      delay(5000);
      ESP.restart();
    }
  } else {
    g_ws.begin(&g_state);
  }

  g_fpsWindowStartMs = millis();
}

void loop() {
  uint32_t now = millis();

  // Mod 0 (SoftAP) aktifken: HTTP port 80/81 arka planda calisir, burada guvenlik + sensor + rampa doner
  if (g_softApMode) {
    g_state.update(now);

    if ((now - g_lastLogMs) >= RobotConfig::STATUS_LOG_INTERVAL_MS) {
      g_lastLogMs = now;
      Serial.printf("[MOD 0] AP=%s | Ist=%u | Pil=%.2fV (sarj=%d) | US(FL=%.1f FR=%.1f R=%.1f) | Fren=%d\n",
                    WiFi.softAPIP().toString().c_str(),
                    static_cast<unsigned>(WiFi.softAPgetStationNum()),
                    static_cast<double>(g_state.batteryVoltage()),
                    g_state.isCharging() ? 1 : 0,
                    static_cast<double>(g_state.distFL()),
                    static_cast<double>(g_state.distFR()),
                    static_cast<double>(g_state.distRear()),
                    g_state.brakeActive() ? 1 : 0);
    }
    delay(2);
    return;
  }

  // Mod 1 / Mod 2 (Ev Wi-Fi + WebSocket): Wi-Fi koptuysa motorlari aninda durdur, yeniden baglan
  if (WiFi.status() != WL_CONNECTED) {
    g_state.emergencyStop("Wi-Fi baglantisi koptu");
    g_state.update(now);
    if ((now - g_lastWifiRetryMs) >= 3000UL) {
      g_lastWifiRetryMs = now;
      Serial.println("[WIFI] Baglanti koptu, yeniden baglaniliyor...");
      WiFi.reconnect();
    }
    delay(5);
    return;
  }

  // 1) WebSocket olaylari + sensorler + yerel fren + rampa + 800 ms fail-safe
  g_ws.loop();
  g_state.update(now);

  // 2) Talep Uzerine Yayin (On-Demand Streaming): streamEnabled aciksa dengeli FPS ile gonder
  if (g_ws.isConnected() && g_state.streamEnabled() &&
      (now - g_lastFrameMs) >= RobotConfig::FRAME_INTERVAL_MS) {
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

  // 3) Periyodik JSON telemetri gonder (gercek HC-SR04 + ADC1 + servo + fren)
  if (g_ws.isConnected() && (now - g_lastTelemetryMs) >= RobotConfig::TELEMETRY_INTERVAL_MS) {
    g_lastTelemetryMs = now;
    g_ws.sendTelemetry(g_currentFps);
  }

  // 4) Periyodik Serial tanilama ozeti
  if ((now - g_lastLogMs) >= RobotConfig::STATUS_LOG_INTERVAL_MS) {
    g_lastLogMs = now;
    Serial.printf(
        "[DURUM] WS=%s | RSSI=%d dBm | FPS=%.1f (yayin=%d) | Pil=%.2fV (sarj=%d) | "
        "US(%.1f/%.1f/%.1f) | Pan=%d Tilt=%d | Fren=%d | PSRAM=%.2f MB\n",
        g_ws.isConnected() ? "BAGLI" : "BEKLIYOR",
        WiFi.RSSI(),
        static_cast<double>(g_currentFps),
        g_state.streamEnabled() ? 1 : 0,
        static_cast<double>(g_state.batteryVoltage()),
        g_state.isCharging() ? 1 : 0,
        static_cast<double>(g_state.distFL()),
        static_cast<double>(g_state.distFR()),
        static_cast<double>(g_state.distRear()),
        g_state.panAngle(),
        g_state.tiltAngle(),
        g_state.brakeActive() ? 1 : 0,
        ESP.getFreePsram() / 1048576.0f);
  }
}
