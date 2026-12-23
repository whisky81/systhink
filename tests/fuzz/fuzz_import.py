"""File nhập vào bất kỳ: hoặc bị từ chối có lý do, hoặc là dữ liệu hợp lệ. Chạy bằng Atheris."""

import sys
from pathlib import Path

import atheris

sys.path.insert(0, str(Path(__file__).parent))
from fingerprint import seen

with atheris.instrument_imports(include=["systhink"]):
    from systhink.domain.errors import RuleViolationError
    from systhink.domain.layout import lay_out
    from systhink.domain.snapshot import verify
    from systhink.domain.system_map import read_map
    from systhink.web.pages import read_snapshot


def check(data: bytes) -> None:
    seen("import", data)
    try:
        snapshot = read_snapshot(data)
        verify(snapshot)
    except RuleViolationError:
        return
    ids = {problem.id for problem in snapshot.problems}
    if any(event.problem_id not in ids for event in snapshot.events):
        raise AssertionError("lọt sự kiện mồ côi")
    if sum(change.running for change in snapshot.interventions) > 3:
        raise AssertionError("lọt quá nhiều thay đổi đang chạy")
    for problem_id in ids:
        # File hợp lệ thì trang bản đồ phải mở được.
        system = snapshot.map_of(problem_id)
        lay_out(system, read_map(system).loops)


if __name__ == "__main__":
    atheris.Setup(sys.argv, check)
    atheris.Fuzz()
