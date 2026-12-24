"""Toàn bộ dữ liệu ở một thời điểm, dùng để xuất và nhập."""

import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import MAX_ACTIVE, CheckIn, Intervention
from systhink.domain.note import Note, Pin
from systhink.domain.pattern import Event
from systhink.domain.problem import Problem
from systhink.domain.quick_fix import QuickFixUse
from systhink.domain.system_map import MapLink, MapNode, SystemMap, clean_name
from systhink.domain.text import InvalidTitleError, clean_text, clean_title
from systhink.domain.wiki import clean_note_title, key

ID_PATTERN = re.compile(r"[A-Za-z0-9-]{1,36}")
NOWHERE = "{id} trỏ tới một thứ không có trong file."
UNCLEAN = "{id} có tên hoặc chữ không hợp lệ."


@dataclass(frozen=True, slots=True)
class Snapshot:
    problems: tuple[Problem, ...] = ()
    events: tuple[Event, ...] = ()
    interventions: tuple[Intervention, ...] = ()
    check_ins: tuple[CheckIn, ...] = ()
    quick_fix_uses: tuple[QuickFixUse, ...] = ()
    notes: tuple[Note, ...] = ()
    map_nodes: tuple[MapNode, ...] = ()
    map_links: tuple[MapLink, ...] = ()
    pins: tuple[Pin, ...] = ()

    def map_of(self, problem_id: str) -> SystemMap:
        return SystemMap(
            tuple(node for node in self.map_nodes if node.problem_id == problem_id),
            tuple(link for link in self.map_links if link.problem_id == problem_id),
        )


def verify(snapshot: Snapshot) -> None:
    """File nhập vào phải là thứ mà app có thể đã tự tạo ra."""
    problems = _by_id(snapshot.problems)
    interventions = _by_id(snapshot.interventions)
    _by_id(snapshot.events)
    _by_id(snapshot.check_ins)
    _by_id(snapshot.quick_fix_uses)
    notes = _by_id(snapshot.notes)
    nodes = _by_id(snapshot.map_nodes)
    _by_id(snapshot.map_links)
    _by_id(snapshot.pins)

    children: tuple[Event | Intervention | QuickFixUse | MapNode | MapLink, ...] = (
        *snapshot.events,
        *snapshot.interventions,
        *snapshot.quick_fix_uses,
        *snapshot.map_nodes,
        *snapshot.map_links,
    )
    for child in children:
        _require(child.problem_id in problems, NOWHERE, id=child.id)
    for note in snapshot.notes:
        _require(note.problem_id in {None, *problems}, NOWHERE, id=note.id)
        _require(note.intervention_id in {None, *interventions}, NOWHERE, id=note.id)
        _require(
            note.intervention_id is None
            or interventions[note.intervention_id].problem_id == note.problem_id,
            "{id} nối với thay đổi của một vấn đề khác.",
            id=note.id,
        )

    for pin in snapshot.pins:
        _require(pin.note_id in notes, NOWHERE, id=pin.id)
        _require(pin.node_id in nodes, NOWHERE, id=pin.id)
    pairs = Counter((pin.note_id, pin.node_id) for pin in snapshot.pins)
    _require(all(n == 1 for n in pairs.values()), "Có ghi chú gắn hai lần vào một mục.")

    days = Counter((c.intervention_id, c.day) for c in snapshot.check_ins)
    _require(all(n == 1 for n in days.values()), "Có ngày được điểm danh hai lần.")
    for check in snapshot.check_ins:
        owner = interventions.get(check.intervention_id)
        _require(owner is not None, NOWHERE, id=check.id)
        _require(
            owner is not None and check.day >= owner.started_on,
            "{id} nằm trước ngày bắt đầu.",
            id=check.id,
        )

    running = Counter(i.problem_id for i in snapshot.interventions if i.running)
    _require(running.total() <= MAX_ACTIVE, "Có hơn {n} thay đổi đang chạy.", n=MAX_ACTIVE)
    _require(all(n == 1 for n in running.values()), "Một vấn đề có hai thay đổi đang chạy.")
    _require(
        all(problems[id_].closed_at is None for id_ in running),
        "Vấn đề đã đóng nhưng còn thay đổi đang chạy.",
    )
    _require(all(t.tzinfo is not None for t in times_of(snapshot)), "Có thời điểm thiếu múi giờ.")
    for id_ in problems:
        # Tạo được bản đồ nghĩa là nó đúng luật.
        snapshot.map_of(id_)
    _verify_text(snapshot)


def _verify_text(snapshot: Snapshot) -> None:
    for problem in snapshot.problems:
        _require(_is_clean(clean_title, problem.title), UNCLEAN, id=problem.id)
    for node in snapshot.map_nodes:
        _require(_is_clean(clean_name, node.name), UNCLEAN, id=node.id)
    for note in snapshot.notes:
        _require(_is_clean(clean_note_title, note.title), UNCLEAN, id=note.id)
    names = Counter(key(note.title) for note in snapshot.notes if note.title)
    _require(all(n == 1 for n in names.values()), "Có hai ghi chú trùng tên.")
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
        _require(clean_text(text) == text, UNCLEAN, id=owner)


def _is_clean(clean: Callable[[str], str], name: str) -> bool:
    try:
        return clean(name) == name
    except (InvalidTitleError, RuleViolationError):
        return False


def _by_id[T: (Problem, Event, Intervention, CheckIn, QuickFixUse, Note, MapNode, MapLink, Pin)](
    items: Iterable[T],
) -> Mapping[str, T]:
    found: dict[str, T] = {}
    for item in items:
        _require(ID_PATTERN.fullmatch(item.id) is not None, "Có mã không hợp lệ.")
        _require(item.id not in found, "Có hai thứ trùng mã {id}.", id=item.id)
        found[item.id] = item
    return found


def _require(condition: bool, message: str, **values: object) -> None:
    if not condition:
        reason = RuleViolationError(message, **values)
        raise RuleViolationError("File không dùng được. {reason}", reason=reason)


def times_of(snapshot: Snapshot) -> tuple[datetime, ...]:
    closed = (p.closed_at for p in snapshot.problems if p.closed_at is not None)
    return (
        *(p.created_at for p in snapshot.problems),
        *closed,
        *(e.occurred_at for e in snapshot.events),
        *(t for n in snapshot.notes for t in (n.created_at, n.updated_at)),
    )
