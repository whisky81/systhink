"""Ghi chú trong trình duyệt thật: nối, gợi ý, xem nhanh, tìm, bầu trời."""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.steps import open_sample, too_wide, write


def test_link_two_notes(page: Page) -> None:
    write(page, "Đích đến", "nội dung")
    page.goto("/notes/new")
    page.get_by_label("Tên", exact=True).fill("Nơi đi")
    area = page.get_by_label("Viết ghi chú")
    area.fill("Xem ")
    page.get_by_role("button", name="Nối ghi chú").click()
    page.keyboard.type("dich")
    page.locator(".names button", has_text="Đích đến").click()
    expect(area).to_have_value("Xem [[Đích đến]]")
    page.get_by_role("button", name="Xem trước").click()
    expect(page.locator(".preview .wiki")).to_have_text("Đích đến")
    page.get_by_role("button", name="Lưu", exact=True).click()
    # Liên kết giữa chữ mở ra ở ô xem nhanh, rồi mới tới cả trang.
    page.locator("main .prose .wiki").click()
    look = page.get_by_role("dialog", name="Đích đến")
    expect(look.locator(".prose")).to_have_text("nội dung")
    look.get_by_role("link", name="Mở cả trang").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Đích đến")
    expect(page.locator(".note", has_text="Nơi đi")).to_be_visible()
    expect(page.locator("note-sky .star")).to_have_count(2)


def test_suggestions_with_the_keyboard(page: Page) -> None:
    write(page, "Phím một", "x")
    page.goto("/notes/new")
    area, picked = page.get_by_label("Viết ghi chú"), page.locator(".names [aria-selected=true]")
    area.click()
    page.keyboard.type("a [[phim")
    expect(picked).to_have_text("Phím một")
    # Con trỏ vẫn ở ô chữ, nên ô chữ phải nói cho trình đọc màn hình biết đang chọn dòng nào.
    expect(area).to_have_attribute("aria-activedescendant", picked.get_attribute("id") or "?")
    page.keyboard.press("Enter")
    expect(area).to_have_value("a [[Phím một]]")
    # Không còn gợi ý thì Enter lại xuống dòng như thường.
    page.keyboard.press("Enter")
    expect(area).to_have_value("a [[Phím một]]\n")
    # Mũi tên để đi trong danh sách, Esc để đóng nó mà không mất chữ nào.
    page.keyboard.type("[[phim")
    page.keyboard.press("ArrowDown")
    expect(picked).to_contain_text("chưa có, vẫn nối được")
    page.keyboard.press("Escape")
    expect(page.locator(".names button")).to_have_count(0)
    expect(area).to_have_value("a [[Phím một]]\n[[phim")


@pytest.mark.parametrize(("width", "height"), [(360, 900), (1280, 900), (360, 640), (1280, 640)])
def test_the_list_opens_right_where_you_type(page: Page, width: int, height: int) -> None:
    for number in range(9):
        write(page, f"Chỗ {width} {height} {number} " + "dài " * 20, "x")
    page.set_viewport_size({"width": width, "height": height})
    page.goto("/notes")
    area, names = page.locator("main textarea"), page.locator(".names")
    area.click()
    page.keyboard.type("Dòng đầu\n\nDòng ba, và [[")
    expect(names.locator("button")).to_have_count(8)
    expect(names).to_be_in_viewport(ratio=0.99)
    box, writing = names.bounding_box(), area.bounding_box()
    assert box
    assert writing
    # Dòng thứ ba nằm sát đáy ô chữ. Danh sách ở ngay dưới dòng đó, hoặc ngay trên khi dưới hết chỗ.
    line = writing["y"] + writing["height"] - 24
    gap = box["y"] - line if box["y"] > writing["y"] else line - box["y"] - box["height"]
    assert 0 < gap < 40
    page.get_by_role("heading", level=1).click()
    expect(names.locator("button")).to_have_count(0)


