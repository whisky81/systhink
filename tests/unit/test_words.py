"""Số, ngày, số nhiều và câu lồng nhau trong từng ngôn ngữ."""

from datetime import UTC, date, datetime

import pytest

from systhink.domain.errors import RuleViolationError
from systhink.domain.language import CODES
from systhink.words import (
    LANGUAGES,
    book,
    day,
    language,
    moment,
    number,
    say,
    speaking,
    tell,
)

ITEMS = "{n} mục"


def test_every_language_has_a_style_and_a_book() -> None:
    assert tuple(LANGUAGES) == CODES
    assert len({one.name for one in LANGUAGES.values()}) == len(CODES)
    assert book("vi") == {}
    assert all(book(code).keys() == book("en").keys() for code in CODES if code != "vi")


@pytest.mark.parametrize(
    ("code", "big", "small", "written", "at"),
    [
        ("vi", "−1.234.567", "0,5", "24/12/2026", "07:05, 24/12/2026"),
        ("en", "−1,234,567", "0.5", "24 Dec 2026", "24 Dec 2026, 07:05"),
        ("zh", "−1,234,567", "0.5", "2026/12/24", "2026/12/24 07:05"),
        ("de", "−1.234.567", "0,5", "24.12.2026", "24.12.2026, 07:05"),
        ("es", "−1.234.567", "0,5", "24/12/2026", "24/12/2026, 07:05"),
        ("fr", "−1\u202f234\u202f567", "0,5", "24/12/2026", "24/12/2026, 07:05"),
        ("pt", "−1.234.567", "0,5", "24/12/2026", "24/12/2026, 07:05"),
        ("ja", "−1,234,567", "0.5", "2026/12/24", "2026/12/24 07:05"),
        ("ko", "−1,234,567", "0.5", "2026.12.24", "2026.12.24 07:05"),
    ],
)
def test_numbers_and_dates(code: str, big: str, small: str, written: str, at: str) -> None:
    with speaking(code):
        assert number(-1234567) == big
        assert number(0.5) == small
        assert number(2) == "2"
        assert day(date(2026, 12, 24)) == written
        assert moment(datetime(2026, 12, 24, 7, 5, tzinfo=UTC)) == at


def test_a_fixed_number_of_digits() -> None:
    assert number(1234.5, 0) == "1.234"
    assert number(1234.56, 1) == "1.234,6"


@pytest.mark.parametrize(
    ("code", "none", "one", "many"),
    [
        ("en", "0 items", "1 item", "1,200 items"),
        ("de", "0 Elemente", "1 Element", "1.200 Elemente"),
        # Hai ngôn ngữ này coi 0 là số ít.
        ("fr", "0 élément", "1 élément", "1\u202f200 éléments"),
        ("pt", "0 item", "1 item", "1.200 itens"),
        # Không có số nhiều.
        ("ja", "0 項目", "1 項目", "1,200 項目"),
        ("vi", "0 mục", "1 mục", "1.200 mục"),
    ],
)
def test_one_and_many(code: str, none: str, one: str, many: str) -> None:
    with speaking(code):
        assert [say(ITEMS, n=n) for n in (0, 1, 1200)] == [none, one, many]


def test_values_inside_a_sentence_are_spoken_too() -> None:
    inner = RuleViolationError("Một hệ thống có tối đa {n} mục.", n=1000)
    reason = RuleViolationError("File không dùng được. {reason}", reason=inner)
    # Nhật ký và bộ test đọc câu gốc, còn người dùng đọc câu dịch.
    assert str(reason) == "File không dùng được. Một hệ thống có tối đa 1000 mục."
    assert tell(reason) == "File không dùng được. Một hệ thống có tối đa 1.000 mục."
    with speaking("en"):
        assert tell(reason) == "This file cannot be used. A system can have at most 1,000 items."


def test_a_sentence_without_values_keeps_its_braces() -> None:
    assert say("Câu {lạ}") == "Câu {lạ}"


def test_the_language_goes_back_after_an_error() -> None:
    def stumble() -> None:
        with speaking("ja"):
            assert language() == "ja"
            raise RuntimeError

    with pytest.raises(RuntimeError):
        stumble()
    assert language() == "vi"
