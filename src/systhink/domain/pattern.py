"""Những lần chuyện đó xảy ra, và so chúng trước với sau một thay đổi (bài 01, 17)."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime, timedelta

# Ghi được ít ngày hơn thế trước khi thử thì so sánh dễ làm người ta hiểu nhầm.
ENOUGH_DAYS = 7


@dataclass(frozen=True, slots=True)
class Event:
    id: str
    problem_id: str
    occurred_at: datetime
    what: str = ""
    just_before: str = ""


@dataclass(frozen=True, slots=True)
class Spell:
    """Một quãng thời gian, và số lần chuyện đó xảy ra trong quãng ấy."""

    days: int
    times: int


def before_and_since(
    seen: Collection[date], known_from: date, started_on: date, today: date
) -> tuple[Spell | None, Spell]:
    """seen: ngày của từng lần xảy ra. known_from: từ ngày nào thì có ghi.

    Quãng trước dài tối đa bằng quãng sau, để hai con số so được với nhau. Ngày bắt đầu thử tính vào
    quãng trước, vì người ta thường thử ngay sau khi chuyện vừa xảy ra.
    """
    length = (today - started_on).days
    since = Spell(length, sum(started_on < day <= today for day in seen))
    first = max(known_from, started_on - timedelta(days=length))
    days = (started_on - first).days
    if days == 0 or days < min(ENOUGH_DAYS, length):
        return None, since
    return Spell(days, sum(first < day <= started_on for day in seen)), since
