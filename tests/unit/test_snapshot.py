from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

import pytest

from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import CheckIn, Intervention, Level, Outcome
from systhink.domain.note import Note, Pin
from systhink.domain.pattern import Event
from systhink.domain.problem import Problem
from systhink.domain.quick_fix import QuickFixUse
from systhink.domain.snapshot import Snapshot, times_of, verify
from systhink.domain.system_map import MapLink, MapNode, Relation

T1, T2, T3, T4, T5 = (datetime(2026, 1, day, tzinfo=UTC) for day in range(1, 6))
DAY, LATER = date(2026, 1, 1), date(2026, 1, 9)
PROBLEM = Problem("p1", "Hết tiền", T1)
CHANGE = Intervention("i1", "p1", Level.HABIT, DAY, LATER)
GOOD = Snapshot(
    problems=(PROBLEM, Problem("p2", "Ngủ muộn", T1, closed_at=T2)),
    events=(Event("e1", "p1", T3),),
    interventions=(CHANGE, Intervention("i2", "p2", Level.RULE, DAY, LATER, Outcome.WORKED)),
    check_ins=(CheckIn("c1", "i1", DAY, True), CheckIn("c2", "i1", LATER, False)),
    quick_fix_uses=(QuickFixUse("q1", "p1", DAY, 5),),
    notes=(Note("n1", "a", T4, T5, 6, "p1", "i1"), Note("n2", "b", T4, T5)),
)


def test_good_snapshot_passes() -> None:
    verify(GOOD)
    verify(Snapshot())
    assert times_of(GOOD) == (T1, T1, T2, T3, T4, T5, T4, T5)


def running(number: int, problem: str) -> Intervention:
    return replace(CHANGE, id=f"r{number}", problem_id=problem)


