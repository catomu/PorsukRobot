"""Adim-Dur-Bak-Duzelt + Son Gorulen Yonu Hatirlayan ArUco Park Durum Makinesi."""

from __future__ import annotations

import asyncio
import enum
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from docking.aruco_pose import ArucoPoseEstimator, MarkerPose
from server.protocol import DriveCommand, PAN_CENTER_DEG, ServoCommand, TILT_CENTER_DEG

if TYPE_CHECKING:
    from server.hub import RobotHub


class DockingPhase(str, enum.Enum):
    IDLE = "idle"
    CENTER_CAMERA = "center_camera"
    ALIGN_AND_APPROACH = "align_and_approach"
    FINE_APPROACH = "fine_approach"
    BACK_OFF = "back_off"
    FINAL_PUSH = "final_push"
    SEARCH_RECOVERY = "search_recovery"
    SUCCEEDED = "succeeded"
    ABORTED_LOST_MARKER = "aborted_lost_marker"
    ABORTED_FINAL_PUSH_TIMEOUT = "aborted_final_push_timeout"
    ABORTED_TIMEOUT = "aborted_timeout"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class DockingConfig:
    """Tum park tolerans ve hiz sabitleri (server/config.py'den doldurulur)."""

    max_lost_frames: int = 5
    max_duration_s: float = 90.0
    fine_zone_cm: float = 20.0
    final_blind_cm: float = 14.0
    blind_entry_max_cm: float = 15.0
    center_x_tol_norm: float = 0.14
    curve_max_x_norm: float = 0.26
    yaw_offset_trigger_deg: float = 18.0
    approach_pwm: int = 160
    fine_pwm: int = 155
    turn_pwm: int = 185
    right_pwm_offset: int = 10
    backoff_zone_cm: float = 26.0
    backoff_yaw_deg: float = 24.0
    backoff_lateral_cm: float = 8.5
    backoff_pwm: int = 160
    backoff_pulse_ms: int = 340
    stuck_steps_threshold: int = 3
    stuck_min_progress_cm: float = 1.5
    tilt_min_deg: int = 55
    tilt_track_step_deg: int = 5
    pan_invert_sign: bool = False
    step_forward_ms: int = 300
    step_fine_ms: int = 240
    turn_pulse_ms: int = 185
    settle_ms: int = 320
    max_final_blind_push_s: float = 2.5
    contact_seat_ms: int = 0


@dataclass(frozen=True)
class DockingDecision:
    phase: DockingPhase
    action: Literal["stop", "forward", "backward", "turn_left", "turn_right", "center_servo"]
    left_pwm: int
    right_pwm: int
    duration_ms: int
    pan_deg: int | None = None
    tilt_deg: int | None = None
    reason: str = ""
    should_stop_loop: bool = False
    success: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "phase": self.phase.value,
            "action": self.action,
            "left_pwm": self.left_pwm,
            "right_pwm": self.right_pwm,
            "duration_ms": self.duration_ms,
            "reason": self.reason,
            "should_stop_loop": self.should_stop_loop,
            "success": self.success,
        }


