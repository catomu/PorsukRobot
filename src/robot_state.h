#pragma once

#include <stdint.h>

#include "pins.h"

class RobotState {
 public:
  void begin();

  // Komut uygulayicilar (Adim 5'te gercek L298N/SG90 suruculerine baglanacak)
  void applyDrive(int left, int right, uint32_t durationMs);
  void applyServo(int panDeg, int tiltDeg);
  void applyMode(bool brakeOverride, bool dockingActive);

  // Kalp atisi ve guvenlik
  void onHeartbeat();
  void onServerDisconnected();
  void update(uint32_t nowMs);
  void emergencyStop(const char* reason);

  // Durum okuyucular (telemetri icin)
  int leftSpeed() const { return leftSpeed_; }
  int rightSpeed() const { return rightSpeed_; }
  int panAngle() const { return panAngle_; }
  int tiltAngle() const { return tiltAngle_; }
  bool brakeOverride() const { return brakeOverride_; }
  bool dockingActive() const { return dockingActive_; }
  bool brakeActive() const { return brakeActive_; }
  bool failsafeActive() const { return failsafeActive_; }

 private:
  int leftSpeed_  = 0;
  int rightSpeed_ = 0;
  uint32_t driveExpireMs_ = 0;

  int panAngle_  = Pins::SERVO_PAN_CENTER_DEG;
  int tiltAngle_ = Pins::SERVO_TILT_CENTER_DEG;

  bool brakeOverride_  = false;
  bool dockingActive_  = false;
  bool brakeActive_    = false;
  bool failsafeActive_ = false;

  bool heartbeatSeen_    = false;
  uint32_t lastHeartbeatMs_ = 0;
};
