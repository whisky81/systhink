"""Giữ bản backup nào, bỏ bản nào."""

from collections.abc import Collection
from datetime import date, datetime

DAYS = 14
MONTHS = 12


def worth_keeping(taken: Collection[datetime]) -> set[datetime]:
    """Bản mới nhất của mỗi ngày trong 14 ngày có backup, và của mỗi tháng trong 12 tháng.

    Đếm theo ngày có backup chứ không theo lịch: app tắt cả năm rồi bật lại thì bản cũ vẫn còn.
    """
    newest_first = sorted(taken, reverse=True)
    days: dict[date, datetime] = {}
    months: dict[date, datetime] = {}
    for moment in newest_first:
        days.setdefault(moment.date(), moment)
        months.setdefault(moment.date().replace(day=1), moment)
    return {*list(days.values())[:DAYS], *list(months.values())[:MONTHS]}
