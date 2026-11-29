#pragma once

// =============================================================================
// PorsukRobot (ROB-24) - Merkezi ESP32-S3-N16R8 WROOM CAM Pin Haritasi
// Kart: Cift Type-C (USB-UART + USB-OTG) Freenove ESP32-S3-WROOM CAM klonu
// Kamera modeli: CAMERA_MODEL_ESP32S3_EYE
// =============================================================================
//
// AYRILMIS / KULLANILMAMASI GEREKEN PINLER (PCB uzerinden dogrulandi):
//   - OV2640 Kamera (_) : GPIO 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 15, 16, 17, 18
//   - OPI PSRAM (*)     : GPIO 35, 36, 37 (ve dahili 33, 34) -- KESINLIKLE KULLANMA
//   - USB-OTG           : GPIO 19 (D-), 20 (D+)
//   - UART0 (USB-UART)  : GPIO 43 (TX), 44 (RX) -- Kod yukleme ve Serial Monitor
//   - Strapping Pinleri : GPIO 0 (BOOT), 3, 45, 46
//
// KART UZERINDEKI DAHILI CEVRE BIRIMLERI:
//   - Dahili Tek LED    : GPIO 2  (PCB uzerinde "IO2")
//   - Dahili RGB LED    : GPIO 48 (PCB uzerinde "48", WS2812)
//   - MicroSD Yuvasi (~): GPIO 38, 39, 40 (SD takilmayacak; arka yuzde pull-up direncleri var)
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

// --- Kart Uzeri Durum LED'leri ---
constexpr int ONBOARD_LED = 2;   // PCB uzerinde IO2 LED
constexpr int ONBOARD_RGB = 48;  // PCB uzerinde WS2812 RGB LED

// --- ADC Telemetri (Adim 4'te donanimda dogrulanacak) ---
// Sarj temas algilama: 22k / 22k gerilim bolucu + 100nF (5V -> 2.50V)
constexpr int CHARGE_DETECT_ADC = 1;  // ADC1_CH0 (tamamen bos ve guvenli)

// NOT (Adim 4 - Pil Voltaji ADC):
// PROJECT_SPEC.md Tablo 1'de GPIO 2 (ADC1_CH1, 47k/22k bolucu + 100nF) planlanmistir;
// ancak bu kartta GPIO 2 uzerinde dahili "IO2" LED baglidir ve yuksek empedansli
// 47k/22k gerilim bolucuyu yukleyerek olcumu bozabilir.
// Adim 4'te once multimetre/ADC ile kontrol edilecek; bozuyorsa bos ve guvenli bir
// ADC pinine (or. GPIO 14 [ADC2_CH3 - ESP32-S3'te Wi-Fi arbiter + coklu ornek/retry
// ile; bu durumda L298N MOTOR_IN1 <-> GPIO 2 takas edilebilir]) gecilecektir.
constexpr int BATTERY_ADC = 2;  // Adim 4'te dogrulanacak / gerekirse degistirilecek

// --- L298N Motor Surucu (Adim 3 - LEDC PWM destekli) ---
// NOT: Adim 4'te pil ADC'si GPIO 14'e tasinirsa MOTOR_IN1 dijital cikis olarak GPIO 2'ye alinabilir.
// NOT: GPIO 48 dahili WS2812 RGB LED ile ortaktir; PWM surusunde RGB LED yanip sonebilir (Adim 3'te teyit edilecek).
constexpr int MOTOR_IN1 = 14;
constexpr int MOTOR_IN2 = 21;
constexpr int MOTOR_IN3 = 47;
constexpr int MOTOR_IN4 = 48;

// --- 3x HC-SR04 Ultrasonik Mesafe Sensorleri (Adim 4) ---
// NOT: GPIO 38, 39, 40 karttaki microSD yuvasina (~) baglidir. SD kart takilmayacaktir;
// ancak PCB arka yuzundeki pull-up direnclerinin 2.2k/3.2k Echo direnc bolucusune etkisi
// Adim 4'te donanimda olculerek dogrulanacaktir.
constexpr int US_TRIG      = 38;
constexpr int US_ECHO_FL   = 39;  // On-Sol (2.2k / 3.2k direnc boluculu)
constexpr int US_ECHO_FR   = 40;  // On-Sag (2.2k / 3.2k direnc boluculu)
constexpr int US_ECHO_REAR = 41;  // Arka   (2.2k / 3.2k direnc boluculu)

// --- Kamera Tilt Servosu SG90 (Adim 3) ---
constexpr int SERVO_TILT = 42;

// --- Derleme Zamani Guvenlik Kontrolleri ---
constexpr bool isReservedSystemPin(int pin) {
  return (pin >= 35 && pin <= 37) ||  // OPI PSRAM
         pin == 19 || pin == 20 ||    // USB-OTG
         pin == 43 || pin == 44 ||    // UART0
         pin == 0 || pin == 3 || pin == 45 || pin == 46;  // Strapping
}

constexpr bool isCameraPin(int pin) {
  return pin == CAM_XCLK || pin == CAM_SIOD || pin == CAM_SIOC ||
         pin == CAM_Y9 || pin == CAM_Y8 || pin == CAM_Y7 || pin == CAM_Y6 ||
         pin == CAM_Y5 || pin == CAM_Y4 || pin == CAM_Y3 || pin == CAM_Y2 ||
         pin == CAM_VSYNC || pin == CAM_HREF || pin == CAM_PCLK;
}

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
static_assert(!isReservedSystemPin(SERVO_TILT) && !isCameraPin(SERVO_TILT), "SERVO_TILT cakismasi!");

}  // namespace Pins
