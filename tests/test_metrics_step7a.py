"""Yazilim Adim 7a dogrulama testleri: Olcum CSV sablonlari, benchmark ve Matplotlib rapor grafikleri."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from server.storage import StorageManager
from tests.benchmark_robot import (
    CSV_TEMPLATES,
    export_sqlite_measurements,
    init_templates,
    parse_mjpeg_chunk_frames,
)
from tests.report_charts import (
    DEMO_WATERMARK,
    compute_scorecard,
    generate_all_reports,
    load_measurements,
    write_demo_csvs,
)

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def test_init_templates_creates_and_preserves_existing_data(tmp_path: Path) -> None:
    """Sablon uretici 6 CSV + rehber olusturur ve mevcut gercek veriyi ezmez."""
    out_dir = tmp_path / "olcumler"
    first = init_templates(out_dir)
    for fname in CSV_TEMPLATES:
        assert first[fname] == "olusturuldu"
        assert (out_dir / fname).exists()
    assert first["README_OLCUMLER.txt"] == "olusturuldu"

    # Gercek bir satir ekleyip tekrar init_templates cagir -> korunmali
    fs_path = out_dir / "failsafe_10.csv"
    with fs_path.open("a", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerow([1, "yerel", "wifi_kes", 845, 1, "gercek"])

    second = init_templates(out_dir, force=False)
    assert second["failsafe_10.csv"] == "korundu"
    assert "845" in fs_path.read_text(encoding="utf-8")

    # force=True ile yeniden baslatilabilir
    forced = init_templates(out_dir, force=True)
    assert forced["failsafe_10.csv"] == "olusturuldu"
    assert "845" not in fs_path.read_text(encoding="utf-8")


def test_sqlite_export_filters_simulator_rows_by_default(tmp_path: Path) -> None:
    """SQLite aktarimi varsayilan olarak simulator RTT satirlarini haric tutar."""
    db_path = tmp_path / "test.db"
    storage = StorageManager(db_path, tmp_path / "photos", save_photos_to_disk=False)
    try:
        sid = storage.start_session("cagri")
        storage.log_latency(seq=1, command_type="drive", rtt_ms=22.5, ok=True, env_label="yerel", session_id=sid)
        storage.log_latency(seq=2, command_type="drive", rtt_ms=115.0, ok=True, env_label="uzak", session_id=sid)
        storage.log_latency(seq=3, command_type="drive", rtt_ms=1.1, ok=True, env_label="simulator", session_id=sid)
        storage.log_docking_attempt(
            duration_s=34.2,
            success=True,
            charge_detected=True,
            start_angle_deg=20.0,
            alignment_error_cm=0.8,
            note="test",
            session_id=sid,
        )
    finally:
        storage.close()

    out_real = tmp_path / "real"
    counts_real = export_sqlite_measurements(db_path, out_real, include_simulator=False)
    assert counts_real["gecikme_kayitlari.csv"] == 2
    assert counts_real["park_detaylari.csv"] == 1

    out_all = tmp_path / "all"
    counts_all = export_sqlite_measurements(db_path, out_all, include_simulator=True)
    assert counts_all["gecikme_kayitlari.csv"] == 3


def test_parse_mjpeg_chunk_frames_across_split_chunks() -> None:
    """Bolunmus MJPEG akis parcalarindan tam JPEG kareleri kayipsiz ayiklanmalidir."""
    frame1 = b"\xff\xd8\xff\xe0FAKE_JPEG_1\xff\xd9"
    frame2 = b"\xff\xd8\xff\xe0FAKE_JPEG_2\xff\xd9"
    raw_stream = (
        b"--porsukframe\r\nContent-Type: image/jpeg\r\n\r\n"
        + frame1
        + b"\r\n--porsukframe\r\nContent-Type: image/jpeg\r\n\r\n"
        + frame2
        + b"\r\n--porsukframe\r\nContent-Type: image/jpeg\r\n\r\n\xff\xd8PARTIAL"
    )

    buf = bytearray()
    extracted: list[bytes] = []
    for i in range(0, len(raw_stream), 7):
        buf.extend(raw_stream[i : i + 7])
        extracted.extend(parse_mjpeg_chunk_frames(buf))

    assert extracted == [frame1, frame2]
    assert buf.startswith(b"\xff\xd8PARTIAL")


def test_empty_directory_renders_waiting_charts_without_error(tmp_path: Path) -> None:
    """Bos/eksik CSV klasorunde tum olcutler BEKLIYOR olur ve 5 PNG hatasiz uretilir."""
    in_dir = tmp_path / "empty_csv"
    out_dir = tmp_path / "empty_charts"
    init_templates(in_dir)

    res = generate_all_reports(in_dir, out_dir, is_demo=False)
    statuses = {c["id"]: c["status"] for c in res["scorecard"]["criteria"]}
    assert all(st == "BEKLIYOR" for st in statuses.values())

    for fname, fpath in res["files"].items():
        p = Path(fpath)
        assert p.exists() and p.stat().st_size > 0
        if fname.endswith(".png"):
            assert p.read_bytes().startswith(PNG_SIGNATURE)


def test_demo_full_pipeline_passes_all_criteria_and_writes_valid_pngs(tmp_path: Path) -> None:
    """Tam ornek veri setiyle 7/7 olcut GECTI verir, simulator atlanir ve 5 PNG olusur."""
    csv_dir = tmp_path / "demo_csv"
    out_dir = tmp_path / "demo_charts"
    write_demo_csvs(csv_dir, seed=24)

    res = generate_all_reports(csv_dir, out_dir, is_demo=True)
    sc = res["scorecard"]
    assert sc["simulator_rows_skipped"] == 10

    by_id = {c["id"]: c for c in sc["criteria"]}
    assert by_id["latency_local"]["status"] == "GECTI"
    assert by_id["latency_remote"]["status"] == "GECTI"
    assert by_id["video_fps"]["status"] == "GECTI"
    assert by_id["video_latency"]["status"] == "GECTI"
    assert by_id["aruco_docking"]["status"] == "GECTI"
    assert by_id["failsafe"]["status"] == "GECTI"
    assert by_id["obstacle_brake"]["status"] == "GECTI"

    assert by_id["latency_local"]["stats"]["count"] == 200
    assert by_id["latency_remote"]["stats"]["count"] == 200
    assert by_id["aruco_docking"]["stats"]["success"] == 18
    assert by_id["aruco_docking"]["stats"]["total"] == 20

    # JSON, Markdown ve 5 PNG dosyasini dogrula
    json_data = json.loads(Path(res["files"]["ozet_metrikler.json"]).read_text(encoding="utf-8"))
    assert len(json_data["criteria"]) == 7

    md_text = Path(res["files"]["ozet_rapor.md"]).read_text(encoding="utf-8")
    assert DEMO_WATERMARK in md_text
    assert "18/20" in md_text

    png_count = 0
    for fname, fpath in res["files"].items():
        if fname.endswith(".png"):
            raw = Path(fpath).read_bytes()
            assert raw.startswith(PNG_SIGNATURE)
            assert len(raw) > 15_000
            png_count += 1
    assert png_count == 5


def test_scorecard_flags_failing_criteria_accurately(tmp_path: Path) -> None:
    """Basarisiz sinir degerleri (RTT>=300, FPS<10, park 15/20, FS>1000, carpisma) KALDI donmelidir."""
    d = tmp_path / "fail_csv"
    init_templates(d)

    # 200 yerel komut medyan 340 ms -> KALDI
    with (d / "gecikme_kayitlari.csv").open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        for i in range(1, 201):
            w.writerow([i, 1, "2026-12-20T00:00:00Z", i, "drive", 340.0, 1, "yerel"])

    # Uzak QVGA 7.5 FPS -> KALDI
    with (d / "fps_olcumleri.csv").open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        for i in range(1, 11):
            w.writerow(["uzak", "320x240", i, 7.5, 9.0, -72, "zayif"])

    # 20 park denemesinde yalnizca 15 basari (< 16) -> KALDI
    with (d / "park_detaylari.csv").open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        for i in range(1, 21):
            ok = 1 if i <= 15 else 0
            w.writerow([i, 1, "2026-12-20T00:00:00Z", 0.0, 1.0, 40.0, ok, ok, ""])

    # 10 fail-safe denemesinde 1 tanesi 1150 ms -> KALDI
    with (d / "failsafe_10.csv").open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        for i in range(1, 11):
            ms = 1150.0 if i == 10 else 860.0
            w.writerow([i, "yerel", "wifi_kes", ms, 1 if ms <= 1000 else 0, ""])

    # 10 engel freninde 1 carpisma -> KALDI
    with (d / "engel_freni_10.csv").open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        for i in range(1, 11):
            hit = 1 if i == 5 else 0
            rem = 0.0 if hit else 5.2
            w.writerow([i, 0.3, "duvar", 8.0, rem, hit, 0 if hit else 1, ""])

    sc = compute_scorecard(load_measurements(d))
    by_id = {c["id"]: c["status"] for c in sc["criteria"]}
    assert by_id["latency_local"] == "KALDI"
    assert by_id["latency_remote"] == "BEKLIYOR"
    assert by_id["video_fps"] == "KALDI"
    assert by_id["aruco_docking"] == "KALDI"
    assert by_id["failsafe"] == "KALDI"
    assert by_id["obstacle_brake"] == "KALDI"
