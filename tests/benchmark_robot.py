"""PorsukRobot (ROB-24) — Adim 7a Olcum, Sablon CSV ve Canli Benchmark Araci.

PROJECT_SPEC.md Bolum 7.3 basari olcutleri icin hem otomatik (WebSocket RTT +
MJPEG FPS) hem de fiziksel (ekran-saat, fail-safe, engel freni, ArUco park)
olcum CSV dosyalarini standart semada uretir.

Kullanim ornekleri:
    # 1) Bos olcum CSV sablonlarini olustur (mevcut gercek dosyalari ezmez):
    .venv\\Scripts\\python.exe -m tests.benchmark_robot --init-templates docs/olcumler

    # 2) SQLite veritabanindan gercek gecikme ve park kayitlarini aktar:
    .venv\\Scripts\\python.exe -m tests.benchmark_robot --export-db data/porsukrobot.db --out-dir docs/olcumler

    # 3) Calisan sunucuda 200 guvenli komut gecikmesi (RTT) + 15 sn MJPEG FPS olc:
    .venv\\Scripts\\python.exe -m tests.benchmark_robot ^
        --url http://127.0.0.1:8000 --env yerel --count 200 ^
        --fps-seconds 15 --resolution 320x240 --out-dir docs/olcumler
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import datetime
import json
import sqlite3
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import websockets

from server.config import PROJECT_ROOT, get_settings

CSV_TEMPLATES: dict[str, list[str]] = {
    "gecikme_kayitlari.csv": [
        "id",
        "oturum_id",
        "zaman",
        "seq",
        "komut_tipi",
        "rtt_ms",
        "ok",
        "ortam",
    ],
    "park_detaylari.csv": [
        "olay_id",
        "oturum_id",
        "zaman",
        "baslangic_acisi_deg",
        "hizalama_hatasi_cm",
        "sure_sn",
        "basarili",
        "sarj_algilandi",
        "not_metni",
    ],
    "fps_olcumleri.csv": [
        "ortam",
        "cozunurluk",
        "ornek_no",
        "fps",
        "kare_boyutu_kb",
        "rssi_dbm",
        "not_metni",
    ],
    "video_gecikme_30.csv": [
        "deneme_no",
        "ortam",
        "cozunurluk",
        "ekran_saati_ms",
        "karedeki_saat_ms",
        "gecikme_ms",
        "not_metni",
    ],
    "failsafe_10.csv": [
        "deneme_no",
        "ortam",
        "kesinti_yontemi",
        "durma_suresi_ms",
        "basarili",
        "not_metni",
    ],
    "engel_freni_10.csv": [
        "deneme_no",
        "hiz_m_s",
        "engel_turu",
        "sensor_tetik_cm",
        "kalan_mesafe_cm",
        "carpti",
        "basarili",
        "not_metni",
    ],
}

MEASUREMENT_GUIDE_TEXT = """PorsukRobot (ROB-24) — Olcum CSV Doldurma Rehberi
==================================================

1) gecikme_kayitlari.csv (Otomatik — benchmark_robot veya SQLite export)
   - ortam: 'yerel' (Mod 1) veya 'uzak' (Mod 2). Her ortam icin >= 200 ornek.
   - Hedef: Medyan < 300 ms, P95 raporda belirtilir.

2) fps_olcumleri.csv (Otomatik — benchmark_robot --fps-seconds)
   - ortam: 'yerel' veya 'uzak'
   - cozunurluk: '320x240' (QVGA) veya '640x480' (VGA)
   - Hedef: 320x240 internette >= 10 FPS (VGA ile karsilastirmali).

3) video_gecikme_30.csv (30 fotograf — ekran-saat yontemi)
   - Bilgisayar ekraninda milisaniyeli kronometre ac, robot kamerasini ona tut.
   - Telefon kamerasiyla hem ekrani hem tarayici canli yayinini ayni karede 30 kez cek.
   - gecikme_ms = ekran_saati_ms - karedeki_saat_ms (veya dogrudan gecikme_ms yaz).

