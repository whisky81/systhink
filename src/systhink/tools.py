"""Lệnh vận hành: python -m systhink.tools backup | restore | fresh | move."""

import argparse
import os
import sys
import time
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

from systhink.adapters.backup import BackupError, back_up, list_backups, restore
from systhink.adapters.database import make_engine
from systhink.adapters.moving import MovingError, move
from systhink.web.place import NEW, address_of

EVERY = timedelta(hours=24)
# Trễ hơn một lần backup là có chuyện.
TOO_OLD = EVERY + timedelta(hours=2)
CHECK_SECONDS = 60


def is_due(folder: Path, now: datetime, age: timedelta) -> bool:
    newest = max(list_backups(folder), default=None)
    return newest is None or now - newest >= age


def _keep_backing_up(database: Path, folder: Path) -> None:
    while True:
        now = datetime.now(UTC)
        # Dựa vào tuổi của bản mới nhất, nên khởi động lại container không làm lệch lịch.
        if is_due(folder, now, EVERY):
            try:
                print(f"Đã sao lưu: {back_up(database, folder, now)}", flush=True)
            except BackupError as error:
                # Không thoát: lệnh fresh sẽ báo đỏ nếu lỗi kéo dài.
                print(f"Sao lưu hỏng: {error}", file=sys.stderr, flush=True)
        time.sleep(CHECK_SECONDS)


def _move_house(settings: Mapping[str, str]) -> int:
    """Chạy ở mỗi lần build trên Vercel. Chỉ làm gì đó khi vừa nối một database mới còn trống."""
    addresses = [address_of(settings, prefix, direct=True) for prefix in ("", NEW)]
    if not all(addresses):
        print("Không có database nào cần chuyển.")
        return 0
    old, new = map(make_engine, addresses)
    try:
        count = move(old, new)
    except MovingError as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        old.dispose()
        new.dispose()
    if count is None:
        print("Database mới đã có dữ liệu, nên không chép gì thêm.")
    else:
        print(f"Đã chép {count} dòng sang database mới. Đọc lại thấy khớp từng dòng.")
    return 0


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="systhink.tools")
    commands = parser.add_subparsers(dest="command", required=True)
    saving = commands.add_parser("backup", help="sao lưu ngay")
    saving.add_argument("--forever", action="store_true", help="sao lưu mỗi 24 giờ")
    loading = commands.add_parser("restore", help="khôi phục từ một bản sao lưu")
    loading.add_argument("file", type=Path)
    loading.add_argument("--replace", action="store_true", help="thay dữ liệu đang có")
    commands.add_parser("fresh", help="lỗi nếu bản sao lưu mới nhất đã quá cũ")
    commands.add_parser("move", help="chép sang database mới, xem docs/vercel.md")
    options = parser.parse_args(arguments)
    if options.command == "move":
        return _move_house(os.environ)
    database = Path(os.environ.get("SYSTHINK_DB", "data/systhink.db"))
    folder = Path(os.environ.get("SYSTHINK_BACKUPS", "data/backups"))
    now = datetime.now(UTC)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if options.command == "fresh":
            return int(is_due(folder, now, TOO_OLD))
        if options.command == "restore":
            restore(options.file, database, folder, now, replace=options.replace)
            print("Đã khôi phục.")
        elif options.forever:
            _keep_backing_up(database, folder)
        else:
            print(back_up(database, folder, now))
    except BackupError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
