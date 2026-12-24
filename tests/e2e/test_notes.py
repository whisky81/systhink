import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.steps import too_wide, write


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


@pytest.mark.parametrize("width", [390, 1280])
def test_tap_a_note_in_the_graph_to_read_it(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 780})
    write(page, f"Gốc {width}", "**Đọc được ngay**")
    write(page, f"Nhánh {width}", f"[[Gốc {width}]]")
    page.emulate_media(reduced_motion="no-preference")
    page.reload()
    scene, look = page.locator("anime-map"), page.get_by_role("dialog", name="Nội dung ghi chú")
    expect(scene).to_have_attribute("data-state", "3d")
    target = scene.locator(".name3d", has_text=f"Gốc {width}").get_attribute("data-node")
    # Chạm đúng vào hòn đảo, không phải vào nhãn tên.
    x, y = scene.evaluate("(it, id) => it.world.spot(id)", target)
    scene.locator("canvas").click(position={"x": x, "y": y})
    expect(look.get_by_role("heading", level=2)).to_have_text(f"Gốc {width}")
    expect(look.locator("strong")).to_have_text("Đọc được ngay")
    # Đi tiếp sang ghi chú nhắc tới nó mà không rời đồ thị.
    look.get_by_role("link", name=f"Nhánh {width}").click()
    expect(look.get_by_role("heading", level=2)).to_have_text(f"Nhánh {width}")
    look.get_by_role("button", name="Đóng").click()
    expect(look).to_be_hidden()
    expect(page.get_by_role("heading", level=1)).to_have_text(f"Nhánh {width}")

    # Kéo để xoay thì không mở gì.
    scene.locator("canvas").hover(position={"x": x, "y": y})
    page.mouse.down()
    page.mouse.move(x + 60, y + 40, steps=4)
    page.mouse.up()
    expect(look).to_be_hidden()


@pytest.mark.parametrize("width", [360, 1280])
def test_long_names_fit(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    title = f"{width}" + "W" * 190
    write(page, title, f"[[{'M' * 200}]] #{'t' * 200}")
    assert too_wide(page) == 0
    page.goto("/notes")
    assert too_wide(page) == 0
