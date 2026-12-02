#pragma once

#include <stdint.h>
#include "esp_camera.h"

class CameraModule {
 public:
  bool begin();
  camera_fb_t* capture();
  void release(camera_fb_t* fb);

  uint16_t sensorPid() const { return sensorPid_; }
  bool isReady() const { return ready_; }

 private:
  bool ready_ = false;
  uint16_t sensorPid_ = 0;
};
