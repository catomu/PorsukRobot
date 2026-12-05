#include "ws_protocol.h"

#include <Arduino.h>
#include <ArduinoJson.h>
#include <WiFi.h>

#include "config.h"
#include "secrets.h"

void WsProtocol::begin(RobotState* state) {
  state_     = state;
  connected_ = false;

  String path = String(WS_SERVER_PATH) + "?token=" + String(WS_AUTH_TOKEN);
  ws_.begin(WS_SERVER_HOST, WS_SERVER_PORT, path);
  ws_.onEvent([this](WStype_t type, uint8_t* payload, size_t length) {
    this->handleEvent(type, payload, length);
  });
  ws_.setReconnectInterval(RobotConfig::WS_RECONNECT_MS);

  Serial.printf("[WS] Hedef sunucu: ws://%s:%d%s\n",
                WS_SERVER_HOST,
                WS_SERVER_PORT,
                WS_SERVER_PATH);
}

void WsProtocol::loop() {
  ws_.loop();
}

bool WsProtocol::sendFrame(const uint8_t* jpegBuf, size_t len) {
  if (!connected_ || !jpegBuf || len == 0) {
    return false;
  }
  return ws_.sendBIN(jpegBuf, len);
}

void WsProtocol::sendTelemetry(float currentFps) {
  if (!connected_ || !state_) {
    return;
  }

  JsonDocument doc;
  doc["type"]            = "telemetry";
  doc["dist_fl"]         = state_->distFL();
  doc["dist_fr"]         = state_->distFR();
  doc["dist_rear"]       = state_->distRear();
  doc["v_bat"]           = state_->batteryVoltage();
  doc["charging"]        = state_->isCharging();
  doc["brake_active"]    = state_->brakeActive();
  doc["pan_angle"]       = state_->panAngle();
  doc["tilt_angle"]      = state_->tiltAngle();
  doc["rssi"]            = WiFi.RSSI();
  doc["free_psram_kb"]   = static_cast<uint32_t>(ESP.getFreePsram() / 1024UL);
  doc["fps"]             = currentFps;
  doc["failsafe_active"] = state_->failsafeActive();

  String out;
  serializeJson(doc, out);
  ws_.sendTXT(out);
}

void WsProtocol::sendAck(int seq, bool ok, const char* note) {
  if (!connected_) {
    return;
  }
  JsonDocument doc;
  doc["type"] = "ack";
  doc["seq"]  = seq;
  doc["ok"]   = ok;
  if (note && note[0] != '\0') {
    doc["note"] = note;
  }
  String out;
  serializeJson(doc, out);
  ws_.sendTXT(out);
}

void WsProtocol::handleEvent(WStype_t type, uint8_t* payload, size_t length) {
  switch (type) {
    case WStype_CONNECTED:
      connected_ = true;
      Serial.println("[WS] Sunucuya baglandi!");
      if (state_) {
        state_->onHeartbeat();
      }
      break;

    case WStype_DISCONNECTED:
      if (connected_) {
        Serial.println("[WS] Sunucu baglantisi koptu!");
      }
      connected_ = false;
      if (state_) {
        state_->onServerDisconnected();
      }
      break;

    case WStype_TEXT:
      handleTextMessage(payload, length);
      break;

    default:
      break;
  }
}

void WsProtocol::handleTextMessage(const uint8_t* payload, size_t length) {
  if (!state_ || !payload || length == 0) {
    return;
  }

  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, payload, length);
  if (err) {
    Serial.printf("[WS] JSON ayristirma hatasi: %s\n", err.c_str());
    return;
  }

  const char* msgType = doc["type"] | "";

  if (strcmp(msgType, "heartbeat") == 0) {
    state_->onHeartbeat();
    return;
  }

  if (strcmp(msgType, "drive") == 0) {
    int seq      = doc["seq"] | 0;
    int left     = doc["left"] | 0;
    int right    = doc["right"] | 0;
    uint32_t dur = doc["duration_ms"] | RobotConfig::MOTOR_DEFAULT_PULSE_MS;
    state_->applyDrive(left, right, dur);
    sendAck(seq, true, state_->brakeActive() ? "brake-blocked" : "drive-ok");
    return;
  }

  if (strcmp(msgType, "servo") == 0) {
    int seq  = doc["seq"] | 0;
    int pan  = doc["pan"] | Pins::SERVO_PAN_CENTER_DEG;
    int tilt = doc["tilt"] | Pins::SERVO_TILT_CENTER_DEG;
    state_->applyServo(pan, tilt);
    sendAck(seq, true, "servo-ok");
    return;
  }

  if (strcmp(msgType, "mode") == 0) {
    int seq            = doc["seq"] | 0;
    bool brakeOverride = doc["brake_override"] | false;
    bool dockingActive = doc["docking_active"] | false;
    bool streamEnabled = doc["stream_enabled"].is<bool>()
                             ? doc["stream_enabled"].as<bool>()
                             : state_->streamEnabled();
    state_->applyMode(brakeOverride, dockingActive, streamEnabled);
    sendAck(seq, true, "mode-ok");
    return;
  }
}
