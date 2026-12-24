"""Chín ngôn ngữ trong trình duyệt thật. Chạy sau cùng, vì mỗi ngôn ngữ tạo thêm ví dụ của mình."""

import re
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page, expect

from systhink.domain.language import CODES
from systhink.domain.note import LESSONS
from systhink.words import LANGUAGES, say, speaking
from tests.e2e.steps import SPILLS

HERE = Path(__file__).parent
FITS = (HERE / "fits.js").read_text(encoding="utf-8")
PLAYS = (HERE / "plays.js").read_text(encoding="utf-8").replace("SPILLS", SPILLS)
FOREIGN = [code for code in CODES if code != "vi"]
PAGES = ["/", "/systems", "/notes", "/notes/new", "/notes/graph", "/data", "/lessons", "/simulate"]


@pytest.fixture
def page(page: Page) -> Page:
    page.set_viewport_size({"width": 320, "height": 800})
    return page


def test_change_language_by_hand(page: Page) -> None:
    page.goto("/lessons/3")
    page.get_by_role("button", name="Ngôn ngữ").click()
    page.get_by_role("button", name="English").click()
    # Vẫn ở bài đang đọc, và chữ do JavaScript viết cũng đổi theo.
    expect(page).to_have_url(re.compile("/lessons/3$"))
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(page.locator("h1")).to_have_text("3. Stocks and flows")
    with speaking("en"):
        expect(page.get_by_role("link", name=say("Bài học"), exact=True)).to_be_visible()
    page.goto("/")
    expect(page.get_by_label("What keeps happening to you?")).to_be_visible()
    page.get_by_role("button", name="Language").click()
    page.get_by_role("button", name="Tiếng Việt").click()
    expect(page.locator("html")).to_have_attribute("lang", "vi")


@pytest.mark.parametrize("code", FOREIGN)
def test_the_browser_language_is_used_when_the_country_is_unknown(
    browser: Browser, base_url: str, code: str
) -> None:
    context = browser.new_context(locale=code, base_url=base_url)
    page = context.new_page()
    page.goto("/lessons/4")
    expect(page.locator("html")).to_have_attribute("lang", LANGUAGES[code].tag)
    # Hình kéo thử được tải bản dịch riêng của nó.
    expect(page.locator("lesson-toy output")).not_to_be_empty()
    assert not re.search(
        "[ăđơưạảấầẩậắằặẹẻẽếềểệỉịọỏốồổộớờởợụủứừửựỳỷỹ]", page.locator("main").inner_text()
    )
    context.close()


@pytest.mark.parametrize("code", FOREIGN)
def test_every_language_fits_a_small_phone(page: Page, base_url: str, code: str) -> None:
    page.context.add_cookies([{"name": "systhink_language", "value": code, "url": base_url}])
    example = page.request.post("/example").url
    wrong: list[str] = []
    for path in (*PAGES, example, f"{example}/map"):
        page.goto(path)
        wrong += [f"{path}: {found}" for found in page.evaluate(FITS)]
    for number in LESSONS:
        page.goto(f"/lessons/{number}")
        wrong += [f"bài {number}: {found}" for found in page.evaluate(FITS)]
        wrong += [f"bài {number}, {found}" for found in page.evaluate(PLAYS)]
    assert wrong == []
