"""Harici WebSocket istemcisi olarak da calistirilabilen sahte robot CLI araci.

Not: Web arayuzundeki 'Simulator' butonu bu araci sunucu icinden tek tikla calistirir.
Bu dosya ayri terminalden uzak/yerel WebSocket testi yapmak isteyenler icindir.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import websockets

from server.config import get_settings
from server.simulator import MockRobotState


async def run_mock_robot(host: str, port: int, token: str, fps: float) -> None:
    uri = f"ws://{host}:{port}/ws/robot?token={token}"
    state = MockRobotState(last_heartbeat=time.monotonic())
    frame_interval = 1.0 / max(1.0, fps)

    while True:
        try:
            print(f"[MOCK] Sunucuya baglaniliyor: ws://{host}:{port}/ws/robot ...")
            async with websockets.connect(uri, max_size=2**20) as ws:
                print(f"[MOCK] Baglandi! Canli 320x240 akis ({fps:.0f} FPS) ve telemetri aktif.")
                state.last_heartbeat = time.monotonic()

                async def receiver() -> None:
                    async for raw in ws:
                        if not isinstance(raw, str):
                            continue
                        try:
                            msg = json.loads(raw)
                        except json.JSONDecodeError:
                            continue
                        ack = state.apply_command(msg, time.monotonic())
                        if ack is not None:
                            await ws.send(json.dumps(ack))

                async def sender() -> None:
                    last_tick = time.monotonic()
                    last_tel = 0.0
                    while True:
                        now = time.monotonic()
                        dt = min(0.25, max(0.001, now - last_tick))
                        last_tick = now
                        state.step(now, dt)

                        if state.stream_enabled:
                            await ws.send(state.render_frame_jpeg(now))

                        if (now - last_tel) >= 0.4:
                            last_tel = now
                            eff_fps = fps if state.stream_enabled else 0.0
                            await ws.send(json.dumps(state.to_telemetry(eff_fps)))

                        await asyncio.sleep(frame_interval)

                recv_task = asyncio.create_task(receiver())
                send_task = asyncio.create_task(sender())
                done, pending = await asyncio.wait(
                    {recv_task, send_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                for task in done:
                    exc = task.exception()
                    if exc:
                        raise exc
        except (OSError, websockets.WebSocketException) as exc:
            print(f"[MOCK] Baglanti koptu ({exc}). 2 sn sonra tekrar deneniyor...")
            await asyncio.sleep(2.0)


def main() -> None:
    cfg = get_settings()
    parser = argparse.ArgumentParser(description="PorsukRobot harici WebSocket robot simulatoru")
    parser.add_argument("--host", default="127.0.0.1", help="Sunucu IP/alan adi (varsayilan: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=cfg.server_port, help="Sunucu portu")
    parser.add_argument("--token", default=cfg.robot_auth_token, help="ROBOT_AUTH_TOKEN")
    parser.add_argument("--fps", type=float, default=15.0, help="Sahte kamera FPS (varsayilan: 15)")
    args = parser.parse_args()

    try:
        asyncio.run(run_mock_robot(args.host, args.port, args.token, args.fps))
    except KeyboardInterrupt:
        print("\n[MOCK] Simulator kapatildi.")


if __name__ == "__main__":
    main()
