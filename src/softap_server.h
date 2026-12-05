#pragma once

class CameraModule;
class RobotState;

// =============================================================================
// Mod 0 (Direkt SoftAP Kurtarici Mod — http://192.168.4.1)
// Ev Wi-Fi'si veya okul agi olmadiginda ESP32-S3 kendi WPA2 agini acar:
// - Port 80: Hafif karanlik tema Web kontrol arayuzu + REST komut/telemetri
// - Port 81: Bagimsiz MJPEG kamera akisi (komutlari asla bloklamaz)
// - 300 ms /api/status yoklamasi ile yerel 800 ms Fail-Safe Mod 0'da da aktiftir
// =============================================================================

class SoftApServer {
 public:
  bool begin(CameraModule* camera, RobotState* state);
  void stop();
  bool isRunning() const { return running_; }

 private:
  void* controlServer_ = nullptr;
  void* streamServer_  = nullptr;
  bool running_        = false;
};
