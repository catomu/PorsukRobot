#pragma once

#include <stdint.h>

// =============================================================================
// PorsukRobot (ROB-24) - Merkezi Gömülü Yazilim Sabitleri
// =============================================================================

namespace RobotConfig {

// Video akis ayarlari (320x240 QVGA, >= 10 FPS hedefi, TCP tikanmasini onleyen sinir)
constexpr uint32_t FRAME_INTERVAL_MS     = 55;   // ~18 FPS dengeli canli yayin
constexpr int      CAMERA_JPEG_QUALITY   = 14;   // 10-63 arasi (dusuk = yuksek kalite)
constexpr int      CAMERA_XCLK_FREQ_HZ   = 20000000;

// Guvenlik ve zaman asimlari (PROJECT_SPEC.md v3.2)
constexpr uint32_t FAILSAFE_TIMEOUT_MS   = 800;  // <= 1000 ms hedefi icin 800 ms guvenlik marji
constexpr uint32_t TELEMETRY_INTERVAL_MS = 500;  // Saniyede 2 telemetri paketi
constexpr uint32_t WS_RECONNECT_MS       = 3000;
constexpr uint32_t STATUS_LOG_INTERVAL_MS = 5000;

}  // namespace RobotConfig
