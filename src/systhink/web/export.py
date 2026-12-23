"""Bản Markdown để đọc và lưu trữ. Muốn nhập lại thì dùng bản JSON."""

from datetime import tzinfo

from systhink.domain.intervention import Level, Outcome
from systhink.domain.note import LESSONS
from systhink.domain.snapshot import Snapshot

_LEVELS = {
    Level.AMOUNT: "lượng",
    Level.HABIT: "thói quen",
    Level.RULE: "quy tắc",
    Level.PURPOSE: "mục đích",
}
_OUTCOMES = {
    None: "đang chạy",
    Outcome.WORKED: "có tác dụng",
    Outcome.FAILED: "không tác dụng",
    Outcome.ABANDONED: "bỏ giữa chừng",
}


def to_markdown(data: Snapshot, zone: tzinfo) -> str:
    lines = ["# systhink", ""]
    for problem in data.problems:
        state = "đã đóng" if problem.closed_at else "đang mở"
        lines += [f"## {problem.title} ({state})", ""]
        if problem.purpose:
            lines += [f"Mục đích: {problem.purpose}", ""]
        for event in data.events:
            if event.problem_id == problem.id:
                before = f" Ngay trước đó: {event.just_before}" if event.just_before else ""
                moment = f"{event.occurred_at.astimezone(zone):%d/%m/%Y %H:%M}"
                lines.append(f"- {moment}: {event.what or 'xảy ra'}.{before}")
        for change in data.interventions:
            if change.problem_id == problem.id:
                done = sum(c.done for c in data.check_ins if c.intervention_id == change.id)
                learned = f" Học được: {change.learned}" if change.learned else ""
                lines.append(
                    f"- Thay đổi ở cấp {_LEVELS[change.level]}, từ {change.started_on:%d/%m/%Y} "
                    f"tới {change.review_on:%d/%m/%Y}: {change.action}. "
                    f"Làm {done} ngày, {_OUTCOMES[change.outcome]}.{learned}"
                )
        lines.append("")
    titles = {problem.id: problem.title for problem in data.problems}
    if data.notes:
        lines += ["## Ghi chú", ""]
    for note in data.notes:
        about = [
            *([f"Bài {note.lesson}: {LESSONS[note.lesson]}"] if note.lesson else []),
            *([titles[note.problem_id]] if note.problem_id else []),
        ]
        heading = f"{note.created_at.astimezone(zone):%d/%m/%Y}"
        lines += [f"### {', '.join([heading, *about])}", "", note.body, ""]
    return "\n".join(lines)
