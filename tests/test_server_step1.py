"""Yazilim Adim 1 dogrulama testleri: FastAPI + WebSocket relay ve protokol guvenligi."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

from server.app import create_app
from server.config import Settings


def _make_test_app(tmp_path: Path) -> tuple[TestClient, Settings]:
    cfg = Settings(
        admin_username="cagri",
        admin_password="test-password",
        session_secret="test-session-secret-key",
        robot_auth_token="test-secret-token",
        heartbeat_interval_ms=200,
        database_path=str(tmp_path / "test_step1.db"),
        photo_dir=str(tmp_path / "photos"),
    )
    app = create_app(cfg)
    return TestClient(app), cfg


def test_health_initial_state(tmp_path: Path) -> None:
    client, _ = _make_test_app(tmp_path)
    with client:
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["robot_connected"] is False
        assert data["clients_count"] == 0


def test_robot_rejects_invalid_token(tmp_path: Path) -> None:
    client, _ = _make_test_app(tmp_path)
    with client:
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws/robot?token=wrong-token"):
                pass
        assert exc_info.value.code == 4401


def test_robot_frame_telemetry_and_command_ack_rtt(tmp_path: Path) -> None:
    client, cfg = _make_test_app(tmp_path)
    with client:
        login_resp = client.post(
            "/api/login",
            json={"username": cfg.admin_username, "password": cfg.admin_password},
        )
        assert login_resp.status_code == 200

        with client.websocket_connect(f"/ws/robot?token={cfg.robot_auth_token}") as robot_ws:
            # Sunucudan en az bir heartbeat geldigini dogrula
            hb = robot_ws.receive_json()
            assert hb["type"] == "heartbeat"
            assert isinstance(hb["ts"], int)

            # Robot ikili JPEG karesi ve telemetri gonderir
            fake_jpeg = b"\xff\xd8\xff\xe0FAKEJPEG\xff\xd9"
            robot_ws.send_bytes(fake_jpeg)
            robot_ws.send_json(
                {
                    "type": "telemetry",
                    "dist_fl": 42.5,
                    "dist_fr": 50.0,
                    "dist_rear": 80.0,
                    "v_bat": 7.9,
                    "charging": False,
                    "brake_active": False,
                    "pan_angle": 90,
                    "tilt_angle": 90,
                    "rssi": -50,
                    "free_psram_kb": 7900,
                }
            )

            with client.websocket_connect("/ws/client") as ui_ws:
                initial_status = ui_ws.receive_json()
                assert initial_status["type"] == "status"
                assert initial_status["robot_connected"] is True

                # Gecerli surus komutu -> robot alir ve ack doner -> istemci rtt_ms alir
                ui_ws.send_json({"type": "drive", "seq": 7, "left": 120, "right": 120, "duration_ms": 300})
                received_cmd = robot_ws.receive_json()
                while received_cmd["type"] == "heartbeat":
                    received_cmd = robot_ws.receive_json()
                assert received_cmd["type"] == "drive"
                assert received_cmd["seq"] == 7
                assert received_cmd["left"] == 120

                robot_ws.send_json({"type": "ack", "seq": 7, "ok": True, "note": "sim-ok"})
                ack = ui_ws.receive_json()
                assert ack["type"] == "ack"
                assert ack["seq"] == 7
                assert ack["ok"] is True
                assert ack["rtt_ms"] is not None
                assert ack["rtt_ms"] >= 0.0

                # Sinir disi Pan acisi (180 > 135) sunucu tarafinda reddedilmelidir
                ui_ws.send_json({"type": "servo", "seq": 8, "pan": 180, "tilt": 90})
                err = ui_ws.receive_json()
                assert err["type"] == "error"

            health = client.get("/health").json()
            assert health["robot_connected"] is True
            assert health["last_frame_bytes"] == len(fake_jpeg)
            assert health["last_ack_rtt_ms"] is not None


def test_robot_reconnect_syncs_non_default_mode_state(tmp_path: Path) -> None:
    """Kullanici yayini duraklatmisken robot yeniden baglanirsa sunucu mevcut modu robota senkronize eder."""
    client, cfg = _make_test_app(tmp_path)
    with client:
        assert client.post(
            "/api/login",
            json={"username": cfg.admin_username, "password": cfg.admin_password},
        ).status_code == 200

        with client.websocket_connect("/ws/client") as ui_ws:
            _ = ui_ws.receive_json()  # initial status (robot yok)

            # Robot ilk kez baglansin -> kullanici yayini duraklatip fren baypas acsin
            with client.websocket_connect(f"/ws/robot?token={cfg.robot_auth_token}") as robot_ws1:
                ui_ws.send_json(
                    {
                        "type": "mode",
                        "seq": 21,
                        "brake_override": True,
                        "docking_active": False,
                        "stream_enabled": False,
                    }
                )
                msg = robot_ws1.receive_json()
                while msg["type"] == "heartbeat":
                    msg = robot_ws1.receive_json()
                assert msg["type"] == "mode"
                assert msg["stream_enabled"] is False

            # Robot kopup yeniden baglandiginda otomatik olarak mode(stream_enabled=False, brake_override=True) almali
            with client.websocket_connect(f"/ws/robot?token={cfg.robot_auth_token}") as robot_ws2:
                synced = robot_ws2.receive_json()
                while synced["type"] == "heartbeat":
                    synced = robot_ws2.receive_json()
                assert synced["type"] == "mode"
                assert synced["stream_enabled"] is False
                assert synced["brake_override"] is True
                assert synced["docking_active"] is False
