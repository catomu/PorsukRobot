"""PorsukRobot (ROB-24) — Adim 7a Matplotlib Rapor Grafikleri ve Basari Karnesi.

PROJECT_SPEC.md Bolum 7.3 basari olcutlerine gore CSV (veya dogrudan SQLite)
verilerinden final raporu icin 300 DPI yuksek cozunurluklu 5 grafik,
JSON metrik ozeti ve Markdown rapor tablosu uretir.

Kullanim ornekleri:
    # 1) Gercek olcum klasorunden rapor grafiklerini uret:
    .venv\\Scripts\\python.exe -m tests.report_charts ^
        --input-dir docs/olcumler --out-dir docs/grafikler

    # 2) Dogrudan SQLite + manuel CSV'leri birlestirerek uret:
    .venv\\Scripts\\python.exe -m tests.report_charts ^
        --db data/porsukrobot.db --input-dir docs/olcumler --out-dir docs/grafikler

    # 3) Goruntu dogrulama icin filigranli ORNEK (simule) grafikler uret:
    .venv\\Scripts\\python.exe -m tests.report_charts ^
        --demo --out-dir captures/demo_grafikler
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import math
import random
import textwrap
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyBboxPatch

from server.config import PROJECT_ROOT
from tests.benchmark_robot import CSV_TEMPLATES, export_sqlite_measurements

# Akademik rapor renk paleti (yuksek kontrast, renk korlugu dostu)
PALETTE = {
    "navy": "#1B365D",
    "teal": "#0D9488",
    "blue": "#2563EB",
    "amber": "#D97706",
    "crimson": "#DC2626",
    "emerald": "#059669",
    "slate": "#475569",
    "muted": "#94A3B8",
    "bg_card": "#F8FAFC",
    "grid": "#E2E8F0",
    "pass_bg": "#DCFCE7",
    "pass_fg": "#166534",
    "warn_bg": "#FEF3C7",
    "warn_fg": "#92400E",
    "fail_bg": "#FEE2E2",
    "fail_fg": "#991B1B",
}

DEMO_WATERMARK = "ÖRNEK SİMÜLE VERİ — GERÇEK DONANIM ÖLÇÜMÜ DEĞİLDİR"


def _configure_matplotlib() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.titlesize": 11.5,
            "axes.titleweight": "bold",
            "axes.labelsize": 10,
            "axes.edgecolor": "#CBD5E1",
            "axes.linewidth": 0.9,
            "xtick.color": "#334155",
            "ytick.color": "#334155",
            "grid.color": PALETTE["grid"],
            "grid.linestyle": "--",
            "grid.linewidth": 0.7,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.dpi": 300,
        }
    )


def _safe_float(raw: Any) -> float | None:
    if raw is None:
        return None
    text = str(raw).strip().replace(",", ".")
    if not text:
        return None
    try:
        val = float(text)
        return val if math.isfinite(val) else None
    except ValueError:
        return None


def _safe_int(raw: Any) -> int | None:
    f = _safe_float(raw)
    return int(round(f)) if f is not None else None


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    arr = sorted(values)
    if len(arr) == 1:
        return round(arr[0], 2)
    idx = (pct / 100.0) * (len(arr) - 1)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(arr[lo], 2)
    frac = idx - lo
    return round(arr[lo] * (1.0 - frac) + arr[hi] * frac, 2)


def _summary_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {
            "count": 0,
            "min": None,
            "median": None,
            "mean": None,
            "std": None,
            "p95": None,
            "max": None,
        }
    arr = np.asarray(values, dtype=float)
    std_val = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
    return {
        "count": len(values),
        "min": round(float(np.min(arr)), 2),
        "median": _percentile(values, 50.0),
        "mean": round(float(np.mean(arr)), 2),
        "std": round(std_val, 2),
        "p95": _percentile(values, 95.0),
        "max": round(float(np.max(arr)), 2),
    }


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return [dict(row) for row in csv.DictReader(f)]


def load_measurements(
    input_dir: str | Path,
    *,
    include_simulator: bool = False,
) -> dict[str, Any]:
    """Klasordeki 6 olcum CSV dosyasini okuyup temizlenmis veri yapisi dondurur."""
    base = Path(input_dir)

    # 1) Komut gecikmesi (yerel / uzak)
    latency_by_env: dict[str, list[float]] = {"yerel": [], "uzak": []}
    latency_failed_by_env: dict[str, int] = {"yerel": 0, "uzak": 0}
    simulator_rows_skipped = 0
    for row in _read_csv_rows(base / "gecikme_kayitlari.csv"):
        env = (row.get("ortam") or "yerel").strip().lower()
        if env == "simulator" and not include_simulator:
            simulator_rows_skipped += 1
            continue
        if env not in latency_by_env:
            latency_by_env[env] = []
            latency_failed_by_env[env] = 0
        ok_val = _safe_int(row.get("ok"))
        rtt = _safe_float(row.get("rtt_ms"))
        if ok_val == 0:
            latency_failed_by_env[env] += 1
            continue
        if rtt is not None and rtt >= 0.0:
            latency_by_env[env].append(rtt)

    # 2) Video FPS (QVGA vs VGA, yerel vs uzak)
    fps_records: list[dict[str, Any]] = []
    for row in _read_csv_rows(base / "fps_olcumleri.csv"):
        fps = _safe_float(row.get("fps"))
        if fps is None or fps < 0.0:
            continue
        env = (row.get("ortam") or "yerel").strip().lower()
        res = (row.get("cozunurluk") or "320x240").strip().lower().replace("×", "x")
        kb = _safe_float(row.get("kare_boyutu_kb"))
        rssi = _safe_float(row.get("rssi_dbm"))
        fps_records.append(
            {
                "ortam": env,
                "cozunurluk": res,
                "fps": fps,
                "kare_boyutu_kb": kb,
                "rssi_dbm": rssi,
            }
        )

    # 3) Ekran-saat 30 fotograf video gecikmesi
    video_latency_records: list[dict[str, Any]] = []
    for idx, row in enumerate(_read_csv_rows(base / "video_gecikme_30.csv"), start=1):
        lat = _safe_float(row.get("gecikme_ms"))
        if lat is None:
            t_scr = _safe_float(row.get("ekran_saati_ms"))
            t_cam = _safe_float(row.get("karedeki_saat_ms"))
            if t_scr is not None and t_cam is not None:
                lat = round(t_scr - t_cam, 2)
        if lat is None or lat < 0.0:
            continue
        video_latency_records.append(
            {
                "deneme_no": _safe_int(row.get("deneme_no")) or idx,
                "ortam": (row.get("ortam") or "uzak").strip().lower(),
                "cozunurluk": (row.get("cozunurluk") or "320x240").strip().lower().replace("×", "x"),
                "gecikme_ms": lat,
            }
        )

    # 4) ArUco otomatik park denemeleri
    park_records: list[dict[str, Any]] = []
    for idx, row in enumerate(_read_csv_rows(base / "park_detaylari.csv"), start=1):
        dur = _safe_float(row.get("sure_sn"))
        ok_flag = _safe_int(row.get("basarili"))
        if dur is None or ok_flag is None:
            continue
        angle = _safe_float(row.get("baslangic_acisi_deg"))
        err_cm = _safe_float(row.get("hizalama_hatasi_cm"))
        chg_flag = _safe_int(row.get("sarj_algilandi"))
        park_records.append(
            {
                "olay_id": _safe_int(row.get("olay_id")) or idx,
                "angle_deg": angle,
                "error_cm": err_cm,
                "duration_s": dur,
                "success": ok_flag == 1,
                "charge_detected": chg_flag == 1,
            }
        )

    # 5) Fail-Safe 10/10
    failsafe_records: list[dict[str, Any]] = []
    for idx, row in enumerate(_read_csv_rows(base / "failsafe_10.csv"), start=1):
        stop_ms = _safe_float(row.get("durma_suresi_ms"))
        if stop_ms is None:
            continue
        ok_flag = _safe_int(row.get("basarili"))
        passed = (ok_flag == 1) if ok_flag is not None else (stop_ms <= 1000.0)
        failsafe_records.append(
            {
                "deneme_no": _safe_int(row.get("deneme_no")) or idx,
                "ortam": (row.get("ortam") or "yerel").strip().lower(),
                "yontem": (row.get("kesinti_yontemi") or "wifi_kes").strip(),
                "stop_ms": stop_ms,
                "success": passed and (stop_ms <= 1000.0),
            }
        )

    # 6) Engel freni 10/10
    brake_records: list[dict[str, Any]] = []
    for idx, row in enumerate(_read_csv_rows(base / "engel_freni_10.csv"), start=1):
        rem_cm = _safe_float(row.get("kalan_mesafe_cm"))
        if rem_cm is None:
            continue
        trig_cm = _safe_float(row.get("sensor_tetik_cm"))
        hit_flag = _safe_int(row.get("carpti"))
        ok_flag = _safe_int(row.get("basarili"))
        no_hit = (hit_flag == 0) if hit_flag is not None else (rem_cm > 0.0)
        passed = no_hit and (rem_cm > 0.0) and (ok_flag != 0)
        brake_records.append(
            {
                "deneme_no": _safe_int(row.get("deneme_no")) or idx,
                "speed_m_s": _safe_float(row.get("hiz_m_s")) or 0.30,
                "sensor_trig_cm": trig_cm,
                "remaining_cm": rem_cm,
                "collided": not no_hit,
                "success": passed,
            }
        )

    return {
        "latency_by_env": latency_by_env,
        "latency_failed_by_env": latency_failed_by_env,
        "simulator_rows_skipped": simulator_rows_skipped,
        "fps_records": fps_records,
        "video_latency_records": video_latency_records,
        "park_records": park_records,
        "failsafe_records": failsafe_records,
        "brake_records": brake_records,
    }


def compute_scorecard(data: dict[str, Any]) -> dict[str, Any]:
    """PROJECT_SPEC.md Bolum 7.3 ders basari olcutlerini objektif olarak hesaplar."""
    lat_local = _summary_stats(data["latency_by_env"].get("yerel", []))
    lat_remote = _summary_stats(data["latency_by_env"].get("uzak", []))

    def _eval_latency(stats: dict[str, Any], label: str) -> dict[str, Any]:
        n = stats["count"]
        if n == 0:
            status = "BEKLIYOR"
            measured = "Ölçüm bekleniyor (0/200)"
        elif n < 200:
            status = "BEKLIYOR" if (stats["median"] is not None and stats["median"] < 300.0) else "KALDI"
            measured = f"Medyan {stats['median']:.1f} ms | P95 {stats['p95']:.1f} ms (n={n}/200)"
        elif stats["median"] is not None and stats["median"] < 300.0:
            status = "GECTI"
            measured = f"Medyan {stats['median']:.1f} ms | P95 {stats['p95']:.1f} ms (n={n})"
        else:
            status = "KALDI"
            measured = f"Medyan {stats['median']:.1f} ms | P95 {stats['p95']:.1f} ms (n={n})"
        return {
            "id": label,
            "title": "Yerel Komut Gecikmesi (Mod 1)" if label == "latency_local" else "Uzak Komut Gecikmesi (Mod 2)",
            "target": "N ≥ 200, Medyan < 300 ms (P95 raporlu)",
            "measured": measured,
            "status": status,
            "stats": stats,
        }

    # FPS (320x240 odak + 640x480 karsilastirma)
    fps_groups: dict[str, dict[str, Any]] = {}
    for rec in data["fps_records"]:
        key = f"{rec['ortam']}_{rec['cozunurluk']}"
        fps_groups.setdefault(key, {"fps": [], "kb": []})
        fps_groups[key]["fps"].append(rec["fps"])
        if rec["kare_boyutu_kb"] is not None:
            fps_groups[key]["kb"].append(rec["kare_boyutu_kb"])

    fps_summary: dict[str, dict[str, Any]] = {}
    for key, grp in fps_groups.items():
        st = _summary_stats(grp["fps"])
        st["avg_kb"] = round(sum(grp["kb"]) / len(grp["kb"]), 2) if grp["kb"] else None
        fps_summary[key] = st

    # Degerlendirme icin uzak 320x240 oncelikli; yoksa yerel 320x240 kontrol edilir
    qvga_remote = fps_summary.get("uzak_320x240")
    qvga_local = fps_summary.get("yerel_320x240")
    vga_remote = fps_summary.get("uzak_640x480")
    vga_local = fps_summary.get("yerel_640x480")

    if qvga_remote and qvga_remote["count"] > 0:
        fps_status = "GECTI" if (qvga_remote["mean"] is not None and qvga_remote["mean"] >= 10.0) else "KALDI"
        parts = [f"Uzak QVGA {qvga_remote['mean']:.1f} FPS"]
        if qvga_local and qvga_local["mean"] is not None:
            parts.append(f"Yerel QVGA {qvga_local['mean']:.1f} FPS")
        if vga_remote and vga_remote["mean"] is not None:
            parts.append(f"Uzak VGA {vga_remote['mean']:.1f} FPS")
        fps_measured = " | ".join(parts)
    elif qvga_local and qvga_local["count"] > 0:
        fps_status = "BEKLIYOR" if (qvga_local["mean"] is not None and qvga_local["mean"] >= 10.0) else "KALDI"
        vga_note = f" | Yerel VGA {vga_local['mean']:.1f} FPS" if (vga_local and vga_local["mean"] is not None) else ""
        fps_measured = f"Yerel QVGA {qvga_local['mean']:.1f} FPS{vga_note} (Uzak bekleniyor)"
    else:
        fps_status = "BEKLIYOR"
        fps_measured = "FPS ölçümü bekleniyor"

    fps_item = {
        "id": "video_fps",
        "title": "Canlı Video Akışı (QVGA vs VGA)",
        "target": "320×240 internette ≥ 10 FPS (+ VGA karşılaştırma)",
        "measured": fps_measured,
        "status": fps_status,
        "groups": fps_summary,
    }

    # Ekran-saat 30 fotograf video gecikmesi
    vid_vals = [r["gecikme_ms"] for r in data["video_latency_records"]]
    vid_stats = _summary_stats(vid_vals)
    if vid_stats["count"] == 0:
        vid_status = "BEKLIYOR"
        vid_measured = "Ölçüm bekleniyor (0/30 fotoğraf)"
    elif vid_stats["count"] < 30:
        vid_status = "BEKLIYOR"
        vid_measured = f"Medyan {vid_stats['median']:.1f} ms | P95 {vid_stats['p95']:.1f} ms (n={vid_stats['count']}/30)"
    else:
        vid_status = "GECTI"
        vid_measured = f"Medyan {vid_stats['median']:.1f} ms | P95 {vid_stats['p95']:.1f} ms (n={vid_stats['count']})"
    video_lat_item = {
        "id": "video_latency",
        "title": "Ekran-Saat Görüntü Gecikmesi",
        "target": "30 fotoğraf ölçümü (Medyan & P95 raporlu)",
        "measured": vid_measured,
        "status": vid_status,
        "stats": vid_stats,
    }

    # ArUco otomatik park (16/20, <= 90 sn)
    parks = data["park_records"]
    park_total = len(parks)
    park_ok = sum(1 for p in parks if p["success"] and p["duration_s"] <= 90.0)
    park_chg_ok = sum(1 for p in parks if p["success"] and p["charge_detected"])
    park_rate = round((park_ok / park_total) * 100.0, 1) if park_total else 0.0
    park_durs = [p["duration_s"] for p in parks if p["success"]]
    park_errs = [p["error_cm"] for p in parks if p["success"] and p["error_cm"] is not None]
    if park_total == 0:
        park_status = "BEKLIYOR"
        park_measured = "Deneme bekleniyor (0/20)"
    elif park_total < 20:
        park_status = "BEKLIYOR"
        park_measured = f"{park_ok}/{park_total} başarı (%{park_rate:.1f}, 20 deneme bekleniyor)"
    else:
        meets_rate = park_ok >= 16 and (park_ok / park_total) >= 0.80
        meets_chg = park_chg_ok == park_ok
        park_status = "GECTI" if (meets_rate and meets_chg) else "KALDI"
        med_dur = _percentile(park_durs, 50.0)
        med_err = _percentile(park_errs, 50.0)
        err_txt = f", Hata med. {med_err:.2f} cm" if med_err is not None else ""
        dur_txt = f", Süre med. {med_dur:.1f} sn" if med_dur is not None else ""
        park_measured = f"{park_ok}/{park_total} (%{park_rate:.1f}){dur_txt}{err_txt}"

    park_item = {
        "id": "aruco_docking",
        "title": "ArUco Otomatik Park (0°, ±20°)",
        "target": "≥ 16/20 (%80) başarı, ≤ 90 sn, ADC şarj teyidi",
        "measured": park_measured,
        "status": park_status,
        "stats": {
            "total": park_total,
            "success": park_ok,
            "charge_verified": park_chg_ok,
            "success_rate_pct": park_rate,
            "duration_s": _summary_stats(park_durs),
            "alignment_error_cm": _summary_stats(park_errs),
        },
    }

    # Fail-safe 10/10 (<= 1000 ms)
    fs = data["failsafe_records"]
    fs_total = len(fs)
    fs_ok = sum(1 for r in fs if r["success"])
    fs_stats = _summary_stats([r["stop_ms"] for r in fs])
    if fs_total == 0:
        fs_status = "BEKLIYOR"
        fs_measured = "Deneme bekleniyor (0/10)"
    elif fs_total < 10:
        fs_status = "BEKLIYOR" if fs_ok == fs_total else "KALDI"
        fs_measured = f"{fs_ok}/{fs_total} (Maks {fs_stats['max']:.0f} ms, 10 deneme bekleniyor)"
    else:
        fs_status = "GECTI" if fs_ok == fs_total else "KALDI"
        fs_measured = f"{fs_ok}/{fs_total} | Medyan {fs_stats['median']:.0f} ms, Maks {fs_stats['max']:.0f} ms"
    fs_item = {
        "id": "failsafe",
        "title": "Bağlantı Kesme (Fail-Safe)",
        "target": "10/10 denemede ≤ 1000 ms içinde durma",
        "measured": fs_measured,
        "status": fs_status,
        "stats": {"total": fs_total, "success": fs_ok, "stop_ms": fs_stats},
    }

    # Engel freni 10/10 (0.3 m/s, carpisma=0)
    br = data["brake_records"]
    br_total = len(br)
    br_ok = sum(1 for r in br if r["success"])
    br_stats = _summary_stats([r["remaining_cm"] for r in br])
    if br_total == 0:
        br_status = "BEKLIYOR"
        br_measured = "Deneme bekleniyor (0/10)"
    elif br_total < 10:
        br_status = "BEKLIYOR" if br_ok == br_total else "KALDI"
        br_measured = f"{br_ok}/{br_total} (Min {br_stats['min']:.1f} cm, 10 deneme bekleniyor)"
    else:
        br_status = "GECTI" if br_ok == br_total else "KALDI"
        br_measured = f"{br_ok}/{br_total} | Kalan mesafe min {br_stats['min']:.1f} cm, ort {br_stats['mean']:.1f} cm"
    br_item = {
        "id": "obstacle_brake",
        "title": "Engel Freni (0,3 m/s Yaklaşma)",
        "target": "10/10 engele değmeden durma (kalan > 0 cm)",
        "measured": br_measured,
        "status": br_status,
        "stats": {"total": br_total, "success": br_ok, "remaining_cm": br_stats},
    }

    criteria = [
        _eval_latency(lat_local, "latency_local"),
        _eval_latency(lat_remote, "latency_remote"),
        fps_item,
        video_lat_item,
        park_item,
        fs_item,
        br_item,
    ]
    return {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
        "simulator_rows_skipped": data["simulator_rows_skipped"],
        "criteria": criteria,
    }


def _apply_demo_banner(fig: plt.Figure, is_demo: bool) -> None:
    if not is_demo:
        return
    fig.text(
        0.5,
        0.992,
        DEMO_WATERMARK,
        ha="center",
        va="top",
        fontsize=8.5,
        fontweight="bold",
        color="#991B1B",
        bbox=dict(boxstyle="round,pad=0.25", facecolor="#FEE2E2", edgecolor="#DC2626", linewidth=0.9),
    )


def _draw_empty_panel(ax: plt.Axes, title: str, message: str) -> None:
    ax.set_title(title, pad=10)
    ax.set_xticks([])
    ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_linestyle("--")
        sp.set_color("#CBD5E1")
    ax.text(
        0.5,
        0.5,
        message,
        ha="center",
        va="center",
        fontsize=10.5,
        color=PALETTE["slate"],
        bbox=dict(boxstyle="round,pad=0.6", facecolor=PALETTE["bg_card"], edgecolor="#CBD5E1"),
    )


def plot_command_latency(data: dict[str, Any], out_path: Path, *, is_demo: bool = False) -> None:
    """Grafik 1: Yerel (Mod 1) ve Uzak (Mod 2) 200'er komut gecikmesi (Histogram + CDF)."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 5.1))
    top_pad = 0.86 if is_demo else 0.90
    fig.suptitle("PorsukRobot (ROB-24) — Komut Gecikmesi (seq/ACK RTT) Analizi", fontsize=13.5, fontweight="bold", y=0.955 if not is_demo else 0.935)

    local_vals = data["latency_by_env"].get("yerel", [])
    remote_vals = data["latency_by_env"].get("uzak", [])
    has_any = bool(local_vals or remote_vals)

    if not has_any:
        _draw_empty_panel(ax1, "Gecikme Dağılımı (Histogram)", "gecikme_kayitlari.csv verisi bekleniyor\n(Yerel ve Uzak 200'er komut)")
        _draw_empty_panel(ax2, "Kümülatif Dağılım (ECDF)", "Veri geldiğinde Medyan ve P95 çizilir")
    else:
        all_vals = local_vals + remote_vals
        max_x = max(330.0, max(all_vals) * 1.12)
        bins = np.linspace(0.0, max_x, 34)

        series = [
            ("Yerel (Mod 1)", local_vals, PALETTE["teal"], "#0F766E"),
            ("Uzak (Mod 2)", remote_vals, PALETTE["blue"], "#1D4ED8"),
        ]
        summary_lines: list[str] = []

        for label, vals, color, dark_color in series:
            if not vals:
                continue
            st = _summary_stats(vals)
            ax1.hist(vals, bins=bins, alpha=0.52, color=color, edgecolor="white", linewidth=0.6, label=f"{label} (n={st['count']})")
            ax1.axvline(st["median"], color=dark_color, linestyle="-", linewidth=1.8, label=f"{label} Medyan: {st['median']:.1f} ms")
            ax1.axvline(st["p95"], color=dark_color, linestyle=":", linewidth=1.5)

            sorted_v = np.sort(vals)
            cdf = np.arange(1, len(sorted_v) + 1) / len(sorted_v) * 100.0
            ax2.step(sorted_v, cdf, where="post", color=color, linewidth=2.1, label=f"{label} (Med={st['median']:.1f}, P95={st['p95']:.1f} ms)")
            ax2.scatter([st["median"], st["p95"]], [50.0, 95.0], color=dark_color, zorder=5, s=34)
            summary_lines.append(
                f"{label}: n={st['count']} | Ort={st['mean']:.1f} | Med={st['median']:.1f} | P95={st['p95']:.1f} ms"
            )

        ax1.axvline(300.0, color=PALETTE["crimson"], linestyle="--", linewidth=1.6, label="Ders Hedefi (< 300 ms)")
        ax1.set_title("Komut RTT Dağılımı (Histogram)", pad=8)
        ax1.set_xlabel("Gidiş-Dönüş Süresi — RTT (ms)")
        ax1.set_ylabel("Komut Sayısı (Adet)")
        ax1.grid(True, axis="y")
        ax1.legend(fontsize=8.2, loc="upper right", framealpha=0.92)

        ax2.axvline(300.0, color=PALETTE["crimson"], linestyle="--", linewidth=1.6, label="Hedef Üst Sınır (300 ms)")
        ax2.axhline(50.0, color=PALETTE["muted"], linestyle="--", linewidth=0.9)
        ax2.axhline(95.0, color=PALETTE["muted"], linestyle=":", linewidth=1.0)
        lbl_x = 293.0
        lbl_bbox = dict(boxstyle="round,pad=0.14", facecolor="white", edgecolor="none", alpha=0.85)
        ax2.text(lbl_x, 51.8, "%50 (Medyan)", ha="right", fontsize=8, color=PALETTE["slate"], bbox=lbl_bbox)
        ax2.text(lbl_x, 96.4, "%95 (P95)", ha="right", fontsize=8, color=PALETTE["slate"], bbox=lbl_bbox)
        ax2.set_title("Ampirik Kümülatif Dağılım (ECDF)", pad=8)
        ax2.set_xlabel("Gidiş-Dönüş Süresi — RTT (ms)")
        ax2.set_ylabel("Kümülatif Komut Oranı (%)")
        ax2.set_ylim(0, 104)
        ax2.set_xlim(0, max_x)
        ax2.grid(True)
        ax2.legend(fontsize=8.2, loc="lower right", framealpha=0.92)

        fig.text(
            0.5,
            0.015,
            "   •   ".join(summary_lines),
            ha="center",
            fontsize=8.8,
            color=PALETTE["navy"],
            bbox=dict(boxstyle="round,pad=0.32", facecolor=PALETTE["bg_card"], edgecolor="#CBD5E1"),
        )

    _apply_demo_banner(fig, is_demo)
    fig.subplots_adjust(left=0.07, right=0.97, top=top_pad - 0.04, bottom=0.17, wspace=0.23)
    fig.savefig(out_path)
    plt.close(fig)


