import re

import pytest
from playwright.sync_api import Page, expect


def write(page: Page, title: str, body: str) -> None:
    page.goto("/notes/new")
    page.get_by_label("Tên", exact=True).fill(title)
    page.get_by_label("Viết ghi chú").fill(body)
    page.get_by_role("button", name="Lưu", exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_have_text(title)


def test_link_two_notes(page: Page) -> None:
    write(page, "Đích đến", "nội dung")
    page.goto("/notes/new")
    page.get_by_label("Tên", exact=True).fill("Nơi đi")
    area = page.get_by_label("Viết ghi chú")
    area.fill("Xem ")
    page.get_by_role("button", name="Nối ghi chú").click()
    page.keyboard.type("dich")
    page.get_by_role("button", name="Đích đến").click()
    expect(area).to_have_value("Xem [[Đích đến]]")
    page.get_by_role("button", name="Xem trước").click()
    expect(page.locator(".preview .wiki")).to_have_text("Đích đến")
    page.get_by_role("button", name="Lưu", exact=True).click()
    page.locator(".prose .wiki").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Đích đến")
    expect(page.locator(".note", has_text="Nơi đi")).to_be_visible()
    expect(page.locator("anime-map .node")).to_have_count(2)


def test_suggestions_with_the_keyboard(page: Page) -> None:
    write(page, "Phím một", "x")
    page.goto("/notes/new")
    area = page.get_by_label("Viết ghi chú")
    area.click()
    page.keyboard.type("a [[phim")
    expect(page.locator(".names button").first).to_have_text("Phím một")
    page.keyboard.press("Enter")
    expect(area).to_have_value("a [[Phím một]]")
    # Không còn gợi ý thì Enter lại xuống dòng như thường.
    page.keyboard.press("Enter")
    expect(area).to_have_value("a [[Phím một]]\n")


def test_find_from_anywhere(page: Page) -> None:
    write(page, "Tìm thấy tôi", "x")
    page.goto("/lessons")
    page.keyboard.press("Control+k")
    page.get_by_label("Tìm nhanh").last.fill("tim thay")
    expect(page.locator(".found a").first).to_have_text("Tìm thấy tôi")
    page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile("/notes/[0-9a-f-]+$"))
    page.get_by_role("link", name="Tìm", exact=True).click()
    expect(page.locator("#tim-nhanh")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#tim-nhanh")).to_be_hidden()


def test_a_missing_link_becomes_a_note(page: Page) -> None:
    write(page, "Có chỗ trống", "[[Sẽ viết sau]]")
    page.locator(".missing").click()
    expect(page.get_by_label("Tên", exact=True)).to_have_value("Sẽ viết sau")


def test_notes_are_islands(page: Page) -> None:
    write(page, "Đảo một", "x")
    write(page, "Đảo hai", "[[Đảo một]]")
    page.emulate_media(reduced_motion="no-preference")
    page.reload()
    scene = page.locator("anime-map")
    expect(scene).to_have_attribute("data-state", "3d")
    assert scene.evaluate("(it) => [it.world.islands, it.world.arrows]") == [2, 1]
    expect(scene.locator(".sign3d")).to_have_count(0)
    scene.locator(".name3d", has_text="Đảo một").click(force=True)
    expect(page.get_by_role("heading", level=1)).to_have_text("Đảo một")


@pytest.mark.parametrize("width", [360, 1280])
def test_long_names_fit(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    title = f"{width}" + "W" * 190
    write(page, title, f"[[{'M' * 200}]] #{'t' * 200}")
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
    page.goto("/notes")
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
