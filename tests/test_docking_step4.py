"""Yazilim Adim 4 dogrulama testleri: OpenCV kalibrasyon, ArUco poz ve park durum makinesi."""

from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient

from docking.aruco_pose import ArucoPoseEstimator, MarkerPose
from docking.calibration import (
    calibrate_from_images,
    default_ov2640_calibration,
    generate_aruco_marker_png,
    generate_chessboard_png,
    load_calibration,
    save_calibration,
)
from docking.controller import DockingConfig, DockingController, DockingPhase
from docking.desktop_test import render_synthetic_aruco_frame
from server.app import create_app
from server.config import Settings


def _make_pose(
    *,
    distance_cm: float = 60.0,
    lateral_cm: float = 0.0,
    yaw_deg: float = 0.0,
    center_x_norm: float = 0.0,
) -> MarkerPose:
    return MarkerPose(
        marker_id=0,
        distance_cm=distance_cm,
        lateral_cm=lateral_cm,
        vertical_cm=0.0,
        yaw_deg=yaw_deg,
        center_x_norm=center_x_norm,
        center_px=(160.0 + center_x_norm * 160.0, 120.0),
        area_px=1200.0,
        corners=[[140, 100], [180, 100], [180, 140], [140, 140]],
    )


def test_aruco_and_chessboard_generation_plus_calibration_roundtrip(tmp_path: Path) -> None:
    marker_path = generate_aruco_marker_png(tmp_path / "aruco_0.png", marker_id=0)
    board_path = generate_chessboard_png(tmp_path / "board_9x6.png", cols=9, rows=6, square_px=60, margin_px=40)
    assert marker_path.exists()
    assert board_path.exists()

    # Sentetik 6 farkli acida satranc tahtasi goruntusu olusturup gercek calibrate_from_images'i dogrula
    board_img = cv2.imread(str(board_path))
    assert board_img is not None
    bh, bw = board_img.shape[:2]
    src_pts = np.array([[0, 0], [bw - 1, 0], [bw - 1, bh - 1], [0, bh - 1]], dtype=np.float32)

    calib_gt = default_ov2640_calibration(320, 240)
    # 10x7 kare + kenar boslugu -> fiziksel kart olculeri (kare = 2.5 cm)
    phys_w = (10 + 2 * (40 / 60.0)) * 2.5
    phys_h = (7 + 2 * (40 / 60.0)) * 2.5
    obj_quad = np.array(
        [[-phys_w / 2, -phys_h / 2, 0], [phys_w / 2, -phys_h / 2, 0], [phys_w / 2, phys_h / 2, 0], [-phys_w / 2, phys_h / 2, 0]],
        dtype=np.float64,
    )

    poses = [
        (0.0, 0.0, 0.0, 0.0, 0.0, 38.0),
        (12.0, -8.0, 4.0, 2.0, -1.5, 42.0),
        (-14.0, 10.0, -5.0, -2.5, 1.5, 44.0),
        (8.0, 14.0, 6.0, 1.0, 2.0, 40.0),
        (-10.0, -12.0, -4.0, -1.5, -1.5, 43.0),
        (15.0, 5.0, -8.0, 2.5, 0.5, 46.0),
    ]
    img_paths: list[Path] = []
    for idx, (rx, ry, rz, tx, ty, tz) in enumerate(poses):
        rvec = np.array([[math.radians(rx)], [math.radians(ry)], [math.radians(rz)]], dtype=np.float64)
        tvec = np.array([[tx], [ty], [tz]], dtype=np.float64)
        proj, _ = cv2.projectPoints(obj_quad, rvec, tvec, calib_gt.camera_matrix, calib_gt.dist_coeffs)
        dst_pts = proj.reshape(4, 2).astype(np.float32)
        H = cv2.getPerspectiveTransform(src_pts, dst_pts)
        warped = cv2.warpPerspective(board_img, H, (320, 240), borderValue=(220, 220, 220))
        p = tmp_path / f"calib_{idx}.png"
        cv2.imwrite(str(p), warped)
        img_paths.append(p)

    calib, used = calibrate_from_images(img_paths, board_cols=9, board_rows=6, square_size_cm=2.5)
    assert used >= 4
    assert calib.is_default is False
    assert calib.reprojection_error_px is not None
    assert calib.reprojection_error_px < 2.5

    saved = save_calibration(calib, tmp_path / "cal.json")
    loaded = load_calibration(saved)
    assert loaded.image_width == 320
    assert loaded.image_height == 240
    assert np.allclose(loaded.camera_matrix, calib.camera_matrix)


