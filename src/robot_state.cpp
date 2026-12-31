#include "robot_state.h"

#include <Arduino.h>

#include "config.h"

namespace {

int clampInt(int value, int minVal, int maxVal) {
  if (value < minVal) return minVal;
  if (value > maxVal) return maxVal;
  return value;
}

bool isForwardMotion(int left, int right) {
  return (left + right) > 0;
}

}  // namespace

void RobotState::begin() {
  commandedLeft_   = 0;
  commandedRight_  = 0;
  driveExpireMs_   = 0;
  brakeOverride_   = false;
  dockingActive_   = false;
  streamEnabled_   = RobotConfig::STREAM_DEFAULT_ON;
  brakeActive_     = false;
  failsafeActive_  = false;
  heartbeatSeen_   = false;
  lastHeartbeatMs_ = millis();

  motors_.begin();
  servos_.begin();
  ultrasonic_.begin();
  power_.begin();

  Serial.println("[STATE] Adim 5 gercek donanim suruculeri baslatildi.");
}

void RobotState::applyDrive(int left, int right, uint32_t durationMs) {
  int safeL = clampInt(left, -255, 255);
  int safeR = clampInt(right, -255, 255);
  failsafeActive_ = false;

  // On acil engel freni aktifken ileri hareket engellenir (geri/donus serbesttir)
  if (brakeActive_ && isForwardMotion(safeL, safeR)) {
    commandedLeft_  = 0;
    commandedRight_ = 0;
    driveExpireMs_  = 0;
    motors_.hardStop();
    Serial.println("[FREN] On engel <= 8 cm: ileri komut yerel olarak engellendi!");
    return;
  }

  commandedLeft_  = safeL;
  commandedRight_ = safeR;

  uint32_t now = millis();
  if (safeL == 0 && safeR == 0) {
    driveExpireMs_ = 0;
    motors_.setTarget(0, 0);
  } else {
    uint32_t safeDur = (durationMs == 0 || durationMs > RobotConfig::MOTOR_MAX_PULSE_MS)
                           ? RobotConfig::MOTOR_DEFAULT_PULSE_MS
                           : durationMs;
    driveExpireMs_ = now + safeDur;
    motors_.setTarget(safeL, safeR);
  }
}

void RobotState::applyServo(int panDeg, int tiltDeg) {
  // Park modunda Python durum makinesi Tilt takibi ve Pan aramasi gonderebilir;
  // tarayici arayuzu park aktifken manuel servo kontrolunu zaten kilitler.
  servos_.setTarget(panDeg, tiltDeg);
}

void RobotState::applyMode(bool brakeOverride, bool dockingActive, bool streamEnabled) {
  bool wasDocking = dockingActive_;
  brakeOverride_  = brakeOverride;
  dockingActive_  = dockingActive;
  streamEnabled_  = streamEnabled;

  if (dockingActive_ && !wasDocking) {
    servos_.setTarget(Pins::SERVO_PAN_CENTER_DEG, Pins::SERVO_TILT_CENTER_DEG);
    brakeActive_ = false;
  } else if (!dockingActive_ && wasDocking) {
    servos_.setTarget(Pins::SERVO_PAN_CENTER_DEG, Pins::SERVO_TILT_CENTER_DEG);
  } else if (dockingActive_) {
    brakeActive_ = false;
  }
  Serial.printf("[MODE] brake_override=%s | docking=%s | stream=%s\n",
                brakeOverride_ ? "true" : "false",
                dockingActive_ ? "true" : "false",
                streamEnabled_ ? "ON" : "OFF");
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
  emergencyStop("Sunucu/WebSocket baglantisi kesildi");
}

void RobotState::emergencyStop(const char* reason) {
  bool wasMoving = (commandedLeft_ != 0 || commandedRight_ != 0 ||
                    motors_.currentLeft() != 0 || motors_.currentRight() != 0);
  commandedLeft_  = 0;
  commandedRight_ = 0;
  driveExpireMs_  = 0;
  failsafeActive_ = true;
  motors_.hardStop();

  if (wasMoving) {
    Serial.printf("[FAILSAFE] ACIL DURDURMA! Sebep: %s\n", reason);
  }
}

void RobotState::update(uint32_t nowMs) {
  // 1) Bloklamasiz ISR ultrasonik + ADC1 guc/sarj sensorlerini guncelle
  ultrasonic_.update(nowMs);
  power_.update(nowMs);

  // 2) Yerel on acil engel freni (<= 8 cm, baypas ve park kapaliysa ileri hareketi aninda kes)
  bool prevBrake = brakeActive_;
  brakeActive_ = (!brakeOverride_ && !dockingActive_) && ultrasonic_.frontObstacleEmergency();
  if (brakeActive_) {
    if (!prevBrake) {
      Serial.printf("[FREN] YEREL ACIL FREN AKTIF! (FL=%.1f cm, FR=%.1f cm)\n",
                    static_cast<double>(ultrasonic_.distFL()),
                    static_cast<double>(ultrasonic_.distFR()));
    }
    if (isForwardMotion(commandedLeft_, commandedRight_) ||
        isForwardMotion(motors_.currentLeft(), motors_.currentRight())) {
      commandedLeft_  = 0;
      commandedRight_ = 0;
      driveExpireMs_  = 0;
      motors_.hardStop();
    }
  }

  // 3) Surus darbe suresi dolduysa hedef hizi sifirla
  if (driveExpireMs_ != 0 && static_cast<int32_t>(nowMs - driveExpireMs_) >= 0) {
    commandedLeft_  = 0;
    commandedRight_ = 0;
    driveExpireMs_  = 0;
    motors_.setTarget(0, 0);
  }

  // 4) Kalp atisi zaman asimi kontrolu (<= 1000 ms garantisi icin 800 ms)
  //    Isaretli int32_t fark + taze millis() ile uint32_t underflow sahte fail-safe onlenir
  uint32_t checkMs = millis();
  int32_t sinceHbMs = static_cast<int32_t>(checkMs - lastHeartbeatMs_);
  if (heartbeatSeen_ && !failsafeActive_ &&
      sinceHbMs > static_cast<int32_t>(RobotConfig::FAILSAFE_TIMEOUT_MS)) {
    emergencyStop("Kalp atisi zaman asimi (>800 ms)");
  }

  // 5) Motor PWM rampasi (100 ms BMS korumali) ve yumusak Pan-Tilt adimlari
  motors_.update(nowMs);
  servos_.update(nowMs);
}