NODE, OTHER = MapNode("m1", "p1", "Lương"), MapNode("m2", "p1", "Tiết kiệm", stock=True)
ARROW = MapLink("l1", "p1", "m1", "m2", Relation.MORE)
PIN = Pin("g1", "n1", "m1")


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"problems": (*GOOD.problems, PROBLEM)}, "Có hai thứ trùng mã p1."),
        ({"interventions": (CHANGE, CHANGE)}, "Có hai thứ trùng mã i1."),
        ({"events": GOOD.events * 2}, "Có hai thứ trùng mã e1."),
        ({"check_ins": GOOD.check_ins * 2}, "Có hai thứ trùng mã c1."),
        ({"quick_fix_uses": GOOD.quick_fix_uses * 2}, "Có hai thứ trùng mã q1."),
        ({"notes": GOOD.notes * 2}, "Có hai thứ trùng mã n1."),
        ({"events": (Event("a/b", "p1", T1),)}, "Có mã không hợp lệ."),
        ({"events": (Event("", "p1", T1),)}, "Có mã không hợp lệ."),
        ({"events": (Event("e" * 37, "p1", T1),)}, "Có mã không hợp lệ."),
        ({"events": (Event("e1", "zz", T1),)}, "e1 trỏ tới một thứ không có trong file."),
        (
            {"quick_fix_uses": (QuickFixUse("q1", "zz", DAY),)},
            "q1 trỏ tới một thứ không có trong file.",
        ),
        ({"interventions": (running(1, "zz"),)}, "r1 trỏ tới một thứ không có trong file."),
        (
            {"notes": (Note("n1", "a", T1, T1, None, "zz"),)},
            "n1 trỏ tới một thứ không có trong file.",
        ),
        (
            {"notes": (Note("n1", "a", T1, T1, None, "p1", "zz"),)},
            "n1 trỏ tới một thứ không có trong file.",
        ),
        (
            {"notes": (Note("n1", "a", T1, T1, None, None, "i1"),)},
            "n1 nối với thay đổi của một vấn đề khác.",
        ),
        (
            {"check_ins": (CheckIn("c1", "zz", DAY, True),)},
            "c1 trỏ tới một thứ không có trong file.",
        ),
        (
            {"check_ins": (CheckIn("c1", "i1", DAY, True), CheckIn("c2", "i1", DAY, True))},
            "Có ngày được điểm danh hai lần.",
        ),
        (
            {"check_ins": (CheckIn("c1", "i1", date(2025, 12, 31), True),)},
            "c1 nằm trước ngày bắt đầu.",
        ),
        ({"interventions": (CHANGE, running(1, "p1"))}, "Một vấn đề có hai thay đổi đang chạy."),
        (
            {"interventions": (CHANGE, running(1, "p2"))},
            "Vấn đề đã đóng nhưng còn thay đổi đang chạy.",
        ),
        (
            {"problems": (replace(PROBLEM, title=" x"), GOOD.problems[1])},
            "p1 có tên hoặc chữ không hợp lệ.",
        ),
        (
            {"problems": (replace(PROBLEM, title=""), GOOD.problems[1])},
            "p1 có tên hoặc chữ không hợp lệ.",
        ),
        (
            {"problems": (replace(PROBLEM, purpose="\x00"), GOOD.problems[1])},
            "p1 có tên hoặc chữ không hợp lệ.",
        ),
        *(
            (
                {"events": (replace(GOOD.events[0], **{name: " x"}),)},
                "e1 có tên hoặc chữ không hợp lệ.",
            )
            for name in ("what", "just_before")
        ),
        *(
            (
                {"interventions": (replace(CHANGE, **{name: " x"}), GOOD.interventions[1])},
                "i1 có tên hoặc chữ không hợp lệ.",
            )
            for name in ("action", "when", "easier", "slack", "learned")
        ),
        ({"events": (Event("e1", "p1", datetime(2026, 1, 1)),)}, "Có thời điểm thiếu múi giờ."),  # noqa: DTZ001
        ({"map_nodes": (NODE, NODE)}, "Có hai thứ trùng mã m1."),
        ({"map_nodes": (NODE, OTHER), "map_links": (ARROW, ARROW)}, "Có hai thứ trùng mã l1."),
        (
            {"map_nodes": (replace(NODE, problem_id="zz"),)},
            "m1 trỏ tới một thứ không có trong file.",
        ),
        (
            {"map_nodes": (NODE, OTHER), "map_links": (replace(ARROW, problem_id="zz"),)},
            "l1 trỏ tới một thứ không có trong file.",
        ),
        ({"map_nodes": (replace(NODE, name="x" * 61),)}, "m1 có tên hoặc chữ không hợp lệ."),
        ({"map_nodes": (replace(NODE, name=" x"),)}, "m1 có tên hoặc chữ không hợp lệ."),
        ({"notes": (Note("n1", " x", T1, T1),)}, "n1 có tên hoặc chữ không hợp lệ."),
        ({"notes": (Note("n1", "x", T1, T1, title="a|b"),)}, "n1 có tên hoặc chữ không hợp lệ."),
        (
            {"notes": (Note("n1", "x", T1, T1, title="A"), Note("n2", "x", T1, T1, title="a"))},
            "Có hai ghi chú trùng tên.",
        ),
        ({"map_nodes": (NODE,), "pins": (PIN, PIN)}, "Có hai thứ trùng mã g1."),
        (
            {"map_nodes": (NODE,), "pins": (replace(PIN, note_id="zz"),)},
            "g1 trỏ tới một thứ không có trong file.",
        ),
        (
            {"map_nodes": (NODE,), "pins": (replace(PIN, node_id="zz"),)},
            "g1 trỏ tới một thứ không có trong file.",
        ),
        (
            {"map_nodes": (NODE,), "pins": (PIN, replace(PIN, id="g2"))},
            "Có ghi chú gắn hai lần vào một mục.",
        ),
    ],
)
def test_bad_snapshots(change: dict[str, Any], reason: str) -> None:
    with pytest.raises(RuleViolationError) as error:
        verify(replace(GOOD, **change))
    assert str(error.value) == f"File không dùng được. {reason}"


def test_at_most_three_running() -> None:
    many = tuple(Problem(f"p{n}", "x", T1) for n in range(4))
    all_running = tuple(running(n, f"p{n}") for n in range(4))
    verify(Snapshot(problems=many, interventions=all_running[:3]))
    with pytest.raises(RuleViolationError, match=r"Có hơn 3 thay đổi đang chạy\.$"):
        verify(Snapshot(problems=many, interventions=all_running))


def test_note_rules() -> None:
    with pytest.raises(RuleViolationError, match=r"^Ghi chú không được để trống\.$"):
        Note("n", "", T1, T1)
    with pytest.raises(RuleViolationError, match=r"^Không có bài học này\.$"):
        Note("n", "a", T1, T1, 18)


def test_maps_must_be_valid() -> None:
    verify(replace(GOOD, map_nodes=(NODE, OTHER), map_links=(ARROW,), pins=(PIN,)))
    elsewhere = replace(OTHER, problem_id="p2")
    with pytest.raises(RuleViolationError, match="Mũi tên phải nối hai mục có trong hệ thống này"):
        verify(replace(GOOD, map_nodes=(NODE, elsewhere), map_links=(ARROW,)))
