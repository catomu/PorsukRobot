"""Donem sonu gizlilik temizleme ve CSV disa aktarma CLI araci.

Kullanim ornekleri:
    # Sadece ne silinecegini onizle (hicbir sey silmez):
    .venv\\Scripts\\python.exe -m server.cleanup --photos --dry-run

    # Yerel captures/photos/ klasorunu ve fotograf DB kayitlarini temizle:
    .venv\\Scripts\\python.exe -m server.cleanup --photos --yes

    # Tum tablolari CSV olarak bir klasore aktar:
    .venv\\Scripts\\python.exe -m server.cleanup --export-csv docs/exports

    # Donem sonu tam temizlik (fotograflar + tum SQLite loglari):
    .venv\\Scripts\\python.exe -m server.cleanup --all --yes
"""

from __future__ import annotations

import argparse
from pathlib import Path

from server.config import PROJECT_ROOT, get_settings
from server.storage import EXPORTABLE_TABLES, StorageManager


def main() -> None:
    parser = argparse.ArgumentParser(description="PorsukRobot yerel veri temizleme ve CSV arac kutusu")
    parser.add_argument("--photos", action="store_true", help="Yerel captures/photos/ dosyalarini temizle")
    parser.add_argument("--all", action="store_true", help="Fotograflar dahil tum yerel SQLite kayitlarini sifirla")
    parser.add_argument("--dry-run", action="store_true", help="Silmeden yalnizca onizleme goster")
    parser.add_argument("--yes", action="store_true", help="Silme islemini onayla (zorunlu)")
    parser.add_argument(
        "--export-csv",
        metavar="DIR",
        help="Tum SQLite tablolarini belirtilen klasore CSV olarak aktar",
    )
    args = parser.parse_args()

    cfg = get_settings()
    storage = StorageManager(
        database_path=cfg.database_path,
        photo_dir=cfg.photo_dir,
        save_photos_to_disk=cfg.save_photos_to_disk,
    )
    try:
        if args.export_csv:
            out_dir = Path(args.export_csv)
            if not out_dir.is_absolute():
                out_dir = PROJECT_ROOT / out_dir
            out_dir.mkdir(parents=True, exist_ok=True)
            for table in sorted(EXPORTABLE_TABLES):
                csv_text = storage.export_table_csv(table)
                target = out_dir / f"{table}.csv"
                target.write_text(csv_text, encoding="utf-8")
                print(f"[CSV] Yazildi: {target}")

        if args.photos or args.all:
            if not args.dry_run and not args.yes:
                print("[UYARI] Silme islemi icin '--yes' parametresi veya onizleme icin '--dry-run' gereklidir.")
                return
            if args.all:
                res = storage.cleanup_all_logs(dry_run=args.dry_run)
                print(f"[TEMIZLIK] Tum veriler: {res}")
            else:
                res = storage.cleanup_photos(dry_run=args.dry_run)
                print(f"[TEMIZLIK] Fotograflar: {res}")

        if not (args.export_csv or args.photos or args.all):
            summary = storage.get_summary()
            print("[OZET] SQLite Durumu:", summary)
            parser.print_help()
    finally:
        storage.close()


if __name__ == "__main__":
    main()