4) park_detaylari.csv (SQLite export + baslangic_acisi_deg & cetvel hizalama_hatasi_cm)
   - 1 m onden 0, +20, -20 derece acilardan toplam 20 deneme.
   - Hedef: >= 16/20 basari (%80), her deneme <= 90 sn, sarj_algilandi=1.

5) failsafe_10.csv (10 deneme — baglanti kesme guvenligi)
   - kesinti_yontemi: 'wifi_kes', 'sunucu_kapat', 'tarayici_kapat' vb.
   - durma_suresi_ms: Baglanti kesilmesinden tekerleklerin tam durmasina kadar (ms).
   - Hedef: 10/10 denemede <= 1000 ms (basarili=1).

6) engel_freni_10.csv (10 deneme — 0.3 m/s yaklasma engel freni)
   - sensor_tetik_cm: Frenin devreye girdigi HC-SR04 degeri (~8.0 cm).
   - kalan_mesafe_cm: Robot durduktan sonra seritmetreyle olculen bosluk (> 0 cm).
   - Hedef: 10/10 carpti=0, basarili=1.
"""


def _utc_iso_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def init_templates(out_dir: str | Path, *, force: bool = False) -> dict[str, str]:
    """Standart olcum CSV sablonlarini olusturur (varsa gercek veriyi korur)."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    statuses: dict[str, str] = {}

    for filename, headers in CSV_TEMPLATES.items():
        path = target_dir / filename
        if path.exists() and not force and path.stat().st_size > 0:
            statuses[filename] = "korundu"
            continue
        with path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(headers)
        statuses[filename] = "olusturuldu"

    guide_path = target_dir / "README_OLCUMLER.txt"
    if not guide_path.exists() or force:
        guide_path.write_text(MEASUREMENT_GUIDE_TEXT, encoding="utf-8")
        statuses["README_OLCUMLER.txt"] = "olusturuldu"
    else:
        statuses["README_OLCUMLER.txt"] = "korundu"

    return statuses


def export_sqlite_measurements(
    db_path: str | Path,
    out_dir: str | Path,
    *,
    include_simulator: bool = False,
) -> dict[str, int]:
    """SQLite veritabanindan gecikme_kayitlari ve park_detaylari CSV'lerini aktarir."""
    src = Path(db_path)
    if not src.exists():
        raise FileNotFoundError(f"SQLite veritabani bulunamadi: {src}")

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}

    conn = sqlite3.connect(str(src))
    conn.row_factory = sqlite3.Row
    try:
        # 1) gecikme_kayitlari.csv
        if include_simulator:
            lat_rows = conn.execute(
                """
                SELECT id, oturum_id, zaman, seq, komut_tipi, rtt_ms, ok, ortam
                FROM gecikme_kayitlari
                ORDER BY id ASC;
                """
            ).fetchall()
        else:
            lat_rows = conn.execute(
                """
                SELECT id, oturum_id, zaman, seq, komut_tipi, rtt_ms, ok, ortam
                FROM gecikme_kayitlari
                WHERE LOWER(ortam) != 'simulator'
                ORDER BY id ASC;
                """
            ).fetchall()

        lat_path = target_dir / "gecikme_kayitlari.csv"
        with lat_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(CSV_TEMPLATES["gecikme_kayitlari.csv"])
            for r in lat_rows:
                writer.writerow([r[col] for col in CSV_TEMPLATES["gecikme_kayitlari.csv"]])
        counts["gecikme_kayitlari.csv"] = len(lat_rows)

        # 2) park_detaylari.csv
        park_rows = conn.execute(
            """
            SELECT p.olay_id, o.oturum_id, o.zaman, p.baslangic_acisi_deg,
                   p.hizalama_hatasi_cm, p.sure_sn, p.basarili, p.sarj_algilandi, o.not_metni
            FROM park_detaylari p
            JOIN olaylar o ON o.id = p.olay_id
            ORDER BY p.olay_id ASC;
            """
        ).fetchall()

        park_path = target_dir / "park_detaylari.csv"
        with park_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(CSV_TEMPLATES["park_detaylari.csv"])
            for r in park_rows:
                writer.writerow([r[col] for col in CSV_TEMPLATES["park_detaylari.csv"]])
        counts["park_detaylari.csv"] = len(park_rows)
    finally:
        conn.close()

    return counts


