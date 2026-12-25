"""Việc nên làm tiếp với một vấn đề.

Người mới chỉ cần nhìn đúng một việc này, không phải thuộc cả quy trình.
"""

from collections.abc import Sequence
from datetime import date
from enum import StrEnum

from systhink.domain.intervention import Intervention, Outcome
from systhink.domain.pattern import Event
from systhink.domain.problem import Problem


class Step(StrEnum):
    LOOK = "look"  # điền chuyện xảy ra ngay trước đó (bài 01)
    DRAW = "draw"  # vẽ hệ thống tạo ra nó (bài 16)
    TRY = "try"  # chọn một thay đổi (bài 17)
    KEEP = "keep"  # đang thử, chưa tới hẹn (bài 06)
    JUDGE = "judge"  # tới hẹn chấm
    WORKED = "worked"  # thay đổi gần nhất có tác dụng, và chuyện chưa quay lại
    REST = "rest"  # đã đóng


def came_back(last: Intervention, last_seen: date | None) -> bool:
    """Thay đổi gần nhất chưa giải được chuyện: nó không có tác dụng, hoặc sau ngày chấm chuyện lại
    xảy ra."""
    if last.outcome is not Outcome.WORKED:
        return True
    return last_seen is not None and last_seen > last.review_on


def next_step(  # noqa: PLR0913
    problem: Problem,
    events: Sequence[Event],
    changes: Sequence[Intervention],
    *,
    drawn: bool,
    today: date,
    last_seen: date | None,
) -> Step:
    """drawn: hệ thống đã có ít nhất một mũi tên. last_seen: ngày gần nhất chuyện đó xảy ra."""
    if problem.closed_at is not None:
        return Step.REST
    running = next((change for change in changes if change.running), None)
    if running is not None:
        return Step.JUDGE if today >= running.review_on else Step.KEEP
    if changes:
        # Đã thử một lần, dù dở dang, thì không quay lại hỏi những câu đã bỏ qua nữa.
        return Step.TRY if came_back(changes[-1], last_seen) else Step.WORKED
    if drawn:
        # Không nhớ gì mà vẫn vẽ được thì đi tiếp.
        return Step.TRY
    if events and not any(event.just_before.strip() for event in events):
        return Step.LOOK
    return Step.DRAW