def plot_fps_and_video_latency(data: dict[str, Any], out_path: Path, *, is_demo: bool = False) -> None:
    """Grafik 2: QVGA vs VGA FPS karsilastirmasi ve 30 fotograf ekran-saat video gecikmesi."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 5.1))
    top_pad = 0.86 if is_demo else 0.90
    fig.suptitle("PorsukRobot (ROB-24) — Canlı Video FPS ve Ekran-Saat Gecikme Analizi", fontsize=13.5, fontweight="bold", y=0.955 if not is_demo else 0.935)

    # Sol panel: FPS gruplari
    fps_recs = data["fps_records"]
    if not fps_recs:
        _draw_empty_panel(ax1, "QVGA (320×240) vs VGA (640×480) FPS", "fps_olcumleri.csv verisi bekleniyor")
    else:
        ordered_keys = [
            ("yerel", "320x240", "Yerel\nQVGA (320×240)", PALETTE["teal"]),
            ("yerel", "640x480", "Yerel\nVGA (640×480)", "#14B8A6"),
            ("uzak", "320x240", "Uzak (VPS)\nQVGA (320×240)", PALETTE["blue"]),
            ("uzak", "640x480", "Uzak (VPS)\nVGA (640×480)", "#60A5FA"),
        ]
        labels, means, stds, colors, kbs = [], [], [], [], []
        for env, res, lbl, col in ordered_keys:
            vals = [r["fps"] for r in fps_recs if r["ortam"] == env and r["cozunurluk"] == res]
            if not vals:
                continue
            st = _summary_stats(vals)
            kb_vals = [r["kare_boyutu_kb"] for r in fps_recs if r["ortam"] == env and r["cozunurluk"] == res and r["kare_boyutu_kb"] is not None]
            labels.append(lbl)
            means.append(st["mean"])
            stds.append(st["std"])
            colors.append(col)
            kbs.append(round(sum(kb_vals) / len(kb_vals), 1) if kb_vals else None)

        x = np.arange(len(labels))
        bars = ax1.bar(x, means, yerr=stds, capsize=5, width=0.56, color=colors, edgecolor="#1E293B", linewidth=0.7, alpha=0.92)
        ax1.axhline(10.0, color=PALETTE["crimson"], linestyle="--", linewidth=1.6, label="Ders Hedefi (≥ 10 FPS)")
        top_y = max(22.0, max((m + s for m, s in zip(means, stds)), default=15.0) * 1.24)
        ax1.set_ylim(0, top_y)
        ax1.set_xticks(x)
        ax1.set_xticklabels(labels, fontsize=8.8)
        ax1.set_ylabel("Ortalama Kare Hızı (FPS ± SD)")
        ax1.set_title("Çözünürlük ve Ortama Göre Video FPS", pad=8)
        ax1.grid(True, axis="y")
        ax1.legend(loc="upper right", fontsize=8.5)

        for bar, mean, std, kb in zip(bars, means, stds, kbs):
            kb_txt = f"\n(~{kb:.1f} KB)" if kb is not None else ""
            ax1.text(
                bar.get_x() + bar.get_width() / 2.0,
                mean + std + top_y * 0.02,
                f"{mean:.1f} FPS{kb_txt}",
                ha="center",
                va="bottom",
                fontsize=8.3,
                fontweight="bold",
                color=PALETTE["navy"],
                bbox=dict(boxstyle="round,pad=0.14", facecolor="white", edgecolor="none", alpha=0.84),
            )

    # Sag panel: 30 fotograf ekran-saat video gecikmesi
    vid_recs = data["video_latency_records"]
    if not vid_recs:
        _draw_empty_panel(ax2, "Ekran-Saat Video Gecikmesi (30 Fotoğraf)", "video_gecikme_30.csv verisi bekleniyor")
    else:
        xs = [r["deneme_no"] for r in vid_recs]
        ys = [r["gecikme_ms"] for r in vid_recs]
        st = _summary_stats(ys)
        ax2.plot(xs, ys, color=PALETTE["navy"], linewidth=1.3, alpha=0.65)
        ax2.scatter(xs, ys, color=PALETTE["blue"], edgecolor="white", linewidth=0.6, s=42, zorder=4, label=f"Ölçümler (n={st['count']})")
        ax2.axhline(st["median"], color=PALETTE["emerald"], linestyle="-", linewidth=1.8, label=f"Medyan: {st['median']:.1f} ms")
        ax2.axhline(st["p95"], color=PALETTE["amber"], linestyle="--", linewidth=1.6, label=f"P95: {st['p95']:.1f} ms")
        ax2.set_title("Ekran-Saat Yöntemi Video Gecikmesi", pad=8)
        ax2.set_xlabel("Fotoğraf Deneme No")
        ax2.set_ylabel("Görüntü Gecikmesi (ms)")
        ax2.set_ylim(0, max(ys) * 1.25 if ys else 500)
        ax2.grid(True)
        ax2.legend(fontsize=8.4, loc="upper right", framealpha=0.92)

    _apply_demo_banner(fig, is_demo)
    fig.subplots_adjust(left=0.07, right=0.97, top=top_pad - 0.04, bottom=0.14, wspace=0.24)
    fig.savefig(out_path)
    plt.close(fig)


def plot_aruco_docking(data: dict[str, Any], out_path: Path, *, is_demo: bool = False) -> None:
    """Grafik 3: ArUco otomatik park basari orani (0, +20, -20 deg) + sure & hizalama hatasi."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 5.1))
    top_pad = 0.86 if is_demo else 0.90
    fig.suptitle("PorsukRobot (ROB-24) — ArUco Otomatik Şarj Park Performansı", fontsize=13.5, fontweight="bold", y=0.955 if not is_demo else 0.935)

    parks = data["park_records"]
    if not parks:
        _draw_empty_panel(ax1, "Başlangıç Açısına Göre Başarı Oranı", "park_detaylari.csv verisi bekleniyor\n(1 m önden 0°, +20°, -20° — 20 deneme)")
        _draw_empty_panel(ax2, "Park Süresi ve Son Hizalama Hatası", "Veri geldiğinde ≤ 90 sn ve cm hatası çizilir")
    else:
        # Sol panel: Aci gruplari
        angle_buckets: dict[str, list[dict[str, Any]]] = {"-20°": [], "0°": [], "+20°": [], "Diğer": []}
        for p in parks:
            ang = p["angle_deg"]
            if ang is None:
                angle_buckets["Diğer"].append(p)
            elif abs(ang + 20.0) <= 5.0:
                angle_buckets["-20°"].append(p)
            elif abs(ang) <= 5.0:
                angle_buckets["0°"].append(p)
            elif abs(ang - 20.0) <= 5.0:
                angle_buckets["+20°"].append(p)
            else:
                angle_buckets["Diğer"].append(p)

        cat_labels, rates, counts_lbl, bar_colors = [], [], [], []
        for lbl in ("-20°", "0°", "+20°", "Diğer"):
            grp = angle_buckets[lbl]
            if not grp:
                continue
            ok_c = sum(1 for p in grp if p["success"] and p["duration_s"] <= 90.0)
            rate = (ok_c / len(grp)) * 100.0
            cat_labels.append(lbl)
            rates.append(rate)
            counts_lbl.append(f"{ok_c}/{len(grp)}\n(%{rate:.0f})")
            bar_colors.append(PALETTE["teal"] if rate >= 80.0 else PALETTE["amber"])

        total_ok = sum(1 for p in parks if p["success"] and p["duration_s"] <= 90.0)
        total_rate = (total_ok / len(parks)) * 100.0
        cat_labels.append("TOPLAM")
        rates.append(total_rate)
        counts_lbl.append(f"{total_ok}/{len(parks)}\n(%{total_rate:.0f})")
        bar_colors.append(PALETTE["navy"] if total_rate >= 80.0 else PALETTE["crimson"])

        x = np.arange(len(cat_labels))
        bars = ax1.bar(x, rates, width=0.56, color=bar_colors, edgecolor="#1E293B", linewidth=0.75)
        ax1.axhline(80.0, color=PALETTE["crimson"], linestyle="--", linewidth=1.6, label="Ders Hedefi (≥ 16/20 = %80)")
        ax1.set_ylim(0, 118)
        ax1.set_xticks(x)
        ax1.set_xticklabels(cat_labels, fontsize=9.5, fontweight="bold")
        ax1.set_ylabel("Park Başarı Oranı (%)")
        ax1.set_title("Başlangıç Açısına Göre Başarı Oranı", pad=8)
        ax1.grid(True, axis="y")
        ax1.legend(loc="lower right", fontsize=8.5, framealpha=0.92)
        for bar, txt, val in zip(bars, counts_lbl, rates):
            ax1.text(bar.get_x() + bar.get_width() / 2.0, val + 2.2, txt, ha="center", va="bottom", fontsize=8.6, fontweight="bold", color=PALETTE["navy"])

        # Sag panel: Sure vs Hizalama hatasi
        ok_pts = [p for p in parks if p["success"]]
        fail_pts = [p for p in parks if not p["success"]]
        has_err = any(p["error_cm"] is not None for p in parks)

        if has_err:
            if ok_pts:
                ax2.scatter(
                    [p["duration_s"] for p in ok_pts],
                    [p["error_cm"] if p["error_cm"] is not None else 0.0 for p in ok_pts],
                    c=PALETTE["emerald"],
                    s=64,
                    edgecolor="#064E3B",
                    linewidth=0.8,
                    label=f"Başarılı + Şarj OK (n={len(ok_pts)})",
                    zorder=4,
                )
            if fail_pts:
                ax2.scatter(
                    [p["duration_s"] for p in fail_pts],
                    [p["error_cm"] if p["error_cm"] is not None else 0.0 for p in fail_pts],
                    c=PALETTE["crimson"],
                    marker="X",
                    s=80,
                    label=f"Başarısız / İptal (n={len(fail_pts)})",
                    zorder=5,
                )
            ax2.set_ylabel("Son Hizalama Hatası — Cetvel (cm)")
            ax2.set_title("Park Süresi ve Son Hizalama Hatası", pad=8)
            all_err = [p["error_cm"] for p in parks if p["error_cm"] is not None]
            ax2.set_ylim(0, max(3.5, max(all_err, default=2.0) * 1.35))
        else:
            xs = list(range(1, len(parks) + 1))
            cols = [PALETTE["emerald"] if p["success"] else PALETTE["crimson"] for p in parks]
            ax2.scatter([p["duration_s"] for p in parks], xs, c=cols, s=60, zorder=4)
            ax2.set_ylabel("Deneme No")
            ax2.set_title("Deneme Bazlı Park Süreleri", pad=8)

        ax2.axvline(90.0, color=PALETTE["crimson"], linestyle="--", linewidth=1.6, label="Süre Sınırı (≤ 90 sn)")
        max_dur = max(96.0, max((p["duration_s"] for p in parks), default=60.0) * 1.1)
        ax2.set_xlim(0, max_dur)
        ax2.set_xlabel("Park Tamamlanma Süresi (sn)")
        ax2.grid(True)
        ax2.legend(fontsize=8.3, loc="upper right", framealpha=0.92)

    _apply_demo_banner(fig, is_demo)
    fig.subplots_adjust(left=0.07, right=0.97, top=top_pad - 0.04, bottom=0.14, wspace=0.24)
    fig.savefig(out_path)
    plt.close(fig)