def test_notes_you_mention_are_offered_first(page: Page) -> None:
    for title in ("Nợ xấu", "Nợ", "Ngủ muộn", "Tập đàn"):
        write(page, title, "x")
    page.goto("/notes/new")
    area, near = page.get_by_label("Viết ghi chú"), page.locator(".near button")
    # Chưa gõ gì thì là các ghi chú mới nhất.
    expect(near.first).to_have_text("Tập đàn")
    area.fill("Lại ngủ muộn, vì nợ xấu.")
    expect(page.locator(".near .named")).to_have_text(["Ngủ muộn", "Nợ xấu"])
    page.locator(".near .named", has_text="Nợ xấu").click()
    expect(area).to_have_value("Lại ngủ muộn, vì [[nợ xấu]].")
    expect(page.locator(".near .named")).to_have_text(["Ngủ muộn"])


def test_link_from_the_box_of_an_item(page: Page) -> None:
    """Ô viết nhỏ trong ô xem nhanh cũng gợi ý như ở trang ghi chú."""
    write(page, "Lãi kép của nợ", "x")
    open_sample(page, "Nối ghi chú từ hòn đảo")
    page.locator(".node", has_text="Nợ thẻ").click()
    look = page.locator("#xem-nhanh")
    area = look.get_by_label("Viết một ghi chú về “Nợ thẻ”")
    area.click()
    page.keyboard.type("Đang trả, xem [[lai kep")
    expect(look.locator(".names")).to_be_in_viewport(ratio=0.99)
    page.keyboard.press("Enter")
    expect(area).to_have_value("Đang trả, xem [[Lãi kép của nợ]]")
    look.get_by_role("button", name="Lưu và gắn vào đây").click()
    expect(page.locator("#muc")).to_contain_text("Đang trả, xem Lãi kép của nợ")


def test_a_note_opens_before_the_server_answers(page: Page) -> None:
    write(page, "Đọc liền", "**Có ngay** trong lúc chờ")
    page.goto("/notes")
    # Máy chủ im lặng mãi, như lúc vừa ngủ dậy.
    page.route("**/peek", lambda route: None)
    look = page.get_by_role("dialog", name="Đọc liền")
    page.locator(".note").get_by_role("link", name="Đọc liền", exact=True).click()
    expect(look.get_by_role("heading", level=2)).to_have_text("Đọc liền")
    expect(look.locator(".prose strong")).to_have_text("Có ngay")
    look.get_by_role("button", name="Đóng").click()
    expect(look).to_be_hidden()
    # Ngôi sao cũng vậy. Trời quanh ghi chú này chỉ có hai sao, dù các test trước viết bao nhiêu.
    write(page, "Nhắc tới nó", "[[Đọc liền]]")
    page.locator(".star", has_text="Đọc liền").click()
    expect(look.locator(".prose strong")).to_have_text("Có ngay")


def test_delete_in_a_long_list_and_stay_there(page: Page) -> None:
    for number in range(12):
        write(page, f"Xóa bớt {number}", "x")
    page.goto("/notes")
    page.get_by_role("navigation", name="Các trang").get_by_role("link", name="2").click()
    expect(page).to_have_url(re.compile(r"/notes\?page=2#danh-sach$"))
    note = page.locator(".note").nth(1)
    title = note.get_by_role("heading").inner_text()
    note.get_by_role("button", name="Xóa").click()
    asked = page.locator(".ask:popover-open")
    expect(asked).to_contain_text(title)
    asked.get_by_role("button", name="Để lại").click()
    expect(asked).to_have_count(0)
    note.get_by_role("button", name="Xóa").click()
    before = page.evaluate("scrollY")
    asked.get_by_role("button", name="Xóa vĩnh viễn").click()
    expect(page.get_by_role("link", name=title, exact=True)).to_have_count(0)
    # Vẫn ở trang hai, và màn hình không nhảy đi đâu.
    expect(page).to_have_url(re.compile(r"/notes\?page=2"))
    assert abs(page.evaluate("scrollY") - before) < 50


