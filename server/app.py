"""PorsukRobot (ROB-24) FastAPI + WebSocket aktarma sunucusu (Yazilim Adim 1)."""

from __future__ import annotations

import asyncio
import hmac
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import ValidationError

from server.config import Settings, get_settings
from server.hub import RobotHub
from server.protocol import parse_client_command

DIAGNOSTIC_HTML = """<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>PorsukRobot — Adim 1 Sunucu Tanilama</title>
  <style>
    body { font-family: system-ui, sans-serif; background: #0f172a; color: #f1f5f9; margin: 0; padding: 18px; }
    .wrap { max-width: 640px; margin: 0 auto; background: #1e293b; border-radius: 12px; padding: 18px; }
    h1 { margin: 0 0 10px; font-size: 1.15rem; color: #38bdf8; }
    .badge { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 0.8rem; font-weight: 600; }
    .on { background: #065f46; color: #6ee7b7; }
    .off { background: #7f1d1d; color: #fca5a5; }
    img { width: 100%; max-width: 480px; display: block; margin: 12px auto; aspect-ratio: 4/3; background: #020617; border-radius: 8px; border: 1px solid #334155; object-fit: contain; }
    .grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; margin: 12px 0; font-size: 0.88rem; }
    .box { background: #0f172a; padding: 8px 10px; border-radius: 8px; }
    .lbl { color: #94a3b8; font-size: 0.75rem; display: block; }
    .btns { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-top: 12px; }
    button { background: #2563eb; color: #fff; border: 0; border-radius: 8px; padding: 8px 12px; cursor: pointer; font-weight: 600; }
    button.stop { background: #dc2626; }
    pre { background: #020617; color: #cbd5e1; padding: 10px; border-radius: 8px; font-size: 0.78rem; max-height: 140px; overflow: auto; }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>PorsukRobot — Adim 1 FastAPI + WebSocket Relay <span id="badge" class="badge off">ROBOT BAGLI DEGIL</span></h1>
    <img id="video" src="/stream" alt="Canli MJPEG akisi">
    <div class="grid">
      <div class="box"><span class="lbl">Sunucu FPS</span><span id="fps">0.0</span></div>
      <div class="box"><span class="lbl">Son Komut RTT (ACK)</span><span id="rtt">-</span></div>
      <div class="box"><span class="lbl">Pan / Tilt Aci</span><span id="angles">90° / 90°</span></div>
      <div class="box"><span class="lbl">RSSI / Bos PSRAM</span><span id="hw">-</span></div>
    </div>
    <div class="btns">
      <button onclick="sendDrive(120, 120)">Test Ileri</button>
      <button onclick="sendDrive(-120, 120)">Test Sol</button>
      <button class="stop" onclick="sendDrive(0, 0)">DUR</button>
      <button onclick="sendServo(60, 105)">Servo Test (60/105)</button>
      <button onclick="sendServo(90, 90)">Servo Merkez (90/90)</button>
    </div>
    <pre id="log">WebSocket baglaniyor...</pre>
  </div>
  <script>
    let seq = 1;
    const logEl = document.getElementById('log');
    function log(msg) { logEl.textContent = msg + "\\n" + logEl.textContent.slice(0, 1500); }
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    const ws = new WebSocket(`${proto}://${location.host}/ws/client`);
    ws.onopen = () => log('[WS] Sunucuya baglandi');
    ws.onmessage = (ev) => {
      const d = JSON.parse(ev.data);
      if (d.type === 'status') {
        const b = document.getElementById('badge');
        b.textContent = d.robot_connected ? 'ROBOT BAGLI' : 'ROBOT BAGLI DEGIL';
        b.className = 'badge ' + (d.robot_connected ? 'on' : 'off');
      } else if (d.type === 'telemetry') {
        document.getElementById('fps').textContent = `${(d.server_fps ?? d.fps ?? 0).toFixed(1)} FPS`;
        document.getElementById('angles').textContent = `${d.pan_angle}° / ${d.tilt_angle}°`;
        document.getElementById('hw').textContent = `${d.rssi ?? '-'} dBm / ${d.free_psram_kb ?? '-'} KB`;
      } else if (d.type === 'ack') {
        document.getElementById('rtt').textContent = d.rtt_ms != null ? `${d.rtt_ms} ms (seq=${d.seq})` : `seq=${d.seq}`;
        log(`[ACK] seq=${d.seq} ok=${d.ok} rtt=${d.rtt_ms}ms ${d.note ?? ''}`);
      } else if (d.type === 'error') {
        log(`[HATA] ${d.detail}`);
      }
    };
    function sendDrive(left, right) {
      const msg = { type: 'drive', seq: seq++, left, right, duration_ms: 400 };
      ws.send(JSON.stringify(msg));
      log(`[TX] ${JSON.stringify(msg)}`);
    }
    function sendServo(pan, tilt) {
      const msg = { type: 'servo', seq: seq++, pan, tilt };
      ws.send(JSON.stringify(msg));
      log(`[TX] ${JSON.stringify(msg)}`);
    }
  </script>
</body>
</html>
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    hub = RobotHub(heartbeat_interval_ms=cfg.heartbeat_interval_ms)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
        stop_event = asyncio.Event()
        hb_task = asyncio.create_task(hub.heartbeat_loop(stop_event))
        try:
            yield
        finally:
            stop_event.set()
            await hb_task

    app = FastAPI(title="PorsukRobot Relay Server", version="0.1.0", lifespan=lifespan)
    app.state.settings = cfg
    app.state.hub = hub

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        return HTMLResponse(DIAGNOSTIC_HTML)

    @app.get("/health", response_class=JSONResponse)
    async def health() -> JSONResponse:
        return JSONResponse(hub.get_health())

    @app.get("/stream")
    async def mjpeg_stream() -> StreamingResponse:
        async def frame_generator() -> AsyncGenerator[bytes, None]:
            last_seq = -1
            while True:
                seq, frame = await hub.wait_next_frame(last_seq, timeout=2.0)
                if frame is None:
                    continue
                last_seq = seq
                header = (
                    b"--porsukframe\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(frame)}\r\n\r\n".encode("ascii")
                )
                yield header + frame + b"\r\n"

        return StreamingResponse(
            frame_generator(),
            media_type="multipart/x-mixed-replace; boundary=porsukframe",
            headers={"Cache-Control": "no-store"},
        )

    @app.websocket("/ws/robot")
    async def robot_ws_endpoint(
        ws: WebSocket,
        token: str | None = Query(default=None),
    ) -> None:
        provided = token or ws.headers.get("x-robot-token", "")
        if not provided or not hmac.compare_digest(provided, cfg.robot_auth_token):
            await ws.close(code=4401, reason="Yetkisiz robot anahtari")
            return

        await ws.accept()
        await hub.attach_robot(ws)
        try:
            while True:
                message = await ws.receive()
                if message.get("type") == "websocket.disconnect":
                    break
                if message.get("bytes") is not None:
                    hub.update_frame(message["bytes"])
                elif message.get("text") is not None:
                    import json

                    try:
                        payload = json.loads(message["text"])
                        if isinstance(payload, dict):
                            await hub.handle_robot_json(payload)
                    except (json.JSONDecodeError, ValidationError):
                        pass
        except WebSocketDisconnect:
            pass
        finally:
            await hub.detach_robot(ws)

    @app.websocket("/ws/client")
    async def client_ws_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        await hub.add_client(ws)
        try:
            while True:
                raw = await ws.receive_json()
                if not isinstance(raw, dict):
                    await ws.send_json({"type": "error", "detail": "JSON nesnesi bekleniyor"})
                    continue
                try:
                    cmd = parse_client_command(raw)
                except (ValueError, ValidationError) as exc:
                    await ws.send_json({"type": "error", "detail": str(exc)})
                    continue

                delivered = await hub.send_command_to_robot(cmd)
                if not delivered:
                    await ws.send_json({"type": "error", "detail": "Robot bagli degil"})
        except WebSocketDisconnect:
            pass
        finally:
            await hub.remove_client(ws)

    return app


app = create_app()
