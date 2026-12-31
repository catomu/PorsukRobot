#include "motor_driver.h"

#include <Arduino.h>
#include <driver/ledc.h>

#include "config.h"
#include "pins.h"

namespace {

constexpr ledc_mode_t  kMotorMode  = LEDC_LOW_SPEED_MODE;
constexpr ledc_timer_t kMotorTimer = LEDC_TIMER_1;  // Timer 0 kameraya ayrildi!

constexpr ledc_channel_t kChIn1 = LEDC_CHANNEL_1;
constexpr ledc_channel_t kChIn2 = LEDC_CHANNEL_2;
constexpr ledc_channel_t kChIn3 = LEDC_CHANNEL_3;
constexpr ledc_channel_t kChIn4 = LEDC_CHANNEL_4;

int clampPwm(int val) {
  if (val < -255) return -255;
  if (val > 255) return 255;
  return val;
}

int signOf(int val) {
  if (val > 0) return 1;
  if (val < 0) return -1;
  return 0;
}

}  // namespace

bool MotorDriver::begin() {
  ledc_timer_config_t timerCfg = {};
  timerCfg.speed_mode      = kMotorMode;
  timerCfg.duty_resolution = static_cast<ledc_timer_bit_t>(RobotConfig::MOTOR_PWM_RES_BITS);
  timerCfg.timer_num       = kMotorTimer;
  timerCfg.freq_hz         = RobotConfig::MOTOR_PWM_FREQ_HZ;
  timerCfg.clk_cfg         = LEDC_AUTO_CLK;

  if (ledc_timer_config(&timerCfg) != ESP_OK) {
    Serial.println("[MOTOR HATA] LEDC_TIMER_1 yapilandirilamadi!");
    return false;
  }

  const int pins[4] = {Pins::MOTOR_IN1, Pins::MOTOR_IN2, Pins::MOTOR_IN3, Pins::MOTOR_IN4};
  const ledc_channel_t chans[4] = {kChIn1, kChIn2, kChIn3, kChIn4};

  for (int i = 0; i < 4; ++i) {
    ledc_channel_config_t chCfg = {};
    chCfg.gpio_num   = pins[i];
    chCfg.speed_mode = kMotorMode;
    chCfg.channel    = chans[i];
    chCfg.timer_sel  = kMotorTimer;
    chCfg.duty       = 0;
    chCfg.hpoint     = 0;

    if (ledc_channel_config(&chCfg) != ESP_OK) {
      Serial.printf("[MOTOR HATA] LEDC kanal %d (GPIO %d) yapilandirilamadi!\n", i + 1, pins[i]);
      return false;
    }
  }

  initialized_ = true;
  hardStop();
  Serial.printf("[MOTOR] OK: LEDC_TIMER_1 (%lu Hz, %u-bit) | IN1-4=%d,%d,%d,%d | Deadtime=%lu ms\n",
                static_cast<unsigned long>(RobotConfig::MOTOR_PWM_FREQ_HZ),
                static_cast<unsigned>(RobotConfig::MOTOR_PWM_RES_BITS),
                Pins::MOTOR_IN1, Pins::MOTOR_IN2, Pins::MOTOR_IN3, Pins::MOTOR_IN4,
                static_cast<unsigned long>(RobotConfig::MOTOR_DIR_DEADTIME_MS));
  return true;
}

void MotorDriver::setTarget(int leftPwm, int rightPwm) {
  left_.target  = clampPwm(leftPwm);
  right_.target = clampPwm(rightPwm);
}

void MotorDriver::hardStop() {
  uint32_t now = millis();
  uint32_t zeroMark = (now == 0) ? 1UL : now;

  left_.target  = 0;
  left_.current = 0;
  left_.deadtimeUntilMs = 0;
  left_.zeroSinceMs = zeroMark;

  right_.target  = 0;
  right_.current = 0;
  right_.deadtimeUntilMs = 0;
  right_.zeroSinceMs = zeroMark;

  writeHardware(0, 0);
}

void MotorDriver::update(uint32_t nowMs) {
  if (!initialized_) {
    return;
  }
  if ((nowMs - lastRampMs_) < RobotConfig::MOTOR_RAMP_INTERVAL_MS) {
    return;
  }
  lastRampMs_ = nowMs;

  stepSide(left_, nowMs);
  stepSide(right_, nowMs);
  writeHardware(left_.current, right_.current);
}

