#pragma once

// PorsukRobot (ROB-24) ESP32-S3 gizli ayarlar sablonu
// Kullanim: Bu dosyayi "include/secrets.h" olarak kopyalayin ve kendi bilgilerinizi yazin.
// "include/secrets.h" dosyasi .gitignore ile korunur; ASLA Git'e eklemeyin.

// ESP32-S3 yalnizca 2.4 GHz Wi-Fi aglarina baglanabilir (5 GHz desteklemez).
#define WIFI_SSID      "YOUR_24GHZ_WIFI_SSID"
#define WIFI_PASSWORD  "YOUR_WIFI_PASSWORD"

// Ileriki adimlarda (Adim 5+) Python FastAPI WebSocket sunucu baglantisi icin:
#define WS_SERVER_HOST "192.168.1.100"
#define WS_SERVER_PORT 8000
#define WS_SERVER_PATH "/ws/robot"
#define WS_AUTH_TOKEN  "CHANGE_ME_ROBOT_TOKEN"
