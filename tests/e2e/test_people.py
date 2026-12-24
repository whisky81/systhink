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
def sign_up(browser: Browser, site: Site, address: str) -> Iterator[Open]:
    """Đăng ký và đăng nhập là một. Mỗi người một trình duyệt riêng, cỡ điện thoại."""
    contexts, errors = [], []

    def open_app(email: str) -> Page:
        context = browser.new_context(
            base_url=address, viewport={"width": 390, "height": 780}, reduced_motion="reduce"
        )
        contexts.append(context)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto("/")
        page.get_by_label("Vào bằng email của bạn").fill(email)
        page.get_by_role("button", name="Gửi mã cho tôi").click()
        code = page.get_by_label("Mã 8 số")
        expect(code).to_be_focused()
        assert site.mailer.sent[-1][0] == email
        code.fill(site.mailer.sent[-1][1])
        page.get_by_role("button", name="Vào", exact=True).click()
        expect(page.get_by_label("Chuyện gì vừa hỏng?")).to_be_visible()
        return page

    yield open_app
    for context in contexts:
        context.close()
    assert [error for error in errors if "409" not in error] == []


def test_the_dashboard_follows_who_is_here(site: Site, sign_up: Open) -> None:
    owner = sign_up(OWNER_EMAIL)
    owner.clock.install()
    owner.goto("/admin")
    count = owner.locator("[data-live] strong")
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
    steps = page.get_by_role("listitem").filter(has_text="Ghi một chuyện cứ lặp lại")
    expect(steps).not_to_have_class("done")
    page.get_by_label("Chuyện gì vừa hỏng?").fill("Hết tiền")
    page.get_by_role("button", name="Ghi lại").click()
    expect(steps).to_have_class("done")
    page.get_by_role("link", name="Điền chuyện xảy ra ngay trước đó").click()
    page.get_by_label("Ngay trước đó có chuyện gì?").first.fill("Đi ăn với bạn")
    page.get_by_role("button", name="Lưu", exact=True).first.click()
    page.get_by_role("link", name="Vấn đề", exact=True).click()
    expect(page.locator(".start .done")).to_have_count(2)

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
