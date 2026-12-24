"""Chạy trên trình duyệt thật, trỏ vào image đã build (xem scripts/gate.sh)."""

import json
from pathlib import Path

import pytest
from playwright.sync_api import Page, Route, expect

from tests.e2e.steps import ASK, record, too_wide

WIDTHS = [320, 390, 1280]


def test_record_a_problem(page: Page) -> None:
    record(page, "Hết tiền trước kỳ lương")
    expect(page.get_by_label(ASK)).to_have_value("")
    page.reload()
    expect(page.get_by_role("link", name="Hết tiền trước kỳ lương").first).to_be_visible()


def test_blank_title_shows_reason(page: Page) -> None:
    page.goto("/")
    page.get_by_role("button", name="Ghi lại").click()
    expect(page.get_by_role("alert")).to_have_text("Tên không được để trống.")


def test_a_late_answer_does_not_undo_the_next_click(page: Page) -> None:
    record(page, "Người bấm nhanh")

    def slow(route: Route) -> None:
        # Trả lời sau khi người dùng đã sang trang khác.
        page.wait_for_timeout(700)
        route.continue_()

    page.route("**/problems", slow)
    page.get_by_label(ASK).fill("Tới muộn")
    page.get_by_role("button", name="Ghi lại").click(no_wait_after=True)
    page.get_by_role("link", name="Bài học").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("17 bài học")
    page.wait_for_timeout(1000)
    expect(page.get_by_role("heading", level=1)).to_have_text("17 bài học")


def test_a_beginner_only_follows_the_next_step(page: Page) -> None:
    """Không biết gì về app, chỉ bấm đúng nút được mời bấm, mà vẫn đi hết quãng đường."""
    here = page.locator(".path [aria-current]")
    record(page, "Ngủ muộn")
    page.get_by_role("link", name="Tiếp: nhìn chuyện ngay trước đó").first.click()
    expect(here).to_have_text("Ghi lại")
    page.get_by_label("Ngay trước lần gần nhất có chuyện gì?").fill("Xem điện thoại trên giường")
    page.get_by_role("button", name="Lưu và đi tiếp").click()
    expect(here).to_have_text("Vẽ hệ thống")
    # Chưa tới lượt thì form thay đổi chưa bày ra.
    expect(page.get_by_label("Bạn sẽ thay đổi điều gì?")).to_be_hidden()

    page.locator("#tiep").get_by_role("link", name="Vẽ hệ thống").click()
    page.get_by_label("Tên mục đầu tiên").fill("Giờ ngủ")
    page.get_by_role("button", name="Đặt hòn đảo đầu tiên").click()
    page.get_by_label("Cái gì làm “Giờ ngủ” thay đổi?").fill("Xem điện thoại")
    page.get_by_role("button", name="Làm nó giảm").click()
    expect(page.locator(".node", has_text="Xem điện thoại")).to_be_visible()
    page.get_by_role("link", name="Chọn một thay đổi để thử").click()

    expect(here).to_have_text("Thử thay đổi")
    page.get_by_label("Bạn sẽ thay đổi điều gì?").fill("Sạc điện thoại ở phòng khách")
    page.get_by_text("Quy tắc", exact=True).click()
    page.get_by_role("button", name="Bắt đầu").click()
    expect(here).to_have_text("Chấm kết quả")
    expect(page.locator("#thay-doi").get_by_text("Chưa hết độ trễ.")).to_be_visible()
    expect(page.get_by_role("button", name="Có tác dụng")).to_have_count(0)

    page.get_by_role("link", name="systhink").first.click()
    page.get_by_role("button", name="Có", exact=True).click()
    expect(page.get_by_role("button", name="Có", exact=True)).to_have_attribute(
        "aria-pressed", "true"
    )


def test_it_happens_again(page: Page) -> None:
    record(page, "Lại quên")
    page.get_by_role("link", name="Lại quên", exact=True).first.click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Lại quên")
    page.get_by_role("button", name="Lại xảy ra").click()
    expect(page.get_by_text("Chuyện này đã lặp lại 2 lần.")).to_be_visible()
    page.locator(".timeline summary").first.click()
    page.get_by_label("Ngay trước đó có chuyện gì?").first.fill("Vội ra khỏi nhà")
    page.locator(".timeline").get_by_role("button", name="Lưu").first.click()
    expect(page.locator(".timeline summary").first).to_contain_text("Vội ra khỏi nhà")