class DockingController:
    """Donanimdan bagimsiz, tamamen test edilebilir park karar durum makinesi."""

    def __init__(self, config: DockingConfig | None = None) -> None:
        self.cfg = config or DockingConfig()
        self.reset()

    def reset(self) -> None:
        self.phase: DockingPhase = DockingPhase.IDLE
        self.consecutive_lost: int = 0
        self.last_seen_direction: Literal["left", "right"] | None = None
        self.last_turn_direction: Literal["left", "right"] | None = None
        self.last_distance_cm: float | None = None
        self.last_lateral_cm: float | None = None
        self.last_center_x_norm: float | None = None
        self.final_push_elapsed_s: float = 0.0
        self.step_count: int = 0
        self._backoff_remaining: int = 0
        self._backoff_count: int = 0
        self._last_action: str | None = None
        self._last_forward_distance_cm: float | None = None
        self._stuck_forward_count: int = 0
        self._last_turn_x_norm: float | None = None
        self._stalled_turn_count: int = 0

    def decide(
        self,
        pose: MarkerPose | None,
        *,
        charging: bool,
        elapsed_s: float,
        current_pan_deg: int = PAN_CENTER_DEG,
        current_tilt_deg: int = TILT_CENTER_DEG,
        dt_s: float = 0.4,
    ) -> DockingDecision:
        """Guncel ArUco pozu ve sarj temasina gore tek bir Adim-Dur-Bak-Duzelt karari uretir."""
        self.step_count += 1

        # 1) GPIO 1 sarj temasi algilandi -> KESIN BASARI!
        if charging:
            self.phase = DockingPhase.SUCCEEDED
            return self._record_action(
                DockingDecision(
                    phase=self.phase,
                    action="stop",
                    left_pwm=0,
                    right_pwm=0,
                    duration_ms=0,
                    reason="Sarj temasi (GPIO 1) algilandi — park basarili",
                    should_stop_loop=True,
                    success=True,
                ),
                pose,
            )

        # 2) <= 90 sn resmi sure siniri
        if elapsed_s >= self.cfg.max_duration_s:
            self.phase = DockingPhase.ABORTED_TIMEOUT
            return self._record_action(
                DockingDecision(
                    phase=self.phase,
                    action="stop",
                    left_pwm=0,
                    right_pwm=0,
                    duration_ms=0,
                    reason=f"Park suresi ({self.cfg.max_duration_s:.0f} sn) asildi — guvenli durma",
                    should_stop_loop=True,
                    success=False,
                ),
                pose,
            )

        # 2b) Devam eden geri cekilme (BACK_OFF) manevrasi varsa tamamla
        if self._backoff_remaining > 0:
            self._backoff_remaining -= 1
            self.phase = DockingPhase.BACK_OFF
            return self._record_action(
                self._backward_step(
                    reason=f"Balkon/aci duzeltme icin geri cekilme (kalan={self._backoff_remaining})",
                ),
                pose,
            )

        # 3) ArUco etiketi goruluyor
        if pose is not None:
            # Onceki donus komutu halida/parkede surtunmeyi yenemeyip yerinde saydiysa torku kademeli artir
            if (
                self._last_action in ("turn_left", "turn_right")
                and self._last_turn_x_norm is not None
            ):
                if abs(pose.center_x_norm - self._last_turn_x_norm) < 0.035:
                    self._stalled_turn_count = min(3, self._stalled_turn_count + 1)
                else:
                    self._stalled_turn_count = 0
            else:
                self._stalled_turn_count = 0

            self.consecutive_lost = 0
            self.last_distance_cm = pose.distance_cm
            self.last_lateral_cm = pose.lateral_cm
            self.last_center_x_norm = pose.center_x_norm
            self.last_seen_direction = "right" if pose.center_x_norm >= 0.0 else "left"

            next_tilt = self._compute_tracking_tilt(pose, current_tilt_deg)

            # 3a) Kapali cevrim Pan-Govde aktarimi:
            #     - Kamera yana bakarken etiket henuz iceri kaymadiysa: PAN SABIT KALIR, sadece govde
            #       kisa adim doner (asla ikisini ayni anda korlemesine cevirip etiketi kacirmaz!).
            #     - Govde donusuyle etiket iceri (merkezin tersine >0.10) kaydiginda: TEKERLEKLER DURUR,
            #       sadece Pan 12 deg 90'a yaklasip etiketi tekrar ortalar!
            pan_err = current_pan_deg - PAN_CENTER_DEG
            if abs(pan_err) > 6:
                self.phase = DockingPhase.CENTER_CAMERA
                turn_right = (pan_err < 0) if self.cfg.pan_invert_sign else (pan_err > 0)
                marker_shifted_inward = (
                    (turn_right and pose.center_x_norm < -0.10)
                    or (not turn_right and pose.center_x_norm > 0.10)
                )
                if marker_shifted_inward:
                    step = min(12, abs(pan_err))
                    next_pan = current_pan_deg + (step if pan_err < 0 else -step)
                    if abs(next_pan - PAN_CENTER_DEG) <= 5:
                        next_pan = PAN_CENTER_DEG
                    return self._record_action(
                        DockingDecision(
                            phase=self.phase,
                            action="center_servo",
                            left_pwm=0,
                            right_pwm=0,
                            duration_ms=0,
                            pan_deg=next_pan,
                            tilt_deg=next_tilt if next_tilt is not None else current_tilt_deg,
                            reason=(
                                f"Kamera merkeze cekiliyor (Pan {current_pan_deg}->{next_pan} deg, "
                                f"x={pose.center_x_norm:+.2f})"
                            ),
                        ),
                        pose,
                    )
                self.last_seen_direction = "right" if turn_right else "left"
                return self._record_action(
                    self._turn_step(
                        turn_right=turn_right,
                        phase=self.phase,
                        duration_ms=self.cfg.turn_pulse_ms,
                        reason=(
                            f"Govde hizalaniyor (Pan {current_pan_deg} deg sabit, "
                            f"x={pose.center_x_norm:+.2f})"
                        ),
                        pan_deg=current_pan_deg,
                        tilt_deg=next_tilt if next_tilt is not None else current_tilt_deg,
                    ),
                    pose,
                )

            # Takilma (balkona dayanma) sayaci: ileri komuta ragmen mesafe azalmiyorsa tespit et
            if (
                self._last_action == "forward"
                and self._last_forward_distance_cm is not None
                and pose.distance_cm > self.cfg.final_blind_cm
            ):
                if (self._last_forward_distance_cm - pose.distance_cm) < self.cfg.stuck_min_progress_cm:
                    self._stuck_forward_count += 1
                else:
                    self._stuck_forward_count = 0
            else:
                self._stuck_forward_count = 0

            # 3a2) Cok yakinda asiri capraz aci veya balkona takilma -> akilli geri cekilme (BACK_OFF)
            too_crooked_near = (
                self.cfg.final_blind_cm < pose.distance_cm <= self.cfg.backoff_zone_cm
                and (
                    abs(pose.yaw_deg) >= self.cfg.backoff_yaw_deg
                    or abs(pose.lateral_cm) >= self.cfg.backoff_lateral_cm
                )
            )
            stuck_on_wall = (
                self._stuck_forward_count >= self.cfg.stuck_steps_threshold
                and pose.distance_cm > self.cfg.final_blind_cm
            )
            if (too_crooked_near or stuck_on_wall) and self._backoff_count < 4:
                self._backoff_count += 1
                self._backoff_remaining = 1  # Bu adim + 1 ek adim = 2 kisa geri adim
                self._stuck_forward_count = 0
                self.final_push_elapsed_s = 0.0
                self.phase = DockingPhase.BACK_OFF
                cause = "balkona takilma" if stuck_on_wall else f"capraz giris (yaw={pose.yaw_deg:+.1f} deg)"
                return self._record_action(
                    self._backward_step(
                        reason=f"Akilli geri cekilme ({cause}, d={pose.distance_cm:.1f} cm)",
                    ),
                    pose,
                )

            # 3b) Son 14 cm hizali temas bolgesi -> donmeden dumduz nazik ileri itis (brownout korumali)
            if pose.distance_cm <= self.cfg.final_blind_cm and (
                abs(pose.center_x_norm) <= 0.26 or abs(pose.lateral_cm) <= 3.2
            ):
                if self.final_push_elapsed_s >= self.cfg.max_final_blind_push_s:
                    self.phase = DockingPhase.ABORTED_FINAL_PUSH_TIMEOUT
                    return self._record_action(
                        DockingDecision(
                            phase=self.phase,
                            action="stop",
                            left_pwm=0,
                            right_pwm=0,
                            duration_ms=0,
                            reason=(
                                f"Son dokunus suresi ({self.cfg.max_final_blind_push_s:.1f} sn) doldu "
                                "fakat sarj temasi (GPIO 1) algilanmadi — huni icinde donmeden guvenli durma"
                            ),
                            should_stop_loop=True,
                            success=False,
                        ),
                        pose,
                    )
                self.phase = DockingPhase.FINAL_PUSH
                self.final_push_elapsed_s += max(0.0, dt_s)
                push_pwm = max(150, self.cfg.fine_pwm - 5)
                return self._record_action(
                    self._forward_step(
                        base_pwm=push_pwm,
                        phase=self.phase,
                        duration_ms=self.cfg.step_fine_ms,
                        reason=f"Son dokunus ({pose.distance_cm:.1f} cm) — nazik dumduz itis",
                        tilt_deg=next_tilt,
                    ),
                    pose,
                )

            self.final_push_elapsed_s = 0.0

            # 3c) Son 28 cm hassas yaklasma: siki ortalama (+-2 cm) — kayiksa mutlaka kisa donusle duzelt
            if pose.distance_cm <= self.cfg.fine_zone_cm:
                self.phase = DockingPhase.FINE_APPROACH
                abs_x = abs(pose.center_x_norm)
                if abs_x <= min(0.12, max(0.08, self.cfg.center_x_tol_norm)):
                    return self._record_action(
                        self._forward_step(
                            base_pwm=self.cfg.fine_pwm,
                            phase=self.phase,
                            duration_ms=self.cfg.step_fine_ms,
                            reason=f"Hassas bolge dumduz ileri ({pose.distance_cm:.1f} cm)",
                            tilt_deg=next_tilt,
                        ),
                        pose,
                    )
                if abs_x <= 0.22:
                    return self._record_action(
                        self._curved_forward_step(
                            base_pwm=self.cfg.fine_pwm,
                            steer_right=(pose.center_x_norm > 0.0),
                            phase=self.phase,
                            duration_ms=self.cfg.step_fine_ms,
                            reason=f"Hassas bolge kavisli hiza (kayma={pose.center_x_norm:+.2f})",
                            tilt_deg=next_tilt,
                            error_mag=abs_x,
                        ),
                        pose,
                    )
                return self._record_action(
                    self._turn_step(
                        turn_right=(pose.center_x_norm > 0.0),
                        phase=self.phase,
                        duration_ms=max(105, int(self.cfg.turn_pulse_ms * 0.90)),
                        reason=f"Hassas bolge kisa donus (kayma={pose.center_x_norm:+.2f})",
                        tilt_deg=next_tilt,
                    ),
                    pose,
                )

            # 3d) Orta / uzak yaklasma (> 28 cm):
            #     >32 cm'de capraz aci (>=yaw_offset_trigger_deg) varsa once 0 deg orta eksene
            #     acilarak balkon korkuluklarina carpmadan ortadan giris hazirlar.
            self.phase = DockingPhase.ALIGN_AND_APPROACH
            target_x_norm = 0.0
            if pose.distance_cm > 32.0 and abs(pose.yaw_deg) >= self.cfg.yaw_offset_trigger_deg:
                target_x_norm = max(-0.36, min(0.36, pose.yaw_deg / 45.0))

            err_x = pose.center_x_norm - target_x_norm
            abs_err = abs(err_x)
            if abs_err <= self.cfg.center_x_tol_norm:
                return self._record_action(
                    self._forward_step(
                        base_pwm=self.cfg.approach_pwm,
                        phase=self.phase,
                        duration_ms=self.cfg.step_forward_ms,
                        reason=f"Hizali dumduz yaklasma ({pose.distance_cm:.1f} cm)",
                        tilt_deg=next_tilt,
                    ),
                    pose,
                )

            if abs_err <= self.cfg.curve_max_x_norm:
                return self._record_action(
                    self._curved_forward_step(
                        base_pwm=self.cfg.approach_pwm,
                        steer_right=(err_x > 0.0),
                        phase=self.phase,
                        duration_ms=self.cfg.step_forward_ms,
                        reason=(
                            f"Yururken yumusak duzeltme (d={pose.distance_cm:.1f} cm, "
                            f"x={pose.center_x_norm:+.2f})"
                        ),
                        tilt_deg=next_tilt,
                        error_mag=abs_err,
                    ),
                    pose,
                )

            return self._record_action(
                self._turn_step(
                    turn_right=(err_x > 0.0),
                    phase=self.phase,
                    duration_ms=self.cfg.turn_pulse_ms,
                    reason=(
                        f"Yonelim duzeltme (d={pose.distance_cm:.1f} cm, "
                        f"x={pose.center_x_norm:+.2f}, yaw={pose.yaw_deg:+.1f} deg)"
                    ),
                    tilt_deg=next_tilt,
                ),
                pose,
            )

        # 4) ArUco etiketi bu karede GORULMUYOR
        # 4a) Yakin & hizali iken Tilt yukari baksa bile etiket kadrajdan ciktiysa -> nazik FINAL_PUSH
        if (
            self.last_distance_cm is not None
            and self.last_distance_cm <= self.cfg.blind_entry_max_cm
            and (
                abs(self.last_center_x_norm or 0.0) <= 0.26
                or abs(self.last_lateral_cm or 99.0) <= 3.2
            )
        ):
            if self.final_push_elapsed_s < self.cfg.max_final_blind_push_s:
                self.phase = DockingPhase.FINAL_PUSH
                self.final_push_elapsed_s += max(0.0, dt_s)
                lift_tilt = max(self.cfg.tilt_min_deg, current_tilt_deg - self.cfg.tilt_track_step_deg)
                push_pwm = max(150, self.cfg.fine_pwm - 5)
                return self._record_action(
                    self._forward_step(
                        base_pwm=push_pwm,
                        phase=self.phase,
                        duration_ms=220,
                        reason=(
                            f"Kor nokta nazik son itis ({self.final_push_elapsed_s:.1f}/"
                            f"{self.cfg.max_final_blind_push_s:.1f} sn)"
                        ),
                        tilt_deg=lift_tilt if lift_tilt != current_tilt_deg else None,
                    ),
                    None,
                )
            self.phase = DockingPhase.ABORTED_FINAL_PUSH_TIMEOUT
            return self._record_action(
                DockingDecision(
                    phase=self.phase,
                    action="stop",
                    left_pwm=0,
                    right_pwm=0,
                    duration_ms=0,
                    reason=(
                        f"Kor nokta son dokunus suresi ({self.cfg.max_final_blind_push_s:.1f} sn) doldu "
                        "fakat sarj temasi (GPIO 1) algilanmadi — huni icinde donmeden guvenli durma"
                    ),
                    should_stop_loop=True,
                    success=False,
                ),
                None,
            )

        # 4b) Ardisik kayip sayaci -> 5 karede KESIN GUVENLI DURMA
        self.consecutive_lost += 1
        if self.consecutive_lost >= self.cfg.max_lost_frames:
            self.phase = DockingPhase.ABORTED_LOST_MARKER
            return self._record_action(
                DockingDecision(
                    phase=self.phase,
                    action="stop",
                    left_pwm=0,
                    right_pwm=0,
                    duration_ms=0,
                    reason=f"ArUco {self.consecutive_lost} ardisik karede gorulmedi — guvenli durma",
                    should_stop_loop=True,
                    success=False,
                ),
                None,
            )

        # 4c) Akilli kurtarma aramasi (1..4 kayip arasi):
        #     - Kamera yana bakiyorken (|pan - 90| > 6) etiket kaybolduysa: Pan'i 90'a firlatmak yerine
        #       kademeli 10 deg yaklastirirken govdeyi baktigi yone dondur.
        #     - Kamera duzken merkeze yakin etiketi bir donusle asiri donup kaybettiysek hemen TERSINE don!
        self.phase = DockingPhase.SEARCH_RECOVERY
        pan_err = current_pan_deg - PAN_CENTER_DEG
        if abs(pan_err) > 6:
            turn_right = (pan_err < 0) if self.cfg.pan_invert_sign else (pan_err > 0)
            search_dir: Literal["left", "right"] = "right" if turn_right else "left"
            step = min(10, abs(pan_err))
            next_pan: int | None = current_pan_deg + (step if pan_err < 0 else -step)
            if abs(next_pan - PAN_CENTER_DEG) <= 5:
                next_pan = PAN_CENTER_DEG
            return self._record_action(
                self._turn_step(
                    turn_right=turn_right,
                    phase=self.phase,
                    duration_ms=max(150, int(self.cfg.turn_pulse_ms * 0.85)),
                    reason=(
                        f"Yan aci kurtarma ({self.consecutive_lost}/{self.cfg.max_lost_frames}, "
                        f"Pan {current_pan_deg}->{next_pan} deg, yon={search_dir})"
                    ),
                    pan_deg=next_pan,
                ),
                None,
            )

        overshot_from_center = (
            self.consecutive_lost == 1
            and self._last_action in ("turn_right", "turn_left")
            and self.last_center_x_norm is not None
            and abs(self.last_center_x_norm) <= 0.30
        )
        if overshot_from_center:
            search_dir = "left" if self._last_action == "turn_right" else "right"
            self.last_seen_direction = search_dir
        elif self.last_seen_direction is not None:
            search_dir = self.last_seen_direction
        elif self.last_turn_direction is not None:
            search_dir = "left" if self.last_turn_direction == "right" else "right"
        else:
            search_dir = "right" if (self.consecutive_lost % 2 == 1) else "left"

        turn_right = search_dir == "right"
        return self._record_action(
            self._turn_step(
                turn_right=turn_right,
                phase=self.phase,
                duration_ms=max(150, int(self.cfg.turn_pulse_ms * 0.85)),
                reason=(
                    f"Kurtarma geri donusu ({self.consecutive_lost}/{self.cfg.max_lost_frames} kayip, "
                    f"yon={search_dir})"
                ),
                pan_deg=PAN_CENTER_DEG if abs(pan_err) > 4 else None,
            ),
            None,
        )

    def _record_action(self, decision: DockingDecision, pose: MarkerPose | None) -> DockingDecision:
        self._last_action = decision.action
        if decision.action == "forward" and pose is not None:
            self._last_forward_distance_cm = pose.distance_cm
        elif decision.action != "forward":
            self._last_forward_distance_cm = None

        if decision.action in ("turn_left", "turn_right") and pose is not None:
            self._last_turn_x_norm = pose.center_x_norm
        elif decision.action not in ("turn_left", "turn_right"):
            self._last_turn_x_norm = None
            self._stalled_turn_count = 0
        return decision

    def _compute_tracking_tilt(self, pose: MarkerPose, current_tilt_deg: int) -> int | None:
        """ArUco kadrajin ustune tirmandikca Tilt'i kademeli yukari (kucuk aci) kaldirir."""
        min_y = min((float(pt[1]) for pt in pose.corners), default=float(pose.center_px[1]))
        y_norm = (float(pose.center_px[1]) - 120.0) / 120.0

        if min_y < 26.0:
            step = min(8, self.cfg.tilt_track_step_deg + 3)
            target = max(self.cfg.tilt_min_deg, current_tilt_deg - step)
            return target if target != current_tilt_deg else None
        if min_y < 46.0 or y_norm < -0.18:
            target = max(self.cfg.tilt_min_deg, current_tilt_deg - self.cfg.tilt_track_step_deg)
            return target if target != current_tilt_deg else None
        if y_norm > 0.30 and current_tilt_deg < TILT_CENTER_DEG:
            target = min(TILT_CENTER_DEG, current_tilt_deg + self.cfg.tilt_track_step_deg)
            return target if target != current_tilt_deg else None
        return None

    def _forward_step(
        self,
        *,
        base_pwm: int,
        phase: DockingPhase,
        duration_ms: int,
        reason: str,
        pan_deg: int | None = None,
        tilt_deg: int | None = None,
    ) -> DockingDecision:
        right_pwm = max(0, min(255, base_pwm + self.cfg.right_pwm_offset))
        return DockingDecision(
            phase=phase,
            action="forward",
            left_pwm=base_pwm,
            right_pwm=right_pwm,
            duration_ms=duration_ms,
            pan_deg=pan_deg,
            tilt_deg=tilt_deg,
            reason=reason,
        )

    def _curved_forward_step(
        self,
        *,
        base_pwm: int,
        steer_right: bool,
        phase: DockingPhase,
        duration_ms: int,
        reason: str,
        tilt_deg: int | None = None,
        error_mag: float = 0.25,
    ) -> DockingDecision:
        """Ileri giderken hata buyuklugune orantili PWM farkiyla yerinde savrulmadan hizalanir."""
        gain = max(0.0, min(1.0, (error_mag - 0.12) / 0.40))
        fast = min(255, int(round(base_pwm + 15 + 20 * gain)))
        slow = max(125, int(round(base_pwm - 12 - 38 * gain)))
        if steer_right:
            left_pwm = fast
            right_pwm = min(255, slow + self.cfg.right_pwm_offset)
        else:
            left_pwm = slow
            right_pwm = min(255, fast + self.cfg.right_pwm_offset)
        return DockingDecision(
            phase=phase,
            action="forward",
            left_pwm=left_pwm,
            right_pwm=right_pwm,
            duration_ms=duration_ms,
            tilt_deg=tilt_deg,
            reason=reason,
        )

    def _backward_step(self, *, reason: str) -> DockingDecision:
        right_pwm = max(0, min(255, self.cfg.backoff_pwm + self.cfg.right_pwm_offset))
        return DockingDecision(
            phase=DockingPhase.BACK_OFF,
            action="backward",
            left_pwm=-self.cfg.backoff_pwm,
            right_pwm=-right_pwm,
            duration_ms=self.cfg.backoff_pulse_ms,
            pan_deg=PAN_CENTER_DEG,
            tilt_deg=TILT_CENTER_DEG,
            reason=reason,
        )

    def _turn_step(
        self,
        *,
        turn_right: bool,
        phase: DockingPhase,
        duration_ms: int,
        reason: str,
        pan_deg: int | None = None,
        tilt_deg: int | None = None,
    ) -> DockingDecision:
        self.last_turn_direction = "right" if turn_right else "left"
        boost_pwm = self._stalled_turn_count * 15
        boost_ms = self._stalled_turn_count * 35
        left_mag = min(255, self.cfg.turn_pwm + boost_pwm)
        right_mag = min(255, self.cfg.turn_pwm + self.cfg.right_pwm_offset + boost_pwm)
        eff_dur = min(360, duration_ms + boost_ms)
        boost_note = f" [tork+{self._stalled_turn_count}]" if self._stalled_turn_count > 0 else ""
        return DockingDecision(
            phase=phase,
            action="turn_right" if turn_right else "turn_left",
            left_pwm=left_mag if turn_right else -left_mag,
            right_pwm=-right_mag if turn_right else right_mag,
            duration_ms=eff_dur,
            pan_deg=pan_deg,
            tilt_deg=tilt_deg,
            reason=f"{reason}{boost_note}",
        )


