"""PorsukRobot (ROB-24) FastAPI + WebSocket + SQLite sunucusu ve parola korumali Web UI."""

from __future__ import annotations

import asyncio
import datetime
import hmac
import json
from contextlib import asynccontextmanager
from typing import AsyncGenerator, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

from docking.aruco_pose import ArucoPoseEstimator
from docking.calibration import load_calibration
from docking.controller import DockingConfig, DockingController, DockingRunner
from server.auth import SessionManager
from server.config import PROJECT_ROOT, Settings, WEB_DIR, get_settings
from server.hub import RobotHub
from server.protocol import parse_client_command
from server.simulator import InProcessSimulator
from server.storage import EXPORTABLE_TABLES, StorageManager


class LoginRequest(BaseModel):
    username: str
    password: str


class SimulatorToggleRequest(BaseModel):
    enabled: bool | None = None


class CleanupRequest(BaseModel):
    target: Literal["photos", "all"] = "photos"
    confirm: bool = False


def _is_https_request(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-proto", "").lower()
    return request.url.scheme == "https" or forwarded == "https"


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    storage = StorageManager(
        database_path=cfg.database_path,
        photo_dir=cfg.photo_dir,
        save_photos_to_disk=cfg.save_photos_to_disk,
    )
    hub = RobotHub(
        heartbeat_interval_ms=cfg.heartbeat_interval_ms,
        fps_stale_timeout_s=cfg.fps_stale_timeout_s,
        storage=storage,
        battery_warn_v=cfg.battery_warn_v,
        deployment_env=cfg.deployment_env,
    )
    sessions = SessionManager(cfg)
    simulator = InProcessSimulator(hub, fps=15.0)

    calib_path = PROJECT_ROOT / cfg.camera_calibration_path
    calibration = load_calibration(calib_path)
    aruco_estimator = ArucoPoseEstimator(
        marker_size_cm=cfg.aruco_marker_size_cm,
        target_marker_id=cfg.aruco_marker_id,
        dict_name=cfg.aruco_dict_name,
        calibration=calibration,
    )
    docking_cfg = DockingConfig(
        max_lost_frames=cfg.dock_max_lost_frames,
        max_duration_s=cfg.dock_max_duration_s,
        fine_zone_cm=cfg.dock_fine_zone_cm,
        final_blind_cm=cfg.dock_final_blind_cm,
        blind_entry_max_cm=cfg.dock_blind_entry_max_cm,
        center_x_tol_norm=cfg.dock_center_x_tol_norm,
        curve_max_x_norm=cfg.dock_curve_max_x_norm,
        yaw_offset_trigger_deg=cfg.dock_yaw_offset_trigger_deg,
        approach_pwm=cfg.dock_approach_pwm,
        fine_pwm=cfg.dock_fine_pwm,
        turn_pwm=cfg.dock_turn_pwm,
        right_pwm_offset=cfg.dock_right_pwm_offset,
        backoff_zone_cm=cfg.dock_backoff_zone_cm,
        backoff_yaw_deg=cfg.dock_backoff_yaw_deg,
        backoff_lateral_cm=cfg.dock_backoff_lateral_cm,
        backoff_pwm=cfg.dock_backoff_pwm,
        backoff_pulse_ms=cfg.dock_backoff_pulse_ms,
        pan_invert_sign=cfg.dock_pan_invert_sign,
        step_forward_ms=cfg.dock_step_forward_ms,
        step_fine_ms=cfg.dock_step_fine_ms,
        turn_pulse_ms=cfg.dock_turn_pulse_ms,
        settle_ms=cfg.dock_settle_ms,
        max_final_blind_push_s=cfg.dock_max_final_blind_push_s,
        contact_seat_ms=cfg.dock_contact_seat_ms,
    )
    docking_runner = DockingRunner(hub, aruco_estimator, docking_cfg)
    hub.docking_runner = docking_runner

    async def aruco_overlay_loop(stop_event: asyncio.Event) -> None:
        """Canli yayinda (park disindayken) ~5 Hz ile yesil ArUco cercevesi yayinlar."""
        last_seq = -1
        was_detected = False
        while not stop_event.is_set():
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=0.20)
                break
            except asyncio.TimeoutError:
                pass
            if (
                hub.clients_count == 0
                or not hub.robot_connected
                or not hub.stream_enabled
                or hub.docking_active
            ):
                if was_detected:
                    was_detected = False
                    await hub.broadcast_json({"type": "aruco_overlay", "detected": False, "pose": None})
                continue
            seq = hub.frame_seq
            frame = hub.latest_frame
            if frame is None or seq == last_seq:
                continue
            last_seq = seq
            pose = await asyncio.to_thread(aruco_estimator.detect_from_jpeg, frame)
            if pose is not None:
                was_detected = True
                await hub.broadcast_json(
                    {"type": "aruco_overlay", "detected": True, "pose": pose.to_dict()}
                )
            elif was_detected:
                was_detected = False
                await hub.broadcast_json({"type": "aruco_overlay", "detected": False, "pose": None})

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
        stop_event = asyncio.Event()
        hb_task = asyncio.create_task(hub.heartbeat_loop(stop_event))
        overlay_task = asyncio.create_task(aruco_overlay_loop(stop_event))
        try:
            yield
        finally:
            await docking_runner.stop()
            await simulator.stop()
            stop_event.set()
            await hb_task
            await overlay_task
            storage.close()

    app = FastAPI(title="PorsukRobot Control Server", version="0.4.0", lifespan=lifespan)
    app.state.settings = cfg
    app.state.storage = storage
    app.state.hub = hub
    app.state.sessions = sessions
    app.state.simulator = simulator
    app.state.aruco_estimator = aruco_estimator
    app.state.docking_runner = docking_runner

    if WEB_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    def require_session(request: Request) -> tuple[str, int | None]:
        token = request.cookies.get(sessions.cookie_name)
        parsed = sessions.verify_token_payload(token)
        if parsed is None:
            raise HTTPException(status_code=401, detail="Oturum acilmamis veya suresi dolmus")
        return parsed

    # --- Web UI ve PWA Dosyalari ---

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(
            WEB_DIR / "index.html",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/manifest.json", include_in_schema=False)
    async def pwa_manifest() -> FileResponse:
        return FileResponse(
            WEB_DIR / "manifest.json",
            media_type="application/manifest+json",
        )

    # --- Kimlik Dogrulama API ---

    @app.post("/api/login")
    async def api_login(body: LoginRequest, request: Request, response: Response) -> dict:
        username = body.username.strip()
        if not sessions.verify_credentials(username, body.password):
            raise HTTPException(status_code=401, detail="Kullanici adi veya parola hatali")
        session_id = storage.start_session(username)
        hub.active_session_id = session_id
        token = sessions.create_token(username, session_id=session_id)
        response.set_cookie(
            key=sessions.cookie_name,
            value=token,
            max_age=sessions.ttl_seconds,
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request),
            path="/",
        )
        return {
            "ok": True,
            "username": username,
            "session_id": session_id,
            "config": cfg.to_ui_config(),
        }

    @app.post("/api/logout")
    async def api_logout(request: Request, response: Response) -> dict:
        token = request.cookies.get(sessions.cookie_name)
        parsed = sessions.verify_token_payload(token)
        if parsed is not None and parsed[1] is not None:
            storage.end_session(parsed[1])
            if hub.active_session_id == parsed[1]:
                hub.active_session_id = None
        response.delete_cookie(key=sessions.cookie_name, path="/")
        return {"ok": True}

    @app.get("/api/me")
    async def api_me(sess: tuple[str, int | None] = Depends(require_session)) -> dict:
        username, session_id = sess
        return {
            "authenticated": True,
            "username": username,
            "session_id": session_id,
            "config": cfg.to_ui_config(),
            "mode": hub.get_mode_state(),
            "robot_connected": hub.robot_connected,
            "simulator_active": simulator.active,
        }

    @app.post("/api/simulator/toggle")
    async def api_simulator_toggle(
        body: SimulatorToggleRequest | None = None,
        _sess: tuple[str, int | None] = Depends(require_session),
    ) -> dict:
        want_on = (not simulator.active) if (body is None or body.enabled is None) else body.enabled
        if want_on:
            try:
                await simulator.start()
            except RuntimeError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
        else:
            await simulator.stop()
        return {
            "ok": True,
            "simulator_active": simulator.active,
            "robot_connected": hub.robot_connected,
            "mode": hub.get_mode_state(),
        }

    # --- Saglik Kontrolu ---

    @app.get("/health", response_class=JSONResponse)
    async def health() -> JSONResponse:
        return JSONResponse(hub.get_health())

    # --- Parola Korumali Canli Video ve Yerel Fotograf Arsivi ---

    @app.get("/stream")
    async def mjpeg_stream(
        request: Request,
        _sess: tuple[str, int | None] = Depends(require_session),
    ) -> StreamingResponse:
        async def frame_generator() -> AsyncGenerator[bytes, None]:
            last_seq = -1
            while True:
                if await request.is_disconnected():
                    break
                seq, frame = await hub.wait_next_frame(last_seq, timeout=2.0)
                if frame is None:
                    continue
                if await request.is_disconnected():
                    break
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

    @app.get("/api/snapshot")
    async def api_snapshot(
        download: bool = Query(default=False),
        save: bool = Query(default=True),
        sess: tuple[str, int | None] = Depends(require_session),
    ) -> Response:
        frame = hub.latest_frame
        if frame is None:
            raise HTTPException(status_code=503, detail="Henuz kamera karesi alinamadi")

        _, session_id = sess
        saved_meta: dict | None = None
        if save:
            saved_meta = storage.save_photo(frame, session_id=session_id)

        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = saved_meta["filename"] if saved_meta else f"porsuk_{stamp}.jpg"
        headers = {
            "Cache-Control": "no-store",
            "X-Photo-Saved": "true" if (saved_meta and saved_meta["saved_to_disk"]) else "false",
            "X-Photo-Filename": filename,
        }
        if download:
            headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        return Response(content=frame, media_type="image/jpeg", headers=headers)

    # --- SQLite Istatistik, Fotograf Listesi, CSV Disa Aktarma ve Temizlik ---

    @app.get("/api/stats")
    async def api_stats(_sess: tuple[str, int | None] = Depends(require_session)) -> dict:
        return storage.get_summary()

    @app.get("/api/docking/detect")
    async def api_docking_detect(_sess: tuple[str, int | None] = Depends(require_session)) -> dict:
        """Son canli JPEG karesinde OpenCV ArUco pozunu ve onerilen park adimini dondurur."""
        frame = hub.latest_frame
        if frame is None:
            raise HTTPException(status_code=503, detail="Henuz kamera karesi alinamadi")
        pose = await asyncio.to_thread(aruco_estimator.detect_from_jpeg, frame)
        preview_ctrl = DockingController(docking_cfg)
        tel = hub.last_telemetry or {}
        decision = preview_ctrl.decide(
            pose,
            charging=bool(tel.get("charging", False)),
            elapsed_s=0.0,
            current_pan_deg=int(tel.get("pan_angle", 90)),
            current_tilt_deg=int(tel.get("tilt_angle", 90)),
        )
        return {
            "detected": pose is not None,
            "calibrated": not aruco_estimator.calibration.is_default,
            "pose": pose.to_dict() if pose else None,
            "recommended": decision.to_dict(),
        }

    @app.get("/api/photos")
    async def api_photos(
        limit: int = Query(default=20, ge=1, le=100),
        _sess: tuple[str, int | None] = Depends(require_session),
    ) -> dict:
        return {
            "save_photos_to_disk": storage.save_photos_to_disk,
            "items": storage.list_recent_photos(limit=limit),
        }

    @app.get("/api/export/{table_name}.csv")
    async def api_export_csv(
        table_name: str,
        _sess: tuple[str, int | None] = Depends(require_session),
    ) -> Response:
        if table_name not in EXPORTABLE_TABLES:
            raise HTTPException(
                status_code=400,
                detail=f"Desteklenmeyen tablo: {table_name}. Gecerli tablolar: {sorted(EXPORTABLE_TABLES)}",
            )
        csv_text = storage.export_table_csv(table_name)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        return Response(
            content=csv_text.encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": f'attachment; filename="porsuk_{table_name}_{stamp}.csv"',
            },
        )

    @app.post("/api/archive/cleanup")
    async def api_archive_cleanup(
        body: CleanupRequest,
        _sess: tuple[str, int | None] = Depends(require_session),
    ) -> dict:
        if not body.confirm:
            raise HTTPException(status_code=400, detail="Temizlik icin confirm=true gereklidir")
        if body.target == "all":
            return {"ok": True, "result": storage.cleanup_all_logs(dry_run=False)}
        return {"ok": True, "result": storage.cleanup_photos(dry_run=False)}

    # --- Robot WebSocket (Token Korumali) ---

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

    # --- Istemci WebSocket (Oturum Cerezi Korumali) ---

    @app.websocket("/ws/client")
    async def client_ws_endpoint(ws: WebSocket) -> None:
        token = ws.cookies.get(sessions.cookie_name)
        parsed = sessions.verify_token_payload(token)
        if parsed is None:
            await ws.close(code=4401, reason="Yetkisiz istemci oturumu")
            return
        _, session_id = parsed

        await ws.accept()
        await hub.add_client(ws, session_id=session_id)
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
