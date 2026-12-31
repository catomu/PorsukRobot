"""Masaustu ArUco poz ve Adim-Dur-Bak-Duzelt simulasyon test araci.

Kullanim ornekleri:
    # 1) Sentetik 3B ArUco senaryolarinda tum poz ve park kararlarini aninda dogrula:
    .venv\\Scripts\\python.exe -m docking.desktop_test --synthetic

    # 2) Bir klasordeki gercek ESP32-S3 / telefon fotograflarinda ArUco test et:
    .venv\\Scripts\\python.exe -m docking.desktop_test --image-dir captures/photos
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import cv2
import numpy as np

from docking.aruco_pose import ArucoPoseEstimator, draw_pose_overlay
from docking.calibration import CameraCalibration, default_ov2640_calibration, load_calibration
from docking.controller import DockingController


def render_synthetic_aruco_frame(
    *,
    distance_cm: float = 60.0,
    lateral_cm: float = 0.0,
    yaw_deg: float = 0.0,
    marker_id: int = 0,
    marker_size_cm: float = 8.0,
    calib: CameraCalibration | None = None,
) -> np.ndarray:
    """Bilinen 3B mesafe/kayma/acida perspektif projeksiyonlu gercekci 320x240 ArUco karesi uretir."""
    cal = calib or default_ov2640_calibration(320, 240)
    w, h = cal.image_width, cal.image_height

    aruco_dict = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_5X5_50)
    raw_marker = cv2.aruco.generateImageMarker(aruco_dict, marker_id, 200)
    # Beyaz cerceve ile birlikte duzlem resmi (8 cm etiket + her yanda 1.5 cm beyaz kenar = 11 cm)
    border_px = 38
    card = np.full((200 + 2 * border_px, 200 + 2 * border_px), 245, dtype=np.uint8)
    card[border_px : border_px + 200, border_px : border_px + 200] = raw_marker
    card_bgr = cv2.cvtColor(card, cv2.COLOR_GRAY2BGR)

    # Kartin 3B koseleri (+X sag, +Y asagi, +Z ileri -> kamera ekseninde)
    card_size_cm = marker_size_cm * (card.shape[0] / 200.0)
    ch = card_size_cm / 2.0
    card_obj = np.array(
        [[-ch, -ch, 0.0], [ch, -ch, 0.0], [ch, ch, 0.0], [-ch, ch, 0.0]],
        dtype=np.float64,
    )

    # Robot istasyonun sagindaysa (yaw_deg > 0) etiketin sag kenari (+X) kameraya daha yakindir (dz < 0)
    rad = math.radians(yaw_deg)
    rot = np.array(
        [
            [math.cos(rad), 0.0, math.sin(rad)],
            [0.0, 1.0, 0.0],
            [-math.sin(rad), 0.0, math.cos(rad)],
        ],
        dtype=np.float64,
    )
    rvec, _ = cv2.Rodrigues(rot)
    tvec = np.array([[lateral_cm], [0.0], [distance_cm]], dtype=np.float64)

    projected, _ = cv2.projectPoints(card_obj, rvec, tvec, cal.camera_matrix, cal.dist_coeffs)
    dst_pts = projected.reshape(4, 2).astype(np.float32)
    src_pts = np.array(
        [[0, 0], [card.shape[1] - 1, 0], [card.shape[1] - 1, card.shape[0] - 1], [0, card.shape[0] - 1]],
        dtype=np.float32,
    )

    bg = np.full((h, w, 3), (48, 40, 32), dtype=np.uint8)
    homography = cv2.getPerspectiveTransform(src_pts, dst_pts)
    warped = cv2.warpPerspective(
        card_bgr,
        homography,
        (w, h),
        flags=cv2.INTER_AREA,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(48, 40, 32),
    )
    mask = cv2.warpPerspective(np.full(card.shape, 255, dtype=np.uint8), homography, (w, h))
    bg[mask > 128] = warped[mask > 128]
    return bg


def run_synthetic_demo() -> None:
    calib = default_ov2640_calibration(320, 240)
    estimator = ArucoPoseEstimator(marker_size_cm=8.0, target_marker_id=0, calibration=calib)
    controller = DockingController()

    scenarios = [
        ("Merkez 70 cm (0 deg)", 70.0, 0.0, 0.0),
        ("Sagda kayik 60 cm (+10 cm, +18 deg)", 60.0, 10.0, 18.0),
        ("Solda kayik 50 cm (-8 cm, -15 deg)", 50.0, -8.0, -15.0),
        ("Son 20 cm hassas yaklasma (18 cm)", 18.0, 0.5, 2.0),
        ("Son dokunus (11 cm)", 11.0, 0.0, 0.0),
    ]

    print("=" * 72)
    print("  PorsukRobot (ROB-24) — ArUco Poz & Adim-Dur-Bak-Duzelt Masaustu Testi")
    print("=" * 72)
    for title, dist, lat, yaw in scenarios:
        frame = render_synthetic_aruco_frame(distance_cm=dist, lateral_cm=lat, yaw_deg=yaw, calib=calib)
        pose = estimator.detect_from_bgr(frame)
        decision = controller.decide(pose, charging=False, elapsed_s=5.0)
        if pose is None:
            print(f"[HATA] {title}: Etiket algilanamadi!")
        else:
            print(
                f"[OK] {title}\n"
                f"     Olculen : d={pose.distance_cm:.1f} cm | x={pose.lateral_cm:+.1f} cm | "
                f"yaw={pose.yaw_deg:+.1f} deg | norm_x={pose.center_x_norm:+.2f}\n"
                f"     Karar   : {decision.phase.value} -> {decision.action} "
                f"(L={decision.left_pwm}, R={decision.right_pwm}, {decision.duration_ms} ms) | {decision.reason}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="PorsukRobot ArUco masaustu test araci")
    parser.add_argument("--synthetic", action="store_true", help="Sentetik 3B ArUco test senaryolarini calistir")
    parser.add_argument("--image-dir", metavar="DIR", help="Gercek fotograflarda ArUco poz kestirimi yap")
    parser.add_argument("--calib", default="docking/calibration_ov2640.json", help="Kalibrasyon JSON dosyasi")
    parser.add_argument("--save-overlay", metavar="DIR", help="Isaretlenmis cikti karelerini kaydet")
    args = parser.parse_args()

    if args.synthetic:
        run_synthetic_demo()

    if args.image_dir:
        calib = load_calibration(args.calib)
        estimator = ArucoPoseEstimator(marker_size_cm=8.0, target_marker_id=0, calibration=calib)
        controller = DockingController()
        src = Path(args.image_dir)
        out_dir = Path(args.save_overlay) if args.save_overlay else None
        if out_dir:
            out_dir.mkdir(parents=True, exist_ok=True)
        for img_path in sorted(src.iterdir()):
            if img_path.suffix.lower() not in (".jpg", ".jpeg", ".png"):
                continue
            bgr = cv2.imread(str(img_path))
            if bgr is None:
                continue
            pose = estimator.detect_from_bgr(bgr)
            dec = controller.decide(pose, charging=False, elapsed_s=2.0)
            print(f"{img_path.name}: pose={pose.to_dict() if pose else None} -> {dec.action} ({dec.reason})")
            if out_dir:
                cv2.imwrite(str(out_dir / img_path.name), draw_pose_overlay(bgr, pose))

    if not args.synthetic and not args.image_dir:
        run_synthetic_demo()


if __name__ == "__main__":
    main()
