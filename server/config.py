"""Ortam degiskenleri ve merkezi sunucu yapilandirmasi (.env dosyasindan okunur)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    server_host: str = os.getenv("SERVER_HOST", "0.0.0.0")
    server_port: int = int(os.getenv("SERVER_PORT", "8000"))
    admin_username: str = os.getenv("ADMIN_USERNAME", "admin")
    admin_password: str = os.getenv("ADMIN_PASSWORD", "CHANGE_ME_STRONG_PASSWORD")
    session_secret: str = os.getenv("SESSION_SECRET", "CHANGE_ME_LONG_RANDOM_HEX_SECRET")
    robot_auth_token: str = os.getenv("ROBOT_AUTH_TOKEN", "CHANGE_ME_ROBOT_TOKEN")
    database_path: str = os.getenv("DATABASE_PATH", "data/porsukrobot.db")
    photo_dir: str = os.getenv("PHOTO_DIR", "captures/photos")
    heartbeat_interval_ms: int = int(os.getenv("HEARTBEAT_INTERVAL_MS", "300"))


def get_settings() -> Settings:
    """Guncel ortam degiskenlerinden yapilandirma nesnesi dondurur."""
    return Settings(
        server_host=os.getenv("SERVER_HOST", "0.0.0.0"),
        server_port=int(os.getenv("SERVER_PORT", "8000")),
        admin_username=os.getenv("ADMIN_USERNAME", "admin"),
        admin_password=os.getenv("ADMIN_PASSWORD", "CHANGE_ME_STRONG_PASSWORD"),
        session_secret=os.getenv("SESSION_SECRET", "CHANGE_ME_LONG_RANDOM_HEX_SECRET"),
        robot_auth_token=os.getenv("ROBOT_AUTH_TOKEN", "CHANGE_ME_ROBOT_TOKEN"),
        database_path=os.getenv("DATABASE_PATH", "data/porsukrobot.db"),
        photo_dir=os.getenv("PHOTO_DIR", "captures/photos"),
        heartbeat_interval_ms=int(os.getenv("HEARTBEAT_INTERVAL_MS", "300")),
    )
