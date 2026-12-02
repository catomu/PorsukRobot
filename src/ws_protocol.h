#pragma once

#include <WebSocketsClient.h>
#include <stddef.h>
#include <stdint.h>

#include "robot_state.h"

class WsProtocol {
 public:
  void begin(RobotState* state);
  void loop();

  bool isConnected() const { return connected_; }
  bool sendFrame(const uint8_t* jpegBuf, size_t len);
  void sendTelemetry(float currentFps);

 private:
  void handleEvent(WStype_t type, uint8_t* payload, size_t length);
  void handleTextMessage(const uint8_t* payload, size_t length);
  void sendAck(int seq, bool ok, const char* note);

  WebSocketsClient ws_;
  RobotState* state_ = nullptr;
  bool connected_ = false;
};