def test_aruco_pose_estimation_accuracy_and_safety() -> None:
    calib = default_ov2640_calibration(320, 240)
    est = ArucoPoseEstimator(marker_size_cm=8.0, target_marker_id=0, calibration=calib)

    # 1) Tam karsidan 60 cm
    frame_center = render_synthetic_aruco_frame(distance_cm=60.0, lateral_cm=0.0, yaw_deg=0.0, calib=calib)
    pose_c = est.detect_from_bgr(frame_center)
    assert pose_c is not None
    assert pose_c.marker_id == 0
    assert abs(pose_c.distance_cm - 60.0) < 3.5
    assert abs(pose_c.lateral_cm) < 1.5
    assert abs(pose_c.yaw_deg) < 6.0
    assert abs(pose_c.center_x_norm) < 0.05

    # 2) Sagda kayik (+10 cm, +18 deg) -> lateral > 0, center_x_norm > 0, yaw > 0
    frame_right = render_synthetic_aruco_frame(distance_cm=62.0, lateral_cm=10.0, yaw_deg=18.0, calib=calib)
    pose_r = est.detect_from_bgr(frame_right)
    assert pose_r is not None
    assert pose_r.lateral_cm > 6.0
    assert pose_r.center_x_norm > 0.15
    assert pose_r.yaw_deg > 8.0

    # 3) Solda kayik (-9 cm, -16 deg) -> lateral < 0, center_x_norm < 0, yaw < 0
    frame_left = render_synthetic_aruco_frame(distance_cm=55.0, lateral_cm=-9.0, yaw_deg=-16.0, calib=calib)
    pose_l = est.detect_from_bgr(frame_left)
    assert pose_l is not None
    assert pose_l.lateral_cm < -5.0
    assert pose_l.center_x_norm < -0.15
    assert pose_l.yaw_deg < -6.0

    # 4) JPEG baytindan cozum + bozuk bayt + yanlis ID guvenligi
    ok, enc = cv2.imencode(".jpg", frame_center)
    assert ok
    assert est.detect_from_jpeg(enc.tobytes()) is not None
    assert est.detect_from_jpeg(b"bozuk-jpeg-baytlari") is None
    assert est.detect_from_jpeg(b"") is None

    wrong_id_frame = render_synthetic_aruco_frame(distance_cm=55.0, marker_id=7, calib=calib)
    assert est.detect_from_bgr(wrong_id_frame) is None