class DockingRunner:
    """Gercek robot bagliyken sunucu icinde Adim-Dur-Bak-Duzelt park dongusunu yurutur."""

    def __init__(
        self,
        hub: RobotHub,
        estimator: ArucoPoseEstimator,
        config: DockingConfig | None = None,
    ) -> None:
        self._hub = hub
        self._estimator = estimator
        self._controller = DockingController(config)
        self._task: asyncio.Task[None] | None = None
        self._seq: int = 200000
        self._tracked_pan: int = PAN_CENTER_DEG
        self._tracked_tilt: int = TILT_CENTER_DEG

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(
        self,
        *,
        initial_pan_deg: int = PAN_CENTER_DEG,
        initial_tilt_deg: int = TILT_CENTER_DEG,
    ) -> None:
        if self.running or self._hub.simulator_active or not self._hub.robot_connected:
            return
        self._controller.reset()
        self._tracked_pan = int(initial_pan_deg)
        self._tracked_tilt = int(initial_tilt_deg)
        self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        task = self._task
        self._task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def _run_loop(self) -> None:
        started_at = time.monotonic()
        last_tick = started_at
        last_frame_seq = -1
        try:
            while self._hub.docking_active and self._hub.robot_connected and not self._hub.simulator_active:
                # 1) Hareket bittikten SONRA cekilmis bulaniksiz taze kare bekle
                wait_after_seq = self._hub.frame_seq if last_frame_seq >= 0 else -1
                frame_seq, jpeg = await self._hub.wait_next_frame(wait_after_seq, timeout=1.5)
                if jpeg is not None:
                    last_frame_seq = frame_seq

                # 2) OpenCV tespitini olay dongusunu kilitlemeden ayri is parcaciginda calistir
                pose: MarkerPose | None = None
                if jpeg is not None:
                    pose = await asyncio.to_thread(self._estimator.detect_from_jpeg, jpeg)

                # 2b) Tek karelik bulaniklik/JPEG titremesi yuzunden hemen donme:
                #     Durgun halde 2 ek taze kareye daha bak (FINAL_PUSH kor itiste bekleme yapma!)
                in_final_push = self._controller.phase == DockingPhase.FINAL_PUSH
                if (
                    pose is None
                    and not in_final_push
                    and self._hub.docking_active
                    and self._hub.robot_connected
                ):
                    for _ in range(2):
                        await asyncio.sleep(0.18)
                        retry_seq = self._hub.frame_seq
                        frame_seq, jpeg = await self._hub.wait_next_frame(retry_seq, timeout=0.8)
                        if jpeg is None:
                            continue
                        last_frame_seq = frame_seq
                        pose = await asyncio.to_thread(self._estimator.detect_from_jpeg, jpeg)
                        if pose is not None:
                            break

                now = time.monotonic()
                dt = now - last_tick
                last_tick = now
                elapsed_s = now - started_at

                tel = self._hub.last_telemetry or {}
                charging = bool(tel.get("charging", False))
                pan_deg = self._tracked_pan
                tilt_deg = self._tracked_tilt

                decision = self._controller.decide(
                    pose,
                    charging=charging,
                    elapsed_s=elapsed_s,
                    current_pan_deg=pan_deg,
                    current_tilt_deg=tilt_deg,
                    dt_s=dt,
                )

                await self._hub.broadcast_json(
                    {
                        "type": "docking_status",
                        "decision": decision.to_dict(),
                        "pose": pose.to_dict() if pose else None,
                        "consecutive_lost": self._controller.consecutive_lost,
                        "elapsed_s": round(elapsed_s, 1),
                    }
                )

                # Tilt takibi veya kademeli Pan ortalamasi gerekirse gonder (diger ekseni koru)
                if decision.pan_deg is not None or decision.tilt_deg is not None:
                    next_pan = decision.pan_deg if decision.pan_deg is not None else pan_deg
                    next_tilt = decision.tilt_deg if decision.tilt_deg is not None else tilt_deg
                    self._tracked_pan = next_pan
                    self._tracked_tilt = next_tilt
                    self._seq += 1
                    await self._hub.send_command_to_robot(
                        ServoCommand(
                            seq=self._seq,
                            pan=next_pan,
                            tilt=next_tilt,
                        )
                    )

                # Sarj temasi algilandiysa sungere tam oturmak icin son kez nazik ileri itis yap
                if decision.success and self._controller.cfg.contact_seat_ms > 0:
                    seat_pwm = max(130, self._controller.cfg.fine_pwm - 10)
                    seat_right = min(255, seat_pwm + self._controller.cfg.right_pwm_offset)
                    self._seq += 1
                    await self._hub.send_command_to_robot(
                        DriveCommand(
                            seq=self._seq,
                            left=seat_pwm,
                            right=seat_right,
                            duration_ms=self._controller.cfg.contact_seat_ms,
                        )
                    )
                    await asyncio.sleep((self._controller.cfg.contact_seat_ms + 80) / 1000.0)

                # Surus / durma komutunu gonder
                self._seq += 1
                await self._hub.send_command_to_robot(
                    DriveCommand(
                        seq=self._seq,
                        left=decision.left_pwm,
                        right=decision.right_pwm,
                        duration_ms=decision.duration_ms,
                    )
                )

                if decision.should_stop_loop:
                    align_err = (
                        round(abs(self._controller.last_lateral_cm), 2)
                        if self._controller.last_lateral_cm is not None
                        else None
                    )
                    await self._hub.finish_docking(
                        success=decision.success,
                        reason=decision.reason,
                        elapsed_s=elapsed_s,
                        alignment_error_cm=align_err,
                    )
                    break

                # Adim-Dur-Bak-Duzelt: sadece servo hareketinde veya kor itiste kisa bekleme
                if decision.action == "center_servo":
                    wait_s = 0.26
                else:
                    settle_ms = 180 if decision.phase == DockingPhase.FINAL_PUSH else self._controller.cfg.settle_ms
                    wait_s = (decision.duration_ms + settle_ms) / 1000.0
                await asyncio.sleep(max(0.2, wait_s))
        except asyncio.CancelledError:
            raise
        finally:
            self._task = None
