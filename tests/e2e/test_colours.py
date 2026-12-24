"""Người dùng tự chọn màu của trang. Chữ có đọc được không thì xem test_screens.py."""

from playwright.sync_api import Page, expect

BACK = "() => getComputedStyle(document.documentElement).backgroundColor"
# Ghi lại số màu đã đặt đúng vào lúc trang bắt đầu có gì đó để hiện ra.
WATCH = """new MutationObserver((_, watching) => {
  if (!document.body) return;
  window.early = document.documentElement.style.length;
  watching.disconnect();
}).observe(document, { childList: true, subtree: true });"""


def choose(page: Page, name: str) -> None:
    page.get_by_role("button", name="Màu của trang").click()
    page.get_by_role("button", name=name, exact=True).click()
    expect(page.get_by_role("button", name=name, exact=True)).to_have_attribute(
        "aria-pressed", "true"
    )
    page.keyboard.press("Escape")


def test_a_chosen_look_stays(page: Page) -> None:
    page.goto("/")
    choose(page, "Tối")
    choose(page, "Than chì")
    assert page.evaluate(BACK) == "rgb(21, 21, 23)"
    # Sang trang khác, tải lại, hay mở thẻ mới thì vẫn màu đó.
    page.get_by_role("link", name="Bài học", exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    assert page.evaluate(BACK) == "rgb(21, 21, 23)"
    other = page.context.new_page()
    other.goto("/lessons/3")
    assert other.evaluate(BACK) == "rgb(21, 21, 23)"
    # Đổi ở một thẻ thì thẻ kia đổi theo ngay.
    choose(other, "Sáng")
    page.wait_for_timeout(200)
    assert page.evaluate(BACK) == "rgb(244, 244, 245)"
    choose(other, "Bầu trời")
    choose(other, "Theo máy")
    assert other.evaluate("() => document.documentElement.style.length") == 0
    other.close()


def test_colours_are_there_from_the_first_moment(page: Page) -> None:
    """Không có lúc nào nháy lên màu cũ rồi mới đổi."""
    page.add_init_script(WATCH)
    page.goto("/lessons")
    assert page.evaluate("early") == 0
    choose(page, "Rừng")
    page.goto("/lessons/3")
    assert page.evaluate("early") > 0


def test_own_colours(page: Page) -> None:
    page.goto("/")
    page.get_by_role("button", name="Màu của trang").click()
    page.get_by_label("Màu nền").fill("#402040")
    page.get_by_label("Màu nút").fill("#00ffcc")
    assert page.evaluate(BACK) == "rgb(64, 32, 64)"
    page.reload()
    assert page.evaluate(BACK) == "rgb(64, 32, 64)"
    assert (
        page.get_by_role("button", name="Ghi lại").evaluate(
            "(it) => getComputedStyle(it).backgroundColor"
        )
        == "rgb(0, 255, 204)"
    )


def test_a_broken_choice_is_ignored(page: Page) -> None:
    page.goto("/")
    for broken in ("{", "null", '{"look":"own","page":"red;}"}', '{"look":"__proto__"}', "[]"):
        page.evaluate("(text) => localStorage.setItem('mau', text)", broken)
        page.reload()
        assert page.evaluate("() => document.documentElement.style.length") == 0