def plot_safety_tests(data: dict[str, Any], out_path: Path, *, is_demo: bool = False) -> None:
    """Grafik 4: 10/10 Fail-Safe durma suresi (ms) ve 10/10 Engel Freni kalan mesafe (cm)."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 5.1))
    top_pad = 0.86 if is_demo else 0.90
    fig.suptitle("PorsukRobot (ROB-24) — Güvenlik Doğrulama Testleri (Fail-Safe ve Engel Freni)", fontsize=13.5, fontweight="bold", y=0.955 if not is_demo else 0.935)

    # Sol panel: Fail-safe
    fs = data["failsafe_records"]
    if not fs:
        _draw_empty_panel(ax1, "Bağlantı Kesme (Fail-Safe — 10 Deneme)", "failsafe_10.csv verisi bekleniyor\n(Hedef: 10/10 ≤ 1000 ms)")
    else:
        xs = [r["deneme_no"] for r in fs]
        ys = [r["stop_ms"] for r in fs]
        cols = [PALETTE["emerald"] if r["success"] else PALETTE["crimson"] for r in fs]
        bars = ax1.bar(xs, ys, color=cols, width=0.62, edgecolor="#1E293B", linewidth=0.7)
        ax1.axhline(800.0, color=PALETTE["amber"], linestyle=":", linewidth=1.6, label="ESP32 Zaman Aşımı (800 ms)")
        ax1.axhline(1000.0, color=PALETTE["crimson"], linestyle="--", linewidth=1.6, label="Ders Üst Sınırı (≤ 1000 ms)")
        top_y = max(1180.0, max(ys) * 1.2)
        ax1.set_ylim(0, top_y)
        ax1.set_xticks(xs)
        ax1.set_xlabel("Deneme No")
        ax1.set_ylabel("Durma Süresi (ms)")
        ok_cnt = sum(1 for r in fs if r["success"])
        ax1.set_title(f"Fail-Safe Durma Süresi ({ok_cnt}/{len(fs)} Başarılı)", pad=8)
        ax1.grid(True, axis="y")
        ax1.legend(fontsize=8.2, loc="upper right", framealpha=0.92)
        for bar, val in zip(bars, ys):
            ax1.text(bar.get_x() + bar.get_width() / 2.0, val + top_y * 0.018, f"{val:.0f}", ha="center", va="bottom", fontsize=8.0, fontweight="bold", color=PALETTE["navy"])

    # Sag panel: Engel freni
    br = data["brake_records"]
    if not br:
        _draw_empty_panel(ax2, "Engel Freni Kalan Mesafe (10 Deneme)", "engel_freni_10.csv verisi bekleniyor\n(Hedef: 10/10 çarpışmasız durma)")
    else:
        xs = [r["deneme_no"] for r in br]
        ys = [r["remaining_cm"] for r in br]
        cols = [PALETTE["teal"] if r["success"] else PALETTE["crimson"] for r in br]
        bars = ax2.bar(xs, ys, color=cols, width=0.62, edgecolor="#1E293B", linewidth=0.7)
        ax2.axhline(8.0, color=PALETTE["amber"], linestyle=":", linewidth=1.6, label="Fren Tetik Eşiği (8,0 cm)")
        ax2.axhline(0.0, color=PALETTE["crimson"], linewidth=1.4, label="Çarpışma Sınırı (0 cm)")
        top_y = max(11.5, max(ys) * 1.32)
        ax2.set_ylim(0, top_y)
        ax2.set_xticks(xs)
        ax2.set_xlabel("Deneme No")
        ax2.set_ylabel("Durma Sonrası Kalan Mesafe — Şeritmetre (cm)")
        ok_cnt = sum(1 for r in br if r["success"])
        ax2.set_title(f"Engel Freni Kalan Mesafe ({ok_cnt}/{len(br)} Çarpışmasız)", pad=8)
        ax2.grid(True, axis="y")
        ax2.legend(fontsize=8.2, loc="upper right", framealpha=0.92)
        for bar, val in zip(bars, ys):
            ax2.text(bar.get_x() + bar.get_width() / 2.0, val + top_y * 0.02, f"{val:.1f}", ha="center", va="bottom", fontsize=8.0, fontweight="bold", color=PALETTE["navy"])

    _apply_demo_banner(fig, is_demo)
    fig.subplots_adjust(left=0.07, right=0.97, top=top_pad - 0.04, bottom=0.14, wspace=0.24)
    fig.savefig(out_path)
    plt.close(fig)


def plot_scorecard(scorecard: dict[str, Any], out_path: Path, *, is_demo: bool = False) -> None:
    """Grafik 5: Final raporu icin tek bakislik ROB-24 Basari Olcutleri Karnesi."""
    criteria = scorecard["criteria"]
    fig, ax = plt.subplots(figsize=(12.2, 6.0))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")

    top_y = 92.0 if not is_demo else 89.5
    ax.text(2.0, top_y, "PorsukRobot (ROB-24) — Ders Başarı Ölçütleri Özet Karnesi", fontsize=14.5, fontweight="bold", color=PALETTE["navy"])
    ax.text(
        2.0,
        top_y - 4.8,
        "PROJECT_SPEC.md Bölüm 7.3 hedeflerine göre otomatik CSV/SQLite doğrulama özeti",
        fontsize=9.5,
        color=PALETTE["slate"],
    )

    # Baslik seridi
    header_y = top_y - 13.5
    header_box = FancyBboxPatch((2.0, header_y), 96.0, 6.8, boxstyle="round,pad=0.3,rounding_size=0.8", facecolor=PALETTE["navy"], edgecolor="none")
    ax.add_patch(header_box)
    ax.text(3.6, header_y + 3.4, "Ölçüt", va="center", fontsize=9.8, fontweight="bold", color="white")
    ax.text(28.0, header_y + 3.4, "Ders Hedefi", va="center", fontsize=9.8, fontweight="bold", color="white")
    ax.text(55.5, header_y + 3.4, "Ölçülen Değer", va="center", fontsize=9.8, fontweight="bold", color="white")
    ax.text(91.75, header_y + 3.4, "Durum", va="center", ha="center", fontsize=9.8, fontweight="bold", color="white")

    row_h = 9.2
    status_styles = {
        "GECTI": ("GEÇTİ", PALETTE["pass_bg"], PALETTE["pass_fg"]),
        "BEKLIYOR": ("BEKLİYOR", PALETTE["warn_bg"], PALETTE["warn_fg"]),
        "KALDI": ("KALDI", PALETTE["fail_bg"], PALETTE["fail_fg"]),
    }

    for idx, item in enumerate(criteria):
        ry = header_y - (idx + 1) * row_h - 1.0
        bg = "white" if idx % 2 == 0 else PALETTE["bg_card"]
        row_box = FancyBboxPatch((2.0, ry), 96.0, row_h - 1.0, boxstyle="round,pad=0.2,rounding_size=0.6", facecolor=bg, edgecolor="#E2E8F0", linewidth=0.8)
        ax.add_patch(row_box)

        cy = ry + (row_h - 1.0) / 2.0
        title_txt = textwrap.fill(item["title"], width=30)
        target_txt = textwrap.fill(item["target"], width=34)
        measured_txt = textwrap.fill(item["measured"], width=39)
        ax.text(3.6, cy, title_txt, va="center", fontsize=9.0, fontweight="bold", color="#0F172A", linespacing=1.2)
        ax.text(28.0, cy, target_txt, va="center", fontsize=8.3, color=PALETTE["slate"], linespacing=1.2)
        ax.text(55.5, cy, measured_txt, va="center", fontsize=8.3, color="#0F172A", linespacing=1.2)

        label, s_bg, s_fg = status_styles.get(item["status"], ("BEKLİYOR", PALETTE["warn_bg"], PALETTE["warn_fg"]))
        badge = FancyBboxPatch((86.5, cy - 2.6), 10.5, 5.2, boxstyle="round,pad=0.2,rounding_size=1.0", facecolor=s_bg, edgecolor=s_fg, linewidth=0.8)
        ax.add_patch(badge)
        ax.text(91.75, cy, label, va="center", ha="center", fontsize=8.3, fontweight="bold", color=s_fg)

    passed_n = sum(1 for c in criteria if c["status"] == "GECTI")
    wait_n = sum(1 for c in criteria if c["status"] == "BEKLIYOR")
    fail_n = sum(1 for c in criteria if c["status"] == "KALDI")
    footer_txt = f"Özet: {passed_n}/{len(criteria)} GEÇTİ  |  {wait_n} BEKLİYOR  |  {fail_n} KALDI   •   Üretim: {scorecard['generated_at']}"
    ax.text(50.0, 2.2, footer_txt, ha="center", va="center", fontsize=8.5, color=PALETTE["slate"])

    _apply_demo_banner(fig, is_demo)
    fig.subplots_adjust(left=0.01, right=0.99, top=0.98, bottom=0.01)
    fig.savefig(out_path)
    plt.close(fig)


def render_markdown_report(scorecard: dict[str, Any], *, is_demo: bool = False) -> str:
    """Final rapora dogrudan yapistirilabilecek Markdown ozet tablosu uretir."""
    lines: list[str] = ["# PorsukRobot (ROB-24) — Ölçüm ve Başarı Ölçütleri Özeti", ""]
    if is_demo:
        lines.append(f"> **UYARI:** `{DEMO_WATERMARK}`")
        lines.append("")
    lines.append(f"- **Üretim Zamanı (UTC):** `{scorecard['generated_at']}`")
    lines.append(f"- **Hariç Tutulan Simülatör Satırı:** `{scorecard['simulator_rows_skipped']}`")
    lines.append("")
    lines.append("| Ölçüt | Ders Hedefi | Ölçülen Değer | Durum |")
    lines.append("| :--- | :--- | :--- | :---: |")

    badge_map = {"GECTI": "GEÇTİ", "BEKLIYOR": "BEKLİYOR", "KALDI": "KALDI"}
    for item in scorecard["criteria"]:
        lines.append(
            f"| **{item['title']}** | {item['target']} | {item['measured']} | **{badge_map.get(item['status'], item['status'])}** |"
        )

    lines.append("")
    lines.append("## Üretilen Grafik Dosyaları")
    lines.append("1. `grafik_1_komut_gecikmesi.png` — Yerel & Uzak 200'er komut RTT histogram + ECDF")
    lines.append("2. `grafik_2_fps_ve_video_gecikmesi.png` — QVGA vs VGA FPS + 30 fotoğraf ekran-saat video gecikmesi")
    lines.append("3. `grafik_3_aruco_otopark.png` — ArUco otomatik park açı bazlı başarı oranı + süre/hata analizi")
    lines.append("4. `grafik_4_guvenlik_testleri.png` — Fail-Safe 10/10 + Engel Freni 10/10 doğrulama")
    lines.append("5. `grafik_5_basari_karnesi.png` — ROB-24 Başarı Ölçütleri Özet Karnesi")
    lines.append("")
    return "\n".join(lines)


def write_demo_csvs(demo_dir: str | Path, *, seed: int = 24) -> Path:
    """Goruntu ve pipeline dogrulamasi icin belirlenimci (deterministic) ORNEK CSV seti uretir."""
    rng = random.Random(seed)
    target = Path(demo_dir)
    target.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime(2026, 12, 20, 12, 0, 0, tzinfo=datetime.timezone.utc)

    # 1) gecikme_kayitlari.csv (200 yerel + 200 uzak + 10 simulator filtre testi)
    lat_rows: list[list[Any]] = []
    rid = 1
    for i in range(200):
        t = (now + datetime.timedelta(seconds=i)).isoformat()
        rtt = max(8.0, rng.gauss(24.0, 7.0) + (rng.uniform(18, 45) if rng.random() < 0.05 else 0.0))
        lat_rows.append([rid, 1, t, 1000 + i, "drive", round(rtt, 2), 1, "yerel"])
        rid += 1
    for i in range(200):
        t = (now + datetime.timedelta(seconds=300 + i)).isoformat()
        rtt = max(45.0, rng.gauss(118.0, 26.0) + (rng.uniform(45, 95) if rng.random() < 0.06 else 0.0))
        lat_rows.append([rid, 2, t, 2000 + i, "drive", round(rtt, 2), 1, "uzak"])
        rid += 1
    for i in range(10):
        t = (now + datetime.timedelta(seconds=600 + i)).isoformat()
        lat_rows.append([rid, 3, t, 3000 + i, "drive", 1.2, 1, "simulator"])
        rid += 1
    with (target / "gecikme_kayitlari.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(CSV_TEMPLATES["gecikme_kayitlari.csv"])
        w.writerows(lat_rows)

    # 2) fps_olcumleri.csv
    fps_rows: list[list[Any]] = []
    configs = [
        ("yerel", "320x240", 17.8, 0.7, 7.6, -51),
        ("yerel", "640x480", 9.6, 0.8, 22.4, -52),
        ("uzak", "320x240", 15.2, 1.1, 7.8, -56),
        ("uzak", "640x480", 7.4, 0.9, 23.1, -56),
    ]
    for env, res, mean_fps, sd, kb, rssi in configs:
        for i in range(1, 16):
            fps_rows.append([env, res, i, round(max(3.0, rng.gauss(mean_fps, sd)), 2), round(kb + rng.uniform(-0.8, 0.8), 2), rssi, "ORNEK_DEMO"])
    with (target / "fps_olcumleri.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(CSV_TEMPLATES["fps_olcumleri.csv"])
        w.writerows(fps_rows)

    # 3) video_gecikme_30.csv
    vid_rows: list[list[Any]] = []
    for i in range(1, 31):
        lat = round(max(120.0, rng.gauss(245.0, 38.0)), 1)
        base_ms = 10000 + i * 1000
        vid_rows.append([i, "uzak", "320x240", base_ms, round(base_ms - lat, 1), lat, "ORNEK_DEMO"])
    with (target / "video_gecikme_30.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(CSV_TEMPLATES["video_gecikme_30.csv"])
        w.writerows(vid_rows)

    # 4) park_detaylari.csv (20 deneme: 7x 0°, 7x +20°, 6x -20°, 18/20 basari)
    park_rows: list[list[Any]] = []
    angles = [0.0] * 7 + [20.0] * 7 + [-20.0] * 6
    fail_indices = {12, 18}
    for i, ang in enumerate(angles, start=1):
        t = (now + datetime.timedelta(minutes=i * 2)).isoformat()
        ok = 0 if i in fail_indices else 1
        dur = round(rng.uniform(76.0, 89.0) if not ok else rng.uniform(26.0, 54.0) + abs(ang) * 0.45, 1)
        err = round(rng.uniform(2.6, 3.8) if not ok else rng.uniform(0.3, 1.4), 2)
        park_rows.append([i, 1, t, ang, err, dur, ok, ok, "ORNEK_DEMO"])
    with (target / "park_detaylari.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(CSV_TEMPLATES["park_detaylari.csv"])
        w.writerows(park_rows)

    # 5) failsafe_10.csv (10/10 <= 1000 ms)
    fs_rows: list[list[Any]] = []
    methods = ["wifi_kes", "sunucu_kapat", "tarayici_kapat"]
    for i in range(1, 11):
        stop_ms = round(rng.uniform(810.0, 895.0), 1)
        fs_rows.append([i, "yerel" if i <= 5 else "uzak", methods[i % len(methods)], stop_ms, 1, "ORNEK_DEMO"])
    with (target / "failsafe_10.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(CSV_TEMPLATES["failsafe_10.csv"])
        w.writerows(fs_rows)

    # 6) engel_freni_10.csv (10/10 carpisma=0)
    br_rows: list[list[Any]] = []
    for i in range(1, 11):
        rem = round(rng.uniform(4.2, 6.8), 1)
        br_rows.append([i, 0.30, "karton_kutu" if i % 2 else "duvar", 7.8, rem, 0, 1, "ORNEK_DEMO"])
    with (target / "engel_freni_10.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(CSV_TEMPLATES["engel_freni_10.csv"])
        w.writerows(br_rows)

    return target


def generate_all_reports(
    input_dir: str | Path,
    out_dir: str | Path,
    *,
    db_path: str | Path | None = None,
    include_simulator: bool = False,
    is_demo: bool = False,
) -> dict[str, Any]:
    """Tum 5 grafigi, JSON metriklerini ve Markdown ozet raporunu uretir."""
    _configure_matplotlib()
    in_path = Path(input_dir)
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    if db_path is not None:
        export_sqlite_measurements(db_path, in_path, include_simulator=include_simulator)

    data = load_measurements(in_path, include_simulator=include_simulator)
    scorecard = compute_scorecard(data)

    outputs = {
        "grafik_1_komut_gecikmesi.png": out_path / "grafik_1_komut_gecikmesi.png",
        "grafik_2_fps_ve_video_gecikmesi.png": out_path / "grafik_2_fps_ve_video_gecikmesi.png",
        "grafik_3_aruco_otopark.png": out_path / "grafik_3_aruco_otopark.png",
        "grafik_4_guvenlik_testleri.png": out_path / "grafik_4_guvenlik_testleri.png",
        "grafik_5_basari_karnesi.png": out_path / "grafik_5_basari_karnesi.png",
    }

    plot_command_latency(data, outputs["grafik_1_komut_gecikmesi.png"], is_demo=is_demo)
    plot_fps_and_video_latency(data, outputs["grafik_2_fps_ve_video_gecikmesi.png"], is_demo=is_demo)
    plot_aruco_docking(data, outputs["grafik_3_aruco_otopark.png"], is_demo=is_demo)
    plot_safety_tests(data, outputs["grafik_4_guvenlik_testleri.png"], is_demo=is_demo)
    plot_scorecard(scorecard, outputs["grafik_5_basari_karnesi.png"], is_demo=is_demo)

    json_path = out_path / "ozet_metrikler.json"
    json_path.write_text(json.dumps(scorecard, indent=2, ensure_ascii=False), encoding="utf-8")

    md_path = out_path / "ozet_rapor.md"
    md_path.write_text(render_markdown_report(scorecard, is_demo=is_demo), encoding="utf-8")

    return {
        "scorecard": scorecard,
        "files": {**{k: str(v) for k, v in outputs.items()}, "ozet_metrikler.json": str(json_path), "ozet_rapor.md": str(md_path)},
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="PorsukRobot (ROB-24) Adim 7a Matplotlib Rapor Grafik Ureticisi")
    parser.add_argument("--input-dir", default="docs/olcumler", help="Olcum CSV klasoru")
    parser.add_argument("--out-dir", default="docs/grafikler", help="Grafik PNG ve ozet cikti klasoru")
    parser.add_argument("--db", default=None, help="Opsiyonel SQLite DB (gecikme & park CSV'lerini gunceller)")
    parser.add_argument("--include-simulator", action="store_true", help="Simulator RTT kayitlarini da dahil et")
    parser.add_argument("--demo", action="store_true", help="Gorsel test icin filigranli ORNEK simule verilerle uret")
    args = parser.parse_args(argv)

    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = PROJECT_ROOT / out_dir

    if args.demo:
        demo_csv_dir = out_dir / "ornek_csv"
        write_demo_csvs(demo_csv_dir)
        result = generate_all_reports(demo_csv_dir, out_dir, is_demo=True)
    else:
        in_dir = Path(args.input_dir)
        if not in_dir.is_absolute():
            in_dir = PROJECT_ROOT / in_dir
        db = None
        if args.db:
            db = Path(args.db)
            if not db.is_absolute():
                db = PROJECT_ROOT / db
        result = generate_all_reports(
            in_dir,
            out_dir,
            db_path=db,
            include_simulator=args.include_simulator,
            is_demo=False,
        )

    print(f"[GRAFIK] Uretilen dosyalar ({out_dir}):")
    for name, path in result["files"].items():
        print(f"  - {name}: {path}")
    for c in result["scorecard"]["criteria"]:
        print(f"  [{c['status']:8s}] {c['title']}: {c['measured']}")


if __name__ == "__main__":
    main()
