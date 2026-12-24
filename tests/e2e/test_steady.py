"""Người dùng khó tính: bấm đúp, bấm Enter, mạng chậm, mất mạng, tải lại, bấm quay lại."""

from playwright.sync_api import Page, Route, expect

from tests.e2e.steps import ASK, record, until, write

WAITING = "getComputedStyle(document.body, '::before').animationName"


def titles(page: Page) -> list[str]:
    return [view["problem"]["title"] for view in page.request.get("/api/problems").json()]


def test_a_double_click_writes_once(page: Page) -> None:
    held: list[Route] = []
    page.goto("/")
    page.get_by_label(ASK).fill("Bấm đúp")
    # Máy chủ chưa trả lời kịp thì người ta bấm thêm lần nữa.
    page.route("**/problems", held.append)
    save = page.get_by_role("button", name="Ghi lại")
    save.dblclick(no_wait_after=True)
    save.click(no_wait_after=True)
    assert len(held) == 1
    held[0].continue_()
    expect(page.get_by_role("link", name="Bấm đúp").first).to_be_visible()
    assert titles(page).count("Bấm đúp") == 1


def test_a_slow_answer_shows_that_it_is_coming(page: Page) -> None:
    held: list[Route] = []
    page.goto("/")
    assert page.evaluate(WAITING) == "none"
    page.route("**/lessons", held.append)
    page.get_by_role("link", name="Bài học", exact=True).click(no_wait_after=True)
    until(page, f"{WAITING} === 'waiting'")
    held[0].continue_()
    expect(page.get_by_role("heading", level=1)).to_have_text("17 bài học")
    assert page.evaluate(WAITING) == "none"


def test_losing_the_network_loses_no_words(page: Page, no_browser_errors: list[str]) -> None:
    lost = page.get_by_text("Không tới được máy chủ.")
    page.goto("/")
    page.get_by_label(ASK).fill("Gõ trong thang máy")
    page.context.set_offline(True)
    page.get_by_role("button", name="Ghi lại").click()
    expect(lost).to_be_visible()
    expect(page.get_by_label(ASK)).to_have_value("Gõ trong thang máy")
    page.context.set_offline(False)
    page.get_by_role("button", name="Ghi lại").click()
    expect(page.get_by_role("link", name="Gõ trong thang máy").first).to_be_visible()
    expect(lost).to_be_hidden()
    # Trình duyệt chỉ được than đúng chuyện mất mạng.
    offline = ("ERR_INTERNET_DISCONNECTED", "htmx:sendError", "htmx:afterRequest")
    assert [e for e in no_browser_errors if not any(known in e for known in offline)] == []
    no_browser_errors.clear()


def test_reload_after_an_error(page: Page) -> None:
    page.goto("/")
    page.get_by_label(ASK).fill("   ")
    page.get_by_role("button", name="Ghi lại").click()
    expect(page.get_by_role("alert")).to_have_text("Tên không được để trống.")
    page.reload()
    expect(page.get_by_label(ASK)).to_be_visible()
    expect(page.get_by_role("alert")).to_have_count(0)


def test_enter_saves_and_never_deletes(page: Page) -> None:
    write(page, "Tên cũ", "Còn nguyên")
    page.get_by_role("link", name="Sửa").click()
    name = page.get_by_label("Tên", exact=True)
    name.fill("Tên mới")
    name.press("Enter")
    expect(page.get_by_role("heading", level=1)).to_have_text("Tên mới")
    expect(page.locator(".prose").first).to_have_text("Còn nguyên")

    record(page, "Đổi tên bằng Enter")
    page.get_by_role("link", name="Đổi tên bằng Enter", exact=True).first.click()
    page.locator("#he-thong").get_by_role("link", name="Vẽ hệ thống").click()
    page.get_by_role("button", name="Mở mẫu").click()
    page.locator(".node", has_text="Nợ thẻ").click()
    look = page.get_by_role("dialog", name="Xem nhanh")
    look.get_by_text("Đổi tên hoặc xóa mục này").click()
    look.get_by_label("Tên mục").fill("Nợ ngân hàng")
    look.get_by_label("Tên mục").press("Enter")
    expect(page.locator(".node", has_text="Nợ ngân hàng")).to_be_visible()


def test_back_returns_to_the_same_spot(page: Page) -> None:
    page.set_viewport_size({"width": 390, "height": 780})
    page.goto("/lessons")
    lesson = page.locator(".trail a").nth(11)
    lesson.scroll_into_view_if_needed()
    before = page.evaluate("scrollY")
    assert before > 0
    lesson.click()
    expect(page.get_by_role("heading", level=1)).to_contain_text("12.")
    # Trang mới thì đọc từ đầu.
    until(page, "scrollY === 0")
    page.go_back()
    expect(page.get_by_role("heading", level=1)).to_have_text("17 bài học")
    until(page, f"Math.abs(scrollY - {before}) < 2")


def test_what_you_just_saved_is_on_the_screen(page: Page) -> None:
    page.set_viewport_size({"width": 390, "height": 780})
    page.goto("/lessons/5")
    page.get_by_label("Bạn thấy bài này ở đâu trong đời mình?").fill("Ở hàng xóm nhà mình")
    page.get_by_role("button", name="Lưu ghi chú").click()
    saved = page.locator("#ghi-chu").get_by_role("link", name="Ở hàng xóm nhà mình")
    expect(saved).to_be_in_viewport()


def test_the_chart_follows_every_number(page: Page) -> None:
    page.goto("/simulate")
    said = page.locator("#ket-qua")
    saved = page.get_by_label("Tự động cất riêng mỗi tháng")
    saved.fill("0")
    expect(said).to_contain_text("Sau 12 tháng, thay đổi này không tạo ra khác biệt")
    saved.fill("100")
    expect(said).to_contain_text("Sau 12 tháng, thay đổi này để lại thêm 1.200")
    # Xóa hết để gõ số khác thì hình cũ vẫn ở đó, không có lời mắng nào.
    saved.fill("")
    page.wait_for_timeout(400)
    expect(said).to_contain_text("để lại thêm 1.200")
    expect(page.get_by_role("alert")).to_have_count(0)
    page.get_by_text("Xem bảng số").click()
    saved.fill("200")
    expect(page.get_by_role("cell", name="2.400")).to_be_visible()
    assert page.url.endswith("/simulate")
