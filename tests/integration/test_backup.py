import io
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from systhink import tools
from systhink.adapters.backup import (
    BackupError,
    back_up,
    check,
    has_content,
    list_backups,
    restore,
)
from systhink.services.access import Access
from systhink.services.journal import Journal, NoteDraft
from tests.support import FakeClock, build_journal

NOW = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    (tmp_path / "backups").mkdir()
    return tmp_path / "backups"


@pytest.fixture
def journal(tmp_path: Path) -> Journal:
    return build_journal(tmp_path / "app.db")


def test_back_up_while_running_then_restore_on_a_clean_machine(
    journal: Journal, tmp_path: Path, folder: Path
) -> None:
    pid = journal.create_problem("Hết tiền trước kỳ lương", happened_now=True).id
    journal.write_note(NoteDraft("nước đang rút ở đâu", problem_id=pid))
    # Kết nối của app vẫn mở, và dữ liệu mới còn nằm trong file -wal.
    assert (tmp_path / "app.db-wal").stat().st_size > 0
    backup = back_up(tmp_path / "app.db", folder, NOW)
    assert [path.name for path in folder.iterdir()] == ["systhink-20261201T000000Z.db"]

    clean = tmp_path / "máy mới" / "app.db"
    restore(backup, clean, folder, NOW, replace=False)
    assert build_journal(clean).export() == journal.export()


def test_restore_into_a_running_app(journal: Journal, tmp_path: Path, folder: Path) -> None:
    journal.create_problem("cũ")
    old = journal.export()
    backup = back_up(tmp_path / "app.db", folder, NOW)
    journal.create_problem("mới")
    with pytest.raises(BackupError, match="--replace"):
        restore(backup, tmp_path / "app.db", folder, NOW, replace=False)
    assert len(journal.problems()) == 2

    restore(backup, tmp_path / "app.db", folder, NOW, replace=True)
    assert journal.export() == old
    # Đổi ý được: bản ngay trước khi khôi phục vẫn còn.
    before = folder / "before-restore-20261201T000000Z.db"
    restore(before, tmp_path / "app.db", folder, NOW + timedelta(1), replace=True)
    assert len(journal.problems()) == 2


def test_a_bad_backup_never_touches_the_data(
    journal: Journal, tmp_path: Path, folder: Path
) -> None:
    journal.create_problem("x")
    good = back_up(tmp_path / "app.db", folder, NOW)
    bad = tmp_path / "bad.db"
    for content in [b"", b"khong phai sqlite" * 100, good.read_bytes()[:5000]]:
        bad.write_bytes(content)
        with pytest.raises(BackupError):
            restore(bad, tmp_path / "app.db", folder, NOW, replace=True)
    with pytest.raises(BackupError):
        restore(tmp_path / "khong co.db", tmp_path / "app.db", folder, NOW, replace=True)
    assert len(journal.problems()) == 1


def test_check_finds_broken_links(journal: Journal, tmp_path: Path, folder: Path) -> None:
    journal.create_problem("x", happened_now=True)
    backup = back_up(tmp_path / "app.db", folder, NOW)
    database = sqlite3.connect(backup)
    database.execute("DELETE FROM problem")
    database.commit()
    database.close()
    with pytest.raises(BackupError, match="hỏng"):
        check(backup)


def test_old_backups_are_removed_but_other_files_stay(
    journal: Journal, tmp_path: Path, folder: Path
) -> None:
    journal.create_problem("x")
    (folder / "ghi chú của tôi.txt").write_text("x")
    for hours in range(0, 60, 20):
        back_up(tmp_path / "app.db", folder, NOW + timedelta(hours=hours))
    assert [f"{moment:%d %H}" for moment in list_backups(folder)] == ["01 20", "02 16"]
    assert (folder / "ghi chú của tôi.txt").exists()


def test_nothing_to_back_up(tmp_path: Path, folder: Path) -> None:
    with pytest.raises(BackupError, match="Không thấy"):
        back_up(tmp_path / "khong co.db", folder, NOW)
    assert not has_content(tmp_path / "khong co.db")


def test_commands(
    journal: Journal,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("SYSTHINK_DB", str(tmp_path / "app.db"))
    monkeypatch.setenv("SYSTHINK_BACKUPS", str(tmp_path / "b"))
    journal.create_problem("x")
    assert tools.main(["fresh"]) == 1
    assert tools.main(["backup"]) == 0
    saved = capsys.readouterr().out.strip()
    assert tools.main(["fresh"]) == 0
    assert tools.main(["restore", saved]) == 1
    assert "--replace" in capsys.readouterr().err
    assert tools.main(["restore", saved, "--replace"]) == 0


def test_a_missed_backup_is_noticed(folder: Path) -> None:
    (folder / f"systhink-{NOW:%Y%m%dT%H%M%SZ}.db").touch()
    assert not tools.is_due(folder, NOW + timedelta(hours=23), tools.EVERY)
    assert tools.is_due(folder, NOW + timedelta(hours=24), tools.EVERY)
    assert not tools.is_due(folder, NOW + timedelta(hours=25), tools.TOO_OLD)
    assert tools.is_due(folder, NOW + timedelta(hours=26), tools.TOO_OLD)


def test_password_command_makes_a_working_hash(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("một mật khẩu dài\n"))
    assert tools.main(["password"]) == 0
    name, _, value = capsys.readouterr().out.strip().partition("=")
    assert name == "SYSTHINK_PASSWORD_HASH"
    assert "$" not in value
    assert Access(value, FakeClock()).sign_in("một mật khẩu dài", "x")
    monkeypatch.setattr("sys.stdin", io.StringIO("ngắn\n"))
    assert tools.main(["password"]) == 1
