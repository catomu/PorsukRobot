"""Robot ve web istemcileri arasindaki canli WebSocket + MJPEG aktarma merkezi."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Any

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


class RobotHub:
    """Tek bir robot baglantisini ve birden fazla istemciyi yoneten durum merkezi."""

    def __init__(
        self,
        heartbeat_interval_ms: int = 300,
        fps_stale_timeout_s: float = 2.5,
    ) -> None:
        self.heartbeat_interval_ms = heartbeat_interval_ms
        self.fps_stale_timeout_s = fps_stale_timeout_s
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

        self._pending_seqs: dict[int, float] = {}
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
        if old is not None and old is not ws:
            try:
                await old.close(code=1000, reason="Yeni robot baglantisi geldi")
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
        async with self._robot_lock:
            if self._robot_ws is ws:
                self._robot_ws = None
                self._robot_connected_at = None
                self._pending_seqs.clear()
                self.docking_active = False
                self._frame_timestamps.clear()
                changed = True
        if changed:
            await self.broadcast_json(
                {
                    "type": "status",
                    "robot_connected": False,
                    "simulator_active": self.simulator_active,
                    "mode": self.get_mode_state(),
                }
            )

    # --- Istemci Baglanti Yonetimi ---

    async def add_client(self, ws: WebSocket) -> None:
        self._clients.add(ws)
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

    # --- Robot Mesaj Isleme ---

    async def handle_robot_json(self, payload: dict[str, Any]) -> None:
        msg_type = payload.get("type")
        if msg_type == "telemetry":
            msg = TelemetryMessage.model_validate(payload)
            data = msg.model_dump()
            data["server_fps"] = self.current_fps
            self.last_telemetry = data
            await self.broadcast_json(data)
        elif msg_type == "ack":
            ack = AckMessage.model_validate(payload)
            sent_at = self._pending_seqs.pop(ack.seq, None)
            rtt_ms: float | None = None
            if sent_at is not None:
                rtt_ms = round((time.monotonic() - sent_at) * 1000.0, 2)
                self.last_ack_rtt_ms = rtt_ms
            out = ack.model_dump()
            out["rtt_ms"] = rtt_ms
            await self.broadcast_json(out)

    # --- Komut ve Kalp Atisi Gonderimi ---

    async def send_command_to_robot(self, cmd: ClientToRobotCommand) -> bool:
        if isinstance(cmd, ModeCommand):
            self.brake_override = cmd.brake_override
            self.docking_active = cmd.docking_active
            if cmd.stream_enabled is not None:
                self.stream_enabled = cmd.stream_enabled
            await self.broadcast_json({"type": "mode_state", "mode": self.get_mode_state()})

        async with self._robot_lock:
            ws = self._robot_ws
        if ws is None:
            return False

        # Park modu baslarken kamerayi 90/90 merkeze kilitle
        if isinstance(cmd, ModeCommand) and cmd.docking_active:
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

        self._pending_seqs[cmd.seq] = time.monotonic()
        try:
            await ws.send_json(cmd.model_dump(exclude_none=True))
            return True
        except Exception:
            self._pending_seqs.pop(cmd.seq, None)
            await self.detach_robot(ws)
            return False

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
