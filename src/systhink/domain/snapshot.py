"""Toàn bộ dữ liệu ở một thời điểm, dùng để xuất và nhập."""

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import MAX_ACTIVE, CheckIn, Intervention
from systhink.domain.note import Note
from systhink.domain.pattern import Event
from systhink.domain.problem import Problem
from systhink.domain.quick_fix import QuickFixUse
from systhink.domain.text import InvalidTitleError, clean_text, clean_title

ID_PATTERN = re.compile(r"[A-Za-z0-9-]{1,36}")


@dataclass(frozen=True, slots=True)
class Snapshot:
    problems: tuple[Problem, ...] = ()
    events: tuple[Event, ...] = ()
    interventions: tuple[Intervention, ...] = ()
    check_ins: tuple[CheckIn, ...] = ()
    quick_fix_uses: tuple[QuickFixUse, ...] = ()
    notes: tuple[Note, ...] = ()


def verify(snapshot: Snapshot) -> None:
    """File nhập vào phải là thứ mà app có thể đã tự tạo ra."""
    problems = _by_id("vấn đề", snapshot.problems)
    interventions = _by_id("thay đổi", snapshot.interventions)
    _by_id("sự kiện", snapshot.events)
    _by_id("lần điểm danh", snapshot.check_ins)
    _by_id("lần sửa nhanh", snapshot.quick_fix_uses)
    _by_id("ghi chú", snapshot.notes)

    children: tuple[Event | Intervention | QuickFixUse, ...] = (
        *snapshot.events,
        *snapshot.interventions,
        *snapshot.quick_fix_uses,
    )
    for child in children:
        _require(child.problem_id in problems, f"{child.id} trỏ tới một vấn đề không có.")
    for note in snapshot.notes:
        _require(note.problem_id in {None, *problems}, f"{note.id} trỏ tới một vấn đề không có.")
        _require(
            note.intervention_id in {None, *interventions},
            f"{note.id} trỏ tới một thay đổi không có.",
        )
        _require(
            note.intervention_id is None
            or interventions[note.intervention_id].problem_id == note.problem_id,
            f"{note.id} nối với thay đổi của một vấn đề khác.",
        )

    days = Counter((c.intervention_id, c.day) for c in snapshot.check_ins)
    _require(all(n == 1 for n in days.values()), "Có ngày được điểm danh hai lần.")
    for check in snapshot.check_ins:
        owner = interventions.get(check.intervention_id)
        _require(owner is not None, f"{check.id} trỏ tới một thay đổi không có.")
        _require(
            owner is not None and check.day >= owner.started_on,
            f"{check.id} nằm trước ngày bắt đầu.",
        )

    running = Counter(i.problem_id for i in snapshot.interventions if i.running)
    _require(running.total() <= MAX_ACTIVE, f"Có hơn {MAX_ACTIVE} thay đổi đang chạy.")
    _require(all(n == 1 for n in running.values()), "Một vấn đề có hai thay đổi đang chạy.")
    _require(
        all(problems[id_].closed_at is None for id_ in running),
        "Vấn đề đã đóng nhưng còn thay đổi đang chạy.",
    )
    _require(all(t.tzinfo is not None for t in times_of(snapshot)), "Có thời điểm thiếu múi giờ.")
    _verify_text(snapshot)


def _verify_text(snapshot: Snapshot) -> None:
    for problem in snapshot.problems:
        _require(_is_clean_title(problem.title), f"{problem.id} có tên không hợp lệ.")
    long_texts = [
        *((p.id, p.purpose) for p in snapshot.problems),
        *((e.id, text) for e in snapshot.events for text in (e.what, e.just_before)),
        *(
            (i.id, text)
            for i in snapshot.interventions
            for text in (i.action, i.when, i.easier, i.slack, i.learned)
        ),
        *((n.id, n.body) for n in snapshot.notes),
    ]
    for owner, text in long_texts:
        _require(clean_text(text) == text, f"{owner} có chữ chứa ký tự không hợp lệ.")


def _is_clean_title(title: str) -> bool:
    try:
        return clean_title(title) == title
    except InvalidTitleError:
        return False


def _by_id[T: (Problem, Event, Intervention, CheckIn, QuickFixUse, Note)](
    kind: str, items: Iterable[T]
) -> Mapping[str, T]:
    found: dict[str, T] = {}
    for item in items:
        _require(ID_PATTERN.fullmatch(item.id) is not None, f"Mã {kind} không hợp lệ.")
        _require(item.id not in found, f"Trùng mã {kind}: {item.id}.")
        found[item.id] = item
    return found


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuleViolationError(f"File không dùng được. {message}")


def times_of(snapshot: Snapshot) -> tuple[datetime, ...]:
    closed = (p.closed_at for p in snapshot.problems if p.closed_at is not None)
    return (
        *(p.created_at for p in snapshot.problems),
        *closed,
        *(e.occurred_at for e in snapshot.events),
        *(t for n in snapshot.notes for t in (n.created_at, n.updated_at)),
    )
