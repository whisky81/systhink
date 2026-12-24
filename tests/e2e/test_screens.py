"""Mọi trạng thái của mọi trang đều phải vừa màn hình và đọc được.

Chạy thành một lớp riêng của gate (screens), chia cho nhiều tiến trình, vì phải nhìn vài nghìn lần:
chín ngôn ngữ, năm cỡ màn hình, hai mươi mốt bộ màu.
"""

import os
from collections.abc import Callable, Iterator
from itertools import islice
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page

from systhink.domain.language import CODES, SPOKEN
from systhink.domain.note import LESSONS
from tests.e2e.steps import SPILLS
from tests.e2e.walk import everything
from tests.support import Site

HERE = Path(__file__).parent
FITS = (HERE / "fits.js").read_text(encoding="utf-8")
READABLE = (HERE / "readable.js").read_text(encoding="utf-8")
PLAYS = (HERE / "plays.js").read_text(encoding="utf-8").replace("SPILLS", SPILLS)
# Mỗi ngôn ngữ một phần, và một phần thử mọi bộ màu.
PARTS = (*CODES, "colours")
# Điện thoại cũ, điện thoại mới, máy tính bảng, laptop, màn hình lớn.
WIDTHS = (320, 390, 640, 1024, 1440)
LOOKS = ("sky", "paper", "graphite", "forest", "sea", "lavender", "sakura", "sunset")
# Màu nền và màu nút khó chiều nhất mà người ta có thể tự chọn.
HARSH = [
    ("#ff5577", "#222222"),
    ("#7a1fa2", "#00e5ff"),
    ("#0b3d2e", "#ffcc00"),
    ("#ffffff", "#000000"),
    ("#6b8e23", "#ff00ff"),
]
CHOICES = [{"look": look, "mode": mode} for look in LOOKS for mode in ("light", "dark")]
CHOICES += [{"look": "own", "page": page, "go": go} for page, go in HARSH]
type Visit = Callable[..., Page]


def chosen(which: str) -> tuple[str, ...]:
    """gate.sh chia việc cho nhiều tiến trình: "2/4" là phần thứ hai trong bốn phần."""
    if which in PARTS:
        return (which,)
    number, total = map(int, which.split("/"))
    return PARTS[number - 1 :: total]


@pytest.fixture
def visit(browser: Browser, address: str, part: str) -> Iterator[Visit]:
    contexts, code = [], part if part in CODES else "vi"

    def open_app(*, foreign: bool = False) -> Page:
        """foreign: trình duyệt thích một ngôn ngữ khác ngôn ngữ của nơi người đó đang ở."""
        wanted = code if not foreign else "en" if code == "ko" else "ko"
        country = next(place for place, codes in SPOKEN.items() if codes[0] == code)
        context = browser.new_context(
            base_url=address,
            locale=wanted,
            reduced_motion="reduce",
            viewport={"width": 1280, "height": 900},
            extra_http_headers={"x-country": country} if foreign else {},
        )
        if not foreign:
            context.add_cookies([{"name": "systhink_language", "value": code, "url": address}])
        contexts.append(context)
        page = context.new_page()
        page.set_default_timeout(10_000)
        return page

    yield open_app
    for context in contexts:
        context.close()


def fits(name: str, page: Page) -> list[str]:
    wrong = []
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        wrong += [f"{name}, rộng {width}: {found}" for found in page.evaluate(FITS)]
    page.set_viewport_size({"width": 1280, "height": 900})
    return wrong


def is_readable(name: str, page: Page) -> list[str]:
    wrong = []
    for choice in CHOICES:
        page.evaluate("(choice) => theme.save(choice)", choice)
        chosen_look = " ".join(choice.values())
        wrong += [f"{name}, màu {chosen_look}: {found}" for found in page.evaluate(READABLE)]
    page.evaluate("() => localStorage.clear()")
    return wrong


def lessons(page: Page) -> Iterator[str]:
    for number in LESSONS:
        page.goto(f"/lessons/{number}")
        yield from fits(f"bài {number}", page)
        page.set_viewport_size({"width": 320, "height": 900})
        yield from (f"bài {number}, {found}" for found in page.evaluate(PLAYS))


def mistakes(visit: Visit, site: Site, part: str) -> Iterator[str]:
    look = fits if part in CODES else is_readable
    for name, page in everything(visit, site):
        yield from look(name, page)
    if part in CODES:
        yield from lessons(visit())


@pytest.mark.parametrize("part", chosen(os.environ.get("SYSTHINK_SCREENS", "1/1")))
def test_every_screen_looks_right(visit: Visit, site: Site, part: str) -> None:
    # Thấy đủ nhiều chỗ sai thì dừng, khỏi soi tiếp vài phút nữa mới báo.
    wrong = list(islice(mistakes(visit, site, part), 40))
    assert not wrong, "\n".join(wrong)
