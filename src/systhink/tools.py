"""Lệnh vận hành: python -m systhink.tools password | backup | restore | fresh."""

import argparse
import getpass
import os
import secrets
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from systhink.adapters.backup import BackupError, back_up, list_backups, restore
from systhink.domain.errors import RuleViolationError
from systhink.services.access import hash_password

EVERY = timedelta(hours=24)
# Trễ hơn một lần backup là có chuyện.
TOO_OLD = EVERY + timedelta(hours=2)
CHECK_SECONDS = 60


def _password() -> None:
    first = (
        getpass.getpass("Mật khẩu: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
    )
    if sys.stdin.isatty() and first != getpass.getpass("Nhập lại: "):
        raise RuleViolationError("Hai lần nhập không giống nhau.")
    print(f"SYSTHINK_PASSWORD_HASH={hash_password(first, secrets.token_bytes(16))}")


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


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="systhink.tools")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("password", help="tạo SYSTHINK_PASSWORD_HASH")
    saving = commands.add_parser("backup", help="sao lưu ngay")
    saving.add_argument("--forever", action="store_true", help="sao lưu mỗi 24 giờ")
    loading = commands.add_parser("restore", help="khôi phục từ một bản sao lưu")
    loading.add_argument("file", type=Path)
    loading.add_argument("--replace", action="store_true", help="thay dữ liệu đang có")
    commands.add_parser("fresh", help="lỗi nếu bản sao lưu mới nhất đã quá cũ")
    options = parser.parse_args(arguments)
    database = Path(os.environ.get("SYSTHINK_DB", "data/systhink.db"))
    folder = Path(os.environ.get("SYSTHINK_BACKUPS", "data/backups"))
    now = datetime.now(UTC)
    try:
        if options.command == "password":
            _password()
            return 0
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
    except (BackupError, RuleViolationError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
