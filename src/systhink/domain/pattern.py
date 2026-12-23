"""R1: từ lần thứ hai thì đừng chỉ sửa, hãy nhìn điều xảy ra ngay trước đó (bài 01)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

PATTERN_FROM = 2


@dataclass(frozen=True, slots=True)
class Event:
    id: str
    problem_id: str
    occurred_at: datetime
    what: str = ""
    just_before: str = ""


@dataclass(frozen=True, slots=True)
class PatternCheck:
    is_pattern: bool
    missing_just_before: tuple[str, ...]

    @property
    def can_close(self) -> bool:
        return not self.missing_just_before


def check_pattern(events: Sequence[Event]) -> PatternCheck:
    if len(events) < PATTERN_FROM:
        return PatternCheck(is_pattern=False, missing_just_before=())
    ordered = sorted(events, key=lambda event: (event.occurred_at, event.id))
    missing = tuple(event.id for event in ordered if not event.just_before.strip())
    return PatternCheck(is_pattern=True, missing_just_before=missing)
