#pragma once

// =============================================================================
// PorsukRobot (ROB-24) - Merkezi ESP32-S3-N16R8 WROOM CAM Pin Haritasi (v3.2)
// Kart: Cift Type-C (USB-UART + USB-OTG) Freenove ESP32-S3-WROOM CAM klonu
// Kamera modeli: CAMERA_MODEL_ESP32S3_EYE (OV2640)
// =============================================================================
//
// AYRILMIS / KULLANILMAMASI GEREKEN PINLER (PCB uzerinden dogrulandi):
//   - OV2640 Kamera (_) : GPIO 4–13, 15–18 (14 pin; GPIO 14 bostadir)
//   - OPI PSRAM (*)     : GPIO 35, 36, 37 (ve dahili 33, 34) -- KESINLIKLE KULLANMA
//   - USB-OTG           : GPIO 19 (D-), 20 (D+)
//   - UART0 (USB-UART)  : GPIO 43 (TX), 44 (RX) -- Kod yukleme ve Serial Monitor
//   - Strapping Pinleri : GPIO 0 (BOOT), 45, 46
//
// KULLANILABILIR 12 GPIO PINI VE KART NOTLARI:
//   - Saf bos pinler     : GPIO 1, 3 (ADC1_CH2), 14, 21, 41, 42, 47
//   - Dahili IO2 LED     : GPIO 2  -> Pan servo (dijital PWM cikisi, LED zararsiz)
//   - Dahili RGB LED     : GPIO 48 -> Motor IN4 (dijital PWM cikisi, LED zararsiz)
//   - MicroSD Yuvasi (~) : GPIO 38, 39, 40 (SD takilmayacak; arka yuz pull-up'lari
//                          HC-SR04 donanim testinde dogrulanacak)
// =============================================================================

