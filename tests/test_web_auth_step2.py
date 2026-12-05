"""Yazilim Adim 2 dogrulama testleri: Parola korumali Web UI, oturum, anlik fotograf ve mock robot."""

from __future__ import annotations

import struct
import time
from pathlib import Path

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

from server.app import create_app
from server.config import Settings
from tests.mock_robot import MockRobotState


def _make_client(tmp_path: Path) -> tuple[TestClient, Settings]:
    cfg = Settings(
        admin_username="cagri",
        admin_password="cagri",
        session_secret="unit-test-secret-0123456789",
        robot_auth_token="robot-token-xyz",
        heartbeat_interval_ms=250,
        database_path=str(tmp_path / "test_step2.db"),
        photo_dir=str(tmp_path / "photos"),
    )
    return TestClient(create_app(cfg)), cfg


def test_unauthenticated_access_blocked(tmp_path: Path) -> None:
    """Parolasiz hicbir video, fotograf veya kontrol WebSocket'i acilmamalidir."""
    client, _ = _make_client(tmp_path)
    with client:
        assert client.get("/api/me").status_code == 401
        assert client.get("/stream").status_code == 401
        assert client.get("/api/snapshot").status_code == 401

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws/client"):
                pass
        assert exc_info.value.code == 4401


def test_static_web_ui_and_pwa_manifest(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    with client:
        index_resp = client.get("/")
        assert index_resp.status_code == 200
        assert "PorsukRobot" in index_resp.text

        manifest_resp = client.get("/manifest.json")
        assert manifest_resp.status_code == 200
        manifest = manifest_resp.json()
        assert manifest["short_name"] == "PorsukRobot"
        assert manifest["display"] == "standalone"

        assert client.get("/static/styles.css").status_code == 200
        assert client.get("/static/app.js").status_code == 200
        assert client.get("/static/icon.svg").status_code == 200


def test_login_logout_and_tampered_cookie(tmp_path: Path) -> None:
    client, cfg = _make_client(tmp_path)
    with client:
        bad = client.post("/api/login", json={"username": "cagri", "password": "wrong"})
        assert bad.status_code == 401

        ok = client.post(
            "/api/login",
            json={"username": cfg.admin_username, "password": cfg.admin_password},
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["ok"] is True
        assert body["username"] == "cagri"
        assert body["config"]["servo"]["pan_min"] == 45
        assert body["config"]["servo"]["tilt_max"] == 120

        me = client.get("/api/me")
        assert me.status_code == 200
        assert me.json()["authenticated"] is True

        # Bozulmus cerez reddedilmelidir
        client.cookies.clear()
        client.cookies.set(cfg.session_cookie_name, "bozuk.imza")
        assert client.get("/api/me").status_code == 401

        # Tekrar giris + cikis
        assert client.post("/api/login", json={"username": "cagri", "password": "cagri"}).status_code == 200
        assert client.post("/api/logout").status_code == 200
        assert client.get("/api/me").status_code == 401


def test_snapshot_and_docking_mode_auto_centers_servos(tmp_path: Path) -> None:
    client, cfg = _make_client(tmp_path)
    with client:
        assert client.post("/api/login", json={"username": "cagri", "password": "cagri"}).status_code == 200

        # Henuz kare yokken 503
        assert client.get("/api/snapshot").status_code == 503

        with client.websocket_connect(f"/ws/robot?token={cfg.robot_auth_token}") as robot_ws:
            # Gecerli 320x240 JPEG karesi yolla
            sim = MockRobotState()
            jpeg = sim.render_frame_jpeg(time.monotonic())
            robot_ws.send_bytes(jpeg)

            snap = client.get("/api/snapshot?download=1")
            assert snap.status_code == 200
            assert snap.headers["content-type"] == "image/jpeg"
            assert "attachment;" in snap.headers.get("content-disposition", "")
            assert snap.content == jpeg

            with client.websocket_connect("/ws/client") as ui_ws:
                _ = ui_ws.receive_json()  # initial status

                # Park Et -> sunucu once 90/90 servo merkezleme, sonra mode komutu gonderir
                ui_ws.send_json(
                    {
                        "type": "mode",
                        "seq": 21,
                        "brake_override": True,
                        "docking_active": True,
                        "stream_enabled": True,
                    }
                )

                mode_broadcast = ui_ws.receive_json()
                assert mode_broadcast["type"] == "mode_state"
                assert mode_broadcast["mode"]["docking_active"] is True
                assert mode_broadcast["mode"]["brake_override"] is True

                received = []
                while len(received) < 2:
                    m = robot_ws.receive_json()
                    if m["type"] != "heartbeat":
                        received.append(m)

                assert received[0]["type"] == "servo"
                assert received[0]["pan"] == 90
                assert received[0]["tilt"] == 90
                assert received[1]["type"] == "mode"
                assert received[1]["docking_active"] is True


def test_mock_robot_jpeg_and_safety_physics() -> None:
    """Saf Python JPEG ureticisi 320x240 gecerli kare uretir ve acil fren calisir."""
    sim = MockRobotState(dist_fl=9.0, dist_fr=9.0, last_heartbeat=100.0)
    jpeg = sim.render_frame_jpeg(100.0)
    assert jpeg.startswith(b"\xff\xd8")
    assert jpeg.endswith(b"\xff\xd9")

    # SOF0 icinde 320x240 boyutunu dogrula
    sof_idx = jpeg.index(b"\xff\xc0")
    height, width = struct.unpack(">HH", jpeg[sof_idx + 5 : sof_idx + 9])
    assert (width, height) == (320, 240)

    # Ileri suruste 8 cm altina inince acil engel freni devreye girer
    sim.left_pwm = 150
    sim.right_pwm = 150
    sim.drive_until = 105.0
    sim.step(now=100.1, dt=0.1)
    sim.step(now=100.2, dt=0.1)
    assert sim.brake_active is True

    # Fren baypasi acilinca fren cozulur ve manuel istasyona yanasinca sarj baslar
    sim.brake_override = True
    sim.left_pwm = 180
    sim.right_pwm = 180
    sim.drive_until = 105.0
    for step_i in range(4):
        sim.step(now=100.3 + step_i * 0.1, dt=0.1)
    assert sim.brake_active is False
    assert sim.charging is True

    # Park Iptal edilse bile robot geriye cikmadigi surece sarj kesilmez
    sim.docking_active = False
    sim.brake_override = False
    sim.left_pwm = 0
    sim.right_pwm = 0
    sim.step(now=100.8, dt=0.1)
    assert sim.charging is True

    # Geri surulunce (istasyondan ayrilinca) sarj kesilir
    sim.last_heartbeat = 100.85
    sim.left_pwm = -180
    sim.right_pwm = -180
    sim.drive_until = 105.0
    for step_i in range(3):
        sim.step(now=100.9 + step_i * 0.1, dt=0.1)
    assert sim.charging is False

    # Sag donus (left=+150, right=-150) heading_offset'i pozitif artirir -> hedef sola kayar
    sim.last_heartbeat = 101.2
    before_heading = sim.heading_offset
    sim.left_pwm = 150
    sim.right_pwm = -150
    sim.drive_until = 105.0
    sim.step(now=101.25, dt=0.1)
    assert sim.heading_offset > before_heading

    # 800 ms heartbeat kesilince fail-safe motorlari sifirlar
    sim.left_pwm = 140
    sim.right_pwm = 140
    sim.step(now=102.5, dt=0.1)
    assert sim.failsafe_active is True
    assert sim.left_pwm == 0 and sim.right_pwm == 0


def test_inprocess_simulator_toggle_and_real_robot_protection(tmp_path: Path) -> None:
    """Ust bardaki Simulator butonu tek tikla acilip kapanir ve gercek robotu ezmez."""
    client, cfg = _make_client(tmp_path)
    with client:
        # Giris yapmadan simulator acilamaz
        assert client.post("/api/simulator/toggle", json={}).status_code == 401

        assert client.post("/api/login", json={"username": "cagri", "password": "cagri"}).status_code == 200

        # Simulatoru ac
        on_resp = client.post("/api/simulator/toggle", json={})
        assert on_resp.status_code == 200
        on_data = on_resp.json()
        assert on_data["simulator_active"] is True
        assert on_data["robot_connected"] is True

        # Acilir acilmaz gecerli JPEG karesi hazir olmali
        snap = client.get("/api/snapshot")
        assert snap.status_code == 200
        assert snap.content.startswith(b"\xff\xd8")

        # WebSocket uzerinden surus komutu aninda ACK donmeli
        with client.websocket_connect("/ws/client") as ui_ws:
            init_status = ui_ws.receive_json()
            assert init_status["robot_connected"] is True
            assert init_status["simulator_active"] is True

            ui_ws.send_json({"type": "drive", "seq": 55, "left": 120, "right": 120, "duration_ms": 300})
            msg = ui_ws.receive_json()
            while msg["type"] != "ack":
                msg = ui_ws.receive_json()
            assert msg["seq"] == 55
            assert msg["ok"] is True
            assert msg["rtt_ms"] is not None

        # Simulatoru kapat -> robot_connected False olur
        off_resp = client.post("/api/simulator/toggle", json={"enabled": False})
        assert off_resp.status_code == 200
        assert off_resp.json()["simulator_active"] is False
        assert off_resp.json()["robot_connected"] is False

        # Gercek robot bagliyken simulator acilmaya calisilirsa 409 Conflict donmeli
        with client.websocket_connect(f"/ws/robot?token={cfg.robot_auth_token}"):
            conflict = client.post("/api/simulator/toggle", json={"enabled": True})
            assert conflict.status_code == 409