void MotorDriver::stepSide(ChannelState& ch, uint32_t nowMs) {
  // 1) Yon degisimi olu zamanindaysak 0'da bekle
  if (ch.deadtimeUntilMs != 0) {
    if (static_cast<int32_t>(nowMs - ch.deadtimeUntilMs) < 0) {
      ch.current = 0;
      return;
    }
    ch.deadtimeUntilMs = 0;
  }

  // 1b) Motor zaten >= MOTOR_DIR_DEADTIME_MS boyunca sifirda durduysa eski yon hafizasini temizle
  //     (park sirasinda 350 ms durduktan sonraki 110 ms donus darbesinde tek teker gecikmesini onler)
  if (ch.current == 0 && ch.lastNonZeroSign != 0 && ch.zeroSinceMs != 0 &&
      (nowMs - ch.zeroSinceMs) >= RobotConfig::MOTOR_DIR_DEADTIME_MS) {
    ch.lastNonZeroSign = 0;
  }

  int curSign = signOf(ch.current);
  int tgtSign = signOf(ch.target);

  // 2) Ters yone gecis algilandi (+ -> - veya - -> +) -> once 0'a in, sonra 100 ms bekle
  if (tgtSign != 0 && curSign != 0 && tgtSign != curSign) {
    ch.current = 0;
    ch.deadtimeUntilMs = nowMs + RobotConfig::MOTOR_DIR_DEADTIME_MS;
    ch.lastNonZeroSign = 0;
    ch.zeroSinceMs = (nowMs == 0) ? 1UL : nowMs;
    return;
  }
  if (curSign == 0 && tgtSign != 0 && ch.lastNonZeroSign != 0 && tgtSign != ch.lastNonZeroSign) {
    ch.current = 0;
    ch.deadtimeUntilMs = nowMs + RobotConfig::MOTOR_DIR_DEADTIME_MS;
    ch.lastNonZeroSign = 0;
    ch.zeroSinceMs = (nowMs == 0) ? 1UL : nowMs;
    return;
  }

  // 3) Yumusak ama olu bolgesiz PWM rampa:
  //    - 0'dan kalkista L298N olu bolgesini (0-130 PWM "iip" viziltisi) atlayip 135'ten baslar
  //    - Dururken (target=0) <=135 altina inince uzatmadan 0'a keser (kuyruk viziltisini onler)
  if (ch.current == 0 && tgtSign != 0) {
    int absTgt = (ch.target >= 0) ? ch.target : -ch.target;
    int kick   = (absTgt > RobotConfig::MOTOR_MIN_START_PWM)
                     ? RobotConfig::MOTOR_MIN_START_PWM
                     : absTgt;
    ch.current = tgtSign * kick;
  } else {
    int diff = ch.target - ch.current;
    if (diff > RobotConfig::MOTOR_RAMP_STEP) {
      ch.current += RobotConfig::MOTOR_RAMP_STEP;
    } else if (diff < -RobotConfig::MOTOR_RAMP_STEP) {
      ch.current -= RobotConfig::MOTOR_RAMP_STEP;
    } else {
      ch.current = ch.target;
    }
    if (ch.target == 0 && ch.current != 0) {
      int absCur = (ch.current >= 0) ? ch.current : -ch.current;
      if (absCur < RobotConfig::MOTOR_MIN_START_PWM) {
        ch.current = 0;
      }
    }
  }

  if (ch.current != 0) {
    ch.lastNonZeroSign = signOf(ch.current);
    ch.zeroSinceMs = 0;
  } else if (ch.zeroSinceMs == 0) {
    ch.zeroSinceMs = (nowMs == 0) ? 1UL : nowMs;
  }
}

void MotorDriver::writeHardware(int leftPwm, int rightPwm) {
  if (!initialized_) {
    return;
  }

  int effLeft  = RobotConfig::MOTOR_INVERT_LEFT  ? -leftPwm  : leftPwm;
  int effRight = RobotConfig::MOTOR_INVERT_RIGHT ? -rightPwm : rightPwm;

  // Sol kanal: IN1 (ileri), IN2 (geri)
  if (effLeft > 0) {
    setChannelDuty(kChIn1, static_cast<uint32_t>(effLeft));
    setChannelDuty(kChIn2, 0);
  } else if (effLeft < 0) {
    setChannelDuty(kChIn1, 0);
    setChannelDuty(kChIn2, static_cast<uint32_t>(-effLeft));
  } else {
    setChannelDuty(kChIn1, 0);
    setChannelDuty(kChIn2, 0);
  }

  // Sag kanal: IN3 (ileri), IN4 (geri)
  if (effRight > 0) {
    setChannelDuty(kChIn3, static_cast<uint32_t>(effRight));
    setChannelDuty(kChIn4, 0);
  } else if (effRight < 0) {
    setChannelDuty(kChIn3, 0);
    setChannelDuty(kChIn4, static_cast<uint32_t>(-effRight));
  } else {
    setChannelDuty(kChIn3, 0);
    setChannelDuty(kChIn4, 0);
  }
}

void MotorDriver::setChannelDuty(int ledcChannel, uint32_t duty) {
  auto ch = static_cast<ledc_channel_t>(ledcChannel);
  ledc_set_duty(kMotorMode, ch, duty);
  ledc_update_duty(kMotorMode, ch);
}
