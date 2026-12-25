"""Chạy trên trình duyệt thật, trỏ vào image đã build (xem scripts/gate.sh)."""

import json
import re
from pathlib import Path

import pytest
from playwright.sync_api import Page, Route, expect

from tests.e2e.steps import BEFORE, MIDDLE, add_first_item, open_sample, record, too_wide

WIDTHS = [320, 390, 1280]
CHANGE = "Bạn sẽ thay đổi điều gì?"


def test_record_a_problem(page: Page) -> None:
    record(page, "Hết tiền trước kỳ lương")
    # Trang vừa mở chỉ hỏi một câu, và con trỏ đã đứng sẵn ở câu đó.
    expect(page.get_by_role("heading", level=2)).to_have_text([BEFORE])
    page.goto("/")
    expect(page.locator("#title")).to_have_value("")
    expect(page.get_by_role("link", name="Hết tiền trước kỳ lương").first).to_be_visible()


def test_a_late_answer_does_not_undo_the_next_click(page: Page) -> None:
    def slow(route: Route) -> None:
        # Trả lời sau khi người dùng đã sang trang khác.
        page.wait_for_timeout(700)
        route.continue_()

    page.goto("/")
    page.route("**/problems", slow)
    page.locator("#title").fill("Tới muộn")
    page.get_by_role("button", name="Bắt đầu", exact=True).click(no_wait_after=True)
    page.get_by_role("link", name="Bài học", exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_have_text("17 bài học")
    page.wait_for_timeout(1000)
    expect(page.get_by_role("heading", level=1)).to_have_text("17 bài học")


def test_a_beginner_only_follows_the_next_step(page: Page) -> None:
    """Không biết gì về app, chỉ bấm đúng nút được mời bấm, mà vẫn đi hết quãng đường."""
    here = page.locator(".path [aria-current]")
    record(page, "Ngủ muộn")
    expect(here).to_have_text("Ghi lại")
    page.get_by_label(BEFORE).fill("Xem điện thoại trên giường")
    page.get_by_role("button", name="Lưu và đi tiếp").click()

    expect(here).to_have_text("Tìm nguyên nhân")
    # Chưa tới lượt thì form thay đổi chưa bày ra.
    expect(page.get_by_label(CHANGE)).to_have_count(0)
    page.get_by_role("link", name="Bắt đầu vẽ").click()
    add_first_item(page, "Giờ ngủ")
    page.get_by_label("Cái gì làm “Giờ ngủ” thay đổi?").fill("Xem điện thoại")
    page.get_by_role("button", name="Làm nó giảm").click()
    # Hỏi chiều ngược lại là đường ngắn nhất để thấy một vòng lặp.
    expect(page.get_by_role("heading", name="Thế ngược lại thì sao?")).to_be_visible()
    page.get_by_role("button", name="Có, nó giảm").click()
    expect(page.get_by_role("heading", name="Bạn vừa tìm ra một vòng lặp!")).to_be_visible()
    page.get_by_role("link", name="Thử thay đổi vòng này").click()

    expect(here).to_have_text("Thử thay đổi")
    expect(page.locator("#tiep")).to_contain_text(
        "Có thể thử ở “Xem điện thoại” trước, vì nó nằm trong vòng lặp."
    )
    page.get_by_label(CHANGE).fill("Sạc điện thoại ở phòng khách")
    page.get_by_role("button", name="Bắt đầu thử").click()
    expect(page.get_by_role("heading", name="Đang thử: Sạc điện thoại")).to_be_visible()
    # Chưa tới hẹn thì chưa hỏi là có tác dụng không.
    expect(page.get_by_role("button", name="Có tác dụng")).to_have_count(0)

    # Từ hôm sau, trang chính chỉ hỏi đúng một câu.
    page.get_by_role("link", name="systhink").first.click()
    today = page.locator("#hom-nay article", has_text="Sạc điện thoại ở phòng khách")
    today.get_by_role("button", name="Có", exact=True).click()
    expect(today).to_contain_text("Đã làm 1 ngày")
    expect(today.get_by_role("button", name="Có", exact=True)).to_have_attribute(
        "aria-pressed", "true"
    )


def test_it_happens_again(page: Page) -> None:
    record(page, "Lại quên")
    page.goto("/")
    page.locator(".problem", has_text="Lại quên").get_by_role("button", name="Lại xảy ra").click()
    # Vừa xảy ra thì hỏi ngay câu dễ quên nhất, và không hỏi gì khác.
    asked = page.locator("#tiep")
    expect(asked.get_by_role("heading", name=re.compile("Đã ghi lúc"))).to_be_visible()
    asked.get_by_label("Ngay trước đó có gì?").fill("Vội ra khỏi nhà")
    asked.get_by_role("button", name="Lưu", exact=True).click()
    times = page.get_by_role("heading", name=re.compile("Những lần đã xảy ra"))
    expect(times).to_contain_text("(2)")
    expect(page.locator(".timeline summary").first).to_contain_text("Vội ra khỏi nhà")
    # Bấm nhầm thì gỡ được ngay tại chỗ.
    page.get_by_role("button", name="Lại xảy ra").click()
    expect(times).to_contain_text("(3)")
    page.get_by_role("button", name="Bấm nhầm, xóa lần này").click()
    expect(times).to_contain_text("(2)")


def test_change_something_before_drawing(page: Page) -> None:
    record(page, "Không thích vẽ")
    page.get_by_role("link", name="Không nhớ, đi tiếp").click()
    page.get_by_role("link", name="Để sau, thử thay đổi luôn").click()
    expect(page.get_by_label(CHANGE)).to_be_in_viewport()


def test_delete_a_problem_only_after_being_asked(page: Page) -> None:
    record(page, "Xóa cũng được")
    page.get_by_text("Đổi tên, đóng hoặc xóa").click()
    page.get_by_role("button", name="Xóa vấn đề này").click()
    asked = page.locator(".ask:popover-open")
    expect(asked).to_contain_text("Xóa cũng được")
    # Bấm Enter theo quán tính thì không mất gì.
    expect(asked.get_by_role("button", name="Để lại")).to_be_focused()
    page.keyboard.press("Enter")
    expect(asked).to_have_count(0)
    page.get_by_role("button", name="Xóa vấn đề này").click()
    asked.get_by_role("button", name="Xóa vĩnh viễn").click()
    expect(page.locator("#title")).to_be_visible()
    expect(page.get_by_role("link", name="Xóa cũng được")).to_have_count(0)


def test_draw_the_map_of_lesson_16(page: Page) -> None:
    page.goto("/systems")
    page.get_by_label("Bạn muốn hiểu chuyện gì?").fill("Tiết kiệm mãi không lên")
    page.get_by_role("button", name="Bắt đầu vẽ").click()
    add_first_item(page, "Tiền tiết kiệm")
    for name, effect in [
        ("Lương", "Làm nó tăng"),
        ("Việc làm thêm", "Làm nó tăng"),
        ("Tiền thuê nhà", "Làm nó giảm"),
        ("Ăn ngoài", "Làm nó giảm"),
        ("Nợ thẻ", "Làm nó giảm"),
    ]:
        page.get_by_label("Cái gì làm “Tiền tiết kiệm” thay đổi?").fill(name)
        page.get_by_role("button", name=effect).click()
        expect(page.locator(".node", has_text=name)).to_be_visible()
        page.get_by_role("link", name="Không đổi").click()
    expect(page.get_by_text("Chưa có vòng lặp nào.")).to_be_visible()

    # Gõ lại tên một mục đã có là vòng lặp khép lại, không cần biết mũi tên là gì.
    page.get_by_text("“Tiền tiết kiệm” tăng thì kéo theo cái gì?").click()
    page.get_by_label("“Tiền tiết kiệm” tăng thì kéo theo cái gì?").fill("nợ thẻ")
    page.get_by_role("button", name="Cái đó giảm").click()
    expect(page.get_by_role("heading", name="Bạn vừa tìm ra một vòng lặp!")).to_be_visible()
    expect(page.locator(".arrow.on")).to_have_count(2)
    page.get_by_role("link", name="Vẽ tiếp", exact=True).click()
    expect(page.locator(".loops li")).to_have_text(re.compile("Củng cố.*Nợ thẻ", re.DOTALL))

    page.locator(".node", has_text="Ăn ngoài").click()
    look = page.get_by_role("dialog", name="Ăn ngoài")
    look.get_by_text("Đổi tên hoặc xóa mục này").click()
    look.get_by_role("button", name="Xóa mục này").click()
    look.get_by_role("button", name="Xóa vĩnh viễn").click()
    expect(page.locator(".node")).to_have_count(5)
    page.get_by_role("link", name="Hệ thống", exact=True).click()
    expect(page.get_by_role("link", name="Tiết kiệm mãi không lên")).to_contain_text("5 mục")


def test_enter_does_not_choose_for_you(page: Page) -> None:
    """Tăng hay giảm là điều cần nghĩ, nên phím Enter chỉ đưa tới hai lựa chọn đó."""
    record(page, "Bấm Enter theo thói quen")
    page.get_by_role("link", name="Không nhớ, đi tiếp").click()
    page.get_by_label(MIDDLE).fill("Giờ ngủ")
    page.keyboard.press("Enter")
    cause = page.get_by_label("Cái gì làm “Giờ ngủ” thay đổi?")
    cause.fill("Cà phê")
    cause.press("Enter")
    expect(page.get_by_role("button", name="Làm nó tăng")).to_be_focused()
    expect(page.locator(".node")).to_have_count(1)
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    expect(page.locator(".node")).to_have_count(2)
    expect(page.locator("#mui-ten")).to_contain_text("Cà phê làm giảm Giờ ngủ")


def test_a_note_and_its_island_lead_to_each_other(page: Page) -> None:
    open_sample(page, "Có ghi chú trên đảo")
    page.locator(".node", has_text="Nợ thẻ").click()
    look = page.locator("#xem-nhanh")
    look.get_by_label("Viết một ghi chú về “Nợ thẻ”").fill("Lãi 3% mỗi tháng")
    look.get_by_role("button", name="Lưu và gắn vào đây").click()
    item = page.locator("#muc")
    expect(item.get_by_role("heading", level=2)).to_have_text("Nợ thẻ")
    item.get_by_role("link", name="Lãi 3% mỗi tháng").click()
    expect(look.locator(".prose")).to_have_text("Lãi 3% mỗi tháng")
    look.get_by_role("link", name="Mở cả trang").click()
    page.locator("#gan").get_by_role("link", name="Nợ thẻ").click()
    expect(item.get_by_role("heading", level=2)).to_have_text("Nợ thẻ")
    item.get_by_role("button", name="Gỡ").click()
    expect(item.get_by_role("link", name="Lãi 3% mỗi tháng")).to_have_count(0)


def test_write_then_find_a_note(page: Page) -> None:
    page.goto("/notes")
    page.locator("textarea").fill("**Độ trễ** làm mình bỏ cuộc sớm")
    page.get_by_role("button", name="Lưu ghi chú").click()
    page.goto("/notes")
    page.get_by_label("Tìm, gõ không dấu cũng được").fill("do tre")
    page.get_by_role("button", name="Tìm", exact=True).click()
    expect(page.locator(".note h3").first).to_have_text("Độ trễ làm mình bỏ cuộc sớm")
    # Gõ không dấu mà vẫn thấy rõ chữ nào khớp.
    expect(page.locator(".note h3 mark").first).to_have_text("Độ")


def test_download_a_backup(page: Page, tmp_path: Path) -> None:
    record(page, "Có bản sao")
    page.goto("/data")
    with page.expect_download() as waiting:
        page.get_by_role("link", name="Tải bản sao (.json)").click()
    waiting.value.save_as(tmp_path / "backup.json")
    saved = json.loads((tmp_path / "backup.json").read_text(encoding="utf-8"))
    assert "Có bản sao" in [problem["title"] for problem in saved["problems"]]


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize(
    "path",
    ["/", "/systems", "/notes", "/notes/new", "/notes/graph", "/data", "/lessons", "/simulate"],
)
def test_page_fits_the_screen(page: Page, path: str, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    record(page, f"{path}{width}".ljust(200, "W"))
    page.goto(path)
    assert too_wide(page) == 0


@pytest.mark.parametrize("width", WIDTHS)
def test_long_names_fit_everywhere(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    record(page, f"{width}".ljust(200, "W"))
    assert too_wide(page) == 0
    page.get_by_role("link", name="Không nhớ, đi tiếp").click()
    add_first_item(page, "M" * 60)
    page.get_by_label("Cái gì làm").fill("W" * 60)
    page.get_by_role("button", name="Làm nó tăng").click()
    expect(page.locator(".node")).to_have_count(2)
    assert too_wide(page) == 0
    page.locator(".node", has_text="W").click()
    look = page.locator("#xem-nhanh")
    expect(look.get_by_role("heading", level=2)).to_have_text("W" * 60)
    assert look.evaluate("(it) => it.scrollWidth - it.clientWidth") <= 0


def test_run_tom_with_and_without_the_transfer(page: Page) -> None:
    page.goto("/lessons/14")
    page.get_by_role("link", name="Thử với số của bạn").click()
    expect(page.get_by_role("heading", level=2).first).to_have_text(
        "Sau 12 tháng, thay đổi này để lại thêm 7.200"
    )
    page.locator(".hit").nth(5).hover()
    expect(page.locator(".tip-box").nth(5)).to_be_visible()
    expect(page.locator(".tip-box").nth(4)).to_be_hidden()
    page.get_by_label("Tự động cất riêng mỗi tháng").fill("0")
    expect(page.get_by_role("heading", level=2).first).to_have_text(
        "Sau 12 tháng, thay đổi này không tạo ra khác biệt"
    )


def test_the_whole_chart_fits_a_phone(page: Page) -> None:
    page.set_viewport_size({"width": 390, "height": 780})
    page.goto("/simulate")
    # Trước đây nửa sau của biểu đồ nằm ngoài màn hình, mà không có dấu hiệu nào là kéo được.
    box = page.locator(".plot svg").bounding_box()
    assert box is not None
    assert box["x"] >= 0
    assert box["x"] + box["width"] <= 390
