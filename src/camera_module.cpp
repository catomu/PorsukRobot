#include "camera_module.h"

#include <Arduino.h>

#include "config.h"
#include "pins.h"

bool CameraModule::begin() {
  if (!psramFound()) {
    Serial.println("[KRITIK HATA] OPI PSRAM algilanamadi!");
    return false;
  }

  Serial.printf("[PSRAM] OK: Toplam = %.2f MB | Bos = %.2f MB\n",
                ESP.getPsramSize() / 1048576.0f,
                ESP.getFreePsram() / 1048576.0f);

  camera_config_t config = {};
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer   = LEDC_TIMER_0;
  config.pin_d0       = Pins::CAM_Y2;
  config.pin_d1       = Pins::CAM_Y3;
  config.pin_d2       = Pins::CAM_Y4;
  config.pin_d3       = Pins::CAM_Y5;
  config.pin_d4       = Pins::CAM_Y6;
  config.pin_d5       = Pins::CAM_Y7;
  config.pin_d6       = Pins::CAM_Y8;
  config.pin_d7       = Pins::CAM_Y9;
  config.pin_xclk     = Pins::CAM_XCLK;
  config.pin_pclk     = Pins::CAM_PCLK;
  config.pin_vsync    = Pins::CAM_VSYNC;
  config.pin_href     = Pins::CAM_HREF;
  config.pin_sccb_sda = Pins::CAM_SIOD;
  config.pin_sccb_scl = Pins::CAM_SIOC;
  config.pin_pwdn     = Pins::CAM_PWDN;
  config.pin_reset    = Pins::CAM_RESET;

  config.xclk_freq_hz = RobotConfig::CAMERA_XCLK_FREQ_HZ;
  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size   = FRAMESIZE_QVGA;  // 320x240
  config.jpeg_quality = RobotConfig::CAMERA_JPEG_QUALITY;
  config.fb_count     = 2;
  config.fb_location  = CAMERA_FB_IN_PSRAM;
  config.grab_mode    = CAMERA_GRAB_LATEST;

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("[HATA] esp_camera_init basarisiz: 0x%x\n", static_cast<unsigned>(err));
    return false;
  }

  sensor_t* sensor = esp_camera_sensor_get();
  if (sensor) {
    sensorPid_ = sensor->id.PID;
    if (RobotConfig::CAMERA_ROTATE_180) {
      sensor->set_vflip(sensor, 1);
      sensor->set_hmirror(sensor, 1);
    }
    Serial.printf("[CAM] Sensor OK: PID=0x%02X | 320x240 QVGA | Kalite=%d | Ters180=%d\n",
                  sensorPid_,
                  RobotConfig::CAMERA_JPEG_QUALITY,
                  RobotConfig::CAMERA_ROTATE_180 ? 1 : 0);
  }

  // Donanim yolunu tek test karesiyle dogrula
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    Serial.println("[HATA] Ilk test karesi yakalanamadi!");
    return false;
  }
  Serial.printf("[CAM] Ilk kare OK: %u bayt (%dx%d)\n",
                static_cast<unsigned>(fb->len),
                fb->width,
                fb->height);
  esp_camera_fb_return(fb);

  ready_ = true;
  return true;
}

camera_fb_t* CameraModule::capture() {
  if (!ready_) {
    return nullptr;
  }
  return esp_camera_fb_get();
}

void CameraModule::release(camera_fb_t* fb) {
  if (fb) {
    esp_camera_fb_return(fb);
  }
}