def parse_mjpeg_chunk_frames(buffer: bytearray) -> list[bytes]:
    """MJPEG akis tamponundan tamamlanmis JPEG karelerini (FFD8..FFD9) cikarir."""
    frames: list[bytes] = []
    while True:
        start = buffer.find(b"\xff\xd8")
        if start < 0:
            if len(buffer) > 4:
                del buffer[:-2]
            break
        end = buffer.find(b"\xff\xd9", start + 2)
        if end < 0:
            if start > 0:
                del buffer[:start]
            break
        frames.append(bytes(buffer[start : end + 2]))
        del buffer[: end + 2]
    return frames


def append_rows_csv(path: Path, headers: list[str], rows: list[list[Any]]) -> None:
    """CSV dosyasina baslik korumali sekilde yeni satirlari ekler."""
    path.parent.mkdir(parents=True, exist_ok=True)
    need_header = (not path.exists()) or path.stat().st_size == 0
    with path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        if need_header:
            writer.writerow(headers)
        writer.writerows(rows)


def _to_ws_url(base_url: str, ws_path: str) -> str:
    parsed = urlparse(base_url.rstrip("/"))
    ws_scheme = "wss" if parsed.scheme == "https" else "ws"
    return f"{ws_scheme}://{parsed.netloc}{ws_path}"


async def run_latency_benchmark(
    *,
    base_url: str,
    cookie_header: str,
    count: int,
    interval_ms: int,
    env_label: str,
    timeout_s: float = 3.0,
) -> list[dict[str, Any]]:
    """Calisan sunucuya N adet guvenli durma (0,0) komutu yollayip seq/ACK RTT olcer."""
    ws_url = _to_ws_url(base_url, "/ws/client")
    results: list[dict[str, Any]] = []
    seq_base = int(time.time()) % 50000 + 10000

    async with websockets.connect(
        ws_url,
        additional_headers={"Cookie": cookie_header},
        ping_interval=None,
    ) as ws:
        # Ilk durum mesajini tuket
        try:
            await asyncio.wait_for(ws.recv(), timeout=2.0)
        except asyncio.TimeoutError:
            pass

        for idx in range(count):
            seq = seq_base + idx
            cmd = {
                "type": "drive",
                "seq": seq,
                "left": 0,
                "right": 0,
                "duration_ms": 0,
            }
            sent_at = time.monotonic()
            await ws.send(json.dumps(cmd))

            matched_ack: dict[str, Any] | None = None
            deadline = sent_at + timeout_s
            while time.monotonic() < deadline:
                remaining = max(0.05, deadline - time.monotonic())
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
                except asyncio.TimeoutError:
                    break
                if not isinstance(raw, str):
                    continue
                msg = json.loads(raw)
                if msg.get("type") == "ack" and int(msg.get("seq", -1)) == seq:
                    matched_ack = msg
                    break

            if matched_ack is not None:
                client_rtt_ms = round((time.monotonic() - sent_at) * 1000.0, 2)
                server_rtt = matched_ack.get("rtt_ms")
                rtt_ms = float(server_rtt) if server_rtt is not None else client_rtt_ms
                results.append(
                    {
                        "zaman": _utc_iso_now(),
                        "seq": seq,
                        "komut_tipi": "drive",
                        "rtt_ms": round(rtt_ms, 2),
                        "ok": 1 if matched_ack.get("ok", True) else 0,
                        "ortam": env_label,
                    }
                )
            else:
                results.append(
                    {
                        "zaman": _utc_iso_now(),
                        "seq": seq,
                        "komut_tipi": "drive",
                        "rtt_ms": round(timeout_s * 1000.0, 2),
                        "ok": 0,
                        "ortam": env_label,
                    }
                )

            if interval_ms > 0:
                await asyncio.sleep(interval_ms / 1000.0)

    return results


