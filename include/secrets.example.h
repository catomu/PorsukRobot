#pragma once

// PorsukRobot (ROB-24) ESP32-S3 gizli ayarlar sablonu
// Kullanim: Bu dosyayi "include/secrets.h" olarak kopyalayin ve kendi bilgilerinizi yazin.
// "include/secrets.h" dosyasi .gitignore ile korunur; ASLA Git'e eklemeyin.

// 1) Birincil 2.4 GHz Wi-Fi agi (ESP32-S3 5 GHz desteklemez)
#define WIFI_SSID           "YOUR_24GHZ_WIFI_SSID"
#define WIFI_PASSWORD       "YOUR_WIFI_PASSWORD"

// Mod 1 (Yerel Ag: ws://IP:8000, TLS=0) veya Mod 2 (Bulut: wss://alan-adi:443, TLS=1)
#define WS_SERVER_HOST      "192.168.1.100"
#define WS_SERVER_PORT      8000
#define WS_SERVER_PATH      "/ws/robot"
#define WS_AUTH_TOKEN       "CHANGE_ME_ROBOT_TOKEN"
#define WS_USE_TLS          0

// 2) Yedek mobil erisim noktasi (birincil ag bulunamazsa otomatik denenir)
#define HOTSPOT_SSID        "YOUR_MOBILE_HOTSPOT_SSID"
#define HOTSPOT_PASSWORD    "YOUR_MOBILE_HOTSPOT_PASSWORD"
#define HOTSPOT_SERVER_HOST "192.168.1.100"
#define HOTSPOT_SERVER_PORT 8000
#define HOTSPOT_USE_TLS     0
