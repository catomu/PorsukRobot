#pragma once

#include <WebSocketsClient.h>
#include <stddef.h>
#include <stdint.h>

#include "robot_state.h"

class WsProtocol {
 public:
  ~WsProtocol();

  void begin(RobotState* state,
             const char* serverHost = nullptr,
             uint16_t serverPort = 0,
             bool useTls = false);
  void loop();

  bool isConnected() const { return connected_; }
  bool sendFrame(const uint8_t* jpegBuf, size_t len);
  void sendTelemetry(float currentFps);

 private:
  bool ensureTxBuffer(size_t payloadLen);
  void handleEvent(WStype_t type, uint8_t* payload, size_t length);
  void handleTextMessage(const uint8_t* payload, size_t length);
  void sendAck(int seq, bool ok, const char* note);

  WebSocketsClient ws_;
  RobotState* state_ = nullptr;
  uint8_t* txBuf_ = nullptr;
  size_t txBufCap_ = 0;
  bool connected_ = false;
};
