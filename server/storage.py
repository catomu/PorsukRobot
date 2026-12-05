"""Faz 1 SQLite iliskisel kayit katmani, yerel fotograf arsivi ve CSV disa aktarma.

PROJECT_SPEC.md Bolum 6.2 & 7.3 ile uyumludur:
- PRAGMA foreign_keys = ON ve WAL modu etkin
- Tablolar: oturumlar, olay_turleri, olaylar, park_detaylari, gecikme_kayitlari, fotograflar
- Gizlilik: Fotograflar yalnizca yerel sunucuda (save_photos_to_disk=True) diske yazilir
"""

from __future__ import annotations

import csv
import datetime
import io
import math
import sqlite3
import threading
from pathlib import Path
from typing import Any

from server.config import PROJECT_ROOT

DEFAULT_EVENT_TYPES = (
    "engel_uyarisi",
    "baglanti_koptu",
    "park_denemesi",
    "dusuk_pil",
    "fotograf_cekildi",
)

EXPORTABLE_TABLES = {
    "oturumlar",
    "olaylar",
    "park_detaylari",
    "gecikme_kayitlari",
    "fotograflar",
}


def _utc_iso_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _resolve_path(raw: str | Path) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (PROJECT_ROOT / p)


def _percentile(sorted_vals: list[float], pct: float) -> float | None:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    idx = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(sorted_vals[lo], 2)
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 2)


