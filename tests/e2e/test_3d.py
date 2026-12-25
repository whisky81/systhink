"""Kiểm nội dung của cảnh 3D, không so ảnh, vì ảnh lệch vài pixel giữa các máy."""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.steps import open_sample


@pytest.fixture
def moving(page: Page) -> Page:
    page.emulate_media(reduced_motion="no-preference")
    return page


def test_3d_shows_the_same_map(moving: Page) -> None:
    scene = open_sample(moving, "Bản đồ ba chiều")
    expect(scene).to_have_attribute("data-state", "3d")
    expect(scene.locator("svg")).to_be_hidden()
    drawn = scene.evaluate("(it) => [it.world.islands, it.world.arrows]")
    assert drawn == [scene.locator(".node").count(), scene.locator(".arrow").count()] == [6, 7]
    moving.wait_for_function("document.querySelector('anime-map').world.triangles > 5000")

    # force: đảo luôn bập bềnh nên nhãn không bao giờ đứng yên hẳn.
    scene.locator(".name3d", has_text="Ăn ngoài").click(force=True)
    look = moving.get_by_role("dialog", name="Ăn ngoài")
    expect(look.get_by_role("heading", level=2)).to_have_text("Ăn ngoài")


def test_tap_an_island_to_see_the_item(moving: Page) -> None:
    moving.set_viewport_size({"width": 390, "height": 780})
    scene = open_sample(moving, "Chạm vào đảo")
    expect(scene).to_have_attribute("data-state", "3d")
    look = moving.locator("#xem-nhanh")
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
    scene = open_sample(page, "Máy đang giảm chuyển động")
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
    scene = open_sample(moving, "Bấm quay lại")
    expect(scene).to_have_attribute("data-state", "3d")
    moving.get_by_role("link", name="Ghi chú", exact=True).click()
    expect(moving.locator("canvas")).to_have_count(0)
    moving.go_back()
    expect(scene).to_have_attribute("data-state", "3d")
    expect(moving.locator("canvas")).to_have_count(1)
    expect(moving.locator(".toggle")).to_have_count(1)


# Cho các đảo lớn hết cỡ, rồi đếm những chấm của đảo nằm ngay mép dưới khung vẽ. Mây thì trắng.
CUT_OFF = """(map) => {
  for (let i = 0; i < 90; i++) map.world.draw();
  const canvas = map.querySelector("canvas"), row = document.createElement("canvas");
  Object.assign(row, { width: canvas.width, height: 1 });
  const pen = row.getContext("2d");
  pen.drawImage(canvas, 0, 1 - canvas.height);
  const { data } = pen.getImageData(0, 0, canvas.width, 1);
  return data.filter((_, i) => i % 4 === 2 && data[i + 1] > 200 && data[i] < 200).length;
}"""


def test_the_growing_islands_stay_in_the_frame(moving: Page, address: str) -> None:
    moving.set_viewport_size({"width": 1366, "height": 768})
    moving.goto(address)
    demo = moving.locator("loop-demo anime-map")
    expect(demo).to_have_attribute("data-state", "3d")
    for _ in range(2):
        moving.get_by_role("button", name="Uống thêm một ly").click()
    assert demo.evaluate("(map) => map.sizes") == [1.24, 1.32, 1.26]
    assert demo.evaluate(CUT_OFF) == 0


def test_the_first_page_is_alive_too(moving: Page, address: str) -> None:
    """Khách thấy cảnh trời ở trang đầu và một vòng lặp chơi thử, cả hai đều là 3D."""
    moving.goto(address)
    demo = moving.locator("loop-demo anime-map")
    expect(demo).to_have_attribute("data-state", "3d")
    assert demo.evaluate("(it) => [it.world.islands, it.world.arrows]") == [3, 3]
    # Cảnh để ngắm thì không bày thêm nút cho người mới phải nghĩ.
    expect(moving.locator(".toggle")).to_have_count(0)
    moving.goto(f"{address}/login")
    expect(moving.locator("anime-hero")).to_have_attribute("data-state", "3d")
