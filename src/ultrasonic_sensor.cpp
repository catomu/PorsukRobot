#include "ultrasonic_sensor.h"

#include <Arduino.h>

#include "config.h"
#include "pins.h"

namespace {

struct EchoIsrState {
  volatile uint32_t riseUs = 0;
  volatile uint32_t pulseUs = 0;
  volatile bool ready = false;
  volatile bool high = false;
};

EchoIsrState g_echo[3];

void IRAM_ATTR handleEchoIsr(int idx, int pin) {
  uint32_t now = micros();
  if (digitalRead(pin) == HIGH) {
    g_echo[idx].riseUs = now;
    g_echo[idx].high = true;
  } else if (g_echo[idx].high) {
    g_echo[idx].pulseUs = now - g_echo[idx].riseUs;
    g_echo[idx].high = false;
    g_echo[idx].ready = true;
  }
}

void IRAM_ATTR isrEchoFL()   { handleEchoIsr(0, Pins::US_ECHO_FL); }
void IRAM_ATTR isrEchoFR()   { handleEchoIsr(1, Pins::US_ECHO_FR); }
void IRAM_ATTR isrEchoRear() { handleEchoIsr(2, Pins::US_ECHO_REAR); }

}  // namespace

void UltrasonicSensor::begin() {
  pinMode(Pins::US_TRIG, OUTPUT);
  digitalWrite(Pins::US_TRIG, LOW);

  // Direnc bolucu harici olarak mevcut (2.2k/3.2k); dahili pull-up acilmaz
  pinMode(Pins::US_ECHO_FL, INPUT);
  pinMode(Pins::US_ECHO_FR, INPUT);
  pinMode(Pins::US_ECHO_REAR, INPUT);

  attachInterrupt(digitalPinToInterrupt(Pins::US_ECHO_FL), isrEchoFL, CHANGE);
  attachInterrupt(digitalPinToInterrupt(Pins::US_ECHO_FR), isrEchoFR, CHANGE);
  attachInterrupt(digitalPinToInterrupt(Pins::US_ECHO_REAR), isrEchoRear, CHANGE);

  initialized_ = true;
  lastPingMs_  = millis();
  Serial.printf("[US] OK: Bloklamasiz ISR | TRIG=%d | ECHO(FL,FR,R)=%d,%d,%d | Fren<=%.1f cm\n",
                Pins::US_TRIG,
                Pins::US_ECHO_FL, Pins::US_ECHO_FR, Pins::US_ECHO_REAR,
                static_cast<double>(RobotConfig::US_BRAKE_DISTANCE_CM));
}

void UltrasonicSensor::triggerAll() {
  for (int i = 0; i < 3; ++i) {
    g_echo[i].ready = false;
    g_echo[i].high  = false;
  }
  digitalWrite(Pins::US_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(Pins::US_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(Pins::US_TRIG, LOW);
}

void UltrasonicSensor::update(uint32_t nowMs) {
  if (!initialized_) {
    return;
  }

  if ((nowMs - lastPingMs_) < RobotConfig::US_PING_INTERVAL_MS) {
    return;
  }
  lastPingMs_ = nowMs;

  // 1) Onceki ping'den gelen ISR sonuclarini topla
  for (int i = 0; i < 3; ++i) {
    bool hasResult = false;
    uint32_t pulse = 0;

    noInterrupts();
    if (g_echo[i].ready) {
      hasResult = true;
      pulse = g_echo[i].pulseUs;
      g_echo[i].ready = false;
    }
    interrupts();

    if (hasResult && pulse > 100UL && pulse <= RobotConfig::US_ECHO_TIMEOUT_US) {
      // Ses hizi: ~343 m/s -> gidip donus: cm = pulse_us / 58.3
      float cm = static_cast<float>(pulse) / 58.3f;
      if (cm >= RobotConfig::US_MIN_VALID_CM && cm <= RobotConfig::US_MAX_VALID_CM) {
        missCount_[i] = 0;
        pushSample(i, cm);
        filteredCm_[i] = computeMedian(i);
        continue;
      }
    }

    // Sensor bagli degilse veya menzil disindaysa 3 ardisik kacirmada -1.0 cm'ye dus
    if (missCount_[i] < 5) {
      missCount_[i]++;
    }
    if (missCount_[i] >= 3) {
      filteredCm_[i] = -1.0f;
      sampleCnt_[i]  = 0;
    }
  }

  // 2) On acil engel freni histerezis + 2 ardisik teyit (sahte sifir okumalari eler)
  float minFront = -1.0f;
  if (filteredCm_[0] > 0.0f) minFront = filteredCm_[0];
  if (filteredCm_[1] > 0.0f && (minFront < 0.0f || filteredCm_[1] < minFront)) {
    minFront = filteredCm_[1];
  }

  if (minFront > 0.0f && minFront <= RobotConfig::US_BRAKE_DISTANCE_CM) {
    if (brakeConfirmCnt_ < RobotConfig::US_BRAKE_CONFIRM_COUNT) {
      brakeConfirmCnt_++;
    }
    if (brakeConfirmCnt_ >= RobotConfig::US_BRAKE_CONFIRM_COUNT) {
      frontBrakeLatched_ = true;
    }
  } else if (minFront < 0.0f || minFront >= RobotConfig::US_BRAKE_RELEASE_CM) {
    brakeConfirmCnt_   = 0;
    frontBrakeLatched_ = false;
  }

  // 3) Yeni paralel ping gonder (10 us)
  triggerAll();
}

bool UltrasonicSensor::frontObstacleWarning() const {
  bool flWarn = (filteredCm_[0] > 0.0f && filteredCm_[0] <= RobotConfig::US_WARN_DISTANCE_CM);
  bool frWarn = (filteredCm_[1] > 0.0f && filteredCm_[1] <= RobotConfig::US_WARN_DISTANCE_CM);
  return flWarn || frWarn;
}

void UltrasonicSensor::pushSample(int idx, float cm) {
  samples_[idx][sampleIdx_[idx]] = cm;
  sampleIdx_[idx] = (sampleIdx_[idx] + 1) % 3;
  if (sampleCnt_[idx] < 3) {
    sampleCnt_[idx]++;
  }
}

float UltrasonicSensor::computeMedian(int idx) const {
  if (sampleCnt_[idx] == 0) return -1.0f;
  if (sampleCnt_[idx] == 1) return samples_[idx][0];
  if (sampleCnt_[idx] == 2) return 0.5f * (samples_[idx][0] + samples_[idx][1]);

  float a = samples_[idx][0];
  float b = samples_[idx][1];
  float c = samples_[idx][2];
  // 3 sayinin medyani (dalgalanma / anlik paraziti %100 bastirir)
  if ((a <= b && b <= c) || (c <= b && b <= a)) return b;
  if ((b <= a && a <= c) || (c <= a && a <= b)) return a;
  return c;
}
