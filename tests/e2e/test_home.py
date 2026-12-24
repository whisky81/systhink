"""Chạy trên trình duyệt thật, trỏ vào image đã build (xem scripts/gate.sh)."""

import json
from pathlib import Path

import pytest
from playwright.sync_api import Page, Route, expect

from tests.e2e.steps import record, too_wide

WIDTHS = [320, 390, 1280]


def test_record_a_problem(page: Page) -> None:
    record(page, "Hết tiền trước kỳ lương")
    expect(page.get_by_label("Chuyện gì vừa hỏng?")).to_have_value("")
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
    page.get_by_label("Chuyện gì vừa hỏng?").fill("Tới muộn")
    page.get_by_role("button", name="Ghi lại").click(no_wait_after=True)
    page.get_by_role("link", name="Bài học").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("17 bài học")
    page.wait_for_timeout(1000)
    expect(page.get_by_role("heading", level=1)).to_have_text("17 bài học")


def test_from_event_to_running_change(page: Page) -> None:
    record(page, "Ngủ muộn")
    page.get_by_role("link", name="Ngủ muộn", exact=True).first.click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Ngủ muộn")
    page.get_by_role("button", name="Lại xảy ra").click()
    expect(page.get_by_text("Chuyện này đã lặp lại 2 lần.")).to_be_visible()
    page.get_by_label("Ngay trước đó có chuyện gì?").first.fill("Xem điện thoại trên giường")
    page.get_by_role("button", name="Lưu", exact=True).first.click()
    expect(page.locator("summary", has_text="Xem điện thoại trên giường")).to_be_visible()

    page.get_by_label("Bạn sẽ thay đổi điều gì?").fill("Sạc điện thoại ở phòng khách")
    page.get_by_text("Quy tắc", exact=True).click()
    page.get_by_role("button", name="Bắt đầu").click()
    expect(page.get_by_text("Chưa hết độ trễ.")).to_be_visible()
    expect(page.get_by_role("button", name="Có tác dụng")).to_have_count(0)

    page.get_by_role("link", name="systhink").first.click()
    page.get_by_role("button", name="Có", exact=True).click()
    expect(page.get_by_role("button", name="Có", exact=True)).to_have_attribute(
        "aria-pressed", "true"
    )


def test_draw_the_map_of_lesson_16(page: Page) -> None:
    record(page, "Tiết kiệm mãi không lên")
    page.get_by_role("link", name="Tiết kiệm mãi không lên").first.click()
    page.get_by_role("link", name="Bản đồ").click()
    page.get_by_label("Tên mục").fill("Tiền tiết kiệm")
    page.get_by_role("button", name="Thêm mục").click()
    expect(page.locator(".node", has_text="Tiền tiết kiệm")).to_be_visible()
    for name, effect in [
        ("Lương", "làm tăng"),
        ("Việc làm thêm", "làm tăng"),
        ("Tiền thuê nhà", "làm giảm"),
        ("Ăn ngoài", "làm giảm"),
        ("Nợ thẻ", "làm giảm"),
    ]:
        page.get_by_label("Tên mục").fill(name)
        page.get_by_label("Khi nó tăng thì").select_option(effect)
        page.get_by_role("button", name="Thêm mục").click()
        expect(page.locator(".node", has_text=name)).to_be_visible()
    expect(page.get_by_text("Chưa có đường nào quay về chỗ cũ.")).to_be_visible()

    page.locator("[name=source_id]").select_option("Tiền tiết kiệm")
    page.get_by_label("Tác động").select_option("tăng thì làm giảm")
    page.locator("form", has_text="Thêm mũi tên").locator("[name=target_id]").select_option(
        "Nợ thẻ"
    )
    page.get_by_role("button", name="Thêm mũi tên").click()
    page.get_by_role("link", name="Củng cố Tiền tiết kiệm → Nợ thẻ → Tiền tiết kiệm").click()
    expect(page.locator(".arrow.on")).to_have_count(2)

    page.locator(".node", has_text="Ăn ngoài").click()
    page.get_by_role("button", name="Xóa cùng mũi tên").click()
    expect(page.locator(".node")).to_have_count(5)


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
    ["/", "/notes", "/notes/new", "/data", "/lessons", "/simulate", "problem"],
)
def test_page_fits_the_screen(page: Page, path: str, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    record(page, "W" * 200)
    if path == "problem":
        page.get_by_role("link", name="W" * 200).first.click()
        expect(page.get_by_role("heading", level=1)).to_have_text("W" * 200)
    else:
        page.goto(path)
    assert too_wide(page) == 0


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
