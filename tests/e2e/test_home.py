"""Chạy trên trình duyệt thật, trỏ vào image đã build (xem scripts/gate.sh)."""

import json
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

WIDTHS = [360, 1200]


@pytest.fixture(autouse=True)
def no_browser_errors(page: Page) -> object:
    """Script lỗi hoặc bị CSP chặn thường không làm hỏng trang ngay, nên phải tự soi console."""
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    yield
    assert [e for e in errors if "409" not in e] == []


def record(page: Page, title: str) -> None:
    page.goto("/")
    page.get_by_label("Chuyện gì vừa hỏng?").fill(title)
    page.get_by_role("button", name="Ghi lại").click()
    expect(page.get_by_role("link", name=title).first).to_be_visible()


def test_record_a_problem(page: Page) -> None:
    record(page, "Hết tiền trước kỳ lương")
    expect(page.get_by_label("Chuyện gì vừa hỏng?")).to_have_value("")
    page.reload()
    expect(page.get_by_role("link", name="Hết tiền trước kỳ lương").first).to_be_visible()


def test_blank_title_shows_reason(page: Page) -> None:
    page.goto("/")
    page.get_by_role("button", name="Ghi lại").click()
    expect(page.get_by_role("alert")).to_have_text("Tên không được để trống.")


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


def test_write_then_find_a_note(page: Page) -> None:
    page.goto("/notes")
    page.get_by_label("Viết bằng Markdown").fill("**Độ trễ** làm mình bỏ cuộc sớm")
    page.get_by_role("button", name="Lưu ghi chú").click()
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
@pytest.mark.parametrize("path", ["/", "/notes", "/data", "problem"])
def test_page_fits_the_screen(page: Page, path: str, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    record(page, "W" * 200)
    if path == "problem":
        page.get_by_role("link", name="W" * 200).first.click()
        expect(page.get_by_role("heading", level=1)).to_have_text("W" * 200)
    else:
        page.goto(path)
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
