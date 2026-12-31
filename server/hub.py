"""Robot ve web istemcileri arasindaki canli WebSocket + MJPEG aktarma merkezi."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import TYPE_CHECKING, Any

from fastapi import WebSocket

from server.protocol import (
    AckMessage,
    ClientToRobotCommand,
    DriveCommand,
    HeartbeatMessage,
    ModeCommand,
    PAN_CENTER_DEG,
    ServoCommand,
    TILT_CENTER_DEG,
    TelemetryMessage,
)

if TYPE_CHECKING:
    from docking.controller import DockingRunner
    from server.storage import StorageManager


class RobotHub:
    """Tek bir robot baglantisini ve birden fazla istemciyi yoneten durum merkezi."""

    def __init__(
        self,
        heartbeat_interval_ms: int = 300,
        fps_stale_timeout_s: float = 2.5,
        storage: StorageManager | None = None,
        battery_warn_v: float = 7.1,
        deployment_env: str = "yerel",
    ) -> None:
        self.heartbeat_interval_ms = heartbeat_interval_ms
        self.fps_stale_timeout_s = fps_stale_timeout_s
        self.storage = storage
        self.battery_warn_v = battery_warn_v
        self.deployment_env = deployment_env

        self._robot_ws: WebSocket | None = None
        self._robot_lock = asyncio.Lock()
        self._clients: set[WebSocket] = set()

        # En son JPEG karesi (eski kare bekletmeden atlanir -> dusuk gecikme)
        self._latest_frame: bytes | None = None
        self._frame_seq: int = 0
        self._frame_event = asyncio.Event()
        self._frame_timestamps: deque[float] = deque(maxlen=40)

        # Telemetri, mod durumu ve komut gecikmesi (RTT) takibi
        self.last_telemetry: dict[str, Any] | None = None
        self.last_ack_rtt_ms: float | None = None
        self.brake_override: bool = False
        self.docking_active: bool = False
        self.stream_enabled: bool = True
        self.simulator_active: bool = False
        self.active_session_id: int | None = None
        self.docking_runner: DockingRunner | None = None

        # Olay spam onleme ve park denemesi takibi
        self._prev_brake_active: bool = False
        self._prev_failsafe_active: bool = False
        self._last_obstacle_log_ts: float = 0.0
        self._last_low_bat_log_ts: float = 0.0
        self._docking_started_at: float | None = None
        self._docking_logged_success: bool = False

        # seq -> (gonderim_zamani, komut_tipi)
        self._pending_seqs: dict[int, tuple[float, str]] = {}
        self._started_at: float = time.monotonic()
        self._robot_connected_at: float | None = None
        self._auto_seq: int = 100000

    @property
    def robot_connected(self) -> bool:
        return self._robot_ws is not None

    @property
    def clients_count(self) -> int:
        return len(self._clients)

    @property
    def current_fps(self) -> float:
        if len(self._frame_timestamps) < 2:
            return 0.0
        now = time.monotonic()
        if (now - self._frame_timestamps[-1]) > self.fps_stale_timeout_s:
            return 0.0
        elapsed = self._frame_timestamps[-1] - self._frame_timestamps[0]
        if elapsed <= 0.0:
            return 0.0
        return round((len(self._frame_timestamps) - 1) / elapsed, 1)

    @property
    def latest_frame(self) -> bytes | None:
        return self._latest_frame

    @property
    def frame_seq(self) -> int:
        return self._frame_seq

    def get_mode_state(self) -> dict[str, bool]:
        return {
            "brake_override": self.brake_override,
            "docking_active": self.docking_active,
            "stream_enabled": self.stream_enabled,
        }

    def get_health(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "robot_connected": self.robot_connected,
            "simulator_active": self.simulator_active,
            "clients_count": self.clients_count,
            "fps": self.current_fps,
            "frame_seq": self._frame_seq,
            "last_frame_bytes": len(self._latest_frame) if self._latest_frame else 0,
            "last_ack_rtt_ms": self.last_ack_rtt_ms,
            "uptime_s": round(time.monotonic() - self._started_at, 1),
        }

    # --- Robot Baglanti Yonetimi ---

    async def attach_robot(self, ws: WebSocket) -> None:
        async with self._robot_lock:
            old = self._robot_ws
            self._robot_ws = ws
            self._robot_connected_at = time.monotonic()
            self._pending_seqs.clear()
            self._prev_brake_active = False
            self._prev_failsafe_active = False
            # Yeni baglanan / yeniden baslayan robotta yarim kalmis park bayragi kalmasin
            self.docking_active = False
            self._docking_started_at = None
            self._docking_logged_success = False
        if old is not None and old is not ws:
            try:
                await old.close(code=1000, reason="Yeni robot baglantisi geldi")
            except Exception:
                pass
        if self.docking_runner is not None:
            await self.docking_runner.stop()

        # Sunucuda yayin duraklatilmis veya fren baypas aciksa yeni baglanan ESP32'ye hemen senkronize et
        # (Varsayilan durumda gereksiz paket yollanmaz -> mevcut protokol akisi ve testler %100 korunur)
        if self.brake_override or not self.stream_enabled:
            self._auto_seq += 1
            sync_cmd = ModeCommand(
                seq=self._auto_seq,
                brake_override=self.brake_override,
                docking_active=False,
                stream_enabled=self.stream_enabled,
            )
            try:
                await ws.send_json(sync_cmd.model_dump())
            except Exception:
                pass

        await self.broadcast_json(
            {
                "type": "status",
                "robot_connected": True,
                "simulator_active": self.simulator_active,
                "mode": self.get_mode_state(),
            }
        )

    async def detach_robot(self, ws: WebSocket) -> None:
        changed = False
        was_docking = False
        dock_elapsed = 0.0
        async with self._robot_lock:
            if self._robot_ws is ws:
                self._robot_ws = None
                self._robot_connected_at = None
                self._pending_seqs.clear()
                if self.docking_active and self._docking_started_at is not None and not self._docking_logged_success:
                    was_docking = True
                    dock_elapsed = time.monotonic() - self._docking_started_at
                self.docking_active = False
                self._docking_started_at = None
                self._docking_logged_success = False
                self._frame_timestamps.clear()
                changed = True
        if changed:
            if self.docking_runner is not None:
                await self.docking_runner.stop()
            if self.storage is not None:
                kaynak = "simulator" if self.simulator_active else "robot"
                self.storage.log_event(
                    "baglanti_koptu",
                    note=f"WebSocket baglantisi kesildi ({kaynak})",
                    session_id=self.active_session_id,
                )
                if was_docking:
                    self.storage.log_docking_attempt(
                        duration_s=dock_elapsed,
                        success=False,
                        charge_detected=False,
                        note="Park sirasinda baglanti kesildi",
                        session_id=self.active_session_id,
                    )
            await self.broadcast_json(
                {
                    "type": "status",
                    "robot_connected": False,
                    "simulator_active": self.simulator_active,
                    "mode": self.get_mode_state(),
                }
            )

    # --- Istemci Baglanti Yonetimi ---

    async def add_client(self, ws: WebSocket, session_id: int | None = None) -> None:
        self._clients.add(ws)
        if session_id is not None:
            self.active_session_id = session_id
        await ws.send_json(
            {
                "type": "status",
                "robot_connected": self.robot_connected,
                "simulator_active": self.simulator_active,
                "fps": self.current_fps,
                "last_ack_rtt_ms": self.last_ack_rtt_ms,
                "last_telemetry": self.last_telemetry,
                "mode": self.get_mode_state(),
            }
        )

    async def remove_client(self, ws: WebSocket) -> None:
        self._clients.discard(ws)
        # Son istemci ayrildiginda robotu guvenli sekilde durdur
        if not self._clients and self.robot_connected:
            self._auto_seq += 1
            stop_cmd = DriveCommand(seq=self._auto_seq, left=0, right=0, duration_ms=0)
            await self.send_command_to_robot(stop_cmd)

    async def broadcast_json(self, payload: dict[str, Any]) -> None:
        if not self._clients:
            return
        dead: list[WebSocket] = []
        for client in list(self._clients):
            try:
                await client.send_json(payload)
            except Exception:
                dead.append(client)
        for client in dead:
            self._clients.discard(client)

    # --- Video Akisi (Binary JPEG) ---

    def update_frame(self, jpeg_bytes: bytes) -> None:
        now = time.monotonic()
        self._latest_frame = jpeg_bytes
        self._frame_seq += 1
        self._frame_timestamps.append(now)
        self._frame_event.set()
        self._frame_event.clear()

    async def wait_next_frame(self, last_seq: int, timeout: float = 2.0) -> tuple[int, bytes | None]:
        if self._frame_seq != last_seq and self._latest_frame is not None:
            return self._frame_seq, self._latest_frame
        try:
            await asyncio.wait_for(self._frame_event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            return last_seq, None
        return self._frame_seq, self._latest_frame

    # --- Robot Mesaj Isleme ve SQLite Olay/Gecikme Kaydi ---

    def _record_telemetry_events(self, msg: TelemetryMessage) -> None:
        if self.storage is None:
            return
        now = time.monotonic()

        # 1. Acil engel freni (yukselen kenar + 5 sn bekleme suresi)
        if msg.brake_active and not self._prev_brake_active and (now - self._last_obstacle_log_ts) >= 5.0:
            self._last_obstacle_log_ts = now
            self.storage.log_event(
                "engel_uyarisi",
                note=f"Acil fren aktif (fl={msg.dist_fl:.1f} cm, fr={msg.dist_fr:.1f} cm)",
                session_id=self.active_session_id,
            )
        self._prev_brake_active = msg.brake_active

        # 2. Yerel fail-safe (yukselen kenar)
        if msg.failsafe_active and not self._prev_failsafe_active:
            self.storage.log_event(
                "baglanti_koptu",
                note="Robot yerel 1 sn fail-safe tetiklendi",
                session_id=self.active_session_id,
            )
        self._prev_failsafe_active = msg.failsafe_active

        # 3. Dusuk pil uyarisi (0.5V < v_bat <= esik, sarjda degil, 60 sn bekleme)
        if (
            msg.v_bat > 0.5
            and msg.v_bat <= self.battery_warn_v
            and not msg.charging
            and (now - self._last_low_bat_log_ts) >= 60.0
        ):
            self._last_low_bat_log_ts = now
            self.storage.log_event(
                "dusuk_pil",
                note=f"Pil voltaji dusuk: {msg.v_bat:.2f} V",
                session_id=self.active_session_id,
            )

        # 4. Otomatik park basarisi (park aktifken sarj algilandiginda 1 kez kaydet)
        if (
            self.docking_active
            and msg.charging
            and self._docking_started_at is not None
            and not self._docking_logged_success
        ):
            self._docking_logged_success = True
            elapsed = now - self._docking_started_at
            self.storage.log_docking_attempt(
                duration_s=elapsed,
                success=True,
                charge_detected=True,
                note="Sarj temasi algilandi (otomatik park basarili)",
                session_id=self.active_session_id,
            )

    async def handle_robot_json(self, payload: dict[str, Any]) -> None:
        msg_type = payload.get("type")
        if msg_type == "telemetry":
            msg = TelemetryMessage.model_validate(payload)
            self._record_telemetry_events(msg)
            data = msg.model_dump()
            data["server_fps"] = self.current_fps
            self.last_telemetry = data
            await self.broadcast_json(data)
        elif msg_type == "ack":
            ack = AckMessage.model_validate(payload)
            pending = self._pending_seqs.pop(ack.seq, None)
            rtt_ms: float | None = None
            cmd_type = "unknown"
            if pending is not None:
                sent_at, cmd_type = pending
                rtt_ms = round((time.perf_counter() - sent_at) * 1000.0, 2)
                self.last_ack_rtt_ms = rtt_ms
                if self.storage is not None:
                    env_label = "simulator" if self.simulator_active else self.deployment_env
                    self.storage.log_latency(
                        seq=ack.seq,
                        command_type=cmd_type,
                        rtt_ms=rtt_ms,
                        ok=ack.ok,
                        env_label=env_label,
                        session_id=self.active_session_id,
                    )
            out = ack.model_dump()
            out["rtt_ms"] = rtt_ms
            await self.broadcast_json(out)

    # --- Komut ve Kalp Atisi Gonderimi ---

    async def send_command_to_robot(self, cmd: ClientToRobotCommand) -> bool:
        if isinstance(cmd, ModeCommand):
            prev_docking = self.docking_active
            self.brake_override = cmd.brake_override
            self.docking_active = cmd.docking_active
            if cmd.docking_active:
                # Park modunda kamera akisi her zaman acik olmak zorundadir
                self.stream_enabled = True
                if cmd.stream_enabled is False:
                    cmd = cmd.model_copy(update={"stream_enabled": True})
            elif cmd.stream_enabled is not None:
                self.stream_enabled = cmd.stream_enabled

            # Park denemesi baslangic/iptal takibi
            if not prev_docking and self.docking_active:
                self._docking_started_at = time.monotonic()
                self._docking_logged_success = False
            elif prev_docking and not self.docking_active:
                if self.docking_runner is not None:
                    await self.docking_runner.stop()
                if (
                    self.storage is not None
                    and self._docking_started_at is not None
                    and not self._docking_logged_success
                ):
                    elapsed = time.monotonic() - self._docking_started_at
                    self.storage.log_docking_attempt(
                        duration_s=elapsed,
                        success=False,
                        charge_detected=False,
                        note="Kullanici park modunu iptal etti",
                        session_id=self.active_session_id,
                    )
                self._docking_started_at = None
                self._docking_logged_success = False

            await self.broadcast_json({"type": "mode_state", "mode": self.get_mode_state()})

        async with self._robot_lock:
            ws = self._robot_ws
        if ws is None:
            return False

        # Park modu baslarken:
        # - Kamera zaten 90 dereceye yakinsa (<=6 deg) 90/90 merkezle.
        # - Kamera yana donukken (orn. 50 deg sag veya 130 deg sol) ArUco bulunup Park Et dendiyse,
        #   Pan'i aninda 90'a firlatip etiketi KAYBETME; once mode'u yolla, hemen ardindan mevcut
        #   Pan/Tilt acisini koru ki DockingRunner govdeyi dondururken Pan'i kademeli 90'a ceksin!
        start_docking = isinstance(cmd, ModeCommand) and cmd.docking_active
        tel = self.last_telemetry or {}
        cur_pan = int(tel.get("pan_angle", PAN_CENTER_DEG))
        cur_tilt = int(tel.get("tilt_angle", TILT_CENTER_DEG))
        keep_side_pan = start_docking and abs(cur_pan - PAN_CENTER_DEG) > 6

        if start_docking and not keep_side_pan:
            self._auto_seq += 1
            center_cmd = ServoCommand(
                seq=self._auto_seq,
                pan=PAN_CENTER_DEG,
                tilt=TILT_CENTER_DEG,
            )
            try:
                await ws.send_json(center_cmd.model_dump())
            except Exception:
                pass

        # Bekleyen seq sayisini sinirla (bellek sizintisi onleme)
        if len(self._pending_seqs) > 256:
            oldest_key = next(iter(self._pending_seqs))
            self._pending_seqs.pop(oldest_key, None)

        self._pending_seqs[cmd.seq] = (time.perf_counter(), cmd.type)
        try:
            await ws.send_json(cmd.model_dump(exclude_none=True))
        except Exception:
            self._pending_seqs.pop(cmd.seq, None)
            await self.detach_robot(ws)
            return False

        if start_docking:
            if keep_side_pan:
                self._auto_seq += 1
                hold_cmd = ServoCommand(
                    seq=self._auto_seq,
                    pan=cur_pan,
                    tilt=cur_tilt,
                )
                try:
                    await ws.send_json(hold_cmd.model_dump())
                except Exception:
                    pass
            if self.docking_runner is not None and not self.simulator_active:
                self.docking_runner.start(
                    initial_pan_deg=cur_pan if keep_side_pan else PAN_CENTER_DEG,
                    initial_tilt_deg=cur_tilt if keep_side_pan else TILT_CENTER_DEG,
                )

        return True

    async def finish_docking(
        self,
        *,
        success: bool,
        reason: str,
        elapsed_s: float,
        alignment_error_cm: float | None = None,
    ) -> None:
        """Park dongusu tamamlandiginda sonucu tek kez kaydeder ve ESP32 kilidini acmak icin mode yollar."""
        if self.storage is not None and not self._docking_logged_success:
            self._docking_logged_success = True
            self.storage.log_docking_attempt(
                duration_s=elapsed_s,
                success=success,
                charge_detected=success,
                alignment_error_cm=alignment_error_cm,
                note=reason,
                session_id=self.active_session_id,
            )

        self.docking_active = False
        self.brake_override = False
        self._docking_started_at = None
        self._docking_logged_success = False

        self._auto_seq += 1
        exit_cmd = ModeCommand(
            seq=self._auto_seq,
            brake_override=False,
            docking_active=False,
            stream_enabled=self.stream_enabled,
        )
        await self.send_command_to_robot(exit_cmd)

    async def send_heartbeat(self) -> bool:
        async with self._robot_lock:
            ws = self._robot_ws
        if ws is None:
            return False
        hb = HeartbeatMessage(ts=int(time.time() * 1000))
        try:
            await ws.send_json(hb.model_dump())
            return True
        except Exception:
            await self.detach_robot(ws)
            return False

    async def heartbeat_loop(self, stop_event: asyncio.Event) -> None:
        interval_s = max(0.1, self.heartbeat_interval_ms / 1000.0)
        while not stop_event.is_set():
            if self.robot_connected:
                await self.send_heartbeat()
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval_s)
            except asyncio.TimeoutError:
                pass