async def run_fps_benchmark(
    *,
    base_url: str,
    cookies: httpx.Cookies,
    duration_s: float,
    env_label: str,
    resolution: str,
    rssi_dbm: str = "",
) -> list[dict[str, Any]]:
    """Canli /stream MJPEG akisindan 1 saniyelik pencerelerle FPS ve kare boyutu olcer."""
    stream_url = f"{base_url.rstrip('/')}/stream"
    samples: list[dict[str, Any]] = []
    buf = bytearray()
    window_frames = 0
    window_bytes = 0
    sample_no = 0
    start_t = time.monotonic()
    window_t = start_t

    async with httpx.AsyncClient(cookies=cookies, timeout=httpx.Timeout(10.0, read=10.0)) as client:
        async with client.stream("GET", stream_url) as resp:
            resp.raise_for_status()
            async for chunk in resp.aiter_bytes(chunk_size=4096):
                buf.extend(chunk)
                frames = parse_mjpeg_chunk_frames(buf)
                for fr in frames:
                    window_frames += 1
                    window_bytes += len(fr)

                now = time.monotonic()
                win_dt = now - window_t
                if win_dt >= 1.0:
                    sample_no += 1
                    fps = round(window_frames / win_dt, 2)
                    avg_kb = round((window_bytes / window_frames) / 1024.0, 2) if window_frames else 0.0
                    samples.append(
                        {
                            "ortam": env_label,
                            "cozunurluk": resolution,
                            "ornek_no": sample_no,
                            "fps": fps,
                            "kare_boyutu_kb": avg_kb,
                            "rssi_dbm": rssi_dbm,
                            "not_metni": "benchmark_robot canli /stream olcumu",
                        }
                    )
                    window_frames = 0
                    window_bytes = 0
                    window_t = now

                if (now - start_t) >= duration_s:
                    break

    return samples


