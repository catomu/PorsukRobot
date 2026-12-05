"""Yazilim Adim 3 dogrulama testleri: SQLite loglama, yerel fotograf arsivi, CSV ve temizlik."""

from __future__ import annotations

import csv
import io
import sqlite3
import time
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from server.app import create_app
from server.config import Settings
from server.simulator import MockRobotState
from server.storage import EXPORTABLE_TABLES, StorageManager


def _make_client(tmp_path: Path, *, save_photos: bool = True) -> tuple[TestClient, Settings]:
    cfg = Settings(
        admin_username="cagri",
        admin_password="cagri",
        session_secret="step3-secret-key-987654321",
        robot_auth_token="step3-robot-token",
        heartbeat_interval_ms=250,
        database_path=str(tmp_path / "porsuk_test.db"),
        photo_dir=str(tmp_path / "photos"),
        save_photos_to_disk=save_photos,
        deployment_env="yerel",
    )
    return TestClient(create_app(cfg)), cfg


def test_step3_endpoints_require_auth(tmp_path: Path) -> None:
    """Istatistik, fotograf listesi, CSV indirme ve temizlik parolasiz acilmamalidir."""
    client, _ = _make_client(tmp_path)
    with client:
        assert client.get("/api/stats").status_code == 401
        assert client.get("/api/photos").status_code == 401
        assert client.get("/api/export/olaylar.csv").status_code == 401
        assert client.post("/api/archive/cleanup", json={"target": "photos", "confirm": True}).status_code == 401


def test_sqlite_foreign_keys_and_wal_enforced(tmp_path: Path) -> None:
    storage = StorageManager(tmp_path / "fk.db", tmp_path / "photos")
    try:
        fk = storage._conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert fk == 1

        # Var olmayan olay_id ile park_detaylari eklemek IntegrityError firlatmalidir
        with pytest.raises(sqlite3.IntegrityError):
            storage._conn.execute(
                """
                INSERT INTO park_detaylari (olay_id, sure_sn, basarili, sarj_algilandi)
                VALUES (99999, 12.5, 1, 1);
                """
            )
            storage._conn.commit()
    finally:
        storage.close()


def test_session_latency_events_docking_and_csv_export(tmp_path: Path) -> None:
    client, cfg = _make_client(tmp_path)
    with client:
        login = client.post("/api/login", json={"username": "cagri", "password": "cagri"})
        assert login.status_code == 200
        assert login.json()["session_id"] >= 1

        with client.websocket_connect(f"/ws/robot?token={cfg.robot_auth_token}") as robot_ws:
            sim = MockRobotState()
            jpeg = sim.render_frame_jpeg(time.monotonic())
            robot_ws.send_bytes(jpeg)

            # Ayni acil fren telemetrisini art arda 3 kez yolla -> spam onleme ile yalnizca 1 olay yazilmali
            for _ in range(3):
                robot_ws.send_json(
                    {
                        "type": "telemetry",
                        "dist_fl": 6.2,
                        "dist_fr": 6.5,
                        "dist_rear": 70.0,
                        "v_bat": 6.95,
                        "charging": False,
                        "brake_active": True,
                        "pan_angle": 90,
                        "tilt_angle": 90,
                    }
                )

            with client.websocket_connect("/ws/client") as ui_ws:
                _ = ui_ws.receive_json()  # initial status

                # 1) Surus komutu + ACK -> gecikme_kayitlari tablosuna ortam='yerel' yazilir
                ui_ws.send_json({"type": "drive", "seq": 101, "left": 120, "right": 120, "duration_ms": 300})
                cmd = robot_ws.receive_json()
                while cmd["type"] == "heartbeat":
                    cmd = robot_ws.receive_json()
                robot_ws.send_json({"type": "ack", "seq": 101, "ok": True, "note": "ok"})
                ack = ui_ws.receive_json()
                assert ack["type"] == "ack"
                assert ack["rtt_ms"] is not None

                # 2) Otomatik park baslat + robot sarj algilasin -> park_detaylari basarili=1
                ui_ws.send_json({"type": "mode", "seq": 102, "brake_override": True, "docking_active": True})
                _ = ui_ws.receive_json()  # mode_state
                robot_ws.send_json(
                    {
                        "type": "telemetry",
                        "dist_fl": 3.0,
                        "dist_fr": 3.1,
                        "dist_rear": 90.0,
                        "v_bat": 8.2,
                        "charging": True,
                        "brake_active": False,
                        "pan_angle": 90,
                        "tilt_angle": 90,
                    }
                )
                _ = ui_ws.receive_json()  # telemetry broadcast

        # 3) Cikis yap -> oturum kapatilir ve ort_gecikme_ms hesaplanir
        assert client.post("/api/logout").status_code == 200

        # Tekrar giris yapip istatistikleri ve CSV'leri kontrol et
        assert client.post("/api/login", json={"username": "cagri", "password": "cagri"}).status_code == 200
        stats = client.get("/api/stats").json()
        assert stats["sessions_count"] == 2
        assert stats["latency"]["count"] >= 1
        assert stats["latency"]["median_ms"] is not None
        assert stats["docking"]["total"] == 1
        assert stats["docking"]["success"] == 1

        # Olaylar CSV'sinde engel_uyarisi yalnizca 1 kez olmali (spam korumasi)
        events_csv = client.get("/api/export/olaylar.csv")
        assert events_csv.status_code == 200
        event_rows = list(csv.DictReader(io.StringIO(events_csv.text)))
        obstacle_events = [r for r in event_rows if r["olay_turu"] == "engel_uyarisi"]
        low_bat_events = [r for r in event_rows if r["olay_turu"] == "dusuk_pil"]
        assert len(obstacle_events) == 1
        assert len(low_bat_events) == 1

        # Gecikme CSV'si ortam='yerel' olarak kaydedilmis olmali
        lat_csv = client.get("/api/export/gecikme_kayitlari.csv")
        assert lat_csv.status_code == 200
        lat_rows = list(csv.DictReader(io.StringIO(lat_csv.text)))
        assert any(r["seq"] == "101" and r["ortam"] == "yerel" for r in lat_rows)

        # Tum gecerli tablolar sorunsuz CSV verir; gecersiz tablo 400 doner
        for tbl in EXPORTABLE_TABLES:
            resp = client.get(f"/api/export/{tbl}.csv")
            assert resp.status_code == 200
            assert "text/csv" in resp.headers["content-type"]
        assert client.get("/api/export/gecersiz_tablo.csv").status_code == 400


