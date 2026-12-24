"""Chữ hiện cho người dùng. Câu gốc viết bằng tiếng Việt, ngay tại chỗ dùng nó.

Mỗi ngôn ngữ khác có một file JSON cạnh file này: câu gốc, rồi câu dịch. Câu dịch là một chuỗi, hoặc
[một, nhiều] nếu ngôn ngữ đó có số nhiều. Chữ của JavaScript nằm ở web/static/words, cùng cách ghi.
scripts/words.py kiểm tra không thiếu và không thừa câu nào.
"""

import json
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime
from functools import cache
from pathlib import Path

from systhink.domain.errors import SpokenError
from systhink.domain.language import HOME

type Book = Mapping[str, str | list[str]]


@dataclass(frozen=True, slots=True)
class Language:
    # Tên do chính người nói ngôn ngữ đó gọi, để họ nhận ra dù trang đang là tiếng khác.
    name: str
    # Thuộc tính lang của trang. Tiếng Trung phải nói rõ là chữ giản thể.
    tag: str
    thousands: str
    decimal: str
    day: str
    moment: str


LANGUAGES = {
    "vi": Language("Tiếng Việt", "vi", ".", ",", "%d/%m/%Y", "%H:%M, %d/%m/%Y"),
    "en": Language("English", "en", ",", ".", "%d %b %Y", "%d %b %Y, %H:%M"),
    "zh": Language("中文", "zh-Hans", ",", ".", "%Y/%m/%d", "%Y/%m/%d %H:%M"),
    "de": Language("Deutsch", "de", ".", ",", "%d.%m.%Y", "%d.%m.%Y, %H:%M"),
    "es": Language("Español", "es", ".", ",", "%d/%m/%Y", "%d/%m/%Y, %H:%M"),
    "fr": Language("Français", "fr", "\u202f", ",", "%d/%m/%Y", "%d/%m/%Y, %H:%M"),
    "pt": Language("Português", "pt", ".", ",", "%d/%m/%Y", "%d/%m/%Y, %H:%M"),
    "ja": Language("日本語", "ja", ",", ".", "%Y/%m/%d", "%Y/%m/%d %H:%M"),
    "ko": Language("한국어", "ko", ",", ".", "%Y.%m.%d", "%Y.%m.%d %H:%M"),
}

_language: ContextVar[str] = ContextVar("systhink_language", default=HOME)


def language() -> str:
    return _language.get()


@contextmanager
def speaking(code: str) -> Iterator[None]:
    token = _language.set(code)
    try:
        yield
    finally:
        _language.reset(token)


@cache
def book(code: str) -> Book:
    if code == HOME:
        return {}
    found: Book = json.loads((Path(__file__).parent / f"{code}.json").read_text("utf-8"))
    return found


def _single(count: object) -> bool:
    """Tiếng Pháp và tiếng Bồ Đào Nha coi 0 là số ít."""
    if language() in {"fr", "pt"}:
        return count in {0, 1}
    return count == 1


def sentence(message: str, values: Mapping[str, object]) -> str:
    """Câu đã dịch, còn nguyên chỗ trống. Số nhiều theo giá trị tên là n."""
    found = book(language()).get(message, message)
    if isinstance(found, str):
        return found
    return found[0] if _single(values.get("n")) else found[1]


def number(amount: float, digits: int | None = None) -> str:
    """Dấu ngăn hàng nghìn và dấu thập phân của từng ngôn ngữ."""
    style = LANGUAGES[language()]
    signs = str.maketrans({",": style.thousands, ".": style.decimal, "-": "−"})
    if digits is not None:
        text = f"{amount:,.{digits}f}"
    else:
        text = f"{amount:,}" if isinstance(amount, int) else f"{amount:,g}"
    return text.translate(signs)


def day(moment: date) -> str:
    return f"{moment:{LANGUAGES[language()].day}}"


def moment(when: datetime) -> str:
    """Giờ và ngày, theo thứ tự quen thuộc của ngôn ngữ đó."""
    return f"{when:{LANGUAGES[language()].moment}}"


def local(value: object) -> object:
    match value:
        case int() | float():
            return number(value)
        case date():
            return day(value)
        case SpokenError():
            return tell(value)
        case _:
            return value


def say(message: str, /, **values: object) -> str:
    """Dịch câu, rồi điền giá trị vào các chỗ trống dạng {tên}."""
    text = sentence(message, values)
    return text.format(**{name: local(value) for name, value in values.items()}) if values else text


def tell(error: SpokenError) -> str:
    return say(error.message, **error.values)