def test_docking_controller_state_machine_and_recovery() -> None:
    cfg = DockingConfig(max_lost_frames=5, max_duration_s=90.0)
    ctrl = DockingController(cfg)

    # 1) Kamera yana donukken etiket gorulurse -> kapali cevrim CENTER_CAMERA
    #    - Etiket henuz iceri kaymadiysa (x=+0.05): Pan sabit kalip sadece govde doner
    #    - Govde donusuyle etiket iceri (x=-0.18) kayinca: tekerler durur, sadece Pan 90'a yaklasir
    d_pan = ctrl.decide(_make_pose(distance_cm=70.0, center_x_norm=0.05), charging=False, elapsed_s=1.0, current_pan_deg=118)
    assert d_pan.phase == DockingPhase.CENTER_CAMERA
    assert d_pan.action == "turn_right"
    assert d_pan.pan_deg == 118
    d_pan_step = ctrl.decide(_make_pose(distance_cm=70.0, center_x_norm=-0.18), charging=False, elapsed_s=1.5, current_pan_deg=118)
    assert d_pan_step.phase == DockingPhase.CENTER_CAMERA
    assert d_pan_step.action == "center_servo"
    assert d_pan_step.left_pwm == 0 and d_pan_step.right_pwm == 0
    assert d_pan_step.pan_deg is not None and d_pan_step.pan_deg < 118

    # 2) Merkezden saga kayik -> turn_right; sola kayik -> turn_left; ortali -> forward
    d_right = ctrl.decide(_make_pose(distance_cm=60.0, center_x_norm=0.30), charging=False, elapsed_s=2.0)
    assert d_right.action == "turn_right"
    assert d_right.left_pwm > 0 and d_right.right_pwm < 0

    d_left = ctrl.decide(_make_pose(distance_cm=60.0, center_x_norm=-0.30), charging=False, elapsed_s=3.0)
    assert d_left.action == "turn_left"
    assert d_left.left_pwm < 0 and d_left.right_pwm > 0

    d_fwd = ctrl.decide(_make_pose(distance_cm=60.0, center_x_norm=0.02), charging=False, elapsed_s=4.0)
    assert d_fwd.phase == DockingPhase.ALIGN_AND_APPROACH
    assert d_fwd.action == "forward"
    assert d_fwd.left_pwm == cfg.approach_pwm

    # 3) Son 20 cm hassas yaklasma -> kucuk PWM & sure
    d_fine = ctrl.decide(_make_pose(distance_cm=18.0, center_x_norm=0.01), charging=False, elapsed_s=6.0)
    assert d_fine.phase == DockingPhase.FINE_APPROACH
    assert d_fine.action == "forward"
    assert d_fine.left_pwm == cfg.fine_pwm
    assert d_fine.duration_ms == cfg.step_fine_ms

    # 4) Son gorulen yonu hatirlayip 1..4 kare kurtarma + 5. karede guvenli durma
    ctrl.reset()
    _ = ctrl.decide(_make_pose(distance_cm=55.0, center_x_norm=0.35), charging=False, elapsed_s=1.0)
    for miss in range(1, 5):
        rec = ctrl.decide(None, charging=False, elapsed_s=1.0 + miss)
        assert rec.phase == DockingPhase.SEARCH_RECOVERY
        assert rec.action == "turn_right"  # Son gorulen sag yone donerek arar
        assert rec.should_stop_loop is False

    aborted = ctrl.decide(None, charging=False, elapsed_s=7.0)
    assert aborted.phase == DockingPhase.ABORTED_LOST_MARKER
    assert aborted.action == "stop"
    assert aborted.left_pwm == 0 and aborted.right_pwm == 0
    assert aborted.should_stop_loop is True
    assert aborted.success is False

    # 5) Son 15 cm kor nokta itisi -> sarj temasi gelince SUCCEEDED
    ctrl.reset()
    _ = ctrl.decide(_make_pose(distance_cm=12.0, center_x_norm=0.02), charging=False, elapsed_s=10.0)
    blind_push = ctrl.decide(None, charging=False, elapsed_s=10.5, dt_s=0.5)
    assert blind_push.phase == DockingPhase.FINAL_PUSH
    assert blind_push.action == "forward"

    done = ctrl.decide(None, charging=True, elapsed_s=11.0)
    assert done.phase == DockingPhase.SUCCEEDED
    assert done.success is True
    assert done.should_stop_loop is True
    assert done.left_pwm == 0 and done.right_pwm == 0

    # 5b) Kor nokta son dokunus suresi (2.5 sn) dolunca sarj temasi yoksa
    #     dar huni icinde SEARCH_RECOVERY ile donmeden aninda guvenli durma
    ctrl.reset()
    _ = ctrl.decide(_make_pose(distance_cm=12.0, center_x_norm=0.01), charging=False, elapsed_s=20.0, dt_s=0.5)
    for step in range(4):
        push = ctrl.decide(None, charging=False, elapsed_s=20.5 + step * 0.5, dt_s=0.5)
        assert push.phase == DockingPhase.FINAL_PUSH
        assert push.action == "forward"
        assert push.should_stop_loop is False
    final_abort = ctrl.decide(None, charging=False, elapsed_s=23.0, dt_s=0.5)
    assert final_abort.phase == DockingPhase.ABORTED_FINAL_PUSH_TIMEOUT
    assert final_abort.action == "stop"
    assert final_abort.left_pwm == 0 and final_abort.right_pwm == 0
    assert final_abort.should_stop_loop is True
    assert final_abort.success is False

    # 6) 90 saniye zaman asimi korumasi
    ctrl.reset()
    timeout = ctrl.decide(_make_pose(distance_cm=50.0), charging=False, elapsed_s=90.1)
    assert timeout.phase == DockingPhase.ABORTED_TIMEOUT
    assert timeout.should_stop_loop is True
    assert timeout.left_pwm == 0 and timeout.right_pwm == 0


