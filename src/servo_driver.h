#pragma once

#include <stdint.h>

#include "pins.h"

// =============================================================================
// 2x SG90 Pan-Tilt Servo Surucu (LEDC_TIMER_2, Kanallar 5..6, 50 Hz, 14-bit)
// - Kamera (Timer 0) ve Motor (Timer 1) zamanlayicilarindan tamamen bagimsizdir
// - Yazilimsal aci sinirlari (Pan: 45-135, Tilt: 75-120) ve yavas adimli donus
// =============================================================================

class ServoDriver {
 public:
  bool begin();

  void setTarget(int panDeg, int tiltDeg);
  void centerImmediate();
  void update(uint32_t nowMs);

  int currentPan() const { return currentPan_; }
  int currentTilt() const { return currentTilt_; }
  int targetPan() const { return targetPan_; }
  int targetTilt() const { return targetTilt_; }

 private:
  void writeAngles(int panDeg, int tiltDeg);
  void detachPanPwm();
  uint32_t angleToDuty(int angleDeg, int trimDeg) const;

  int currentPan_  = Pins::SERVO_PAN_CENTER_DEG;
  int currentTilt_ = Pins::SERVO_TILT_CENTER_DEG;
  int targetPan_   = Pins::SERVO_PAN_CENTER_DEG;
  int targetTilt_  = Pins::SERVO_TILT_CENTER_DEG;
  uint32_t lastStepMs_    = 0;
  uint32_t lastPanMoveMs_ = 0;
  bool panPwmActive_      = false;
  bool initialized_       = false;
};
