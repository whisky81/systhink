"""Chín ngôn ngữ trong trình duyệt thật. Bản dịch có vừa màn hình không thì xem test_screens.py."""

import re

import pytest
from playwright.sync_api import Browser, Page, expect

from systhink.domain.language import CODES
from systhink.words import LANGUAGES, say, speaking

FOREIGN = [code for code in CODES if code != "vi"]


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
    expect(page.locator("#title")).to_have_attribute("placeholder", "e.g. broke before payday")
    page.get_by_role("button", name="Language").click()
    page.get_by_role("button", name="Tiếng Việt").click()
    expect(page.locator("html")).to_have_attribute("lang", "vi")


def test_the_slogan_stays_in_english(page: Page, base_url: str) -> None:
    for code in CODES:
        page.context.add_cookies([{"name": "systhink_language", "value": code, "url": base_url}])
        page.goto("/")
        expect(page.locator("html")).to_have_attribute("lang", LANGUAGES[code].tag)
        expect(page.locator(".motto")).to_have_text("Use systems thinking to win at life")
        expect(page.locator(".motto")).to_have_attribute("lang", "en")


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
    # Hàng gợi ý có tên ghi chú, tức là chữ của người dùng chứ không phải của app.
    page.locator(".near").evaluate("(row) => row.remove()")
    assert not re.search(
        "[ăđơưạảấầẩậắằặẹẻẽếềểệỉịọỏốồổộớờởợụủứừửựỳỷỹ]", page.locator("main").inner_text()
    )
    context.close()