def test_docking_detect_endpoint_with_auth_and_live_aruco_jpeg(tmp_path: Path) -> None:
    cfg = Settings(
        admin_username="cagri",
        admin_password="cagri",
        session_secret="step4-secret-0123456789",
        robot_auth_token="step4-robot-tok",
        database_path=str(tmp_path / "step4.db"),
        photo_dir=str(tmp_path / "photos"),
        camera_calibration_path=str(tmp_path / "missing_cal.json"),
    )
    client = TestClient(create_app(cfg))
    with client:
        assert client.get("/api/docking/detect").status_code == 401
        assert client.post("/api/login", json={"username": "cagri", "password": "cagri"}).status_code == 200
        assert client.get("/api/docking/detect").status_code == 503

        frame = render_synthetic_aruco_frame(distance_cm=58.0, lateral_cm=0.0, yaw_deg=0.0)
        ok, enc = cv2.imencode(".jpg", frame)
        assert ok

        with client.websocket_connect(f"/ws/robot?token={cfg.robot_auth_token}") as robot_ws:
            robot_ws.send_bytes(enc.tobytes())
            resp = client.get("/api/docking/detect")
            assert resp.status_code == 200
            data = resp.json()
            assert data["detected"] is True
            assert data["pose"]["marker_id"] == 0
            assert abs(data["pose"]["distance_cm"] - 58.0) < 4.0
            assert data["recommended"]["action"] == "forward"


def _render_ground_truth_world_camera(cam_pos_xyz: tuple[float, float, float]) -> np.ndarray:
    """Bagimsiz gercek 3B dunya->kamera projeksiyonu (+X sag, +Y yukari, +Z odaya dogru)."""
    cal = default_ov2640_calibration(320, 240)
    cam = np.array(cam_pos_xyz, dtype=np.float64)
    fwd = np.array([0.0, 0.0, 0.0]) - cam
    fwd /= np.linalg.norm(fwd)
    right = np.cross(fwd, np.array([0.0, 1.0, 0.0]))
    right /= np.linalg.norm(right)
    down = np.cross(fwd, right)
    R_wc = np.vstack([right, down, fwd])
    t_wc = (-R_wc @ cam).reshape(3, 1)
    rvec, _ = cv2.Rodrigues(R_wc)

    aruco_dict = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_5X5_50)
    raw = cv2.aruco.generateImageMarker(aruco_dict, 0, 200)
    card = np.full((276, 276), 245, dtype=np.uint8)
    card[38:238, 38:238] = raw
    card_bgr = cv2.cvtColor(card, cv2.COLOR_GRAY2BGR)
    ch = (8.0 * 276.0 / 200.0) / 2.0
    obj = np.array([[-ch, ch, 0], [ch, ch, 0], [ch, -ch, 0], [-ch, -ch, 0]], dtype=np.float64)
    proj, _ = cv2.projectPoints(obj, rvec, t_wc, cal.camera_matrix, cal.dist_coeffs)
    dst = proj.reshape(4, 2).astype(np.float32)
    src = np.array([[0, 0], [275, 0], [275, 275], [0, 275]], dtype=np.float32)
    bg = np.full((240, 320, 3), (42, 42, 42), dtype=np.uint8)
    H = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(card_bgr, H, (320, 240), borderValue=(42, 42, 42))
    mask = cv2.warpPerspective(np.full((276, 276), 255, dtype=np.uint8), H, (320, 240))
    bg[mask > 128] = warped[mask > 128]
    return bg


