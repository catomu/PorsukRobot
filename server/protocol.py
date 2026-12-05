"""PorsukRobot (ROB-24) WebSocket mesaj sozlesmesi (PROJECT_SPEC.md v3.3 Bolum 7.2)."""

from __future__ import annotations

from typing import Literal, Union

from pydantic import BaseModel, Field

# Pan-Tilt yazilimsal aci sinirlari (include/pins.h ile birebir ayni)
PAN_MIN_DEG = 45
PAN_CENTER_DEG = 90
PAN_MAX_DEG = 135

TILT_MIN_DEG = 75
TILT_CENTER_DEG = 90
TILT_MAX_DEG = 120


# --- Sunucu -> Robot Komutlari ---

class DriveCommand(BaseModel):
    type: Literal["drive"] = "drive"
    seq: int = Field(ge=0)
    left: int = Field(ge=-255, le=255)
    right: int = Field(ge=-255, le=255)
    duration_ms: int = Field(default=450, ge=0, le=5000)


class ServoCommand(BaseModel):
    type: Literal["servo"] = "servo"
    seq: int = Field(ge=0)
    pan: int = Field(default=PAN_CENTER_DEG, ge=PAN_MIN_DEG, le=PAN_MAX_DEG)
    tilt: int = Field(default=TILT_CENTER_DEG, ge=TILT_MIN_DEG, le=TILT_MAX_DEG)


class ModeCommand(BaseModel):
    type: Literal["mode"] = "mode"
    seq: int = Field(default=0, ge=0)
    brake_override: bool = False
    docking_active: bool = False
    stream_enabled: bool | None = None


class HeartbeatMessage(BaseModel):
    type: Literal["heartbeat"] = "heartbeat"
    ts: int = Field(ge=0)


ClientToRobotCommand = Union[DriveCommand, ServoCommand, ModeCommand]


# --- Robot -> Sunucu Mesajlari ---

class TelemetryMessage(BaseModel):
    type: Literal["telemetry"] = "telemetry"
    dist_fl: float = -1.0
    dist_fr: float = -1.0
    dist_rear: float = -1.0
    v_bat: float = 0.0
    charging: bool = False
    brake_active: bool = False
    pan_angle: int = PAN_CENTER_DEG
    tilt_angle: int = TILT_CENTER_DEG
    # Ek tanilama alanlari (opsiyonel)
    rssi: int | None = None
    free_psram_kb: int | None = None
    fps: float | None = None
    failsafe_active: bool = False


class AckMessage(BaseModel):
    type: Literal["ack"] = "ack"
    seq: int = Field(ge=0)
    ok: bool = True
    note: str | None = None


def parse_client_command(payload: dict) -> ClientToRobotCommand:
    """Istemciden gelen JSON komutu dogrular; hataliysa ValueError firlatir."""
    msg_type = payload.get("type")
    if msg_type == "drive":
        return DriveCommand.model_validate(payload)
    if msg_type == "servo":
        return ServoCommand.model_validate(payload)
    if msg_type == "mode":
        return ModeCommand.model_validate(payload)
    raise ValueError(f"Desteklenmeyen komut tipi: {msg_type!r}")