async def _run_live_benchmarks(args: argparse.Namespace) -> None:
    cfg = get_settings()
    username = args.username or cfg.admin_username
    password = args.password or cfg.admin_password
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = PROJECT_ROOT / out_dir

    async with httpx.AsyncClient(timeout=10.0) as client:
        login = await client.post(
            f"{args.url.rstrip('/')}/api/login",
            json={"username": username, "password": password},
        )
        login.raise_for_status()
        session_id = login.json().get("session_id", "")
        cookies = client.cookies
        cookie_val = cookies.get(cfg.session_cookie_name)
        if not cookie_val:
            raise RuntimeError("Oturum cerezi alinamadi")
        cookie_header = f"{cfg.session_cookie_name}={cookie_val}"

        if args.count > 0:
            print(f"[RTT] {args.url} ({args.env}) -> {args.count} komut gonderiliyor...")
            lat_rows = await run_latency_benchmark(
                base_url=args.url,
                cookie_header=cookie_header,
                count=args.count,
                interval_ms=args.interval_ms,
                env_label=args.env,
            )
            csv_rows = [
                [i + 1, session_id, r["zaman"], r["seq"], r["komut_tipi"], r["rtt_ms"], r["ok"], r["ortam"]]
                for i, r in enumerate(lat_rows)
            ]
            append_rows_csv(out_dir / "gecikme_kayitlari.csv", CSV_TEMPLATES["gecikme_kayitlari.csv"], csv_rows)
            ok_rtts = sorted(r["rtt_ms"] for r in lat_rows if r["ok"] == 1)
            med = ok_rtts[len(ok_rtts) // 2] if ok_rtts else 0.0
            print(f"[RTT] Tamamlandi: {len(ok_rtts)}/{len(lat_rows)} ACK | Medyan={med:.2f} ms")

        if args.fps_seconds > 0:
            print(f"[FPS] {args.url}/stream ({args.env}, {args.resolution}) -> {args.fps_seconds} sn olculuyor...")
            fps_rows = await run_fps_benchmark(
                base_url=args.url,
                cookies=cookies,
                duration_s=float(args.fps_seconds),
                env_label=args.env,
                resolution=args.resolution,
                rssi_dbm=args.rssi_dbm,
            )
            csv_rows = [
                [
                    r["ortam"],
                    r["cozunurluk"],
                    r["ornek_no"],
                    r["fps"],
                    r["kare_boyutu_kb"],
                    r["rssi_dbm"],
                    r["not_metni"],
                ]
                for r in fps_rows
            ]
            append_rows_csv(out_dir / "fps_olcumleri.csv", CSV_TEMPLATES["fps_olcumleri.csv"], csv_rows)
            avg_fps = sum(r["fps"] for r in fps_rows) / len(fps_rows) if fps_rows else 0.0
            print(f"[FPS] Tamamlandi: {len(fps_rows)} pencere | Ortalama={avg_fps:.2f} FPS")

        await client.post(f"{args.url.rstrip('/')}/api/logout")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="PorsukRobot (ROB-24) Adim 7a Olcum ve CSV Araci")
    parser.add_argument("--init-templates", metavar="DIR", help="Standart CSV sablonlarini olustur")
    parser.add_argument("--force", action="store_true", help="Sablonlari mevcut dosyalarin ustune yaz")
    parser.add_argument("--export-db", metavar="DB_PATH", help="SQLite DB'den gercek gecikme ve park CSV aktar")
    parser.add_argument("--include-simulator", action="store_true", help="SQLite aktarimina simulator satirlarini da kat")
    parser.add_argument("--url", help="Canli sunucu adresi (orn: http://127.0.0.1:8000)")
    parser.add_argument("--username", default="", help="Web UI kullanici adi (bos ise .env)")
    parser.add_argument("--password", default="", help="Web UI parola (bos ise .env)")
    parser.add_argument("--env", default="yerel", choices=["yerel", "uzak"], help="Ortam etiketi")
    parser.add_argument("--count", type=int, default=200, help="Gonderilecek RTT komut sayisi (varsayilan: 200)")
    parser.add_argument("--interval-ms", type=int, default=40, help="Komutlar arasi bekleme (ms)")
    parser.add_argument("--fps-seconds", type=float, default=0.0, help="Canli /stream FPS olcum suresi (sn)")
    parser.add_argument("--resolution", default="320x240", help="Video cozunurluk etiketi (320x240 / 640x480)")
    parser.add_argument("--rssi-dbm", default="", help="Opsiyonel Wi-Fi RSSI degeri (orn: -54)")
    parser.add_argument("--out-dir", default="docs/olcumler", help="CSV cikti klasoru")
    args = parser.parse_args(argv)

    did_work = False

    if args.init_templates:
        out = Path(args.init_templates)
        if not out.is_absolute():
            out = PROJECT_ROOT / out
        res = init_templates(out, force=args.force)
        print(f"[SABLON] {out}: {res}")
        did_work = True

    if args.export_db:
        db = Path(args.export_db)
        if not db.is_absolute():
            db = PROJECT_ROOT / db
        out = Path(args.out_dir)
        if not out.is_absolute():
            out = PROJECT_ROOT / out
        res = export_sqlite_measurements(db, out, include_simulator=args.include_simulator)
        print(f"[EXPORT] {db} -> {out}: {res}")
        did_work = True

    if args.url:
        asyncio.run(_run_live_benchmarks(args))
        did_work = True

    if not did_work:
        parser.print_help()


if __name__ == "__main__":
    main()