def test_aruco_3d_yaw_sign_and_curved_approach_direction() -> None:
    """Gercek 3B fizikte sagda duran robot orta hatta girmek icin sola, soldaki saga donmelidir."""
    cal = default_ov2640_calibration(320, 240)
    est = ArucoPoseEstimator(marker_size_cm=8.0, target_marker_id=0, calibration=cal)
    ctrl = DockingController()

    # 1) Robot istasyonun SAGINDA (+25 cm, 60 cm uzakta) -> sag kenar daha yakin (yuksek)
    frame_from_right = _render_ground_truth_world_camera((25.0, 0.0, 60.0))
    pose_right = est.detect_from_bgr(frame_from_right)
    assert pose_right is not None
    left_h_r = pose_right.corners[3][1] - pose_right.corners[0][1]
    right_h_r = pose_right.corners[2][1] - pose_right.corners[1][1]
    assert right_h_r > left_h_r
    assert pose_right.yaw_deg > 12.0
    dec_right = ctrl.decide(pose_right, charging=False, elapsed_s=5.0)
    assert dec_right.action == "turn_left"  # Orta hatta (sola) dogru kir

    # 2) Robot istasyonun SOLUNDA (-25 cm, 60 cm uzakta) -> sol kenar daha yakin (yuksek)
    ctrl.reset()
    frame_from_left = _render_ground_truth_world_camera((-25.0, 0.0, 60.0))
    pose_left = est.detect_from_bgr(frame_from_left)
    assert pose_left is not None
    left_h_l = pose_left.corners[3][1] - pose_left.corners[0][1]
    right_h_l = pose_left.corners[2][1] - pose_left.corners[1][1]
    assert left_h_l > right_h_l
    assert pose_left.yaw_deg < -12.0
    dec_left = ctrl.decide(pose_left, charging=False, elapsed_s=5.0)
    assert dec_left.action == "turn_right"  # Orta hatta (saga) dogru kir

    # 3) desktop_test sentetik ureteci de ayni fiziksel isaretle tutarli olmali
    syn_right = render_synthetic_aruco_frame(distance_cm=35.0, lateral_cm=0.0, yaw_deg=25.0, calib=cal)
    p_syn = est.detect_from_bgr(syn_right)
    assert p_syn is not None
    assert (p_syn.corners[2][1] - p_syn.corners[1][1]) > (p_syn.corners[3][1] - p_syn.corners[0][1])
    assert p_syn.yaw_deg > 15.0


