#pragma once

#include <stdint.h>

// =============================================================================
// PorsukRobot (ROB-24) - Merkezi Gomulu Yazilim & Kalibrasyon Sabitleri
// Donanim toplandiktan sonra hiz, yon, fren esigi, servo trim ve ADC ayarlari
// yalnizca bu dosyadaki sabitler degistirilerek ince ayarlanir.
// =============================================================================

namespace RobotConfig {

// --- Video Akisi & Termal Yonetim (320x240 QVGA, Talep Uzerine Yayin) ---
constexpr uint32_t FRAME_INTERVAL_MS          = 75;        // ~13 FPS (Wi-Fi tikanmasini onler, >=10 FPS kriterini saglar)
constexpr uint32_t STREAM_WARMUP_MS           = 2000;      // WS baglaninca ilk 2 sn hattin oturmasini bekle
constexpr uint32_t STREAM_STALL_THRESHOLD_MS  = 320;       // Tek kare gonderimi >=320 ms surerse ag sikisik say (mobil hotspot+TLS uyumlu)
constexpr uint32_t STREAM_BACKOFF_MS          = 120;       // Sikismada kisa kare atlama (1.6 FPS kilitlenmesini onler)
constexpr int      CAMERA_JPEG_QUALITY        = 20;        // 10-63 arasi (20 = ~5 KB hizli JPEG, ArUco net kalir)
constexpr int      CAMERA_XCLK_FREQ_HZ    = 10000000;  // 10 MHz (20 MHz'in 2420 MHz Kanal-3 Wi-Fi harmonigini onler)
constexpr bool     CAMERA_ROTATE_180      = true;      // ESP32-S3 CAM ters (USB-C yukari) montaj -> 0 ms donanimsal vflip+hmirror
constexpr bool     STREAM_DEFAULT_ON      = true;      // Baglantida canli yayin acik baslar

// --- Ag, Kalp Atisi ve Guvenlik Zaman Asimlari ---
constexpr uint32_t WIFI_CONNECT_TIMEOUT_MS = 15000;    // Ev Wi-Fi bulunamazsa Mod 0 SoftAP'a gecer
constexpr uint32_t FAILSAFE_TIMEOUT_MS     = 800;      // <= 1000 ms kriteri icin 800 ms marj
constexpr uint32_t TELEMETRY_INTERVAL_MS   = 400;      // 2.5 Hz telemetri gonderimi
constexpr uint32_t WS_RECONNECT_MS         = 3000;
constexpr uint32_t STATUS_LOG_INTERVAL_MS  = 2000;     // 2 sn periyodik Serial tanilama ozeti

// --- L298N Motor Surucu (LEDC_TIMER_1, Kanallar 1..4 — Kamera Timer 0'dan izole) ---
constexpr uint32_t MOTOR_PWM_FREQ_HZ       = 1000;     // 1 kHz sessiz ve yuksek torklu DC PWM
constexpr uint8_t  MOTOR_PWM_RES_BITS      = 8;        // 0..255
constexpr uint32_t MOTOR_DIR_DEADTIME_MS   = 100;      // Yon degisiminde 5A BMS kilitlemesini onleyen bekleme
constexpr uint32_t MOTOR_RAMP_INTERVAL_MS  = 20;       // Yumusak PWM rampa periyodu
constexpr int      MOTOR_MIN_START_PWM     = 135;      // L298N olu bolgesini (0-130 PWM vizilti) atlayan ilk adim
constexpr int      MOTOR_RAMP_STEP         = 45;       // Her 20 ms'de +45 PWM (~40 ms'de tam hiz, 3 kademeli BMS korumali)
constexpr uint32_t MOTOR_DEFAULT_PULSE_MS  = 450;
constexpr uint32_t MOTOR_MAX_PULSE_MS      = 5000;
// Donanim testinde (Kapi 2) sol veya sag tekerlek ters donerse yalnizca true yapin:
constexpr bool     MOTOR_INVERT_LEFT       = false;
constexpr bool     MOTOR_INVERT_RIGHT      = false;

// --- 2x SG90 Pan-Tilt Servolar (LEDC_TIMER_2, Kanallar 5..6 — 50 Hz, 14-bit) ---
constexpr uint32_t SERVO_PWM_FREQ_HZ       = 50;       // 20 ms standart servo periyodu
constexpr uint8_t  SERVO_PWM_RES_BITS      = 14;       // 16384 adim (~1.22 us hassasiyet)
constexpr uint32_t SERVO_MIN_PULSE_US      = 500;      // 0 derece darbe genisligi (us)
constexpr uint32_t SERVO_MAX_PULSE_US      = 2400;     // 180 derece darbe genisligi (us)
constexpr int      SERVO_STEP_DEG           = 2;        // Kablo demetini yormayan yavas adim
constexpr uint32_t SERVO_STEP_INTERVAL_MS   = 18;       // ~110 deg/sn yumusak donus
constexpr uint32_t SERVO_PAN_IDLE_DETACH_MS = 450;      // Hedefte 450 ms sonra Pan PWM kes (SG90 mezdeke titremesini onler)
// Mekanik 90 derece merkezleme ince ayari (-10..+10 deg):
constexpr int      SERVO_PAN_TRIM_DEG      = 5;
constexpr int      SERVO_TILT_TRIM_DEG     = 0;

// --- 3x HC-SR04 Ultrasonik Sensorler (Bloklamasiz ISR + Medyan Filtre) ---
constexpr uint32_t US_PING_INTERVAL_MS     = 65;       // 65 ms (>60 ms yanki sonumleme suresi)
constexpr uint32_t US_ECHO_TIMEOUT_US      = 16000;    // ~275 cm ust sinir (takili pini eler)
constexpr float    US_MIN_VALID_CM         = 2.0f;
constexpr float    US_MAX_VALID_CM         = 250.0f;
constexpr float    US_WARN_DISTANCE_CM     = 32.0f;    // Yakin engel uyari esigi
constexpr float    US_BRAKE_DISTANCE_CM    = 22.0f;    // <= 22 cm on engelde yerel acil fren (200 PWM guvenli durma payli)
constexpr float    US_BRAKE_RELEASE_CM     = 25.0f;    // Fren titremesini onleyen histerezis
constexpr uint8_t  US_BRAKE_CONFIRM_COUNT  = 2;        // Sahte sifir okumaya karsi 2 ardisik teyit

// --- ADC1 Pil (GPIO 3) ve Sarj Temas (GPIO 1) Kalibrasyonu ---
constexpr uint32_t POWER_SAMPLE_INTERVAL_MS = 500;
constexpr uint8_t  ADC_AVG_SAMPLES          = 12;
// Pil gerilim bolucu: 47k / 22k -> oran = (47 + 22) / 22 = 3.13636
constexpr float    BATTERY_DIVIDER_RATIO    = 69.0f / 22.0f;
constexpr float    BATTERY_CAL_FACTOR       = 1.15f;   // Multimetreye gore kalibre edildi (KL1=7.78V / ham=6.74V)
// Sarj temas bolucu: 22k / 22k -> oran = 2.00 (1N5822 diyot oncesi ~5.0V -> 2.50V)
constexpr float    CHARGE_DIVIDER_RATIO     = 2.00f;
constexpr float    CHARGE_CAL_FACTOR        = 1.00f;
constexpr float    CHARGE_DETECT_MIN_V      = 2.50f;   // >= 2.5V dis besleme = sarj temasi var (yuk altinda sarkma + ADC sapma payli)
constexpr uint8_t  CHARGE_CONFIRM_COUNT     = 2;

// --- Mod 0 (SoftAP Kurtarici Mod — Ev Wi-Fi yokken veya BOOT tusuna basiliyken) ---
constexpr const char* SOFTAP_SSID           = "PorsukRobot-AP";
constexpr const char* SOFTAP_PASSWORD       = "porsuk2026";  // WPA2 en az 8 karakter
constexpr uint16_t    SOFTAP_HTTP_PORT      = 80;
constexpr uint16_t    SOFTAP_STREAM_PORT    = 81;

}  // namespace RobotConfig
