#pragma once

#include <stdint.h>

// =============================================================================
// L298N Cift Kanalli DC Motor Surucu (LEDC_TIMER_1, Kanallar 1..4)
// - Kamera XCLK (LEDC_TIMER_0 / CHANNEL_0) ile %100 izole donanim zamanlayicisi
// - Yon degisiminde 100 ms olu zaman (5A BMS kilitlenmesini onler) + PWM rampa
// =============================================================================

class MotorDriver {
 public:
  bool begin();

  // Hedef hizlari belirler (-255..+255); rampa ve 100 ms yon gecisi update()'te uygulanir
  void setTarget(int leftPwm, int rightPwm);

  // Acil fren ve 800 ms fail-safe icin rampasiz aninda durdurma
  void hardStop();

  // Periyodik olarak loop()'tan cagrilir (rampa + yon degisim duraklamasi)
  void update(uint32_t nowMs);

  int currentLeft() const { return left_.current; }
  int currentRight() const { return right_.current; }
  int targetLeft() const { return left_.target; }
  int targetRight() const { return right_.target; }

 private:
  struct ChannelState {
    int current = 0;
    int target = 0;
    uint32_t deadtimeUntilMs = 0;
    uint32_t zeroSinceMs = 0;
    int lastNonZeroSign = 0;  // -1 veya +1
  };

  void stepSide(ChannelState& ch, uint32_t nowMs);
  void writeHardware(int leftPwm, int rightPwm);
  void setChannelDuty(int ledcChannel, uint32_t duty);

  ChannelState left_;
  ChannelState right_;
  uint32_t lastRampMs_ = 0;
  bool initialized_ = false;
};
