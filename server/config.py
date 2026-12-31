"""Ortam degiskenleri ve merkezi sunucu/arayuz yapilandirmasi (.env dosyasindan okunur)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT_ROOT / "web"
load_dotenv(PROJECT_ROOT / ".env")


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


@dataclass(frozen=True)
class Settings:
    # Sunucu ag ayarlari
    server_host: str = "0.0.0.0"
    server_port: int = 8000

    # Web arayuzu kimlik dogrulama (.env)
    admin_username: str = "admin"
    admin_password: str = "CHANGE_ME_STRONG_PASSWORD"
    session_secret: str = "CHANGE_ME_LONG_RANDOM_HEX_SECRET"
    session_cookie_name: str = "porsuk_session"
    session_ttl_seconds: int = 43200  # 12 saat

    # Robot WebSocket kimlik dogrulama
    robot_auth_token: str = "CHANGE_ME_ROBOT_TOKEN"

    # Yerel veritabani ve fotograf arsivi (.gitignore icinde)
    database_path: str = "data/porsukrobot.db"
    photo_dir: str = "captures/photos"
    save_photos_to_disk: bool = True  # Mod 2 bulutta gizlilik icin False yapilir
    deployment_env: str = "yerel"     # "yerel" (Mod 1) veya "uzak" (Mod 2)

    # Kalp atisi ve zaman asimi sabitleri
    heartbeat_interval_ms: int = 300
    fps_stale_timeout_s: float = 2.5

    # Merkezi surus ve kalibrasyon sabitleri (donanim bitince tek yerden ayarlanir)
    drive_speed_slow: int = 115
    drive_speed_normal: int = 200
    drive_speed_min: int = 80
    drive_speed_max: int = 230
    drive_pulse_ms: int = 450
    drive_repeat_ms: int = 220

    # Pan-Tilt aci sinirlari (include/pins.h ile birebir eslesir)
    pan_min_deg: int = 45
    pan_center_deg: int = 90
    pan_max_deg: int = 135
    tilt_min_deg: int = 55
    tilt_center_deg: int = 90
    tilt_max_deg: int = 120

    # Ultrasonik engel esikleri (cm)
    obstacle_warn_cm: float = 32.0
    obstacle_brake_cm: float = 22.0
    sensor_max_display_cm: float = 100.0

    # 2S Li-Ion 18650 pil voltaj esikleri (V)
    battery_min_v: float = 6.6
    battery_warn_v: float = 7.1
    battery_max_v: float = 8.4

    # ArUco otomatik park ve kamera kalibrasyon sabitleri (tek merkezden ince ayar)
    aruco_dict_name: str = "DICT_5X5_50"
    aruco_marker_id: int = 0
    aruco_marker_size_cm: float = 8.0
    camera_calibration_path: str = "docking/calibration_ov2640.json"
    dock_max_lost_frames: int = 5
    dock_max_duration_s: float = 90.0
    dock_fine_zone_cm: float = 28.0
    dock_final_blind_cm: float = 14.0
    dock_blind_entry_max_cm: float = 36.0
    dock_center_x_tol_norm: float = 0.10
    dock_curve_max_x_norm: float = 0.32
    dock_yaw_offset_trigger_deg: float = 8.0
    dock_approach_pwm: int = 165
    dock_fine_pwm: int = 158
    dock_turn_pwm: int = 185
    dock_right_pwm_offset: int = 15
    dock_backoff_zone_cm: float = 30.0
    dock_backoff_yaw_deg: float = 16.0
    dock_backoff_lateral_cm: float = 7.0
    dock_backoff_pwm: int = 165
    dock_backoff_pulse_ms: int = 210
    dock_pan_invert_sign: bool = True
    dock_step_forward_ms: int = 160
    dock_step_fine_ms: int = 120
    dock_turn_pulse_ms: int = 125
    dock_settle_ms: int = 420
    dock_max_final_blind_push_s: float = 7.0
    dock_contact_seat_ms: int = 350

    def to_ui_config(self) -> dict[str, Any]:
        """Tarayici arayuzune guvenle gonderilebilecek (gizli olmayan) sabitler."""
        return {
            "drive": {
                "slow": self.drive_speed_slow,
                "normal": self.drive_speed_normal,
                "min": self.drive_speed_min,
                "max": self.drive_speed_max,
                "pulse_ms": self.drive_pulse_ms,
                "repeat_ms": self.drive_repeat_ms,
            },
            "servo": {
                "pan_min": self.pan_min_deg,
                "pan_center": self.pan_center_deg,
                "pan_max": self.pan_max_deg,
                "tilt_min": self.tilt_min_deg,
                "tilt_center": self.tilt_center_deg,
                "tilt_max": self.tilt_max_deg,
            },
            "sensors": {
                "warn_cm": self.obstacle_warn_cm,
                "brake_cm": self.obstacle_brake_cm,
                "max_display_cm": self.sensor_max_display_cm,
            },
            "battery": {
                "min_v": self.battery_min_v,
                "warn_v": self.battery_warn_v,
                "max_v": self.battery_max_v,
            },
            "heartbeat_interval_ms": self.heartbeat_interval_ms,
        }


def get_settings() -> Settings:
    """Guncel ortam degiskenlerinden yapilandirma nesnesi dondurur."""
    return Settings(
        server_host=os.getenv("SERVER_HOST", "0.0.0.0"),
        server_port=_env_int("SERVER_PORT", 8000),
        admin_username=os.getenv("ADMIN_USERNAME", "admin"),
        admin_password=os.getenv("ADMIN_PASSWORD", "CHANGE_ME_STRONG_PASSWORD"),
        session_secret=os.getenv("SESSION_SECRET", "CHANGE_ME_LONG_RANDOM_HEX_SECRET"),
        session_ttl_seconds=_env_int("SESSION_TTL_SECONDS", 43200),
        robot_auth_token=os.getenv("ROBOT_AUTH_TOKEN", "CHANGE_ME_ROBOT_TOKEN"),
        database_path=os.getenv("DATABASE_PATH", "data/porsukrobot.db"),
        photo_dir=os.getenv("PHOTO_DIR", "captures/photos"),
        save_photos_to_disk=os.getenv("SAVE_PHOTOS_TO_DISK", "true").strip().lower() not in ("0", "false", "no"),
        deployment_env=os.getenv("DEPLOYMENT_ENV", "yerel").strip() or "yerel",
        heartbeat_interval_ms=_env_int("HEARTBEAT_INTERVAL_MS", 300),
        drive_speed_slow=_env_int("DRIVE_SPEED_SLOW", 115),
        drive_speed_normal=_env_int("DRIVE_SPEED_NORMAL", 200),
        drive_pulse_ms=_env_int("DRIVE_PULSE_MS", 450),
        obstacle_warn_cm=_env_float("OBSTACLE_WARN_CM", 32.0),
        obstacle_brake_cm=_env_float("OBSTACLE_BRAKE_CM", 22.0),
        aruco_marker_id=_env_int("ARUCO_MARKER_ID", 0),
        aruco_marker_size_cm=_env_float("ARUCO_MARKER_SIZE_CM", 8.0),
        camera_calibration_path=os.getenv("CAMERA_CALIBRATION_PATH", "docking/calibration_ov2640.json"),
        dock_fine_zone_cm=_env_float("DOCK_FINE_ZONE_CM", 28.0),
        dock_center_x_tol_norm=_env_float("DOCK_CENTER_X_TOL_NORM", 0.10),
        dock_curve_max_x_norm=_env_float("DOCK_CURVE_MAX_X_NORM", 0.32),
        dock_yaw_offset_trigger_deg=_env_float("DOCK_YAW_OFFSET_TRIGGER_DEG", 8.0),
        dock_approach_pwm=_env_int("DOCK_APPROACH_PWM", 165),
        dock_fine_pwm=_env_int("DOCK_FINE_PWM", 158),
        dock_turn_pwm=_env_int("DOCK_TURN_PWM", 185),
        dock_right_pwm_offset=_env_int("DOCK_RIGHT_PWM_OFFSET", 15),
        dock_backoff_zone_cm=_env_float("DOCK_BACKOFF_ZONE_CM", 30.0),
        dock_backoff_yaw_deg=_env_float("DOCK_BACKOFF_YAW_DEG", 16.0),
        dock_backoff_lateral_cm=_env_float("DOCK_BACKOFF_LATERAL_CM", 7.0),
        dock_blind_entry_max_cm=_env_float("DOCK_BLIND_ENTRY_MAX_CM", 36.0),
        dock_backoff_pwm=_env_int("DOCK_BACKOFF_PWM", 165),
        dock_backoff_pulse_ms=_env_int("DOCK_BACKOFF_PULSE_MS", 210),
        dock_step_forward_ms=_env_int("DOCK_STEP_FORWARD_MS", 160),
        dock_step_fine_ms=_env_int("DOCK_STEP_FINE_MS", 120),
        dock_turn_pulse_ms=_env_int("DOCK_TURN_PULSE_MS", 125),
        dock_settle_ms=_env_int("DOCK_SETTLE_MS", 420),
        dock_max_final_blind_push_s=_env_float("DOCK_MAX_FINAL_BLIND_PUSH_S", 7.0),
        dock_contact_seat_ms=_env_int("DOCK_CONTACT_SEAT_MS", 350),
    )