def test_results_are_still_there_when_you_come_back(page: Page) -> None:
    """Chữ đang tìm không nằm trong địa chỉ trang, nhưng quay lại hay tải lại thì không mất nó."""
    for number in range(12):
        write(page, f"Chim sẻ {number}", "x")
    page.goto("/notes")
    page.get_by_label("Tìm, gõ không dấu cũng được").fill("chim se")
    page.get_by_role("button", name="Tìm", exact=True).click()
    found, second = page.get_by_text("Tìm thấy 12 ghi chú."), page.locator("[aria-current=page]")
    expect(found).to_be_visible()
    page.get_by_role("navigation", name="Các trang").get_by_role("button", name="2").click()
    expect(second.last).to_have_text("2")
    assert page.url.endswith("/notes/search")
    page.locator(".note").first.get_by_role("link", name="Sửa").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Sửa ghi chú")
    page.go_back()
    expect(found).to_be_visible()
    expect(second.last).to_have_text("2")
    page.reload()
    expect(found).to_be_visible()
    expect(page.get_by_label("Tìm, gõ không dấu cũng được")).to_have_value("chim se")
    # Xóa một kết quả thì vẫn ở lại các kết quả còn lại.
    page.locator(".note").first.get_by_role("button", name="Xóa").click()
    page.locator(".ask:popover-open").get_by_role("button", name="Xóa vĩnh viễn").click()
    expect(page.get_by_text("Tìm thấy 11 ghi chú.")).to_be_visible()


def test_find_from_anywhere(page: Page) -> None:
    write(page, "Tìm thấy tôi", "chữ nằm sâu trong nội dung")
    page.goto("/lessons")
    page.keyboard.press("Control+k")
    finder = page.locator("#tim-nhanh")
    finder.get_by_role("searchbox").fill("tim thay")
    expect(finder.locator(".found a").first).to_have_text("Tìm thấy tôi")
    # Người nghe trang được báo là vừa có kết quả.
    expect(finder.get_by_role("status")).to_have_text(re.compile(r"Có \d+ kết quả\."))
    page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile("/notes/[0-9a-z-]+$"))
    page.get_by_role("link", name="Tìm", exact=True).click()
    expect(finder).to_be_visible()
    # Nhớ một chữ bên trong là đủ.
    finder.get_by_role("searchbox").fill("nam sau")
    expect(finder.locator(".found a").first).to_have_text("Tìm thấy tôi")
    page.keyboard.press("Escape")
    expect(finder).to_be_hidden()


def test_a_missing_link_becomes_a_note(page: Page) -> None:
    write(page, "Có chỗ trống", "[[Sẽ viết sau]]")
    page.locator(".missing").click()
    expect(page.get_by_label("Tên", exact=True)).to_have_value("Sẽ viết sau")


@pytest.mark.parametrize("width", [390, 1280])
def test_tap_a_star_to_read_it(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 780})
    write(page, f"Gốc {width}", "**Đọc được ngay**")
    write(page, f"Nhánh {width}", f"[[Gốc {width}]]")
    sky, look = page.locator("note-sky"), page.locator("#xem-nhanh")
    expect(sky).to_have_attribute("data-state", "sky")
    assert sky.evaluate("(it) => [it.stars.length, it.rays.length]") == [2, 1]
    # Chạm đúng vào ngôi sao, không phải vào tên của nó.
    sky.scroll_into_view_if_needed()
    x, y = sky.evaluate("(it) => it.spot(it.stars[1].id)")
    sky.locator("canvas").click(position={"x": x, "y": y})
    expect(look.get_by_role("heading", level=2)).to_have_text(f"Gốc {width}")
    expect(look.locator(".prose strong")).to_have_text("Đọc được ngay")
    # Đi tiếp sang ghi chú nhắc tới nó mà không rời bầu trời.
    look.get_by_role("link", name=f"Nhánh {width}").click()
    expect(look.get_by_role("heading", level=2)).to_have_text(f"Nhánh {width}")
    look.get_by_role("button", name="Đóng").click()
    expect(look).to_be_hidden()
    expect(page.get_by_role("heading", level=1)).to_have_text(f"Nhánh {width}")

    # Kéo để xoay thì không mở gì.
    sky.locator("canvas").hover(position={"x": x, "y": y})
    page.mouse.down()
    page.mouse.move(x + 60, y + 40, steps=4)
    page.mouse.up()
    expect(look).to_be_hidden()
    assert sky.evaluate("(it) => it.spot(it.stars[1].id)") != [x, y]