def test_docking_runner_forces_stream_and_unlocks_esp32_on_finish(tmp_path: Path) -> None:
    """Park baslarken yayin acilir, 90/90 kilitlenir; bitince ESP32'ye mode(false) gider ve tek kayit atilir."""
    cfg = Settings(
        admin_username="cagri",
        admin_password="cagri",
        session_secret="step4-unlock-secret-123456",
        robot_auth_token="step4-unlock-tok",
        heartbeat_interval_ms=500,
        database_path=str(tmp_path / "unlock.db"),
        photo_dir=str(tmp_path / "photos"),
        camera_calibration_path=str(tmp_path / "missing_cal.json"),
    )
    client = TestClient(create_app(cfg))
    with client:
        assert client.post("/api/login", json={"username": "cagri", "password": "cagri"}).status_code == 200
        frame = render_synthetic_aruco_frame(distance_cm=40.0, lateral_cm=0.0, yaw_deg=0.0)
        ok, enc = cv2.imencode(".jpg", frame)
        assert ok

        with client.websocket_connect(f"/ws/robot?token={cfg.robot_auth_token}") as robot_ws:
            # Kamera 60 derecede yana donukken telemetri gelsin
            robot_ws.send_json(
                {
                    "type": "telemetry",
                    "dist_fl": 40.0,
                    "dist_fr": 40.0,
                    "dist_rear": 90.0,
                    "v_bat": 8.0,
                    "charging": False,
                    "brake_active": False,
                    "pan_angle": 60,
                    "tilt_angle": 90,
                }
            )
            with client.websocket_connect("/ws/client") as ui_ws:
                _ = ui_ws.receive_json()  # initial status

                # Yayin kapali (stream_enabled=False) halde Park Et istegi gonder
                ui_ws.send_json(
                    {
                        "type": "mode",
                        "seq": 50,
                        "brake_override": True,
                        "docking_active": True,
                        "stream_enabled": False,
                    }
                )

                # Robot: kamera yana donukken (pan=60) Park Et gelince once mode(docking_active=True, stream_enabled=True),
                # hemen ardindan etiketi kaybetmemek icin servo(pan=60) koruma komutu almali
                start_cmds = []
                while len(start_cmds) < 2:
                    msg = robot_ws.receive_json()
                    if msg["type"] != "heartbeat":
                        start_cmds.append(msg)
                assert start_cmds[0]["type"] == "mode"
                assert start_cmds[0]["docking_active"] is True
                assert start_cmds[0]["stream_enabled"] is True
                assert start_cmds[1]["type"] == "servo"
                assert start_cmds[1]["pan"] == 60 and start_cmds[1]["tilt"] == 90

                # Robot sarj temasi (charging=True) + taze kare yollasin -> DockingRunner basariyla bitmeli
                robot_ws.send_json(
                    {
                        "type": "telemetry",
                        "dist_fl": 3.0,
                        "dist_fr": 3.0,
                        "dist_rear": 110.0,
                        "v_bat": 8.2,
                        "charging": True,
                        "brake_active": False,
                        "pan_angle": 90,
                        "tilt_angle": 90,
                    }
                )
                robot_ws.send_bytes(enc.tobytes())

                # Robot tarafina hem drive(0,0) hem de docking_active=False, brake_override=False mode gelmeli!
                finish_cmds = []
                for _ in range(12):
                    msg = robot_ws.receive_json()
                    if msg["type"] != "heartbeat":
                        finish_cmds.append(msg)
                        if any(m["type"] == "mode" and m["docking_active"] is False for m in finish_cmds):
                            break

                assert any(m["type"] == "drive" and m["left"] == 0 and m["right"] == 0 for m in finish_cmds)
                unlock_modes = [m for m in finish_cmds if m["type"] == "mode" and m["docking_active"] is False]
                assert len(unlock_modes) == 1
                assert unlock_modes[0]["brake_override"] is False

        # SQLite'a cift kayit degil, TAM OLARAK 1 basarili park kaydi atilmis olmali
        stats = client.get("/api/stats").json()
        assert stats["docking"]["total"] == 1
        assert stats["docking"]["success"] == 1


