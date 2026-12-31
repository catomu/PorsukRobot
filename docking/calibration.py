"""OV2640 kamera kalibrasyonu (satranc tahtasi) ve mat A4 cikti ureteci.

Kullanim ornekleri:
    # Mat A4'e basilacak ArUco (ID 0, DICT_5X5_50) ve 9x6 satranc tahtasi olustur:
    .venv\\Scripts\\python.exe -m docking.calibration --generate-assets docs

    # Cekilen satranc tahtasi fotograflarindan OV2640 kalibrasyon matrisi uret:
    .venv\\Scripts\\python.exe -m docking.calibration --calibrate-dir captures/calib --out docking/calibration_ov2640.json
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import cv2
import numpy as np


@dataclass(frozen=True)
class CameraCalibration:
    camera_matrix: np.ndarray
    dist_coeffs: np.ndarray
    image_width: int
    image_height: int
    reprojection_error_px: float | None = None
    is_default: bool = False

    def scaled_for(self, width: int, height: int) -> CameraCalibration:
        """Kalibrasyon cozunurlugu ile gelen kare cozunurlugu farkliysa (orn. VGA <-> QVGA) olcekler."""
        if width == self.image_width and height == self.image_height:
            return self
        sx = width / float(self.image_width)
        sy = height / float(self.image_height)
        mat = self.camera_matrix.copy().astype(np.float64)
        mat[0, 0] *= sx
        mat[0, 2] *= sx
        mat[1, 1] *= sy
        mat[1, 2] *= sy
        return CameraCalibration(
            camera_matrix=mat,
            dist_coeffs=self.dist_coeffs.copy(),
            image_width=width,
            image_height=height,
            reprojection_error_px=self.reprojection_error_px,
            is_default=self.is_default,
        )


def default_ov2640_calibration(width: int = 320, height: int = 240) -> CameraCalibration:
    """Kalibrasyon dosyasi henuz uretilmediyse OV2640 (~66 deg HFOV) yaklasik varsayilan matris."""
    # f = (width / 2) / tan(HFOV / 2); 66 deg icin tan(33 deg) ~= 0.6494 -> f ~= 0.77 * width
    fx = round(0.77 * width, 2)
    fy = fx
    cx = width / 2.0
    cy = height / 2.0
    camera_matrix = np.array(
        [
            [fx, 0.0, cx],
            [0.0, fy, cy],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    dist_coeffs = np.zeros((5, 1), dtype=np.float64)
    return CameraCalibration(
        camera_matrix=camera_matrix,
        dist_coeffs=dist_coeffs,
        image_width=width,
        image_height=height,
        reprojection_error_px=None,
        is_default=True,
    )


def save_calibration(calib: CameraCalibration, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "image_width": int(calib.image_width),
        "image_height": int(calib.image_height),
        "reprojection_error_px": calib.reprojection_error_px,
        "is_default": calib.is_default,
        "camera_matrix": calib.camera_matrix.tolist(),
        "dist_coeffs": calib.dist_coeffs.reshape(-1).tolist(),
    }
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return target


def load_calibration(path: str | Path, fallback_width: int = 320, fallback_height: int = 240) -> CameraCalibration:
    src = Path(path)
    if not src.exists():
        return default_ov2640_calibration(fallback_width, fallback_height)
    data = json.loads(src.read_text(encoding="utf-8"))
    return CameraCalibration(
        camera_matrix=np.array(data["camera_matrix"], dtype=np.float64),
        dist_coeffs=np.array(data["dist_coeffs"], dtype=np.float64).reshape(-1, 1),
        image_width=int(data["image_width"]),
        image_height=int(data["image_height"]),
        reprojection_error_px=data.get("reprojection_error_px"),
        is_default=bool(data.get("is_default", False)),
    )


def calibrate_from_images(
    image_paths: Sequence[str | Path],
    *,
    board_cols: int = 9,
    board_rows: int = 6,
    square_size_cm: float = 2.5,
) -> tuple[CameraCalibration, int]:
    """Satranc tahtasi goruntulerinden gercek camera_matrix ve dist_coeffs hesaplar."""
    objp = np.zeros((board_rows * board_cols, 3), np.float32)
    objp[:, :2] = np.mgrid[0:board_cols, 0:board_rows].T.reshape(-1, 2) * float(square_size_cm)

    objpoints: list[np.ndarray] = []
    imgpoints: list[np.ndarray] = []
    img_size: tuple[int, int] | None = None

    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)
    used_count = 0

    for raw_path in image_paths:
        img = cv2.imread(str(raw_path))
        if img is None:
            continue
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape[:2]
        if img_size is None:
            img_size = (w, h)
        elif img_size != (w, h):
            continue

        # OpenCV SB algilayicisi (320x240 QVGA'da 11x11 cornerSubPix tasmasi yapmaz, alt-piksel dogrudur)
        found = False
        refined = None
        if hasattr(cv2, "findChessboardCornersSB"):
            found, refined = cv2.findChessboardCornersSB(gray, (board_cols, board_rows), None)
        if not found or refined is None:
            found, corners = cv2.findChessboardCorners(gray, (board_cols, board_rows), None)
            if not found:
                continue
            win = 3 if w <= 480 else 7
            refined = cv2.cornerSubPix(gray, corners, (win, win), (-1, -1), criteria)

        objpoints.append(objp)
        imgpoints.append(refined)
        used_count += 1

    if used_count < 3 or img_size is None:
        raise ValueError(
            f"Kalibrasyon icin en az 3 gecerli satranc tahtasi goruntusu gerekir (bulunan: {used_count})."
        )

    ret_rms, cam_mat, dist_coeffs, rvecs, tvecs = cv2.calibrateCamera(
        objpoints, imgpoints, img_size, None, None
    )
    if not np.isfinite(ret_rms):
        raise ValueError("Kalibrasyon sayisal olarak yakinsamadi.")

    # Ortalama yeniden projeksiyon hatasi (piksel — OpenCV 4.x ve 5.x uyumlu NumPy hesabi)
    total_err = 0.0
    for i in range(len(objpoints)):
        projected, _ = cv2.projectPoints(objpoints[i], rvecs[i], tvecs[i], cam_mat, dist_coeffs)
        diff = imgpoints[i].reshape(-1, 2).astype(np.float64) - projected.reshape(-1, 2).astype(np.float64)
        err = float(np.mean(np.linalg.norm(diff, axis=1)))
        total_err += err
    mean_err = round(total_err / len(objpoints), 4)

    calib = CameraCalibration(
        camera_matrix=cam_mat,
        dist_coeffs=dist_coeffs,
        image_width=img_size[0],
        image_height=img_size[1],
        reprojection_error_px=mean_err,
        is_default=False,
    )
    return calib, used_count


def generate_aruco_marker_png(
    output_path: str | Path,
    *,
    marker_id: int = 0,
    dict_name: str = "DICT_5X5_50",
    size_px: int = 600,
    border_px: int = 110,
) -> Path:
    """Mat A4'e basilmaya hazir, beyaz cerceveli ArUco PNG etiketi uretir."""
    dict_id = getattr(cv2.aruco, dict_name)
    aruco_dict = cv2.aruco.getPredefinedDictionary(dict_id)
    marker = cv2.aruco.generateImageMarker(aruco_dict, marker_id, size_px)
    canvas = np.full((size_px + 2 * border_px, size_px + 2 * border_px), 255, dtype=np.uint8)
    canvas[border_px : border_px + size_px, border_px : border_px + size_px] = marker

    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(target), canvas)
    return target


