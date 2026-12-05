"""Donanim yokken tek tikla calisan dahili robot simulatoru ve 320x240 JPEG ureticisi."""

from __future__ import annotations

import asyncio
import math
import struct
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from server.hub import RobotHub

# =============================================================================
# Sifir dis bagimlilikli saf Python 320x240 Baseline JPEG Kare Ureticisi
# (40x30 MCU bloklari, 4:4:4 YCbCr, standart ITU-T T.81 Huffman tablolari)
# =============================================================================

_DC_LUMA_BITS = bytes([0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0])
_DC_LUMA_VALS = bytes([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11])

_DC_CHROMA_BITS = bytes([0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0])
_DC_CHROMA_VALS = bytes([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11])

_AC_MIN_BITS = bytes([0, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
_AC_MIN_VALS = bytes([0x00, 0x01, 0xF0])


def _build_huff_map(bits: bytes, vals: bytes) -> dict[int, tuple[int, int]]:
    table: dict[int, tuple[int, int]] = {}
    code = 0
    idx = 0
    for length_minus_1, count in enumerate(bits):
        length = length_minus_1 + 1
        for _ in range(count):
            table[vals[idx]] = (code, length)
            code += 1
            idx += 1
        code <<= 1
    return table


_DC_LUMA_MAP = _build_huff_map(_DC_LUMA_BITS, _DC_LUMA_VALS)
_DC_CHROMA_MAP = _build_huff_map(_DC_CHROMA_BITS, _DC_CHROMA_VALS)
_AC_EOB_CODE, _AC_EOB_LEN = _build_huff_map(_AC_MIN_BITS, _AC_MIN_VALS)[0x00]


def _make_jpeg_header(width: int, height: int) -> bytes:
    parts = [b"\xff\xd8"]
    parts.append(b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")

    q_table = bytes([8] + [16] * 63)
    for table_id in (0, 1):
        parts.append(b"\xff\xdb" + struct.pack(">HB", 67, table_id) + q_table)

    sof_body = struct.pack(">BHHB", 8, height, width, 3)
    sof_body += bytes([1, 0x11, 0, 2, 0x11, 1, 3, 0x11, 1])
    parts.append(b"\xff\xc0" + struct.pack(">H", len(sof_body) + 2) + sof_body)

    for tc_th, bits, vals in (
        (0x00, _DC_LUMA_BITS, _DC_LUMA_VALS),
        (0x01, _DC_CHROMA_BITS, _DC_CHROMA_VALS),
        (0x10, _AC_MIN_BITS, _AC_MIN_VALS),
        (0x11, _AC_MIN_BITS, _AC_MIN_VALS),
    ):
        body = bytes([tc_th]) + bits + vals
        parts.append(b"\xff\xc4" + struct.pack(">H", len(body) + 2) + body)

    sos_body = bytes([3, 1, 0x00, 2, 0x11, 3, 0x11, 0x00, 0x3F, 0x00])
    parts.append(b"\xff\xda" + struct.pack(">H", len(sos_body) + 2) + sos_body)
    return b"".join(parts)


_JPEG_HEADER_320X240 = _make_jpeg_header(320, 240)


def _rgb_to_ycbcr_dc(r: int, g: int, b: int) -> tuple[int, int, int]:
    y = int(0.299 * r + 0.587 * g + 0.114 * b) - 128
    cb = int(-0.168736 * r - 0.331264 * g + 0.5 * b)
    cr = int(0.5 * r - 0.418688 * g - 0.081312 * b)
    return (
        max(-128, min(127, y)),
        max(-128, min(127, cb)),
        max(-128, min(127, cr)),
    )


def encode_block_grid_jpeg(grid_rgb: list[list[tuple[int, int, int]]]) -> bytes:
    """40x30 RGB blok dizisini gecerli 320x240 Baseline JPEG baytlarina kodlar."""
    out = bytearray(_JPEG_HEADER_320X240)
    bit_buf = 0
    bit_cnt = 0

    def put_bits(val: int, nbits: int) -> None:
        nonlocal bit_buf, bit_cnt
        bit_buf = (bit_buf << nbits) | (val & ((1 << nbits) - 1))
        bit_cnt += nbits
        while bit_cnt >= 8:
            bit_cnt -= 8
            byte = (bit_buf >> bit_cnt) & 0xFF
            out.append(byte)
            if byte == 0xFF:
                out.append(0x00)
        bit_buf &= (1 << bit_cnt) - 1

    prev_y = prev_cb = prev_cr = 0
    for row in grid_rgb:
        for r, g, b in row:
            y, cb, cr = _rgb_to_ycbcr_dc(r, g, b)
            for comp_val, prev_val, hmap in (
                (y, prev_y, _DC_LUMA_MAP),
                (cb, prev_cb, _DC_CHROMA_MAP),
                (cr, prev_cr, _DC_CHROMA_MAP),
            ):
                diff = comp_val - prev_val
                if diff == 0:
                    code, clen = hmap[0]
                    put_bits(code, clen)
                else:
                    mag = abs(diff)
                    cat = mag.bit_length()
                    code, clen = hmap[cat]
                    put_bits(code, clen)
                    put_bits(diff if diff > 0 else diff + (1 << cat) - 1, cat)
                put_bits(_AC_EOB_CODE, _AC_EOB_LEN)
            prev_y, prev_cb, prev_cr = y, cb, cr

    if bit_cnt > 0:
        pad = 8 - bit_cnt
        put_bits((1 << pad) - 1, pad)

    out.extend(b"\xff\xd9")
    return bytes(out)


# =============================================================================
# Robot Fizik ve Durum Simulasyonu
# =============================================================================

@dataclass
class MockRobotState:
    dist_fl: float = 54.0
    dist_fr: float = 52.0
    dist_rear: float = 85.0
    v_bat: float = 8.14
    charging: bool = False
    brake_active: bool = False
    brake_override: bool = False
    docking_active: bool = False
    stream_enabled: bool = True
    failsafe_active: bool = False
    pan_angle: int = 90
    tilt_angle: int = 90
    left_pwm: int = 0
    right_pwm: int = 0
    drive_until: float = 0.0
    last_heartbeat: float = 0.0
    heading_offset: float = 0.0
    frame_count: int = 0

    def apply_command(self, msg: dict[str, Any], now: float) -> dict[str, Any] | None:
        mtype = msg.get("type")
        if mtype == "heartbeat":
            self.last_heartbeat = now
            return None
        if mtype == "drive":
            seq = int(msg.get("seq", 0))
            self.left_pwm = int(msg.get("left", 0))
            self.right_pwm = int(msg.get("right", 0))
            dur = int(msg.get("duration_ms", 450))
            self.drive_until = now + (dur / 1000.0) if dur > 0 else 0.0
            return {"type": "ack", "seq": seq, "ok": True, "note": "sim-drive"}
        if mtype == "servo":
            seq = int(msg.get("seq", 0))
            self.pan_angle = int(msg.get("pan", self.pan_angle))
            self.tilt_angle = int(msg.get("tilt", self.tilt_angle))
            return {"type": "ack", "seq": seq, "ok": True, "note": "sim-servo"}
        if mtype == "mode":
            seq = int(msg.get("seq", 0))
            self.brake_override = bool(msg.get("brake_override", self.brake_override))
            self.docking_active = bool(msg.get("docking_active", self.docking_active))
            if "stream_enabled" in msg and msg["stream_enabled"] is not None:
                self.stream_enabled = bool(msg["stream_enabled"])
            return {"type": "ack", "seq": seq, "ok": True, "note": "sim-mode"}
        return None

    def step(self, now: float, dt: float) -> None:
        if self.last_heartbeat > 0 and (now - self.last_heartbeat) > 0.8:
            self.failsafe_active = True
            self.left_pwm = 0
            self.right_pwm = 0
        else:
            self.failsafe_active = False

        if self.docking_active:
            self.pan_angle = 90
            self.tilt_angle = 90
            self.heading_offset *= max(0.0, 1.0 - 2.5 * dt)
            avg_front = (self.dist_fl + self.dist_fr) / 2.0
            if avg_front > 3.0:
                delta = 18.0 * dt
                self.dist_fl = max(2.5, self.dist_fl - delta)
                self.dist_fr = max(2.5, self.dist_fr - delta)
                self.dist_rear = min(150.0, self.dist_rear + delta)
            else:
                self.left_pwm = 0
                self.right_pwm = 0
            self.brake_active = False
        else:
            if now > self.drive_until:
                self.left_pwm = 0
                self.right_pwm = 0

            linear = (self.left_pwm + self.right_pwm) / 2.0 / 255.0
            # Sag donuste (sol=+pwm, sag=-pwm) angular > 0 -> bakis saga doner, duvar sola kayar
            angular = (self.left_pwm - self.right_pwm) / 2.0 / 255.0

            min_front = min(self.dist_fl, self.dist_fr)
            if not self.brake_override and min_front <= 8.0 and linear > 0:
                self.brake_active = True
                linear = 0.0
                self.left_pwm = 0
                self.right_pwm = 0
            else:
                self.brake_active = (not self.brake_override) and (min_front <= 8.0)

            speed_cm_s = 32.0 * linear
            self.dist_fl = max(2.5, min(140.0, self.dist_fl - speed_cm_s * dt))
            self.dist_fr = max(2.5, min(140.0, self.dist_fr - speed_cm_s * dt))
            self.dist_rear = max(4.0, min(150.0, self.dist_rear + speed_cm_s * dt))
            self.heading_offset = max(-14.0, min(14.0, self.heading_offset + angular * 18.0 * dt))

        # Gercek donanimdaki GPIO 1 temasi gibi: istasyona hizali ve <= 4.5 cm ise sarj olur
        # ("Park Iptal"e basilsa bile geri cikana kadar sarj kesilmez; manuel yanasmada da sarj olur)
        avg_front_now = (self.dist_fl + self.dist_fr) / 2.0
        self.charging = (avg_front_now <= 4.5) and (abs(self.heading_offset) <= 3.5)

        if self.charging:
            self.v_bat = min(8.40, self.v_bat + 0.025 * dt)
        else:
            linear_mag = abs((self.left_pwm + self.right_pwm) / 2.0 / 255.0)
            draw = 0.002 + 0.004 * linear_mag
            self.v_bat = max(6.75, self.v_bat - draw * dt)

    def render_frame_jpeg(self, now: float) -> bytes:
        """Pan/Tilt, mesafe ve canli hareketle degisen 320x240 test kamerasi karesi."""
        self.frame_count += 1
        cols, rows = 40, 30
        horizon = int(14 + (self.tilt_angle - 90) * 0.28)
        pan_shift = (self.pan_angle - 90) * 0.25 + self.heading_offset

        avg_front = max(6.0, (self.dist_fl + self.dist_fr) / 2.0)
        marker_half = max(2, min(7, int(110.0 / avg_front)))
        marker_cx = int(20 - pan_shift)
        marker_cy = max(4, min(24, horizon - 2))

        aruco_pattern = (
            (1, 0, 1, 1, 0),
            (0, 1, 0, 1, 1),
            (1, 1, 1, 0, 1),
            (0, 0, 1, 1, 0),
            (1, 0, 0, 1, 1),
        )

        scan_x = int((math.sin(now * 2.4) * 0.5 + 0.5) * (cols - 4)) + 2

        # Ileri/geri hareketin her mesafede aninda hissedilmesi icin zemin karo kaydirma ofseti
        floor_scroll = int((140.0 - avg_front) * 0.45)

        grid: list[list[tuple[int, int, int]]] = []
        for y in range(rows):
            row: list[tuple[int, int, int]] = []
            for x in range(cols):
                if y < horizon:
                    shade = 26 + int((y / max(1, horizon)) * 22)
                    rgb = (shade, shade + 10, shade + 24)
                elif y == horizon:
                    rgb = (56, 76, 104)
                else:
                    tile = ((x + int(pan_shift)) // 3 + (y - horizon + floor_scroll) // 2) % 2
                    rgb = (44, 54, 72) if tile == 0 else (34, 42, 58)

                dx = x - marker_cx
                dy = y - marker_cy
                if abs(dx) <= marker_half + 1 and abs(dy) <= marker_half + 1:
                    if abs(dx) == marker_half + 1 or abs(dy) == marker_half + 1:
                        rgb = (232, 238, 246)
                    elif abs(dx) == marker_half or abs(dy) == marker_half:
                        rgb = (15, 20, 28)
                    else:
                        px = min(4, max(0, int((dx + marker_half) * 5 / max(1, 2 * marker_half))))
                        py = min(4, max(0, int((dy + marker_half) * 5 / max(1, 2 * marker_half))))
                        rgb = (16, 20, 28) if aruco_pattern[py][px] else (238, 242, 248)

                if (x == 20 and abs(y - 15) <= 2) or (y == 15 and abs(x - 20) <= 2):
                    rgb = (56, 189, 248)

                if y == 1 and abs(x - scan_x) <= 1:
                    rgb = (52, 211, 153) if not self.brake_active else (248, 113, 113)

                if y == rows - 1:
                    if self.charging:
                        rgb = (52, 211, 153)
                    elif self.brake_active or avg_front <= 8.0:
                        rgb = (239, 68, 68)
                    elif avg_front <= 20.0:
                        rgb = (245, 158, 11)
                    else:
                        rgb = (14, 165, 233)

                row.append(rgb)
            grid.append(row)

        return encode_block_grid_jpeg(grid)

    def to_telemetry(self, fps: float) -> dict[str, Any]:
        return {
            "type": "telemetry",
            "dist_fl": round(self.dist_fl, 1),
            "dist_fr": round(self.dist_fr, 1),
            "dist_rear": round(self.dist_rear, 1),
            "v_bat": round(self.v_bat, 2),
            "charging": self.charging,
            "brake_active": self.brake_active,
            "pan_angle": self.pan_angle,
            "tilt_angle": self.tilt_angle,
            "rssi": -46,
            "free_psram_kb": 7860,
            "fps": round(fps, 1),
            "failsafe_active": self.failsafe_active,
        }


# =============================================================================
# Sunucu Ici (In-Process) Tek Tikla Acilip Kapanan Simulator Denetleyicisi
# =============================================================================

class _SimulatorAdapter:
    """RobotHub'in WebSocket bekledigi send_json / close arayuzunu saglar."""

    def __init__(self, controller: InProcessSimulator) -> None:
        self._controller = controller

    async def send_json(self, payload: dict[str, Any]) -> None:
        await self._controller.handle_command(payload)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        # Gercek bir ESP32-S3 baglanirsa simulatoru otomatik kapatir
        await self._controller.stop(detach_from_hub=False)


class InProcessSimulator:
    """Web arayuzundeki 'Simulator' butonuyla tek tikla baslatilan dahili test robotu."""

    def __init__(self, hub: RobotHub, fps: float = 15.0) -> None:
        self._hub = hub
        self._fps = fps
        self._task: asyncio.Task[None] | None = None
        self._adapter: _SimulatorAdapter | None = None
        self._state: MockRobotState | None = None

    @property
    def active(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if self.active:
            return
        if self._hub.robot_connected:
            raise RuntimeError("Gercek robot zaten bagli — simulator baslatilamadi")

        now = time.monotonic()
        self._state = MockRobotState(last_heartbeat=now)
        self._adapter = _SimulatorAdapter(self)
        self._hub.stream_enabled = True
        self._hub.brake_override = False
        self._hub.docking_active = False
        self._hub.simulator_active = True

        # Ilk kareyi ve telemetriyi hemen yukle ki tarayici aninda canli acilsin
        self._hub.update_frame(self._state.render_frame_jpeg(now))
        await self._hub.attach_robot(self._adapter)  # type: ignore[arg-type]
        await self._hub.handle_robot_json(self._state.to_telemetry(self._fps))
        self._task = asyncio.create_task(self._loop())
        await self._hub.broadcast_json(
            {
                "type": "mode_state",
                "mode": self._hub.get_mode_state(),
                "simulator_active": True,
            }
        )

    async def stop(self, detach_from_hub: bool = True) -> None:
        task = self._task
        adapter = self._adapter
        self._task = None
        self._adapter = None
        self._state = None

        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        if detach_from_hub and adapter is not None:
            # detach_robot icinde '(simulator)' etiketi dogru yazilsin diye once detach et
            await self._hub.detach_robot(adapter)  # type: ignore[arg-type]
            self._hub.simulator_active = False
            await self._hub.broadcast_json({"type": "simulator_state", "simulator_active": False})
        else:
            self._hub.simulator_active = False
            await self._hub.broadcast_json({"type": "simulator_state", "simulator_active": False})

    async def handle_command(self, payload: dict[str, Any]) -> None:
        if self._state is None:
            return
        ack = self._state.apply_command(payload, time.monotonic())
        if ack is not None:
            await self._hub.handle_robot_json(ack)

    async def _loop(self) -> None:
        frame_interval = 1.0 / max(1.0, self._fps)
        last_tick = time.monotonic()
        last_tel = 0.0
        try:
            while self._state is not None:
                now = time.monotonic()
                dt = min(0.25, max(0.001, now - last_tick))
                last_tick = now
                self._state.step(now, dt)

                if self._state.stream_enabled:
                    self._hub.update_frame(self._state.render_frame_jpeg(now))

                if (now - last_tel) >= 0.4:
                    last_tel = now
                    eff_fps = self._fps if self._state.stream_enabled else 0.0
                    await self._hub.handle_robot_json(self._state.to_telemetry(eff_fps))

                await asyncio.sleep(frame_interval)
        except asyncio.CancelledError:
            raise
