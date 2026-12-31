#include "servo_driver.h"

#include <Arduino.h>
#include <driver/ledc.h>

#include "config.h"

namespace {

constexpr ledc_mode_t    kServoMode  = LEDC_LOW_SPEED_MODE;
constexpr ledc_timer_t   kServoTimer = LEDC_TIMER_2;  // Timer 0=Kamera, Timer 1=Motor
constexpr ledc_channel_t kChPan      = LEDC_CHANNEL_5;
constexpr ledc_channel_t kChTilt     = LEDC_CHANNEL_6;

int clampInt(int v, int lo, int hi) {
  if (v < lo) return lo;
  if (v > hi) return hi;
  return v;
}

}  // namespace

bool ServoDriver::begin() {
  ledc_timer_config_t timerCfg = {};
  timerCfg.speed_mode      = kServoMode;
  timerCfg.duty_resolution = static_cast<ledc_timer_bit_t>(RobotConfig::SERVO_PWM_RES_BITS);
  timerCfg.timer_num       = kServoTimer;
  timerCfg.freq_hz         = RobotConfig::SERVO_PWM_FREQ_HZ;
  timerCfg.clk_cfg         = LEDC_AUTO_CLK;

  if (ledc_timer_config(&timerCfg) != ESP_OK) {
    Serial.println("[SERVO HATA] LEDC_TIMER_2 yapilandirilamadi!");
    return false;
  }

  const int pins[2] = {Pins::SERVO_PAN, Pins::SERVO_TILT};
  const ledc_channel_t chans[2] = {kChPan, kChTilt};

  for (int i = 0; i < 2; ++i) {
    ledc_channel_config_t chCfg = {};
    chCfg.gpio_num   = pins[i];
    chCfg.speed_mode = kServoMode;
    chCfg.channel    = chans[i];
    chCfg.timer_sel  = kServoTimer;
    chCfg.duty       = 0;
    chCfg.hpoint     = 0;

    if (ledc_channel_config(&chCfg) != ESP_OK) {
      Serial.printf("[SERVO HATA] LEDC kanal %d (GPIO %d) yapilandirilamadi!\n", i + 5, pins[i]);
      return false;
    }
  }

  initialized_ = true;
  centerImmediate();
  Serial.printf("[SERVO] OK: LEDC_TIMER_2 (%lu Hz, %u-bit) | Pan=GPIO %d (%d-%d) | Tilt=GPIO %d (%d-%d)\n",
                static_cast<unsigned long>(RobotConfig::SERVO_PWM_FREQ_HZ),
                static_cast<unsigned>(RobotConfig::SERVO_PWM_RES_BITS),
                Pins::SERVO_PAN, Pins::SERVO_PAN_MIN_DEG, Pins::SERVO_PAN_MAX_DEG,
                Pins::SERVO_TILT, Pins::SERVO_TILT_MIN_DEG, Pins::SERVO_TILT_MAX_DEG);
  return true;
}

void ServoDriver::setTarget(int panDeg, int tiltDeg) {
  int nextPan  = clampInt(panDeg, Pins::SERVO_PAN_MIN_DEG, Pins::SERVO_PAN_MAX_DEG);
  int nextTilt = clampInt(tiltDeg, Pins::SERVO_TILT_MIN_DEG, Pins::SERVO_TILT_MAX_DEG);
  if (nextPan != targetPan_ || nextPan != currentPan_) {
    lastPanMoveMs_ = millis();
  }
  targetPan_  = nextPan;
  targetTilt_ = nextTilt;
}

void ServoDriver::centerImmediate() {
  targetPan_     = Pins::SERVO_PAN_CENTER_DEG;
  targetTilt_    = Pins::SERVO_TILT_CENTER_DEG;
  currentPan_    = targetPan_;
  currentTilt_   = targetTilt_;
  lastPanMoveMs_ = millis();
  writeAngles(currentPan_, currentTilt_);
}

void ServoDriver::update(uint32_t nowMs) {
  if (!initialized_) {
    return;
  }
  if (currentPan_ == targetPan_ && currentTilt_ == targetTilt_) {
    if (panPwmActive_ && (nowMs - lastPanMoveMs_) >= RobotConfig::SERVO_PAN_IDLE_DETACH_MS) {
      detachPanPwm();
    }
    return;
  }
  if ((nowMs - lastStepMs_) < RobotConfig::SERVO_STEP_INTERVAL_MS) {
    return;
  }
  lastStepMs_ = nowMs;

  auto moveToward = [](int cur, int tgt) -> int {
    int diff = tgt - cur;
    if (diff > RobotConfig::SERVO_STEP_DEG) return cur + RobotConfig::SERVO_STEP_DEG;
    if (diff < -RobotConfig::SERVO_STEP_DEG) return cur - RobotConfig::SERVO_STEP_DEG;
    return tgt;
  };

  int prevPan  = currentPan_;
  currentPan_  = moveToward(currentPan_, targetPan_);
  currentTilt_ = moveToward(currentTilt_, targetTilt_);
  if (currentPan_ != prevPan) {
    lastPanMoveMs_ = nowMs;
  }
  writeAngles(currentPan_, currentTilt_);
}

void ServoDriver::writeAngles(int panDeg, int tiltDeg) {
  if (!initialized_) {
    return;
  }
  uint32_t panDuty  = angleToDuty(panDeg, RobotConfig::SERVO_PAN_TRIM_DEG);
  uint32_t tiltDuty = angleToDuty(tiltDeg, RobotConfig::SERVO_TILT_TRIM_DEG);

  ledc_set_duty(kServoMode, kChPan, panDuty);
  ledc_update_duty(kServoMode, kChPan);
  panPwmActive_ = true;

  ledc_set_duty(kServoMode, kChTilt, tiltDuty);
  ledc_update_duty(kServoMode, kChTilt);
}

void ServoDriver::detachPanPwm() {
  if (!initialized_) {
    return;
  }
  ledc_set_duty(kServoMode, kChPan, 0);
  ledc_update_duty(kServoMode, kChPan);
  panPwmActive_ = false;
}

uint32_t ServoDriver::angleToDuty(int angleDeg, int trimDeg) const {
  int adj = clampInt(angleDeg + trimDeg, 0, 180);
  uint32_t pulseUs = RobotConfig::SERVO_MIN_PULSE_US +
                     (static_cast<uint32_t>(adj) *
                      (RobotConfig::SERVO_MAX_PULSE_US - RobotConfig::SERVO_MIN_PULSE_US)) /
                         180UL;

  // 50 Hz = 20000 us periyot; 14-bit max duty = (1 << 14) - 1 = 16383
  const uint32_t periodUs = 1000000UL / RobotConfig::SERVO_PWM_FREQ_HZ;
  const uint32_t maxDuty  = (1UL << RobotConfig::SERVO_PWM_RES_BITS) - 1UL;
  return (pulseUs * maxDuty) / periodUs;
}
