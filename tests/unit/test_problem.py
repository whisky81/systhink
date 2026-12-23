from datetime import UTC, datetime

import pytest

from systhink.domain.problem import Problem, new_problem

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def test_new_problem_cleans_title() -> None:
    assert new_problem("p1", " Hết  tiền ", NOW) == Problem("p1", "Hết tiền", NOW)


def test_new_problem_requires_timezone() -> None:
    with pytest.raises(ValueError, match=r"^Thời điểm phải có múi giờ\.$"):
        new_problem("p1", "Hết tiền", NOW.replace(tzinfo=None))
