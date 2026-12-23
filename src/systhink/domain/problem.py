from dataclasses import dataclass
from datetime import datetime

from systhink.domain.text import clean_title


@dataclass(frozen=True, slots=True)
class Problem:
    """Một vấn đề cứ quay lại mà người dùng muốn hiểu."""

    id: str
    title: str
    created_at: datetime


def new_problem(problem_id: str, raw_title: str, now: datetime) -> Problem:
    if now.tzinfo is None:
        raise ValueError("Thời điểm phải có múi giờ.")
    return Problem(id=problem_id, title=clean_title(raw_title), created_at=now)
