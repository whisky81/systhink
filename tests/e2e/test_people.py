"""App có đăng nhập, dùng qua trình duyệt thật: đăng ký, ai đang ở đây, nhắn admin, rời đi.

Máy chủ chạy ngay trong test, để đọc được mã trong hộp thư giả và tự đẩy đồng hồ.
"""

import threading
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Browser, Page, expect

from tests.e2e.steps import ASK
from tests.support import OWNER_EMAIL, Site, build_site

FRIEND = "ban@example.com"
type Open = Callable[[str], Page]


@pytest.fixture
def site(tmp_path: Path) -> Site:
    site = build_site(tmp_path / "app.db")
    site.clock.step = timedelta(0)
    return site


@pytest.fixture
def address(site: Site) -> Iterator[str]:
    server = uvicorn.Server(uvicorn.Config(site.app, port=0, log_level="error"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        assert thread.is_alive()
    port = server.servers[0].sockets[0].getsockname()[1]
    # Trình duyệt coi localhost là an toàn, nên cookie chỉ-HTTPS vẫn dùng được ở đây.
    yield f"http://localhost:{port}"
    server.should_exit = True
    thread.join()


@pytest.fixture
def visit(browser: Browser, address: str) -> Iterator[Callable[[], Page]]:
    """Mỗi lần gọi là một khách mới, trên một trình duyệt riêng cỡ điện thoại."""
    contexts, errors = [], []

    def open_app() -> Page:
        context = browser.new_context(
            base_url=address,
            viewport={"width": 390, "height": 780},
            reduced_motion="reduce",
            locale="vi-VN",
        )
        contexts.append(context)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto("/")
        return page

    yield open_app
    for context in contexts:
        context.close()
    assert [error for error in errors if "409" not in error] == []


def give_email(site: Site, page: Page, email: str) -> None:
    """Đăng ký và đăng nhập là một."""
    page.get_by_label("Vào bằng email của bạn").fill(email)
    page.get_by_role("button", name="Gửi mã cho tôi").click()
    code = page.get_by_label("Mã 8 số")
    expect(code).to_be_focused()
    expect(page.get_by_text(f"Mở hộp thư {email}")).to_be_visible()
    assert site.mailer.sent[-1][0] == email
    code.fill(site.mailer.sent[-1][1])
    page.get_by_role("button", name="Vào", exact=True).click()


@pytest.fixture
def sign_up(site: Site, visit: Callable[[], Page]) -> Open:
    def open_app(email: str) -> Page:
        page = visit()
        page.get_by_role("link", name="Đăng nhập").first.click()
        give_email(site, page, email)
        expect(page.get_by_label(ASK)).to_be_visible()
        return page

    return open_app


def test_read_first_and_sign_in_only_to_write(site: Site, visit: Callable[[], Page]) -> None:
    page = visit()
    page.get_by_role("link", name="Đọc bài đầu tiên").click()
    page.get_by_role("link", name="Bài sau").click()
    expect(page.get_by_role("heading", level=1)).to_contain_text("2.")
    expect(page.locator("lesson-toy output")).not_to_be_empty()
    page.get_by_role("link", name="Đăng nhập để ghi chú").click()
    give_email(site, page, FRIEND)
    # Quay lại đúng bài đang đọc dở, ngay chỗ viết.
    expect(page.get_by_role("heading", level=1)).to_contain_text("2.")
    page.get_by_label("Bạn thấy bài này ở đâu trong đời mình?").fill("Ở chỗ làm")
    page.get_by_role("button", name="Lưu ghi chú").click()
    expect(page.locator(".note")).to_contain_text("Ở chỗ làm")


def test_a_typo_in_the_email_is_easy_to_fix(site: Site, visit: Callable[[], Page]) -> None:
    page = visit()
    page.get_by_role("link", name="Đăng nhập").first.click()
    page.get_by_label("Vào bằng email của bạn").fill("bann@example.com")
    page.get_by_role("button", name="Gửi mã cho tôi").click()
    expect(page.get_by_text("Mở hộp thư bann@example.com")).to_be_visible()
    page.get_by_role("link", name="Xin mã khác").click()
    # Sửa chữ vừa gõ, không phải gõ lại từ đầu.
    expect(page.get_by_label("Vào bằng email của bạn")).to_have_value("bann@example.com")
    give_email(site, page, FRIEND)
    expect(page.get_by_label(ASK)).to_be_visible()
    # Vào được rồi thì máy này không giữ email đó nữa.
    assert page.evaluate("sessionStorage.getItem('email')") is None


def test_visitors_are_counted_live(site: Site, sign_up: Open, visit: Callable[[], Page]) -> None:
    owner = sign_up(OWNER_EMAIL)
    owner.clock.install()
    owner.goto("/admin")
    guests = owner.locator("[data-live] .guest strong")
    # Máy này đã xem trang đầu như một khách trước khi đăng nhập, nên đợi lượt đó hết hạn.
    site.clock.current += timedelta(minutes=2)
    owner.clock.fast_forward(10_000)
    expect(guests).to_have_text("0")
    guest = visit()
    with guest.expect_response("**/here"):
        guest.goto("/lessons/3")
    owner.clock.fast_forward(10_000)
    expect(guests).to_have_text("1")
    guest.close()
    site.clock.current += timedelta(minutes=2)
    owner.clock.fast_forward(10_000)
    expect(guests).to_have_text("0")


def test_the_dashboard_follows_who_is_here(site: Site, sign_up: Open) -> None:
    owner = sign_up(OWNER_EMAIL)
    owner.clock.install()
    owner.goto("/admin")
    count = owner.locator("[data-live] .now:not(.guest) strong")
    expect(count).to_have_text("1")

    friend = sign_up(FRIEND)
    friend.clock.install()
    friend.goto("/notes")
    # Không tải lại trang.
    owner.clock.fast_forward(10_000)
    expect(count).to_have_text("2")
    expect(owner.locator("[data-live]")).to_contain_text(FRIEND)

    # Ngồi đọc mà không bấm gì thì vẫn là đang ở đây.
    site.clock.current += timedelta(seconds=60)
    for page in (friend, owner):
        with page.expect_response("**/here"):
            page.clock.fast_forward(35_000)
    site.clock.current += timedelta(seconds=60)
    with owner.expect_response("**/admin/live"):
        owner.clock.fast_forward(10_000)
    expect(count).to_have_text("2")

    friend.close()
    site.clock.current += timedelta(seconds=30)
    with owner.expect_response("**/here"):
        owner.clock.fast_forward(35_000)
    owner.clock.fast_forward(10_000)
    expect(count).to_have_text("1")
    expect(owner.locator("[data-live]")).not_to_contain_text(FRIEND)


def test_a_new_person_finds_their_way(site: Site, sign_up: Open) -> None:
    page = sign_up(FRIEND)
    expect(page.get_by_role("heading", name="Bốn chặng, làm từng chặng một")).to_be_visible()
    page.get_by_role("button", name="Xem một ví dụ làm sẵn").click()
    expect(page.locator(".path [aria-current]")).to_have_text("Thử thay đổi")
    page.get_by_role("link", name="Vấn đề", exact=True).click()
    page.get_by_label(ASK).fill("Hết tiền")
    page.get_by_role("button", name="Ghi lại").click()
    page.get_by_role("link", name="Tiếp: nhìn chuyện ngay trước đó").click()
    page.get_by_label("Ngay trước lần gần nhất có chuyện gì?").fill("Đi ăn với bạn")
    page.get_by_role("button", name="Lưu và đi tiếp").click()
    expect(page.locator(".path [aria-current]")).to_have_text("Vẽ hệ thống")

    page.get_by_role("link", name="Nhắn admin").click()
    page.get_by_label("Bạn gặp chuyện gì").fill("Chào admin")
    page.get_by_role("button", name="Gửi").click()
    expect(page.get_by_role("status")).to_contain_text("Đã gửi")
    assert [reply_to for reply_to, _ in site.mailer.letters] == [FRIEND]


def test_leave_for_good(site: Site, sign_up: Open) -> None:
    page = sign_up(FRIEND)
    page.goto("/account")
    page.get_by_text("Xóa tài khoản", exact=True).click()
    confirm = page.get_by_label(f"Gõ {FRIEND} để xác nhận")
    confirm.fill("nham@example.com")
    page.get_by_role("button", name="Xóa vĩnh viễn").click()
    expect(page.get_by_role("alert")).to_contain_text("chưa khớp")
    confirm.fill(FRIEND)
    page.get_by_role("button", name="Xóa vĩnh viễn").click()
    expect(page.get_by_label("Vào bằng email của bạn")).to_be_visible()
    page.goto("/account")
    page.wait_for_url("**/login")
    assert site.access.census.usage() == {}
