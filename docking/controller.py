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
    FINAL_PUSH = "final_push"
    SEARCH_RECOVERY = "search_recovery"
    SUCCEEDED = "succeeded"
    ABORTED_LOST_MARKER = "aborted_lost_marker"
    ABORTED_TIMEOUT = "aborted_timeout"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class DockingConfig:
    """Tum park tolerans ve hiz sabitleri (server/config.py'den doldurulur)."""

    max_lost_frames: int = 5
    max_duration_s: float = 90.0
    fine_zone_cm: float = 20.0
    final_blind_cm: float = 13.0
    center_x_tol_norm: float = 0.08
    yaw_offset_trigger_deg: float = 16.0
    approach_pwm: int = 120
    fine_pwm: int = 105
    turn_pwm: int = 125
    step_forward_ms: int = 260
    step_fine_ms: int = 150
    turn_pulse_ms: int = 110
    settle_ms: int = 350
    max_final_blind_push_s: float = 2.5


@dataclass(frozen=True)
class DockingDecision:
    phase: DockingPhase
    action: Literal["stop", "forward", "turn_left", "turn_right", "center_servo"]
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

    def decide(
        self,
        pose: MarkerPose | None,
        *,
        charging: bool,
        elapsed_s: float,
        current_pan_deg: int = PAN_CENTER_DEG,
        dt_s: float = 0.4,
    ) -> DockingDecision:
        """Guncel ArUco pozu ve sarj temasina gore tek bir Adim-Dur-Bak-Duzelt karari uretir."""
        self.step_count += 1

        # 1) GPIO 1 sarj temasi algilandi -> KESIN BASARI!
        if charging:
            self.phase = DockingPhase.SUCCEEDED
            return DockingDecision(
                phase=self.phase,
                action="stop",
                left_pwm=0,
                right_pwm=0,
                duration_ms=0,
                reason="Sarj temasi (GPIO 1) algilandi — park basarili",
                should_stop_loop=True,
                success=True,
            )

        # 2) <= 90 sn resmi sure siniri
        if elapsed_s >= self.cfg.max_duration_s:
            self.phase = DockingPhase.ABORTED_TIMEOUT
            return DockingDecision(
                phase=self.phase,
                action="stop",
                left_pwm=0,
                right_pwm=0,
                duration_ms=0,
                reason=f"Park suresi ({self.cfg.max_duration_s:.0f} sn) asildi — guvenli durma",
                should_stop_loop=True,
                success=False,
            )

        # 3) ArUco etiketi goruluyor
        if pose is not None:
            self.consecutive_lost = 0
            self.last_distance_cm = pose.distance_cm
            self.last_lateral_cm = pose.lateral_cm
            self.last_center_x_norm = pose.center_x_norm
            self.last_seen_direction = "right" if pose.center_x_norm >= 0.0 else "left"

            # 3a) Kamera yana bakarken etiket gorulduyse: govdeyi o tarafa cevirirken kamerayi 90 dereceye cek
            pan_err = current_pan_deg - PAN_CENTER_DEG
            if abs(pan_err) > 6:
                self.phase = DockingPhase.CENTER_CAMERA
                next_pan = PAN_CENTER_DEG + int(pan_err * 0.5)
                if abs(next_pan - PAN_CENTER_DEG) <= 4:
                    next_pan = PAN_CENTER_DEG
                turn_right = pan_err > 0
                self.last_turn_direction = "right" if turn_right else "left"
                self.last_seen_direction = self.last_turn_direction
                return DockingDecision(
                    phase=self.phase,
                    action="turn_right" if turn_right else "turn_left",
                    left_pwm=self.cfg.turn_pwm if turn_right else -self.cfg.turn_pwm,
                    right_pwm=-self.cfg.turn_pwm if turn_right else self.cfg.turn_pwm,
                    duration_ms=self.cfg.turn_pulse_ms,
                    pan_deg=next_pan,
                    tilt_deg=TILT_CENTER_DEG,
                    reason=f"Kamera ({current_pan_deg} deg) merkeze cekilirken govde hizalaniyor",
                )

            # 3b) Son 13 cm hizali temas bolgesi -> nazik ileri itis
            if pose.distance_cm <= self.cfg.final_blind_cm and abs(pose.center_x_norm) <= 0.18:
                self.phase = DockingPhase.FINAL_PUSH
                self.final_push_elapsed_s += max(0.0, dt_s)
                return DockingDecision(
                    phase=self.phase,
                    action="forward",
                    left_pwm=self.cfg.fine_pwm,
                    right_pwm=self.cfg.fine_pwm,
                    duration_ms=self.cfg.step_fine_ms,
                    reason=f"Son dokunus ({pose.distance_cm:.1f} cm) — bakir temas bekleniyor",
                )

            # 3c) Son 20 cm hassas yaklasma bolgesi (kucuk adimlar + siki ortalama)
            if pose.distance_cm <= self.cfg.fine_zone_cm:
                self.phase = DockingPhase.FINE_APPROACH
                fine_tol = self.cfg.center_x_tol_norm * 0.85
                if abs(pose.center_x_norm) > fine_tol:
                    return self._turn_step(
                        turn_right=(pose.center_x_norm > 0.0),
                        phase=self.phase,
                        duration_ms=max(70, int(self.cfg.turn_pulse_ms * 0.8)),
                        reason=f"Son 20 cm ince hizalama (kayma={pose.center_x_norm:+.2f})",
                    )
                return DockingDecision(
                    phase=self.phase,
                    action="forward",
                    left_pwm=self.cfg.fine_pwm,
                    right_pwm=self.cfg.fine_pwm,
                    duration_ms=self.cfg.step_fine_ms,
                    reason=f"Son 20 cm kucuk ileri adim ({pose.distance_cm:.1f} cm)",
                )

            # 3d) Orta / uzak yaklasma (> 20 cm): yan aci varsa orta hatta dogru kavisli hiza
            self.phase = DockingPhase.ALIGN_AND_APPROACH
            target_x_norm = 0.0
            if pose.distance_cm > 35.0 and abs(pose.yaw_deg) >= self.cfg.yaw_offset_trigger_deg:
                # Robot istasyonun sagindaysa (yaw > 0) etiketi hafif sagda tutarak orta hatta kay
                target_x_norm = max(-0.22, min(0.22, pose.yaw_deg / 120.0))

            err_x = pose.center_x_norm - target_x_norm
            if abs(err_x) > self.cfg.center_x_tol_norm:
                return self._turn_step(
                    turn_right=(err_x > 0.0),
                    phase=self.phase,
                    duration_ms=self.cfg.turn_pulse_ms,
                    reason=(
                        f"Yonelim duzeltme (d={pose.distance_cm:.1f} cm, "
                        f"x={pose.center_x_norm:+.2f}, yaw={pose.yaw_deg:+.1f} deg)"
                    ),
                )

            return DockingDecision(
                phase=self.phase,
                action="forward",
                left_pwm=self.cfg.approach_pwm,
                right_pwm=self.cfg.approach_pwm,
                duration_ms=self.cfg.step_forward_ms,
                reason=f"Hizali yaklasma adimi ({pose.distance_cm:.1f} cm)",
            )

        # 4) ArUco etiketi bu karede GORULMUYOR
        # 4a) Son 15 cm kor noktasindayken hizali girdiysek (en fazla 2.5 sn) nazik son dokunus
        if (
            self.last_distance_cm is not None
            and self.last_distance_cm <= 15.0
            and abs(self.last_center_x_norm or 0.0) <= 0.22
            and self.final_push_elapsed_s < self.cfg.max_final_blind_push_s
        ):
            self.phase = DockingPhase.FINAL_PUSH
            self.final_push_elapsed_s += max(0.0, dt_s)
            return DockingDecision(
                phase=self.phase,
                action="forward",
                left_pwm=self.cfg.fine_pwm,
                right_pwm=self.cfg.fine_pwm,
                duration_ms=self.cfg.step_fine_ms,
                reason=(
                    f"Kor nokta son dokunus ({self.final_push_elapsed_s:.1f}/"
                    f"{self.cfg.max_final_blind_push_s:.1f} sn)"
                ),
            )

        # 4b) Ardisik kayip sayaci -> 5 karede KESIN GUVENLI DURMA
        self.consecutive_lost += 1
        if self.consecutive_lost >= self.cfg.max_lost_frames:
            self.phase = DockingPhase.ABORTED_LOST_MARKER
            return DockingDecision(
                phase=self.phase,
                action="stop",
                left_pwm=0,
                right_pwm=0,
                duration_ms=0,
                reason=f"ArUco {self.consecutive_lost} ardisik karede gorulmedi — guvenli durma",
                should_stop_loop=True,
                success=False,
            )

        # 4c) Son gorulen yonu hatirlayarak kurtarma taramasi (1..4 kayip arasi)
        self.phase = DockingPhase.SEARCH_RECOVERY
        search_dir: Literal["left", "right"]
        if self.last_seen_direction is not None:
            search_dir = self.last_seen_direction
        elif self.last_turn_direction is not None:
            search_dir = "left" if self.last_turn_direction == "right" else "right"
        else:
            search_dir = "right" if (self.consecutive_lost % 2 == 1) else "left"

        return self._turn_step(
            turn_right=(search_dir == "right"),
            phase=self.phase,
            duration_ms=max(80, int(self.cfg.turn_pulse_ms * 0.9)),
            reason=(
                f"Kurtarma aramasi ({self.consecutive_lost}/{self.cfg.max_lost_frames} kayip, "
                f"son yon={search_dir})"
            ),
        )

    def _turn_step(
        self,
        *,
        turn_right: bool,
        phase: DockingPhase,
        duration_ms: int,
        reason: str,
    ) -> DockingDecision:
        self.last_turn_direction = "right" if turn_right else "left"
        return DockingDecision(
            phase=phase,
            action="turn_right" if turn_right else "turn_left",
            left_pwm=self.cfg.turn_pwm if turn_right else -self.cfg.turn_pwm,
            right_pwm=-self.cfg.turn_pwm if turn_right else self.cfg.turn_pwm,
            duration_ms=duration_ms,
            reason=reason,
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

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if self.running or self._hub.simulator_active or not self._hub.robot_connected:
            return
        self._controller.reset()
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
                # 1) Bulaniksiz taze kare bekle
                frame_seq, jpeg = await self._hub.wait_next_frame(last_frame_seq, timeout=1.5)
                if jpeg is not None:
                    last_frame_seq = frame_seq

                # 2) OpenCV tespitini olay dongusunu kilitlemeden ayri is parcaciginda calistir
                pose: MarkerPose | None = None
                if jpeg is not None:
                    pose = await asyncio.to_thread(self._estimator.detect_from_jpeg, jpeg)

                now = time.monotonic()
                dt = now - last_tick
                last_tick = now
                elapsed_s = now - started_at

                tel = self._hub.last_telemetry or {}
                charging = bool(tel.get("charging", False))
                pan_deg = int(tel.get("pan_angle", PAN_CENTER_DEG))

                decision = self._controller.decide(
                    pose,
                    charging=charging,
                    elapsed_s=elapsed_s,
                    current_pan_deg=pan_deg,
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

                # Servo merkezleme gerekirse gonder
                if decision.pan_deg is not None or decision.tilt_deg is not None:
                    self._seq += 1
                    await self._hub.send_command_to_robot(
                        ServoCommand(
                            seq=self._seq,
                            pan=decision.pan_deg if decision.pan_deg is not None else PAN_CENTER_DEG,
                            tilt=decision.tilt_deg if decision.tilt_deg is not None else TILT_CENTER_DEG,
                        )
                    )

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
                    # Sonucu SQLite'a kaydet (basari zaten telemetride kaydedilmediyse)
                    if self._hub.storage is not None and not decision.success:
                        self._hub.storage.log_docking_attempt(
                            duration_s=elapsed_s,
                            success=False,
                            charge_detected=False,
                            alignment_error_cm=(
                                round(abs(self._controller.last_lateral_cm), 2)
                                if self._controller.last_lateral_cm is not None
                                else None
                            ),
                            note=decision.reason,
                            session_id=self._hub.active_session_id,
                        )
                    self._hub.docking_active = False
                    self._hub.brake_override = False
                    await self._hub.broadcast_json(
                        {"type": "mode_state", "mode": self._hub.get_mode_state()}
                    )
                    break

                # Adim-Dur-Bak-Duzelt: adim suresi + durma/netlesme beklemesi
                wait_s = (decision.duration_ms + self._controller.cfg.settle_ms) / 1000.0
                await asyncio.sleep(max(0.2, wait_s))
        except asyncio.CancelledError:
            raise
        finally:
            self._task = None
