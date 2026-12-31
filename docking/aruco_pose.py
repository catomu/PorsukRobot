"""OpenCV ArUco (DICT_5X5_50) etiket tespiti ve 3B poz (mesafe/kayma/aci) kestirimi."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from docking.calibration import CameraCalibration, default_ov2640_calibration


@dataclass(frozen=True)
class MarkerPose:
    marker_id: int
    distance_cm: float     # Kameradan etikete optik eksen mesafesi (tvec_z)
    lateral_cm: float      # Yatay kayma cm (+: etiket kameranin saginda, -: solunda)
    vertical_cm: float     # Dikey kayma cm (+: etiket asagida, -: yukarida)
    yaw_deg: float         # Etiket normaline gore bakis acisi (+: robot istasyonun saginda)
    center_x_norm: float   # -1.0 (en sol) .. 0.0 (tam orta) .. +1.0 (en sag)
    center_px: tuple[float, float]
    area_px: float
    corners: list[list[float]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "marker_id": self.marker_id,
            "distance_cm": round(self.distance_cm, 2),
            "lateral_cm": round(self.lateral_cm, 2),
            "vertical_cm": round(self.vertical_cm, 2),
            "yaw_deg": round(self.yaw_deg, 2),
            "center_x_norm": round(self.center_x_norm, 3),
            "center_px": [round(self.center_px[0], 1), round(self.center_px[1], 1)],
            "area_px": round(self.area_px, 1),
            "corners": [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in self.corners],
        }


class ArucoPoseEstimator:
    """DICT_5X5_50 ArUco etiketini algilar ve SOLVEPNP_IPPE_SQUARE ile poz hesaplar."""

    def __init__(
        self,
        *,
        marker_size_cm: float = 8.0,
        target_marker_id: int | None = 0,
        dict_name: str = "DICT_5X5_50",
        calibration: CameraCalibration | None = None,
    ) -> None:
        self.marker_size_cm = float(marker_size_cm)
        self.target_marker_id = target_marker_id
        self.dict_name = dict_name
        self.calibration = calibration or default_ov2640_calibration(320, 240)

        dict_id = getattr(cv2.aruco, dict_name)
        self._dictionary = cv2.aruco.getPredefinedDictionary(dict_id)
        params = cv2.aruco.DetectorParameters()
        params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
        self._detector = cv2.aruco.ArucoDetector(self._dictionary, params)

        # OpenCV SOLVEPNP_IPPE_SQUARE zorunlu kose sirasi (+X sag, +Y yukari, +Z kameraya dogru)
        half = self.marker_size_cm / 2.0
        self._obj_points = np.array(
            [
                [-half, half, 0.0],   # Sol-Ust
                [half, half, 0.0],    # Sag-Ust
                [half, -half, 0.0],   # Sag-Alt
                [-half, -half, 0.0],  # Sol-Alt
            ],
            dtype=np.float64,
        )

    def detect_from_jpeg(self, jpeg_bytes: bytes) -> MarkerPose | None:
        """Ikili JPEG karesini cozer ve hedef ArUco etiketinin pozunu dondurur."""
        if not jpeg_bytes:
            return None
        buf = np.frombuffer(jpeg_bytes, dtype=np.uint8)
        frame = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        if frame is None:
            return None
        return self.detect_from_bgr(frame)

    def detect_from_bgr(self, frame_bgr: np.ndarray) -> MarkerPose | None:
        """OpenCV BGR karesinde hedef ArUco etiketini bulur ve uzaklik/kayma/aci hesaplar."""
        if frame_bgr is None or frame_bgr.size == 0:
            return None

        h, w = frame_bgr.shape[:2]
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY) if frame_bgr.ndim == 3 else frame_bgr
        corners_list, ids, _ = self._detector.detectMarkers(gray)
        if ids is None or len(ids) == 0:
            return None

        ids_flat = ids.flatten().tolist()
        selected_idx: int | None = None
        if self.target_marker_id is not None:
            for i, mid in enumerate(ids_flat):
                if int(mid) == self.target_marker_id:
                    selected_idx = i
                    break
            if selected_idx is None:
                return None
        else:
            # Hedef ID kisiti yoksa en buyuk (en yakin) etiketi sec
            selected_idx = max(
                range(len(ids_flat)),
                key=lambda i: float(cv2.contourArea(corners_list[i].reshape(4, 2).astype(np.float32))),
            )

        marker_id = int(ids_flat[selected_idx])
        img_pts = corners_list[selected_idx].reshape(4, 2).astype(np.float64)
        calib = self.calibration.scaled_for(w, h)

        # OpenCV SOLVEPNP_IPPE_SQUARE tam dikey kenarlarda (duz zeminde 90 deg kamera)
        # nadiren 0/0 tekilligiyle NaN donebilir; bu durumda SOLVEPNP_IPPE / ITERATIVE yedegine gecilir.
        solver_flags = []
        for attr in ("SOLVEPNP_IPPE_SQUARE", "SOLVEPNP_IPPE", "SOLVEPNP_ITERATIVE"):
            flg = getattr(cv2, attr, None)
            if flg is not None and flg not in solver_flags:
                solver_flags.append(flg)

        rvec = None
        tvec = None
        for flag in solver_flags:
            ok, rv, tv = cv2.solvePnP(
                self._obj_points,
                img_pts,
                calib.camera_matrix,
                calib.dist_coeffs,
                flags=flag,
            )
            if ok and rv is not None and tv is not None:
                tv_flat = tv.reshape(3)
                if np.all(np.isfinite(rv)) and np.all(np.isfinite(tv_flat)) and float(tv_flat[2]) > 0.0:
                    rvec, tvec = rv, tv
                    break

        if rvec is None or tvec is None:
            return None

        t = tvec.reshape(3)
        distance_cm = float(t[2])

        rot_mat, _ = cv2.Rodrigues(rvec)
        # IPPE_SQUARE'da +Z_marker kameraya dogru bakar (0 derecede n_cam = [0, 0, -1]).
        # Etiket normalinin kamera duzlemindeki yatay egimi:
        # Robot istasyonun sagindaysa sag kenar kameraya yakindir -> normal sola (-X) bakar
        # (nx < 0, nz < 0) -> atan2(-nx, -nz) > 0 deg (istasyon saginda pozitif yaw).
        nx = float(rot_mat[0, 2])
        nz = float(rot_mat[2, 2])
        yaw_deg = math.degrees(math.atan2(-nx, -nz))

        cx = float(np.mean(img_pts[:, 0]))
        cy = float(np.mean(img_pts[:, 1]))
        center_x_norm = (cx - (w / 2.0)) / max(1.0, w / 2.0)
        area_px = float(cv2.contourArea(img_pts.astype(np.float32)))

        return MarkerPose(
            marker_id=marker_id,
            distance_cm=distance_cm,
            lateral_cm=float(t[0]),
            vertical_cm=float(t[1]),
            yaw_deg=yaw_deg,
            center_x_norm=center_x_norm,
            center_px=(cx, cy),
            area_px=area_px,
            corners=img_pts.tolist(),
        )


def draw_pose_overlay(frame_bgr: np.ndarray, pose: MarkerPose | None) -> np.ndarray:
    """Masaustu test/tanilama icin kare uzerine ArUco cercevesi ve mesafe/aci yazar."""
    vis = frame_bgr.copy()
    h, w = vis.shape[:2]
    cv2.line(vis, (w // 2, 0), (w // 2, h), (80, 140, 180), 1)
    if pose is None:
        cv2.putText(vis, "ArUco YOK", (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (60, 60, 240), 2)
        return vis

    pts = np.array(pose.corners, dtype=np.int32).reshape((-1, 1, 2))
    cv2.polylines(vis, [pts], isClosed=True, color=(80, 230, 120), thickness=2)
    cx, cy = int(pose.center_px[0]), int(pose.center_px[1])
    cv2.circle(vis, (cx, cy), 4, (0, 200, 255), -1)
    label = f"ID:{pose.marker_id} d={pose.distance_cm:.1f}cm x={pose.lateral_cm:+.1f}cm yaw={pose.yaw_deg:+.1f}deg"
    cv2.putText(vis, label, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (240, 250, 255), 1, cv2.LINE_AA)
    return vis