class StorageManager:
    """Is parcacigi guvenli SQLite + yerel fotograf yonetimi."""

    def __init__(
        self,
        database_path: str | Path,
        photo_dir: str | Path,
        save_photos_to_disk: bool = True,
    ) -> None:
        self.db_path = _resolve_path(database_path)
        self.photo_dir = _resolve_path(photo_dir)
        self.save_photos_to_disk = save_photos_to_disk
        self._lock = threading.Lock()

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        if self.save_photos_to_disk:
            self.photo_dir.mkdir(parents=True, exist_ok=True)

        self._conn = sqlite3.connect(
            str(self.db_path),
            timeout=5.0,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA foreign_keys = ON;")
            cur.execute("PRAGMA journal_mode = WAL;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS oturumlar (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    kullanici_adi   TEXT    NOT NULL,
                    baslangic       TEXT    NOT NULL,
                    bitis           TEXT,
                    ort_gecikme_ms  REAL
                );

                CREATE TABLE IF NOT EXISTS olay_turleri (
                    id   INTEGER PRIMARY KEY AUTOINCREMENT,
                    ad   TEXT    NOT NULL UNIQUE
                );

                CREATE TABLE IF NOT EXISTS olaylar (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    oturum_id   INTEGER REFERENCES oturumlar(id) ON DELETE SET NULL,
                    tur_id      INTEGER NOT NULL REFERENCES olay_turleri(id) ON DELETE RESTRICT,
                    zaman       TEXT    NOT NULL,
                    not_metni   TEXT
                );

                CREATE TABLE IF NOT EXISTS park_detaylari (
                    olay_id              INTEGER PRIMARY KEY REFERENCES olaylar(id) ON DELETE CASCADE,
                    baslangic_acisi_deg  REAL,
                    hizalama_hatasi_cm   REAL,
                    sure_sn              REAL    NOT NULL,
                    basarili             INTEGER NOT NULL CHECK (basarili IN (0, 1)),
                    sarj_algilandi       INTEGER NOT NULL CHECK (sarj_algilandi IN (0, 1))
                );

                CREATE TABLE IF NOT EXISTS gecikme_kayitlari (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    oturum_id   INTEGER REFERENCES oturumlar(id) ON DELETE SET NULL,
                    zaman       TEXT    NOT NULL,
                    seq         INTEGER NOT NULL,
                    komut_tipi  TEXT    NOT NULL,
                    rtt_ms      REAL    NOT NULL,
                    ok          INTEGER NOT NULL CHECK (ok IN (0, 1)),
                    ortam       TEXT    NOT NULL DEFAULT 'yerel'
                );

                CREATE TABLE IF NOT EXISTS fotograflar (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    oturum_id   INTEGER REFERENCES oturumlar(id) ON DELETE SET NULL,
                    olay_id     INTEGER REFERENCES olaylar(id) ON DELETE SET NULL,
                    dosya_yolu  TEXT    NOT NULL,
                    boyut_bayt  INTEGER NOT NULL,
                    zaman       TEXT    NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_olaylar_zaman ON olaylar(zaman);
                CREATE INDEX IF NOT EXISTS idx_gecikme_ortam ON gecikme_kayitlari(ortam, zaman);
                CREATE INDEX IF NOT EXISTS idx_fotograflar_zaman ON fotograflar(zaman);
                """
            )
            cur.executemany(
                "INSERT OR IGNORE INTO olay_turleri (ad) VALUES (?);",
                [(name,) for name in DEFAULT_EVENT_TYPES],
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- Oturumlar ---

    def start_session(self, username: str) -> int:
        now = _utc_iso_now()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO oturumlar (kullanici_adi, baslangic) VALUES (?, ?);",
                (username, now),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def end_session(self, session_id: int) -> None:
        now = _utc_iso_now()
        with self._lock:
            row = self._conn.execute(
                "SELECT AVG(rtt_ms) AS avg_rtt FROM gecikme_kayitlari WHERE oturum_id = ?;",
                (session_id,),
            ).fetchone()
            avg_rtt = round(float(row["avg_rtt"]), 2) if (row and row["avg_rtt"] is not None) else None
            self._conn.execute(
                "UPDATE oturumlar SET bitis = ?, ort_gecikme_ms = ? WHERE id = ?;",
                (now, avg_rtt, session_id),
            )
            self._conn.commit()

    # --- Olaylar ve Park Detaylari ---

    def _valid_session_id(self, session_id: int | None) -> int | None:
        """Veritabani temizlenmisse eski cerezdeki oturum_id yuzunden FK hatasi cikmasini onler."""
        if session_id is None:
            return None
        row = self._conn.execute("SELECT 1 FROM oturumlar WHERE id = ?;", (session_id,)).fetchone()
        return session_id if row is not None else None

    def _get_or_create_event_type_id(self, event_type: str) -> int:
        row = self._conn.execute(
            "SELECT id FROM olay_turleri WHERE ad = ?;",
            (event_type,),
        ).fetchone()
        if row is not None:
            return int(row["id"])
        cur = self._conn.execute("INSERT INTO olay_turleri (ad) VALUES (?);", (event_type,))
        return int(cur.lastrowid)

    def log_event(
        self,
        event_type: str,
        note: str = "",
        session_id: int | None = None,
    ) -> int:
        now = _utc_iso_now()
        with self._lock:
            sid = self._valid_session_id(session_id)
            tur_id = self._get_or_create_event_type_id(event_type)
            cur = self._conn.execute(
                "INSERT INTO olaylar (oturum_id, tur_id, zaman, not_metni) VALUES (?, ?, ?, ?);",
                (sid, tur_id, now, note),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def log_docking_attempt(
        self,
        *,
        duration_s: float,
        success: bool,
        charge_detected: bool,
        start_angle_deg: float | None = None,
        alignment_error_cm: float | None = None,
        note: str = "",
        session_id: int | None = None,
    ) -> int:
        now = _utc_iso_now()
        with self._lock:
            sid = self._valid_session_id(session_id)
            tur_id = self._get_or_create_event_type_id("park_denemesi")
            cur = self._conn.execute(
                "INSERT INTO olaylar (oturum_id, tur_id, zaman, not_metni) VALUES (?, ?, ?, ?);",
                (sid, tur_id, now, note),
            )
            olay_id = int(cur.lastrowid)
            self._conn.execute(
                """
                INSERT INTO park_detaylari
                    (olay_id, baslangic_acisi_deg, hizalama_hatasi_cm, sure_sn, basarili, sarj_algilandi)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    olay_id,
                    start_angle_deg,
                    alignment_error_cm,
                    round(max(0.0, duration_s), 2),
                    1 if success else 0,
                    1 if charge_detected else 0,
                ),
            )
            self._conn.commit()
            return olay_id

    # --- Komut Gecikmesi (seq/ACK RTT) ---

    def log_latency(
        self,
        *,
        seq: int,
        command_type: str,
        rtt_ms: float,
        ok: bool = True,
        env_label: str = "yerel",
        session_id: int | None = None,
    ) -> int:
        now = _utc_iso_now()
        with self._lock:
            sid = self._valid_session_id(session_id)
            cur = self._conn.execute(
                """
                INSERT INTO gecikme_kayitlari
                    (oturum_id, zaman, seq, komut_tipi, rtt_ms, ok, ortam)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    sid,
                    now,
                    int(seq),
                    command_type,
                    round(float(rtt_ms), 2),
                    1 if ok else 0,
                    env_label,
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    # --- Yerel Fotograf Arsivi ---

    def save_photo(
        self,
        jpeg_bytes: bytes,
        *,
        session_id: int | None = None,
        note: str = "Web UI anlik fotograf",
    ) -> dict[str, Any]:
        """Fotografi yalnizca yerel diske (izinliyse) yazar ve SQLite'a metadata ekler."""
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        filename = f"porsuk_{stamp}.jpg"
        saved_to_disk = False
        stored_rel_path = ""

        if self.save_photos_to_disk:
            self.photo_dir.mkdir(parents=True, exist_ok=True)
            target = (self.photo_dir / filename).resolve()
            if self.photo_dir.resolve() not in target.parents:
                raise ValueError("Gecersiz fotograf dosya yolu")
            target.write_bytes(jpeg_bytes)
            saved_to_disk = True
            try:
                stored_rel_path = target.relative_to(PROJECT_ROOT).as_posix()
            except ValueError:
                stored_rel_path = target.as_posix()

            now = _utc_iso_now()
            with self._lock:
                sid = self._valid_session_id(session_id)
                tur_id = self._get_or_create_event_type_id("fotograf_cekildi")
                ev_cur = self._conn.execute(
                    "INSERT INTO olaylar (oturum_id, tur_id, zaman, not_metni) VALUES (?, ?, ?, ?);",
                    (sid, tur_id, now, note),
                )
                olay_id = int(ev_cur.lastrowid)
                ph_cur = self._conn.execute(
                    """
                    INSERT INTO fotograflar (oturum_id, olay_id, dosya_yolu, boyut_bayt, zaman)
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    (sid, olay_id, stored_rel_path, len(jpeg_bytes), now),
                )
                photo_id = int(ph_cur.lastrowid)
                self._conn.commit()
        else:
            photo_id = None

        return {
            "id": photo_id,
            "filename": filename,
            "saved_to_disk": saved_to_disk,
            "path": stored_rel_path,
            "size_bytes": len(jpeg_bytes),
        }

    def list_recent_photos(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, oturum_id, olay_id, dosya_yolu, boyut_bayt, zaman
                FROM fotograflar
                ORDER BY id DESC
                LIMIT ?;
                """,
                (max(1, min(100, limit)),),
            ).fetchall()
        return [dict(r) for r in rows]

    # --- Ozet Istatistikler ve CSV Disa Aktarma ---

    def get_summary(self) -> dict[str, Any]:
        with self._lock:
            sessions_cnt = int(self._conn.execute("SELECT COUNT(*) FROM oturumlar;").fetchone()[0])
            events_cnt = int(self._conn.execute("SELECT COUNT(*) FROM olaylar;").fetchone()[0])
            photos_cnt = int(self._conn.execute("SELECT COUNT(*) FROM fotograflar;").fetchone()[0])
            docking_rows = self._conn.execute(
                "SELECT basarili, sure_sn FROM park_detaylari;"
            ).fetchall()
            rtt_rows = self._conn.execute(
                "SELECT rtt_ms FROM gecikme_kayitlari ORDER BY rtt_ms ASC;"
            ).fetchall()
            recent_events = self._conn.execute(
                """
                SELECT o.id, t.ad AS tur, o.zaman, o.not_metni
                FROM olaylar o
                JOIN olay_turleri t ON t.id = o.tur_id
                ORDER BY o.id DESC
                LIMIT 10;
                """
            ).fetchall()

        rtts = [float(r["rtt_ms"]) for r in rtt_rows]
        dock_total = len(docking_rows)
        dock_ok = sum(1 for r in docking_rows if int(r["basarili"]) == 1)

        return {
            "sessions_count": sessions_cnt,
            "events_count": events_cnt,
            "photos_count": photos_cnt,
            "save_photos_to_disk": self.save_photos_to_disk,
            "docking": {
                "total": dock_total,
                "success": dock_ok,
                "success_rate_pct": round((dock_ok / dock_total) * 100.0, 1) if dock_total else 0.0,
            },
            "latency": {
                "count": len(rtts),
                "median_ms": _percentile(rtts, 50.0),
                "p95_ms": _percentile(rtts, 95.0),
                "avg_ms": round(sum(rtts) / len(rtts), 2) if rtts else None,
            },
            "recent_events": [dict(r) for r in recent_events],
        }

    def export_table_csv(self, table_name: str) -> str:
        """Istenen tabloyu rapor/Matplotlib icin standart UTF-8 CSV metnine aktarir."""
        if table_name not in EXPORTABLE_TABLES:
            raise ValueError(f"Gecersiz CSV tablo adi: {table_name!r}")

        queries = {
            "oturumlar": """
                SELECT id, kullanici_adi, baslangic, bitis, ort_gecikme_ms
                FROM oturumlar
                ORDER BY id ASC;
            """,
            "olaylar": """
                SELECT o.id, o.oturum_id, t.ad AS olay_turu, o.zaman, o.not_metni
                FROM olaylar o
                JOIN olay_turleri t ON t.id = o.tur_id
                ORDER BY o.id ASC;
            """,
            "park_detaylari": """
                SELECT p.olay_id, o.oturum_id, o.zaman, p.baslangic_acisi_deg,
                       p.hizalama_hatasi_cm, p.sure_sn, p.basarili, p.sarj_algilandi, o.not_metni
                FROM park_detaylari p
                JOIN olaylar o ON o.id = p.olay_id
                ORDER BY p.olay_id ASC;
            """,
            "gecikme_kayitlari": """
                SELECT id, oturum_id, zaman, seq, komut_tipi, rtt_ms, ok, ortam
                FROM gecikme_kayitlari
                ORDER BY id ASC;
            """,
            "fotograflar": """
                SELECT id, oturum_id, olay_id, dosya_yolu, boyut_bayt, zaman
                FROM fotograflar
                ORDER BY id ASC;
            """,
        }

        with self._lock:
            cur = self._conn.execute(queries[table_name])
            headers = [desc[0] for desc in cur.description]
            rows = cur.fetchall()

        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(headers)
        for row in rows:
            writer.writerow([row[col] for col in headers])
        return buf.getvalue()

    # --- Donem Sonu Temizleme Yordami (Gizlilik) ---

    def cleanup_photos(self, dry_run: bool = False) -> dict[str, Any]:
        """Yerel captures/photos/ klasorundeki .jpg dosyalarini ve DB kayitlarini temizler."""
        deleted_files: list[str] = []
        if self.photo_dir.exists():
            resolved_root = self.photo_dir.resolve()
            for item in sorted(self.photo_dir.iterdir()):
                if not item.is_file() or item.suffix.lower() not in (".jpg", ".jpeg", ".png"):
                    continue
                resolved_item = item.resolve()
                if resolved_root not in resolved_item.parents:
                    continue
                deleted_files.append(item.name)
                if not dry_run:
                    item.unlink(missing_ok=True)

        db_rows_deleted = 0
        if not dry_run:
            with self._lock:
                cur = self._conn.execute("DELETE FROM fotograflar;")
                db_rows_deleted = cur.rowcount if cur.rowcount is not None else 0
                self._conn.commit()
        else:
            with self._lock:
                db_rows_deleted = int(self._conn.execute("SELECT COUNT(*) FROM fotograflar;").fetchone()[0])

        return {
            "dry_run": dry_run,
            "deleted_files_count": len(deleted_files),
            "deleted_files": deleted_files,
            "db_rows_deleted": db_rows_deleted,
        }

    def cleanup_all_logs(self, dry_run: bool = False) -> dict[str, Any]:
        """Donem sonunda tum gecici yerel fotograflari ve veritabani loglarini sifirlar."""
        photo_res = self.cleanup_photos(dry_run=dry_run)
        if not dry_run:
            with self._lock:
                self._conn.executescript(
                    """
                    DELETE FROM park_detaylari;
                    DELETE FROM gecikme_kayitlari;
                    DELETE FROM fotograflar;
                    DELETE FROM olaylar;
                    DELETE FROM oturumlar;
                    """
                )
                self._conn.commit()
        return {
            "dry_run": dry_run,
            "photos": photo_res,
            "logs_cleared": not dry_run,
        }
