from datetime import UTC, datetime, timedelta

from hypothesis import given
from hypothesis import strategies as st

from systhink.domain.retention import DAYS, MONTHS, worth_keeping

NOON = datetime(2026, 12, 31, 12, tzinfo=UTC)
TIMES = st.sets(st.integers(0, 24 * 900).map(lambda hours: NOON - timedelta(hours=hours)))


def test_two_years_of_daily_backups() -> None:
    kept = sorted(worth_keeping({NOON - timedelta(days=day) for day in range(730)}), reverse=True)
    assert kept[:DAYS] == [NOON - timedelta(days=day) for day in range(DAYS)]
    # Tháng 12 đã có trong phần theo ngày, còn lại là ngày cuối của 11 tháng trước đó.
    assert [f"{moment:%d/%m}" for moment in kept[DAYS:]] == [
        "30/11", "31/10", "30/09", "31/08", "31/07", "30/06",
        "31/05", "30/04", "31/03", "28/02", "31/01",
    ]  # fmt: skip


def test_same_day_keeps_the_newest() -> None:
    assert worth_keeping({NOON, NOON - timedelta(hours=1)}) == {NOON}


@given(TIMES)
def test_newest_survives_and_nothing_is_invented(taken: set[datetime]) -> None:
    kept = worth_keeping(taken)
    assert kept <= taken
    assert len(kept) <= DAYS + MONTHS
    assert not taken or max(taken) in kept
    assert worth_keeping(kept) == kept
