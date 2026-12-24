"""Kiểm nội dung của cảnh 3D, không so ảnh, vì ảnh lệch vài pixel giữa các máy."""

import pytest
from playwright.sync_api import Locator, Page, expect

from tests.e2e.steps import record


@pytest.fixture
def moving(page: Page) -> Page:
    page.emulate_media(reduced_motion="no-preference")
    return page


def open_sample(page: Page, title: str) -> Locator:
    record(page, title)
    page.get_by_role("link", name=title, exact=True).first.click()
    page.locator("#he-thong").get_by_role("link", name="Vẽ hệ thống").click()
    page.get_by_role("button", name="Mở mẫu").click()
    return page.locator("anime-map")


def test_3d_shows_the_same_map(moving: Page) -> None:
    scene = open_sample(moving, "Bản đồ ba chiều")
    expect(scene).to_have_attribute("data-state", "3d")
    expect(scene.locator("svg")).to_be_hidden()
    drawn = scene.evaluate("(it) => [it.world.islands, it.world.arrows]")
    assert drawn == [scene.locator(".node").count(), scene.locator(".arrow").count()] == [6, 6]
    moving.wait_for_function("document.querySelector('anime-map').world.triangles > 5000")

    # force: đảo luôn bập bềnh nên nhãn không bao giờ đứng yên hẳn.
    scene.locator(".name3d", has_text="Ăn ngoài").click(force=True)
    look = moving.get_by_role("dialog", name="Xem nhanh")
    expect(look.get_by_role("heading", level=2)).to_have_text("Ăn ngoài")


def test_tap_an_island_to_see_the_item(moving: Page) -> None:
    moving.set_viewport_size({"width": 390, "height": 780})
    scene = open_sample(moving, "Chạm vào đảo")
    expect(scene).to_have_attribute("data-state", "3d")
    look = moving.get_by_role("dialog", name="Xem nhanh")
    target = scene.locator(".name3d", has_text="Nợ thẻ").get_attribute("data-node")
    # Chạm đúng vào hòn đảo, không phải vào nhãn tên.
    x, y = scene.evaluate("(it, id) => it.world.spot(id)", target)
    scene.locator("canvas").click(position={"x": x, "y": y})
    expect(look.get_by_role("heading", level=2)).to_have_text("Nợ thẻ")
    look.get_by_label("Viết một ghi chú về “Nợ thẻ”").fill("Trả dần")
    look.get_by_role("button", name="Lưu và gắn vào đây").click()
    # Hòn đảo mang theo một ngôi sao, vì có một ghi chú gắn vào nó.
    expect(scene.locator(".name3d", has_text="Nợ thẻ")).to_contain_text("★ 1")

    # Kéo để xoay thì không mở gì.
    scene.locator("canvas").hover(position={"x": x, "y": y})
    moving.mouse.down()
    moving.mouse.move(x + 60, y + 40, steps=4)
    moving.mouse.up()
    expect(look).to_be_hidden()


def test_choice_of_flat_is_remembered(moving: Page) -> None:
    scene = open_sample(moving, "Thích bản phẳng")
    expect(scene).to_have_attribute("data-state", "3d")
    moving.get_by_role("button", name="Xem phẳng").click()
    expect(scene.locator("svg")).to_be_visible()
    moving.reload()
    expect(scene).to_have_attribute("data-state", "flat")
    expect(scene.locator("canvas")).to_have_count(0)


def test_reduced_motion_starts_flat_but_can_opt_in(page: Page) -> None:
    page.goto("/")
    scene = page.locator("anime-hero")
    expect(scene).to_have_attribute("data-state", "flat")
    page.get_by_role("button", name="Xem 3D").click()
    expect(scene).to_have_attribute("data-state", "3d")


def test_without_webgl_the_flat_map_stays(moving: Page) -> None:
    moving.add_init_script("HTMLCanvasElement.prototype.getContext = () => null")
    scene = open_sample(moving, "Máy không có WebGL")
    expect(scene).to_have_attribute("data-state", "flat")
    expect(scene.locator("svg")).to_be_visible()
    expect(moving.get_by_role("button", name="Xem 3D")).to_be_hidden()


def test_going_back_does_not_leave_a_second_scene(moving: Page) -> None:
    moving.goto("/")
    expect(moving.locator("anime-hero")).to_have_attribute("data-state", "3d")
    moving.get_by_role("link", name="Ghi chú").click()
    expect(moving.locator("canvas")).to_have_count(0)
    moving.go_back()
    expect(moving.locator("anime-hero")).to_have_attribute("data-state", "3d")
    expect(moving.locator("canvas")).to_have_count(1)
    expect(moving.locator(".toggle")).to_have_count(1)
