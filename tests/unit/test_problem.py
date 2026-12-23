from datetime import UTC, date, datetime

import pytest

from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import Intervention, Level, Outcome
from systhink.domain.pattern import Event
from systhink.domain.problem import Problem, close, new_problem

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def test_new_problem_cleans_title() -> None:
    assert new_problem("p1", " Hết  tiền ", NOW) == Problem("p1", "Hết tiền", NOW)


def test_new_problem_requires_timezone() -> None:
    with pytest.raises(ValueError, match=r"^Thời điểm phải có múi giờ\.$"):
        new_problem("p1", "Hết tiền", NOW.replace(tzinfo=None))


def test_close() -> None:
    problem = new_problem("p1", "x", NOW)
    closed = close(problem, [Event("e1", "p1", NOW)], [], NOW)
    assert closed == Problem("p1", "x", NOW, closed_at=NOW)
    with pytest.raises(RuleViolationError, match=r"^Vấn đề này đã đóng rồi\.$"):
        close(closed, [], [], NOW)


def test_repeated_problem_needs_an_explanation_before_closing() -> None:
    events = [Event("e1", "p1", NOW, just_before="y"), Event("e2", "p1", NOW)]
    with pytest.raises(RuleViolationError, match=r"^Vấn đề này đã lặp lại\."):
        close(new_problem("p1", "x", NOW), events, [], NOW)


def test_running_change_blocks_closing() -> None:
    days = date(2026, 1, 1), date(2026, 1, 2)
    running = Intervention("i", "p1", Level.HABIT, *days)
    done = Intervention("j", "p1", Level.HABIT, *days, Outcome.WORKED)
    problem = new_problem("p1", "x", NOW)
    with pytest.raises(RuleViolationError, match=r"^Còn một thay đổi đang chạy\."):
        close(problem, [], [done, running], NOW)
    assert close(problem, [], [done], NOW).closed_at == NOW
