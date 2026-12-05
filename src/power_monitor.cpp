#include "power_monitor.h"

#include <Arduino.h>

#include "config.h"
#include "pins.h"

void PowerMonitor::begin() {
  analogReadResolution(12);
  analogSetPinAttenuation(Pins::BATTERY_ADC, ADC_11db);
  analogSetPinAttenuation(Pins::CHARGE_DETECT_ADC, ADC_11db);

  initialized_  = true;
  lastSampleMs_ = 0;
  update(millis());

  Serial.printf("[PWR] OK: ADC1 | Pil=GPIO %d (%.2f V) | Sarj=GPIO %d (%.2f V, sarj=%s)\n",
                Pins::BATTERY_ADC, static_cast<double>(batteryV_),
                Pins::CHARGE_DETECT_ADC, static_cast<double>(chargeV_),
                charging_ ? "EVET" : "HAYIR");
}

float PowerMonitor::readPinVolts(int pin) const {
  uint32_t sumMv = 0;
  for (uint8_t i = 0; i < RobotConfig::ADC_AVG_SAMPLES; ++i) {
    sumMv += static_cast<uint32_t>(analogReadMilliVolts(pin));
  }
  return (static_cast<float>(sumMv) / static_cast<float>(RobotConfig::ADC_AVG_SAMPLES)) / 1000.0f;
}

void PowerMonitor::update(uint32_t nowMs) {
  if (!initialized_) {
    return;
  }
  if (lastSampleMs_ != 0 && (nowMs - lastSampleMs_) < RobotConfig::POWER_SAMPLE_INTERVAL_MS) {
    return;
  }
  lastSampleMs_ = nowMs;

  float rawBatPinV = readPinVolts(Pins::BATTERY_ADC);
  float rawChgPinV = readPinVolts(Pins::CHARGE_DETECT_ADC);

  // Pin bos/yuzer iken gurultuyu bastir: gercek 2S pil bolucusunde ~1.9V-2.7V okunur
  float calcBat = rawBatPinV * RobotConfig::BATTERY_DIVIDER_RATIO * RobotConfig::BATTERY_CAL_FACTOR;
  batteryV_ = (calcBat < 1.0f) ? 0.0f : calcBat;

  chargeV_ = rawChgPinV * RobotConfig::CHARGE_DIVIDER_RATIO * RobotConfig::CHARGE_CAL_FACTOR;

  if (chargeV_ >= RobotConfig::CHARGE_DETECT_MIN_V) {
    if (chargeConfirmCnt_ < RobotConfig::CHARGE_CONFIRM_COUNT) {
      chargeConfirmCnt_++;
    }
    if (chargeConfirmCnt_ >= RobotConfig::CHARGE_CONFIRM_COUNT) {
      charging_ = true;
    }
  } else {
    chargeConfirmCnt_ = 0;
    charging_         = false;
  }
}
