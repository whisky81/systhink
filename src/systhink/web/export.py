"""Bản Markdown để đọc và lưu trữ. Muốn nhập lại thì dùng bản JSON."""

from datetime import tzinfo

from systhink.domain.intervention import Intervention
from systhink.domain.note import LESSONS
from systhink.domain.snapshot import Snapshot
from systhink.web.names import LEVELS, OUTCOMES
from systhink.words import day, say


def to_markdown(data: Snapshot, zone: tzinfo) -> str:
    lines = ["# systhink", ""]
    for problem in data.problems:
        state = say("đã đóng") if problem.closed_at else say("đang mở")
        lines += [f"## {problem.title} ({state})", ""]
        if problem.purpose:
            lines += [f"{say('Mục đích')}: {problem.purpose}", ""]
        for event in data.events:
            if event.problem_id == problem.id:
                moment = event.occurred_at.astimezone(zone)
                lines.append(f"- {day(moment)} {moment:%H:%M}: {event.what or '…'}")
                if event.just_before:
                    lines.append(f"  - {say('Ngay trước đó')}: {event.just_before}")
        for change in data.interventions:
            if change.problem_id == problem.id:
                done = sum(c.done for c in data.check_ins if c.intervention_id == change.id)
                lines += _change(change, done)
        lines.append("")
    titles = {problem.id: problem.title for problem in data.problems}
    if data.notes:
        lines += [f"## {say('Ghi chú')}", ""]
    for note in data.notes:
        lesson = note.lesson
        about = [
            *([say("Bài {n}: {name}", n=lesson, name=say(LESSONS[lesson]))] if lesson else []),
            *([titles[note.problem_id]] if note.problem_id else []),
        ]
        heading = ", ".join([day(note.created_at.astimezone(zone)), *about])
        lines += [f"### {heading}", "", note.body, ""]
    return "\n".join(lines)


def _change(change: Intervention, done: int) -> list[str]:
    result = say(OUTCOMES[change.outcome]) if change.outcome else say("đang chạy")
    span = f"{day(change.started_on)} → {day(change.review_on)}"
    lines = [
        f"- {say('Thay đổi')}: {change.action}",
        f"  - {say(LEVELS[change.level][0])}, {span}, {say('{n} ngày', n=done)}, {result}",
    ]
    if change.learned:
        lines.append(f"  - {say('Học được')}: {change.learned}")
    return lines
