"""Người dùng khó tính: bấm đúp, bấm Enter, mạng chậm, mất mạng, tải lại, bấm quay lại."""

from playwright.sync_api import Page, Route, expect

from tests.e2e.steps import BEFORE, open_sample, record, until, write

WAITING = "getComputedStyle(document.body, '::before').animationName"
# Trình duyệt cấm mọi trang lưu gì xuống máy, như khi mở ẩn danh ở vài nơi.
BLOCKED = """for (const name of ["localStorage", "sessionStorage"]) {
  const get = () => { throw new DOMException("cấm", "SecurityError"); };
  Object.defineProperty(window, name, { get });
}"""


def titles(page: Page) -> list[str]:
    return [view["problem"]["title"] for view in page.request.get("/api/problems").json()]


def test_a_double_click_writes_once(page: Page) -> None:
    held: list[Route] = []
    page.goto("/")
    page.locator("#title").fill("Bấm đúp")
    # Máy chủ chưa trả lời kịp thì người ta bấm thêm lần nữa.
    page.route("**/problems", held.append)
    save = page.get_by_role("button", name="Bắt đầu", exact=True)
    save.dblclick(no_wait_after=True)
    save.click(no_wait_after=True)
    assert len(held) == 1
    held[0].continue_()
    expect(page.get_by_role("heading", level=1)).to_have_text("Bấm đúp")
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
    page.locator("#title").fill("Gõ trong thang máy")
    page.context.set_offline(True)
    page.get_by_role("button", name="Bắt đầu", exact=True).click()
    expect(lost).to_be_visible()
    expect(page.locator("#title")).to_have_value("Gõ trong thang máy")
    page.context.set_offline(False)
    page.get_by_role("button", name="Bắt đầu", exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Gõ trong thang máy")
    expect(lost).to_be_hidden()
    # Trình duyệt chỉ được than đúng chuyện mất mạng.
    offline = ("ERR_INTERNET_DISCONNECTED", "htmx:sendError", "htmx:afterRequest")
    assert [e for e in no_browser_errors if not any(known in e for known in offline)] == []
    no_browser_errors.clear()


def test_reload_after_an_error(page: Page) -> None:
    page.goto("/")
    page.locator("#title").fill("   ")
    page.get_by_role("button", name="Bắt đầu", exact=True).click()
    expect(page.get_by_role("alert")).to_have_text("Tên không được để trống.")
    page.reload()
    expect(page.locator("#title")).to_be_visible()
    expect(page.get_by_role("alert")).to_have_count(0)


def test_enter_saves_and_never_deletes(page: Page) -> None:
    write(page, "Tên cũ", "Còn nguyên")
    page.get_by_role("link", name="Sửa", exact=True).click()
    name = page.get_by_label("Tên", exact=True)
    name.fill("Tên mới")
    name.press("Enter")
    expect(page.get_by_role("heading", level=1)).to_have_text("Tên mới")
    expect(page.locator(".prose").first).to_have_text("Còn nguyên")

    open_sample(page, "Đổi tên bằng Enter")
    page.locator(".node", has_text="Nợ thẻ").click()
    look = page.locator("#xem-nhanh")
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
    saved = page.locator("#ghi-chu").get_by_role("link", name="Ở hàng xóm nhà mình", exact=True)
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


def test_the_keyboard_is_never_lost(page: Page) -> None:
    """Trang thay đổi mà bàn phím rơi về đầu trang thì người nghe trang không biết có gì mới."""
    record(page, "Chỉ dùng bàn phím")
    # Gửi một form thì tới đúng câu hỏi vừa hiện ra.
    expect(page.get_by_role("heading", name=BEFORE)).to_be_focused()
    page.get_by_role("link", name="Bài học", exact=True).press("Enter")
    # Mở một trang thì tới tên của trang đó.
    expect(page.get_by_role("heading", level=1, name="17 bài học")).to_be_focused()
    page.goto("/notes")
    # Phím Tab đầu tiên là lối tắt qua cả thanh trên cùng.
    page.keyboard.press("Tab")
    skip = page.get_by_role("link", name="Tới nội dung")
    expect(skip).to_be_focused()
    expect(skip).to_be_in_viewport()
    page.keyboard.press("Enter")
    page.keyboard.press("Tab")
    expect(page.locator("main textarea")).to_be_focused()


def test_nothing_breaks_when_the_browser_remembers_nothing(page: Page) -> None:
    page.add_init_script(BLOCKED)
    record(page, "Trình duyệt cấm lưu")
    page.get_by_label(BEFORE).fill("Mở ẩn danh")
    page.get_by_role("button", name="Lưu và đi tiếp").click()
    expect(page.locator(".path [aria-current]")).to_have_text("Tìm nguyên nhân")
    write(page, "Vẫn lưu được", "x")
    # Màu vẫn đổi được, chỉ là tải lại trang thì về màu mặc định.
    page.get_by_role("button", name="Màu của trang").click()
    for choice in ("Than chì", "Tối"):
        page.get_by_role("button", name=choice, exact=True).click()
    for choice in ("Than chì", "Tối"):
        expect(page.get_by_role("button", name=choice, exact=True)).to_have_attribute(
            "aria-pressed", "true"
        )
