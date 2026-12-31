#include <Arduino.h>
#include <WiFi.h>
#include <esp_wifi.h>

#include "camera_module.h"
#include "config.h"
#include "robot_state.h"
#include "secrets.h"
#include "softap_server.h"
#include "ws_protocol.h"

#ifndef WS_USE_TLS
#define WS_USE_TLS 0
#endif
#ifndef HOTSPOT_SERVER_PORT
#define HOTSPOT_SERVER_PORT WS_SERVER_PORT
#endif
#ifndef HOTSPOT_USE_TLS
#define HOTSPOT_USE_TLS WS_USE_TLS
#endif

namespace {

CameraModule g_camera;
RobotState   g_state;
WsProtocol   g_ws;
SoftApServer g_softAp;

bool     g_forceSoftAp      = false;
bool     g_wifiConnected    = false;
bool     g_softApMode       = false;
const char* g_activeWsHost  = WS_SERVER_HOST;
uint16_t g_activeWsPort     = WS_SERVER_PORT;
bool     g_activeWsTls      = (WS_USE_TLS != 0);
uint8_t  g_initStage        = 0;  // 0->State(+0.5s)->Kamera(+1.5s)->WS/AP(+3.5s)
uint32_t g_bootDoneMs       = 0;
uint32_t g_lastFrameMs      = 0;
uint32_t g_lastTelemetryMs  = 0;
uint32_t g_lastLogMs        = 0;
uint32_t g_lastWifiCheckMs      = 0;
uint32_t g_lastWifiRetryMs      = 0;
uint32_t g_maxLoopMs            = 0;
bool     g_wsWasConnected       = false;
uint32_t g_wsConnectedAtMs      = 0;
uint32_t g_streamBackoffUntilMs = 0;

uint32_t g_fpsWindowStartMs = 0;
uint32_t g_fpsWindowFrames  = 0;
float    g_currentFps       = 0.0f;

bool tryConnectNetwork(const char* ssid, const char* pass, uint32_t timeoutMs) {
  WiFi.disconnect(false, false);
  delay(100);
  WiFi.begin(ssid, pass);

  Serial.printf("[WIFI] '%s' agina baglaniliyor (en fazla %lu sn)",
                ssid,
                static_cast<unsigned long>(timeoutMs / 1000UL));
  uint32_t startMs = millis();
  while (WiFi.status() != WL_CONNECTED && (millis() - startMs) < timeoutMs) {
    delay(400);
    Serial.print('.');
  }
  Serial.println();
  return (WiFi.status() == WL_CONNECTED);
}

bool connectWifi() {
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  // Turkiye (TR) ulke kodu: 2.4 GHz kanal 1-13 (telefon hotspot kanal 13 dahil)
  esp_wifi_set_country_code("TR", true);
  esp_wifi_set_bandwidth(WIFI_IF_STA, WIFI_BW20);
  WiFi.setSleep(false);  // Dusuk gecikmeli WebSocket ve MJPEG akisi icin

  // 1) Once Ev Wi-Fi'ini dene
  if (tryConnectNetwork(WIFI_SSID, WIFI_PASSWORD, 10000UL)) {
    g_activeWsHost = WS_SERVER_HOST;
    g_activeWsPort = WS_SERVER_PORT;
    g_activeWsTls  = (WS_USE_TLS != 0);
  } else if (tryConnectNetwork(HOTSPOT_SSID, HOTSPOT_PASSWORD, 12000UL)) {
    // 2) Ev Wi-Fi yoksa okul/disari icin Telefon Hotspot (Xiaomi 12T) dene
    g_activeWsHost = HOTSPOT_SERVER_HOST;
    g_activeWsPort = HOTSPOT_SERVER_PORT;
    g_activeWsTls  = (HOTSPOT_USE_TLS != 0);
  } else {
    Serial.printf("[WIFI] Ev ve Hotspot bulunamadi (status=%d) -> Mod 0 SoftAP'a geciliyor.\n",
                  static_cast<int>(WiFi.status()));
    return false;
  }

  // Baglanti kurulduktan SONRA guc tasarrufunu kesin kapat (tam TX gucu varsayilan)
  WiFi.setSleep(false);
  esp_wifi_set_ps(WIFI_PS_NONE);

  int8_t txPowerQuarterDbm = 0;
  esp_wifi_get_max_tx_power(&txPowerQuarterDbm);

  Serial.printf("[WIFI] Baglandi! SSID: %s | IP: %s | WS: %s | Ch: %d | RSSI: %d dBm | TX=%.1f dBm | PS=NONE\n",
                WiFi.SSID().c_str(),
                WiFi.localIP().toString().c_str(),
                g_activeWsHost,
                WiFi.channel(),
                WiFi.RSSI(),
                txPowerQuarterDbm / 4.0f);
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

  // 1) setup() sadece Wi-Fi RF kalibrasyonu ve baglantisini yapar;
  //    donanim/kamera/WS loop() icinde kademeli (FreeRTOS/lwIP nefes alarak) acilir.
  g_forceSoftAp   = (digitalRead(0) == LOW);
  if (g_forceSoftAp) {
    Serial.println("[MOD 0] BOOT tusu algilandi -> Direkt SoftAP modu baslatiliyor.");
  }
  g_wifiConnected = (!g_forceSoftAp) ? connectWifi() : false;
  g_initStage     = 0;
  g_bootDoneMs    = millis();
  g_fpsWindowStartMs = g_bootDoneMs;
}

void loop() {
  uint32_t loopStartMs = millis();
  uint32_t now = loopStartMs;

  // Kademeli acilis (izolatorde 6 dk 14ms / 18 FPS veren sira + nefes payi)
  if (g_initStage < 3) {
    uint32_t elapsed = now - g_bootDoneMs;
    if (g_initStage == 0 && elapsed >= 500UL) {
      g_state.begin();
      if (g_wifiConnected) {
        WiFi.setSleep(false);
        esp_wifi_set_ps(WIFI_PS_NONE);
      }
      g_initStage = 1;
      Serial.println("[BOOT] Asama 1/3 OK (LEDC/Motor/Servo/US/ADC)");
    } else if (g_initStage == 1 && elapsed >= 1500UL) {
      if (!g_camera.begin()) {
        Serial.println("[KRITIK HATA] Kamera veya OPI PSRAM baslatilamadi. Sistem durduruldu.");
        while (true) {
          delay(1000);
        }
      }
      if (g_wifiConnected) {
        WiFi.setSleep(false);
        esp_wifi_set_ps(WIFI_PS_NONE);
      }
      g_initStage = 2;
      Serial.println("[BOOT] Asama 2/3 OK (Kamera 10 MHz)");
    } else if (g_initStage == 2 && elapsed >= 3500UL) {
      if (g_forceSoftAp || !g_wifiConnected) {
        g_softApMode = g_softAp.begin(&g_camera, &g_state);
        if (!g_softApMode) {
          Serial.println("[HATA] SoftAP baslatilamadi, 5 sn sonra yeniden baslatiliyor...");
          delay(5000);
          ESP.restart();
        }
      } else {
        WiFi.setSleep(false);
        esp_wifi_set_ps(WIFI_PS_NONE);
        g_ws.begin(&g_state, g_activeWsHost, g_activeWsPort, g_activeWsTls);
      }
      g_initStage = 3;
      g_fpsWindowStartMs = millis();
      Serial.println("[BOOT] Asama 3/3 OK (Ag Aktif)");
    }
    if (g_initStage >= 1) {
      g_state.update(now);
    }
    delay(1);
    return;
  }

  // Mod 0 (SoftAP) aktifken: HTTP port 80/81 arka planda calisir, burada guvenlik + sensor + rampa doner
  if (g_softApMode) {
    g_state.update(now);

    if ((now - g_lastLogMs) >= RobotConfig::STATUS_LOG_INTERVAL_MS) {
      g_lastLogMs = now;
      Serial.printf("[MOD 0] AP=%s | Ist=%u | Pil=%.2fV | Sarj=%.2fV (temas=%d) | US(FL=%.1f FR=%.1f R=%.1f) | Fren=%d\n",
                    WiFi.softAPIP().toString().c_str(),
                    static_cast<unsigned>(WiFi.softAPgetStationNum()),
                    static_cast<double>(g_state.batteryVoltage()),
                    static_cast<double>(g_state.chargeVoltage()),
                    g_state.isCharging() ? 1 : 0,
                    static_cast<double>(g_state.distFL()),
                    static_cast<double>(g_state.distFR()),
                    static_cast<double>(g_state.distRear()),
                    g_state.brakeActive() ? 1 : 0);
    }
    delay(2);
    return;
  }

  // Mod 1 / Mod 2 (Ev Wi-Fi + WebSocket): Wi-Fi durumunu 500 ms'de bir denetle
  if ((now - g_lastWifiCheckMs) >= 500UL) {
    g_lastWifiCheckMs = now;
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
  }

  // 1) WebSocket olaylari + sensorler + yerel fren + rampa + 800 ms fail-safe
  g_ws.loop();
  now = millis();
  g_state.update(now);

  // WS yeni baglandiysa isinma sayacini baslat (acilis TCP tikanmasini onler)
  bool wsNowConnected = g_ws.isConnected();
  if (wsNowConnected && !g_wsWasConnected) {
    g_wsConnectedAtMs      = now;
    g_streamBackoffUntilMs = 0;
  }
  g_wsWasConnected = wsNowConnected;

  // 2) Talep Uzerine Yayin + Akilli Kare Atlama: TCP sikisirsa video yavaslar, komutlar kilitlenmez
  bool warmupDone  = (now - g_wsConnectedAtMs) >= RobotConfig::STREAM_WARMUP_MS;
  bool backoffDone = (g_streamBackoffUntilMs == 0) ||
                     (static_cast<int32_t>(now - g_streamBackoffUntilMs) >= 0);
  if (wsNowConnected && g_state.streamEnabled() && warmupDone && backoffDone &&
      (now - g_lastFrameMs) >= RobotConfig::FRAME_INTERVAL_MS) {
    g_lastFrameMs = now;
    camera_fb_t* fb = g_camera.capture();
    if (fb) {
      uint32_t sendStartMs = millis();
      bool sent = g_ws.sendFrame(fb->buf, fb->len);
      uint32_t sendDurMs = millis() - sendStartMs;
      g_camera.release(fb);
      if (sent) {
        g_fpsWindowFrames++;
      }
      if (!sent || sendDurMs >= RobotConfig::STREAM_STALL_THRESHOLD_MS) {
        g_streamBackoffUntilMs = millis() + RobotConfig::STREAM_BACKOFF_MS;
      }
    }
    // Kare gonderimi sonrasinda gelen kalp atisi / komutlari geciktirmeden isle
    g_ws.loop();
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

  uint32_t loopDurMs = millis() - loopStartMs;
  if (loopDurMs > g_maxLoopMs) {
    g_maxLoopMs = loopDurMs;
  }

  // 4) Periyodik Serial tanilama ozeti
  if ((now - g_lastLogMs) >= RobotConfig::STATUS_LOG_INTERVAL_MS) {
    g_lastLogMs = now;
    wifi_ps_type_t psType = WIFI_PS_NONE;
    esp_wifi_get_ps(&psType);
    Serial.printf(
        "[DURUM] WS=%s | RSSI=%d dBm | PS=%d | maxLoop=%lums | FPS=%.1f (yayin=%d) | Pil=%.2fV | Sarj=%.2fV (temas=%d) | "
        "US(%.1f/%.1f/%.1f) | ISR=%lu/%lu/%lu | Pan=%d Tilt=%d | Fren=%d | PSRAM=%.2f MB\n",
        g_ws.isConnected() ? "BAGLI" : "BEKLIYOR",
        WiFi.RSSI(),
        static_cast<int>(psType),
        static_cast<unsigned long>(g_maxLoopMs),
        static_cast<double>(g_currentFps),
        g_state.streamEnabled() ? 1 : 0,
        static_cast<double>(g_state.batteryVoltage()),
        static_cast<double>(g_state.chargeVoltage()),
        g_state.isCharging() ? 1 : 0,
        static_cast<double>(g_state.distFL()),
        static_cast<double>(g_state.distFR()),
        static_cast<double>(g_state.distRear()),
        static_cast<unsigned long>(g_state.takeUltrasonicIsrCount(0)),
        static_cast<unsigned long>(g_state.takeUltrasonicIsrCount(1)),
        static_cast<unsigned long>(g_state.takeUltrasonicIsrCount(2)),
        g_state.panAngle(),
        g_state.tiltAngle(),
        g_state.brakeActive() ? 1 : 0,
        ESP.getFreePsram() / 1048576.0f);
    g_maxLoopMs = 0;
  }

  // FreeRTOS / lwIP Wi-Fi gorevlerinin kesintisiz calismasi icin 1 ms nefes payi
  delay(1);
}