def test_change_something_before_drawing(page: Page) -> None:
    record(page, "Không thích vẽ")
    page.get_by_role("link", name="Không thích vẽ", exact=True).first.click()
    page.get_by_label("Ngay trước lần gần nhất có chuyện gì?").fill("x")
    page.get_by_role("button", name="Lưu và đi tiếp").click()
    page.get_by_role("link", name="Để sau, thử thay đổi luôn").click()
    expect(page.get_by_label("Bạn sẽ thay đổi điều gì?")).to_be_in_viewport()


def test_draw_the_map_of_lesson_16(page: Page) -> None:
    page.goto("/systems")
    page.get_by_label("Bạn muốn hiểu chuyện gì?").fill("Tiết kiệm mãi không lên")
    page.get_by_role("button", name="Bắt đầu vẽ").click()
    page.get_by_label("Tên mục đầu tiên").fill("Tiền tiết kiệm")
    page.get_by_role("button", name="Đặt hòn đảo đầu tiên").click()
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
    expect(page.get_by_text("Chưa có đường nào quay về chỗ cũ.")).to_be_visible()

    # Gõ lại tên một mục đã có là vòng lặp khép lại, không cần biết mũi tên là gì.
    page.get_by_label("“Tiền tiết kiệm” tăng thì kéo theo cái gì?").fill("nợ thẻ")
    page.get_by_role("button", name="Cái đó giảm").click()
    page.get_by_role("link", name="Củng cố").click()
    expect(page.locator(".arrow.on")).to_have_count(2)
    expect(page.locator(".loops")).to_contain_text("Tự nuôi chính nó")

    page.locator(".node", has_text="Ăn ngoài").click()
    look = page.get_by_role("dialog", name="Xem nhanh")
    look.get_by_text("Đổi tên hoặc xóa mục này").click()
    look.get_by_role("button", name="Xóa cùng mũi tên").click()
    expect(page.locator(".node")).to_have_count(5)
    page.get_by_role("link", name="Hệ thống", exact=True).click()
    expect(page.get_by_role("link", name="Tiết kiệm mãi không lên")).to_contain_text("5 mục")


def test_a_note_and_its_island_lead_to_each_other(page: Page) -> None:
    record(page, "Có ghi chú trên đảo")
    page.get_by_role("link", name="Có ghi chú trên đảo", exact=True).first.click()
    page.locator("#he-thong").get_by_role("link", name="Vẽ hệ thống").click()
    page.get_by_role("button", name="Mở mẫu").click()
    page.locator(".node", has_text="Nợ thẻ").click()
    look = page.get_by_role("dialog", name="Xem nhanh")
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
    page.get_by_label("Viết ghi chú").fill("**Độ trễ** làm mình bỏ cuộc sớm")
    page.get_by_role("button", name="Lưu ghi chú").click()
    page.goto("/notes")
    page.get_by_label("Tìm, gõ không dấu cũng được").fill("do tre")
    page.get_by_role("button", name="Tìm", exact=True).click()
    expect(page.locator(".note strong").first).to_have_text("Độ trễ")


def test_download_a_backup(page: Page, tmp_path: Path) -> None:
    record(page, "Có bản sao")
    page.goto("/data")
    with page.expect_download() as waiting:
        page.get_by_role("link", name="Tải JSON").click()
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
    title = f"{width}".ljust(200, "W")
    record(page, title)
    page.get_by_role("link", name=title).first.click()
    expect(page.get_by_role("heading", level=1)).to_have_text(title)
    assert too_wide(page) == 0
    page.locator("#he-thong").get_by_role("link", name="Vẽ hệ thống").click()
    page.get_by_label("Tên mục đầu tiên").fill("M" * 60)
    page.get_by_role("button", name="Đặt hòn đảo đầu tiên").click()
    page.get_by_label("Cái gì làm").fill("W" * 60)
    page.get_by_role("button", name="Làm nó tăng").click()
    expect(page.locator(".node")).to_have_count(2)
    assert too_wide(page) == 0
    page.locator(".node", has_text="W").click()
    look = page.get_by_role("dialog", name="Xem nhanh")
    expect(look).to_be_visible()
    assert look.evaluate("(it) => it.scrollWidth - it.clientWidth") <= 0


def test_run_tom_with_and_without_the_transfer(page: Page) -> None:
    page.goto("/lessons/14")
    page.get_by_role("link", name="Chạy mô phỏng").click()
    expect(page.get_by_role("heading", level=2).first).to_have_text(
        "Sau 12 tháng, thay đổi này để lại thêm 7.200"
    )
    page.locator(".hit").nth(5).hover()
    expect(page.locator(".tip-box").nth(5)).to_be_visible()
    expect(page.locator(".tip-box").nth(4)).to_be_hidden()
    page.get_by_label("Tự động cất riêng mỗi tháng").fill("0")
    page.get_by_role("button", name="Chạy thử").click()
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
