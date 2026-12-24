"""Việc nên làm tiếp với một vấn đề.

Người mới chỉ cần nhìn đúng một việc này, không phải thuộc cả quy trình.
"""

from collections.abc import Sequence
from datetime import date
from enum import StrEnum

from systhink.domain.intervention import Intervention
from systhink.domain.pattern import Event
from systhink.domain.problem import Problem


class Step(StrEnum):
    LOOK = "look"  # điền chuyện xảy ra ngay trước đó (bài 01)
    DRAW = "draw"  # vẽ hệ thống tạo ra nó (bài 16)
    TRY = "try"  # chọn một thay đổi (bài 17)
    KEEP = "keep"  # đang thử, chưa tới hẹn (bài 06)
    JUDGE = "judge"  # tới hẹn chấm
    REST = "rest"  # đã đóng


def next_step(
    problem: Problem,
    events: Sequence[Event],
    changes: Sequence[Intervention],
    *,
    drawn: bool,
    today: date,
) -> Step:
    """drawn: hệ thống đã có ít nhất một mũi tên."""
    if problem.closed_at is not None:
        return Step.REST
    running = next((change for change in changes if change.running), None)
    if running is not None:
        return Step.JUDGE if today >= running.review_on else Step.KEEP
    if events and not any(event.just_before.strip() for event in events):
        return Step.LOOK
    return Step.TRY if drawn else Step.DRAW