def generate_chessboard_png(
    output_path: str | Path,
    *,
    cols: int = 9,
    rows: int = 6,
    square_px: int = 120,
    margin_px: int = 80,
) -> Path:
    """Kamera kalibrasyonu icin mat A4'e basilabilir 9x6 ic koseli satranc tahtasi uretir."""
    squares_x = cols + 1
    squares_y = rows + 1
    board_w = squares_x * square_px
    board_h = squares_y * square_px
    canvas = np.full((board_h + 2 * margin_px, board_w + 2 * margin_px), 255, dtype=np.uint8)

    for r in range(squares_y):
        for c in range(squares_x):
            if (r + c) % 2 == 0:
                y0 = margin_px + r * square_px
                x0 = margin_px + c * square_px
                canvas[y0 : y0 + square_px, x0 : x0 + square_px] = 0

    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(target), canvas)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="PorsukRobot OV2640 kamera kalibrasyon araci")
    parser.add_argument("--generate-assets", metavar="DIR", help="Baskiya hazir ArUco + satranc tahtasi PNG uret")
    parser.add_argument("--marker-id", type=int, default=0, help="ArUco etiket ID (varsayilan: 0)")
    parser.add_argument("--calibrate-dir", metavar="DIR", help="Satranc tahtasi fotograflarinin klasoru")
    parser.add_argument("--out", default="docking/calibration_ov2640.json", help="Cikti JSON yolu")
    parser.add_argument("--cols", type=int, default=9, help="Ic kose sutun sayisi (varsayilan: 9)")
    parser.add_argument("--rows", type=int, default=6, help="Ic kose satir sayisi (varsayilan: 6)")
    parser.add_argument("--square-cm", type=float, default=2.5, help="Kare kenar uzunlugu cm (varsayilan: 2.5)")
    args = parser.parse_args()

    if args.generate_assets:
        out_dir = Path(args.generate_assets)
        m_path = generate_aruco_marker_png(out_dir / f"aruco_5x5_id{args.marker_id}.png", marker_id=args.marker_id)
        c_path = generate_chessboard_png(out_dir / f"chessboard_{args.cols}x{args.rows}.png", cols=args.cols, rows=args.rows)
        print(f"[OK] ArUco etiketi   : {m_path}")
        print(f"[OK] Satranc tahtasi : {c_path}")

    if args.calibrate_dir:
        src_dir = Path(args.calibrate_dir)
        imgs = sorted(
            [p for p in src_dir.iterdir() if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png")]
        )
        calib, used = calibrate_from_images(
            imgs,
            board_cols=args.cols,
            board_rows=args.rows,
            square_size_cm=args.square_cm,
        )
        saved = save_calibration(calib, args.out)
        print(
            f"[OK] Kalibrasyon tamamlandi: {used}/{len(imgs)} kare kullanildi | "
            f"Ortalama hata: {calib.reprojection_error_px} px -> {saved}"
        )

    if not args.generate_assets and not args.calibrate_dir:
        parser.print_help()


if __name__ == "__main__":
    main()
