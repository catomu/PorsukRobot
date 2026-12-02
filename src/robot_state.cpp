#include "robot_state.h"

#include <Arduino.h>

#include "config.h"

namespace {

int clampInt(int value, int minVal, int maxVal) {
  if (value < minVal) return minVal;
  if (value > maxVal) return maxVal;
  return value;
}

}  // namespace

void RobotState::begin() {
  leftSpeed_      = 0;
  rightSpeed_     = 0;
  driveExpireMs_  = 0;
  panAngle_       = Pins::SERVO_PAN_CENTER_DEG;
  tiltAngle_      = Pins::SERVO_TILT_CENTER_DEG;
  brakeOverride_  = false;
  dockingActive_  = false;
  brakeActive_    = false;
  failsafeActive_ = false;
  heartbeatSeen_  = false;
  lastHeartbeatMs_ = millis();
  Serial.println("[STATE] Baslatildi (Adim 1: Motor/Servo simule log modu)");
}

void RobotState::applyDrive(int left, int right, uint32_t durationMs) {
  leftSpeed_  = clampInt(left, -255, 255);
  rightSpeed_ = clampInt(right, -255, 255);
  failsafeActive_ = false;

  uint32_t now = millis();
  if (leftSpeed_ == 0 && rightSpeed_ == 0) {
    driveExpireMs_ = 0;
  } else {
    uint32_t safeDur = (durationMs == 0 || durationMs > 5000UL) ? 400UL : durationMs;
    driveExpireMs_ = now + safeDur;
  }

  Serial.printf("[MOTOR-SIM] L=%d R=%d sure=%lu ms\n",
                leftSpeed_,
                rightSpeed_,
                static_cast<unsigned long>(durationMs));
}

void RobotState::applyServo(int panDeg, int tiltDeg) {
  if (dockingActive_) {
    // Park modunda her iki eksen 90 derece merkezde kilitli kalir
    panAngle_  = Pins::SERVO_PAN_CENTER_DEG;
    tiltAngle_ = Pins::SERVO_TILT_CENTER_DEG;
    Serial.println("[SERVO-SIM] Park modu aktif: Pan=90, Tilt=90 kilitli");
    return;
  }

  panAngle_  = clampInt(panDeg, Pins::SERVO_PAN_MIN_DEG, Pins::SERVO_PAN_MAX_DEG);
  tiltAngle_ = clampInt(tiltDeg, Pins::SERVO_TILT_MIN_DEG, Pins::SERVO_TILT_MAX_DEG);
  Serial.printf("[SERVO-SIM] Pan=%d deg | Tilt=%d deg\n", panAngle_, tiltAngle_);
}

void RobotState::applyMode(bool brakeOverride, bool dockingActive) {
  brakeOverride_ = brakeOverride;
  dockingActive_ = dockingActive;

  if (dockingActive_) {
    panAngle_    = Pins::SERVO_PAN_CENTER_DEG;
    tiltAngle_   = Pins::SERVO_TILT_CENTER_DEG;
    brakeActive_ = false;
  }
  Serial.printf("[MODE] brake_override=%s | docking_active=%s\n",
                brakeOverride_ ? "true" : "false",
                dockingActive_ ? "true" : "false");
}

void RobotState::onHeartbeat() {
  heartbeatSeen_   = true;
  lastHeartbeatMs_ = millis();
  if (failsafeActive_) {
    failsafeActive_ = false;
    Serial.println("[FAILSAFE] Kalp atisi geri geldi, guvenli mod temizlendi.");
  }
}

void RobotState::onServerDisconnected() {
  heartbeatSeen_ = false;
  emergencyStop("WebSocket baglantisi kesildi");
}

void RobotState::emergencyStop(const char* reason) {
  bool wasMoving = (leftSpeed_ != 0 || rightSpeed_ != 0);
  leftSpeed_     = 0;
  rightSpeed_    = 0;
  driveExpireMs_ = 0;
  failsafeActive_ = true;

  if (wasMoving) {
    Serial.printf("[FAILSAFE] ACIL DURDURMA! Sebep: %s\n", reason);
  }
}

void RobotState::update(uint32_t nowMs) {
  // 1) Surus komut suresi dolduysa motorlari durdur
  if (driveExpireMs_ != 0 && static_cast<int32_t>(nowMs - driveExpireMs_) >= 0) {
    leftSpeed_     = 0;
    rightSpeed_    = 0;
    driveExpireMs_ = 0;
    Serial.println("[MOTOR-SIM] Surus suresi doldu -> L=0 R=0");
  }

  // 2) Kalp atisi zaman asimi kontrolu (<= 1000 ms garantisi icin 800 ms)
  if (heartbeatSeen_ && !failsafeActive_ &&
      (nowMs - lastHeartbeatMs_) > RobotConfig::FAILSAFE_TIMEOUT_MS) {
    emergencyStop("Kalp atisi zaman asimi (>800 ms)");
  }
}
