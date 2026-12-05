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

    # 1) Kamera yana donukken etiket gorulurse -> CENTER_CAMERA
    d_pan = ctrl.decide(_make_pose(distance_cm=70.0, center_x_norm=0.05), charging=False, elapsed_s=1.0, current_pan_deg=118)
    assert d_pan.phase == DockingPhase.CENTER_CAMERA
    assert d_pan.action == "turn_right"
    assert d_pan.pan_deg is not None and d_pan.pan_deg < 118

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
