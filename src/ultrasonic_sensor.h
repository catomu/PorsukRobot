#pragma once

#include <stdint.h>

// =============================================================================
// 3x HC-SR04 Bloklamasiz Donanim Kesmeli (IRAM_ATTR ISR) Ultrasonik Surucu
// - pulseIn() kullanmaz -> 0 ms CPU bloklamasi, kamera FPS'i asla dusmez
// - Ortak TRIG (GPIO 38) + 3 paralel ECHO kesmesi (GPIO 39, 40, 41)
// - 3 ornekli medyan filtre + takili/bagli olmayan sensor tespiti (-1.0 cm)
// =============================================================================

class UltrasonicSensor {
 public:
  void begin();
  void update(uint32_t nowMs);

  float distFL() const { return filteredCm_[0]; }
  float distFR() const { return filteredCm_[1]; }
  float distRear() const { return filteredCm_[2]; }
  uint32_t takeIsrCount(int idx);

  // On-Sol veya On-Sag sensorun guvenilir 2 ardisik okuma ile <= 8 cm engel gormesi
  bool frontObstacleEmergency() const { return frontBrakeLatched_; }
  bool frontObstacleWarning() const;

 private:
  void triggerAll();
  void pushSample(int idx, float cm);
  float computeMedian(int idx) const;

  float samples_[3][3]   = {{-1.0f, -1.0f, -1.0f}, {-1.0f, -1.0f, -1.0f}, {-1.0f, -1.0f, -1.0f}};
  uint8_t sampleIdx_[3]  = {0, 0, 0};
  uint8_t sampleCnt_[3]  = {0, 0, 0};
  float filteredCm_[3]   = {-1.0f, -1.0f, -1.0f};
  uint8_t missCount_[3]  = {0, 0, 0};

  uint8_t brakeConfirmCnt_ = 0;
  bool frontBrakeLatched_  = false;
  uint32_t lastPingMs_     = 0;
  bool initialized_        = false;
};