namespace Pins {

// --- OV2640 Kamera (CAMERA_MODEL_ESP32S3_EYE) ---
constexpr int CAM_PWDN  = -1;
constexpr int CAM_RESET = -1;
constexpr int CAM_XCLK  = 15;
constexpr int CAM_SIOD  = 4;
constexpr int CAM_SIOC  = 5;

constexpr int CAM_Y9    = 16;
constexpr int CAM_Y8    = 17;
constexpr int CAM_Y7    = 18;
constexpr int CAM_Y6    = 12;
constexpr int CAM_Y5    = 10;
constexpr int CAM_Y4    = 8;
constexpr int CAM_Y3    = 9;
constexpr int CAM_Y2    = 11;

constexpr int CAM_VSYNC = 6;
constexpr int CAM_HREF  = 7;
constexpr int CAM_PCLK  = 13;

// --- Kart Uzeri Durum LED'leri (Bilgi amacli) ---
constexpr int ONBOARD_LED = 2;   // PCB uzerinde IO2 LED (SERVO_PAN ile ortak)
constexpr int ONBOARD_RGB = 48;  // PCB uzerinde WS2812 RGB LED (MOTOR_IN4 ile ortak)

// --- ADC1 Telemetri (Wi-Fi ile %100 uyumlu saf ADC1 kanallari) ---
// Sarj temas algilama: 22k / 22k gerilim bolucu + 100nF (5V -> 2.50V)
constexpr int CHARGE_DETECT_ADC = 1;  // ADC1_CH0

// Pil voltaji olcumu: 47k / 22k gerilim bolucu + 100nF (8.4V -> maks. 2.68V)
// Dahili LED yuku yok; fabrika cikisinda JTAG eFuse yakili olmadigindan normal boot'u bozmaz.
constexpr int BATTERY_ADC = 3;  // ADC1_CH2

// --- L298N Motor Surucu (LEDC PWM destekli) ---
// Not: GPIO 48 dahili WS2812 RGB LED ile ortaktir; PWM sirasinda LED yanip sonebilir.
constexpr int MOTOR_IN1 = 14;
constexpr int MOTOR_IN2 = 21;
constexpr int MOTOR_IN3 = 47;
constexpr int MOTOR_IN4 = 48;

// --- 3x HC-SR04 Ultrasonik Mesafe Sensorleri ---
// Not: GPIO 38, 39, 40 bos microSD yuvasina (~) baglidir; arka yuz pull-up etkisi
// ilk ultrasonik donanim testinde dogrulanacaktir.
constexpr int US_TRIG      = 38;
constexpr int US_ECHO_FL   = 39;  // On-Sol (2.2k / 3.2k direnc boluculu)
constexpr int US_ECHO_FR   = 40;  // On-Sag (2.2k / 3.2k direnc boluculu)
constexpr int US_ECHO_REAR = 41;  // Arka   (2.2k / 3.2k direnc boluculu)

// --- 2x SG90 Pan-Tilt Kamera Servolari ---
// Pan (Sag-Sol): 45°–135° (±45°, merkez 90°). Dijital PWM oldugu icin IO2 LED sorun yaratmaz.
// B Plani: Donanim cakismasi olursa arka HC-SR04 iptal edilip GPIO 41 kullanilir.
constexpr int SERVO_PAN  = 2;
// Tilt (Yukari-Asagi): 55°–120° (-35° yukari / +30° asagi, merkez 90°).
constexpr int SERVO_TILT = 42;

// --- Pan-Tilt Yazilimsal Aci Sinirlari (PROJECT_SPEC.md v3.2) ---
constexpr int SERVO_PAN_MIN_DEG     = 45;
constexpr int SERVO_PAN_CENTER_DEG  = 90;
constexpr int SERVO_PAN_MAX_DEG     = 135;

constexpr int SERVO_TILT_MIN_DEG    = 55;
constexpr int SERVO_TILT_CENTER_DEG = 90;
constexpr int SERVO_TILT_MAX_DEG    = 120;

// --- Derleme Zamani Guvenlik Kontrolleri ---
constexpr bool isReservedSystemPin(int pin) {
  return (pin >= 35 && pin <= 37) ||            // OPI PSRAM
         pin == 19 || pin == 20 ||              // USB-OTG
         pin == 43 || pin == 44 ||              // UART0
         pin == 0 || pin == 45 || pin == 46;    // Kullanilmayan Strapping pinleri
}

constexpr bool isCameraPin(int pin) {
  return pin == CAM_XCLK || pin == CAM_SIOD || pin == CAM_SIOC ||
         pin == CAM_Y9 || pin == CAM_Y8 || pin == CAM_Y7 || pin == CAM_Y6 ||
         pin == CAM_Y5 || pin == CAM_Y4 || pin == CAM_Y3 || pin == CAM_Y2 ||
         pin == CAM_VSYNC || pin == CAM_HREF || pin == CAM_PCLK;
}

constexpr int ALL_USER_PINS[12] = {
    CHARGE_DETECT_ADC, BATTERY_ADC,
    MOTOR_IN1, MOTOR_IN2, MOTOR_IN3, MOTOR_IN4,
    US_TRIG, US_ECHO_FL, US_ECHO_FR, US_ECHO_REAR,
    SERVO_PAN, SERVO_TILT
};

constexpr bool hasDuplicateUserPin() {
  for (int i = 0; i < 12; ++i) {
    for (int j = i + 1; j < 12; ++j) {
      if (ALL_USER_PINS[i] == ALL_USER_PINS[j]) {
        return true;
      }
    }
  }
  return false;
}

static_assert(!hasDuplicateUserPin(), "Kullanici pinleri arasinda tekrar eden GPIO var!");
static_assert(!isReservedSystemPin(CHARGE_DETECT_ADC) && !isCameraPin(CHARGE_DETECT_ADC), "CHARGE_DETECT_ADC cakismasi!");
static_assert(!isReservedSystemPin(BATTERY_ADC) && !isCameraPin(BATTERY_ADC), "BATTERY_ADC cakismasi!");
static_assert(!isReservedSystemPin(MOTOR_IN1) && !isCameraPin(MOTOR_IN1), "MOTOR_IN1 cakismasi!");
static_assert(!isReservedSystemPin(MOTOR_IN2) && !isCameraPin(MOTOR_IN2), "MOTOR_IN2 cakismasi!");
static_assert(!isReservedSystemPin(MOTOR_IN3) && !isCameraPin(MOTOR_IN3), "MOTOR_IN3 cakismasi!");
static_assert(!isReservedSystemPin(MOTOR_IN4) && !isCameraPin(MOTOR_IN4), "MOTOR_IN4 cakismasi!");
static_assert(!isReservedSystemPin(US_TRIG) && !isCameraPin(US_TRIG), "US_TRIG cakismasi!");
static_assert(!isReservedSystemPin(US_ECHO_FL) && !isCameraPin(US_ECHO_FL), "US_ECHO_FL cakismasi!");
static_assert(!isReservedSystemPin(US_ECHO_FR) && !isCameraPin(US_ECHO_FR), "US_ECHO_FR cakismasi!");
static_assert(!isReservedSystemPin(US_ECHO_REAR) && !isCameraPin(US_ECHO_REAR), "US_ECHO_REAR cakismasi!");
static_assert(!isReservedSystemPin(SERVO_PAN) && !isCameraPin(SERVO_PAN), "SERVO_PAN cakismasi!");
static_assert(!isReservedSystemPin(SERVO_TILT) && !isCameraPin(SERVO_TILT), "SERVO_TILT cakismasi!");

}  // namespace Pins