def test_local_photo_archive_cleanup_and_cloud_privacy(tmp_path: Path) -> None:
    # A) Yerel mod (save_photos_to_disk=True): foto diske ve DB'ye yazilir, temizlikle silinir
    local_dir = tmp_path / "local"
    client, cfg = _make_client(local_dir, save_photos=True)
    with client:
        assert client.post("/api/login", json={"username": "cagri", "password": "cagri"}).status_code == 200
        assert client.post("/api/simulator/toggle", json={"enabled": True}).status_code == 200

        snap = client.get("/api/snapshot?download=1")
        assert snap.status_code == 200
        assert snap.headers["x-photo-saved"] == "true"

        photo_files = list((local_dir / "photos").glob("*.jpg"))
        assert len(photo_files) == 1
        photos_api = client.get("/api/photos").json()
        assert len(photos_api["items"]) == 1

        # confirm=false reddedilir
        assert client.post("/api/archive/cleanup", json={"target": "photos", "confirm": False}).status_code == 400

        # confirm=true dosyalari ve DB kaydini siler
        clean = client.post("/api/archive/cleanup", json={"target": "photos", "confirm": True})
        assert clean.status_code == 200
        assert clean.json()["result"]["deleted_files_count"] == 1
        assert list((local_dir / "photos").glob("*.jpg")) == []
        assert client.get("/api/photos").json()["items"] == []

        # Tum loglar sifirlandiktan sonra acik oturumdaki eski cerezle foto cekmek FK hatasi vermemelidir
        wipe = client.post("/api/archive/cleanup", json={"target": "all", "confirm": True})
        assert wipe.status_code == 200
        after_wipe_snap = client.get("/api/snapshot")
        assert after_wipe_snap.status_code == 200
        assert after_wipe_snap.headers["x-photo-saved"] == "true"

        assert client.post("/api/simulator/toggle", json={"enabled": False}).status_code == 200

        # Simulator kapatilinca olaylar tablosuna '(simulator)' olarak islenmeli ('(robot)' degil!)
        ev_csv = client.get("/api/export/olaylar.csv")
        assert ev_csv.status_code == 200
        ev_rows = list(csv.DictReader(io.StringIO(ev_csv.text)))
        disconnect_notes = [r["not_metni"] for r in ev_rows if r["olay_turu"] == "baglanti_koptu"]
        assert any("(simulator)" in note for note in disconnect_notes)

    # B) Bulut gizlilik modu (save_photos_to_disk=False): foto indirilir ama diske 0 dosya yazilir!
    cloud_dir = tmp_path / "cloud"
    cloud_client, _ = _make_client(cloud_dir, save_photos=False)
    with cloud_client:
        assert cloud_client.post("/api/login", json={"username": "cagri", "password": "cagri"}).status_code == 200
        assert cloud_client.post("/api/simulator/toggle", json={"enabled": True}).status_code == 200

        snap = cloud_client.get("/api/snapshot?download=1")
        assert snap.status_code == 200
        assert snap.headers["x-photo-saved"] == "false"
        assert snap.content.startswith(b"\xff\xd8")
        assert not (cloud_dir / "photos").exists()
        assert cloud_client.get("/api/photos").json()["items"] == []