# Dựng lại bầu trời với 150 ghi chú chưa nối với nhau, rồi đọc những cái tên còn thấy được.
CROWD = """(sky) => {
  const note = (_, i) => ({ id: `${i}`, name: `Ghi chú số ${i}`, url: "/", peek: "/" });
  const crowd = { stars: Array.from({ length: 150 }, note), rays: [] };
  sky.querySelector("script").textContent = JSON.stringify(crowd);
  sky.replaceWith(sky);
  const named = () => sky.stars.filter((star) => star.name.style.visibility === "visible");
  return new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(
    () => done(named().map((star) => Number(star.id))),
  )));
}"""


def test_in_a_crowded_sky_the_newest_note_keeps_its_name(page: Page) -> None:
    write(page, "Trời đông", "x")
    page.goto("/notes/graph")
    named = page.locator("note-sky").evaluate(CROWD)
    assert 149 in named
    assert len(named) < 100
    # Hết chỗ thì những ghi chú cũ nhường tên trước.
    assert sum(named) / len(named) > 75


# Số điểm sáng trên khung vẽ, để biết có vẽ ra thật chứ không phải một khung trống.
BRIGHT = """(sky) => {
  const { data } = sky.pen.getImageData(0, 0, sky.canvas.width, sky.canvas.height);
  let bright = 0;
  for (let i = 0; i < data.length; i += 4) if (data[i] > 200 && data[i + 3] > 200) bright++;
  return bright;
}"""


def test_the_sky_moves_and_leaves_nothing_behind(page: Page) -> None:
    write(page, "Sao một", "x")
    write(page, "Sao hai", "[[Sao một]]")
    page.emulate_media(reduced_motion="no-preference")
    page.goto("/notes/graph")
    sky = page.locator("note-sky")
    expect(sky).to_have_attribute("data-state", "sky")
    before = sky.evaluate("(it) => it.turn")
    page.wait_for_function("(old) => document.querySelector('note-sky').turn > old", arg=before)
    assert sky.evaluate(BRIGHT) > 0
    page.get_by_role("link", name="Bài học", exact=True).click()
    expect(page.locator(".star")).to_have_count(0)
    page.go_back()
    expect(page.locator("note-sky .stars")).to_have_count(1)
    expect(page.locator("note-sky .sky-tools")).to_have_count(1)


def test_zoom_the_sky(page: Page) -> None:
    write(page, "Gần xa hai", "x")
    write(page, "Gần xa", "[[Gần xa hai]]")
    page.goto("/notes/graph")
    sky = page.locator("note-sky")
    page.get_by_role("button", name="Lại gần").click()
    assert sky.evaluate("(it) => it.zoom") > 1
    page.get_by_role("button", name="Ra xa").click()
    assert round(sky.evaluate("(it) => it.zoom"), 6) == 1


@pytest.mark.parametrize("width", [360, 1280])
def test_long_names_fit(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    title = f"{width}" + "W" * 190
    write(page, title, f"[[{'M' * 200}]] #{'t' * 200}")
    assert too_wide(page) == 0
    page.goto("/notes")
    assert too_wide(page) == 0
