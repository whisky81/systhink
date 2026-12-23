from fractions import Fraction

import pytest

from systhink.domain.bottleneck import Step, parse_steps
from systhink.domain.errors import RuleViolationError


def test_parse_steps() -> None:
    text = "  Sơ chế: 40 \n\nBếp nướng 15,5\nBày món, 0.25"
    assert parse_steps(text) == (
        Step("Sơ chế", Fraction(40)),
        Step("Bếp nướng", Fraction(31, 2)),
        Step("Bày món", Fraction(1, 4)),
    )
    assert parse_steps(" \n ") == ()


@pytest.mark.parametrize("line", ["Bếp", "15", ": 15", "Bếp -1", "Bếp 1/2", "Bếp ١", "a 1e5"])
def test_unreadable_steps(line: str) -> None:
    with pytest.raises(RuleViolationError) as error:
        parse_steps(line)
    assert str(error.value) == f"Không đọc được “{line}”. Hãy viết như: Bếp nướng 15."


def test_step_limits() -> None:
    assert len(parse_steps("a 1\n" * 50)) == 50
    with pytest.raises(RuleViolationError, match=r"^Tối đa 50 bước\.$"):
        parse_steps("a 1\n" * 51)
    assert parse_steps("a " + "9" * 12)
    with pytest.raises(RuleViolationError, match="Không đọc được"):
        parse_steps("a " + "9" * 13)
    with pytest.raises(RuleViolationError) as error:
        parse_steps("x" * 70)
    assert f"“{'x' * 60}”" in str(error.value)
