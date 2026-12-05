#pragma once

#include <stdint.h>

// =============================================================================
// ADC1 Pil Voltaji (GPIO 3) ve Sarj Temas Algilama (GPIO 1)
// - Wi-Fi ile %100 uyumlu saf ADC1 kanallari (fabrika eFuse mV kalibrasyonlu)
// - 12 ornekli ortalama + sarj temasi icin 2 ardisik okuma teyidi
// =============================================================================

class PowerMonitor {
 public:
  void begin();
  void update(uint32_t nowMs);

  float batteryVoltage() const { return batteryV_; }
  float chargeVoltage() const { return chargeV_; }
  bool isCharging() const { return charging_; }

 private:
  float readPinVolts(int pin) const;

  float batteryV_ = 0.0f;
  float chargeV_  = 0.0f;
  bool charging_  = false;
  uint8_t chargeConfirmCnt_ = 0;
  uint32_t lastSampleMs_    = 0;
  bool initialized_         = false;
};
