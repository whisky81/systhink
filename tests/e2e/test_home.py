"""Chạy trên trình duyệt thật, trỏ vào image đã build (xem scripts/gate.sh)."""

from playwright.sync_api import Page, expect


def test_record_a_problem(page: Page) -> None:
    page.goto("/")
    page.get_by_label("Tên vấn đề").fill("Hết tiền trước kỳ lương")
    page.get_by_role("button", name="Ghi lại").click()
    expect(page.get_by_role("listitem").first).to_have_text("Hết tiền trước kỳ lương")
    expect(page.get_by_label("Tên vấn đề")).to_have_value("")
    page.reload()
    expect(page.get_by_role("listitem").first).to_have_text("Hết tiền trước kỳ lương")


def test_blank_title_shows_reason(page: Page) -> None:
    page.goto("/")
    page.get_by_role("button", name="Ghi lại").click()
    expect(page.get_by_role("alert")).to_have_text("Tên không được để trống.")
