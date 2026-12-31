#pragma once

#include <stdint.h>

#include "motor_driver.h"
#include "pins.h"
#include "power_monitor.h"
#include "servo_driver.h"
#include "ultrasonic_sensor.h"

class RobotState {
 public:
  void begin();

  // Komut uygulayicilar (gercek L298N, SG90 ve akis yonetimine bagli)
  void applyDrive(int left, int right, uint32_t durationMs);
  void applyServo(int panDeg, int tiltDeg);
  void applyMode(bool brakeOverride, bool dockingActive, bool streamEnabled);

  // Kalp atisi, guvenlik ve periyodik dongu
  void onHeartbeat();
  void onServerDisconnected();
  void update(uint32_t nowMs);
  void emergencyStop(const char* reason);

  // Durum ve gercek sensor okuyucular (telemetri + Mod 0 SoftAP icin)
  int leftSpeed() const { return motors_.currentLeft(); }
  int rightSpeed() const { return motors_.currentRight(); }
  int panAngle() const { return servos_.currentPan(); }
  int tiltAngle() const { return servos_.currentTilt(); }

  float distFL() const { return ultrasonic_.distFL(); }
  float distFR() const { return ultrasonic_.distFR(); }
  float distRear() const { return ultrasonic_.distRear(); }
  uint32_t takeUltrasonicIsrCount(int idx) { return ultrasonic_.takeIsrCount(idx); }

  float batteryVoltage() const { return power_.batteryVoltage(); }
  float chargeVoltage() const { return power_.chargeVoltage(); }
  bool isCharging() const { return power_.isCharging(); }

  bool brakeOverride() const { return brakeOverride_; }
  bool dockingActive() const { return dockingActive_; }
  bool streamEnabled() const { return streamEnabled_; }
  bool brakeActive() const { return brakeActive_; }
  bool failsafeActive() const { return failsafeActive_; }

 private:
  MotorDriver      motors_;
  ServoDriver      servos_;
  UltrasonicSensor ultrasonic_;
  PowerMonitor     power_;

  int commandedLeft_  = 0;
  int commandedRight_ = 0;
  uint32_t driveExpireMs_ = 0;

  bool brakeOverride_  = false;
  bool dockingActive_  = false;
  bool streamEnabled_  = true;
  bool brakeActive_    = false;
  bool failsafeActive_ = false;

  volatile bool heartbeatSeen_       = false;
  volatile uint32_t lastHeartbeatMs_ = 0;
};