def test_smart_docking_tilt_tracking_backoff_and_overlay_corners() -> None:
    """Akilli Tilt yukari takibi, balkon/capraz BACK_OFF, ters Pan isareti ve yesil kose ciktisi."""
    cfg = DockingConfig(
        blind_entry_max_cm=24.0,
        max_final_blind_push_s=3.5,
        pan_invert_sign=True,
    )
    ctrl = DockingController(cfg)

    # 1) ArUco kadrajin ustune cikinca Tilt yukari (kucuk aci) kalkmali + corners to_dict icinde olmali
    high_pose = MarkerPose(
        marker_id=0,
        distance_cm=22.0,
        lateral_cm=0.0,
        vertical_cm=-4.0,
        yaw_deg=2.0,
        center_x_norm=0.01,
        center_px=(162.0, 52.0),
        area_px=2400.0,
        corners=[[130, 22], [194, 22], [194, 82], [130, 82]],
    )
    assert len(high_pose.to_dict()["corners"]) == 4
    d_tilt = ctrl.decide(high_pose, charging=False, elapsed_s=2.0, current_tilt_deg=90)
    assert d_tilt.action == "forward"
    assert d_tilt.tilt_deg is not None and d_tilt.tilt_deg < 90

    # 2) Yakin & hizali iken Tilt'e ragmen etiket kaybolursa -> donmeden FINAL_PUSH
    d_blind = ctrl.decide(None, charging=False, elapsed_s=2.5, current_tilt_deg=70)
    assert d_blind.phase == DockingPhase.FINAL_PUSH
    assert d_blind.action == "forward"

    # 3) Yakin mesafede (24 cm) asiri capraz (yaw=26 deg) -> BACK_OFF geri cekilme
    ctrl.reset()
    crooked = _make_pose(distance_cm=24.0, lateral_cm=9.5, yaw_deg=26.0, center_x_norm=0.05)
    d_back1 = ctrl.decide(crooked, charging=False, elapsed_s=5.0)
    assert d_back1.phase == DockingPhase.BACK_OFF
    assert d_back1.action == "backward"
    assert d_back1.left_pwm < 0 and d_back1.right_pwm < 0
    d_back2 = ctrl.decide(crooked, charging=False, elapsed_s=5.5)
    assert d_back2.phase == DockingPhase.BACK_OFF

    # 3b) Hafif kaymada (x=+0.18) yerinde donmek yerine yururken yumusak kavis (left > right)
    ctrl.reset()
    d_curve = ctrl.decide(_make_pose(distance_cm=40.0, center_x_norm=0.18), charging=False, elapsed_s=6.0)
    assert d_curve.action == "forward"
    assert d_curve.left_pwm > d_curve.right_pwm > 0

    # 3c) Merkeze yakin etiketi (x=+0.28) saga donerken asiri donup kaybettiyse -> TERSINE (turn_left) geri don
    ctrl.reset()
    d_turn_r = ctrl.decide(_make_pose(distance_cm=45.0, center_x_norm=0.28), charging=False, elapsed_s=7.0)
    assert d_turn_r.action == "turn_right"
    d_rev = ctrl.decide(None, charging=False, elapsed_s=7.5)
    assert d_rev.phase == DockingPhase.SEARCH_RECOVERY
    assert d_rev.action == "turn_left"

    # 4) Balkona takilma: 3 ardisik ileri adimda mesafe azalmiyorsa -> otomatik BACK_OFF
    ctrl.reset()
    stuck_pose = _make_pose(distance_cm=25.0, lateral_cm=1.0, yaw_deg=2.0, center_x_norm=0.01)
    for step_i in range(3):
        d = ctrl.decide(stuck_pose, charging=False, elapsed_s=10.0 + step_i)
        assert d.action == "forward"
    d_unstuck = ctrl.decide(stuck_pose, charging=False, elapsed_s=13.5)
    assert d_unstuck.phase == DockingPhase.BACK_OFF
    assert d_unstuck.action == "backward"

    # 5) Gercek SG90 ters Pan isareti ile kapali cevrim Pan-Govde aktarimi:
    #    - Pan=125 (sola bakiyor), etiket henuz saga kaymamis (x=0.0) -> Pan sabit kalip sadece govde sola doner
    #    - Govde donup etiket saga (x=+0.18) kayinca -> tekerler durur, sadece Pan 125->113 merkeze gelir
    #    - Pan=50 (saga bakiyor), etiket sola (x=-0.18) kayinca -> tekerler durur, sadece Pan 50->62 merkeze gelir
    ctrl.reset()
    d_hold_l = ctrl.decide(_make_pose(distance_cm=60.0, center_x_norm=0.0), charging=False, elapsed_s=1.0, current_pan_deg=125)
    assert d_hold_l.phase == DockingPhase.CENTER_CAMERA
    assert d_hold_l.action == "turn_left"
    assert d_hold_l.pan_deg == 125

    d_pan_l = ctrl.decide(_make_pose(distance_cm=60.0, center_x_norm=0.18), charging=False, elapsed_s=1.5, current_pan_deg=125)
    assert d_pan_l.phase == DockingPhase.CENTER_CAMERA
    assert d_pan_l.action == "center_servo"
    assert d_pan_l.left_pwm == 0 and d_pan_l.right_pwm == 0
    assert d_pan_l.pan_deg == 113

    d_pan_r = ctrl.decide(_make_pose(distance_cm=60.0, center_x_norm=-0.18), charging=False, elapsed_s=2.0, current_pan_deg=50)
    assert d_pan_r.phase == DockingPhase.CENTER_CAMERA
    assert d_pan_r.action == "center_servo"
    assert d_pan_r.left_pwm == 0 and d_pan_r.right_pwm == 0
    assert d_pan_r.pan_deg == 62

    # 6) 13.5 cm dibinde bakir plaka siniri icinde (yanal=-2.8 cm) etiket kaybolursa
    #    turn_left ile savrulmak yerine nazik dumduz FINAL_PUSH yapmali
    ctrl.reset()
    d_near = ctrl.decide(
        _make_pose(distance_cm=13.46, lateral_cm=-2.8, yaw_deg=-8.0, center_x_norm=-0.22),
        charging=False,
        elapsed_s=1.0,
    )
    assert d_near.phase == DockingPhase.FINAL_PUSH
    assert d_near.action == "forward"
    d_blind = ctrl.decide(None, charging=False, elapsed_s=1.6, dt_s=0.6)
    assert d_blind.phase == DockingPhase.FINAL_PUSH
    assert d_blind.action == "forward"

    # 7) Yerinde donus takilinca (x degismeyince) otomatik tork+sure artirimi ve donunce sifirlama
    ctrl.reset()
    stuck_turn_pose = _make_pose(distance_cm=30.0, center_x_norm=-0.40)
    t1 = ctrl.decide(stuck_turn_pose, charging=False, elapsed_s=1.0)
    assert t1.action == "turn_left"
    assert abs(t1.right_pwm) > abs(t1.left_pwm)  # Sag-on zayif teker telafisi
    t2 = ctrl.decide(stuck_turn_pose, charging=False, elapsed_s=2.0)
    assert t2.action == "turn_left"
    assert t2.duration_ms > t1.duration_ms
    assert abs(t2.left_pwm) > abs(t1.left_pwm)
    # Donus basarili olunca (x -0.40 -> -0.32 kaydi) tork artirimi sifirlanmali
    moved_pose = _make_pose(distance_cm=30.0, center_x_norm=-0.32)
    t3 = ctrl.decide(moved_pose, charging=False, elapsed_s=3.0)
    assert t3.action == "turn_left"
    assert t3.duration_ms == t1.duration_ms

    # 8) -15 deg soldan capraz yaklasma (44 cm): duz dalip balkona carpmak yerine saga orta eksene acilmali
    diag_ctrl = DockingController(DockingConfig(yaw_offset_trigger_deg=8.0, curve_max_x_norm=0.32))
    d_diag = diag_ctrl.decide(
        _make_pose(distance_cm=44.0, lateral_cm=0.0, yaw_deg=-15.3, center_x_norm=0.0),
        charging=False,
        elapsed_s=1.0,
    )
    assert d_diag.action == "turn_right"
