"""App có đăng nhập, dùng qua trình duyệt thật: thử trước, đăng ký, ai đang ở đây, rời đi.

Máy chủ chạy ngay trong test, để đọc được mã trong hộp thư giả và tự đẩy đồng hồ.
"""

import re
from datetime import timedelta

from playwright.sync_api import expect

from tests.e2e.conftest import SignUp, Visit
from tests.e2e.steps import BEFORE, give_email
from tests.support import OWNER_EMAIL, Site

FRIEND, OTHER = "ban@example.com", "khac@example.com"
# HTMX tự nhớ địa chỉ trang đang mở, không kèm chữ nào của người dùng.
REMEMBERED = "() => Object.keys(sessionStorage).filter((key) => !key.startsWith('htmx'))"


def test_two_taps_show_what_the_app_is_about(visit: Visit) -> None:
    page = visit()
    demo = page.locator("loop-demo")
    for _ in range(2):
        demo.get_by_role("button", name="Uống thêm một ly").click()
    expect(demo.get_by_role("status")).to_contain_text("cái vòng này đang chạy")
    demo.get_by_role("button", name="Thôi uống sau 2 giờ chiều").click()
    expect(demo.get_by_role("status")).to_contain_text("Cắt đúng một mũi tên")
    expect(demo.locator(".arrow.gone")).to_have_count(1)
    demo.get_by_role("button", name="Tìm vòng của bạn").click()
    expect(page.get_by_label("Chuyện gì cứ lặp lại với bạn?")).to_be_focused()


def test_a_story_told_before_signing_in_is_kept(site: Site, visit: Visit) -> None:
    page = visit()
    page.get_by_label("Chuyện gì cứ lặp lại với bạn?").fill("Hết tiền trước kỳ lương")
    page.get_by_role("button", name="Bắt đầu").click()
    expect(page.locator("[data-told]")).to_contain_text("Hết tiền trước kỳ lương")
    # Chữ của người dùng không bao giờ nằm trong địa chỉ trang.
    expect(page).to_have_url(re.compile("/login$"))
    give_email(site, page, FRIEND)
    expect(page.get_by_role("heading", level=1)).to_have_text("Hết tiền trước kỳ lương")
    expect(page.get_by_label(BEFORE)).to_be_visible()
    page.goto("/")
    expect(page.locator(".problem")).to_have_count(1)
    expect(page.locator("#title")).to_have_value("")


def test_read_first_and_sign_in_only_to_write(site: Site, visit: Visit) -> None:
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


def test_a_typo_in_the_email_is_easy_to_fix(site: Site, visit: Visit) -> None:
    page = visit()
    page.get_by_role("link", name="Đăng nhập").first.click()
    page.get_by_label("Vào bằng email của bạn").fill("bann@example.com")
    page.get_by_role("button", name="Gửi mã cho tôi").click()
    expect(page.get_by_text("Mở hộp thư bann@example.com")).to_be_visible()
    page.get_by_role("link", name="Xin mã khác").click()
    # Sửa chữ vừa gõ, không phải gõ lại từ đầu.
    expect(page.get_by_label("Vào bằng email của bạn")).to_have_value("bann@example.com")
    give_email(site, page, FRIEND)
    expect(page.locator("#title")).to_be_visible()
    # Vào được rồi thì máy này không giữ email đó nữa.
    assert page.evaluate("sessionStorage.getItem('email')") is None


def test_an_expired_session_loses_no_words(site: Site, sign_up: SignUp) -> None:
    page = sign_up(FRIEND)
    page.goto("/notes/new")
    page.get_by_label("Viết ghi chú").fill("Viết dở thì hết phiên")
    site.clock.skip(31)
    page.get_by_role("button", name="Lưu", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("chữ vừa viết vẫn còn")
    give_email(site, page, FRIEND)
    # Vào lại đúng trang đang viết, chữ còn nguyên.
    expect(page).to_have_url(re.compile("/notes/new$"))
    expect(page.get_by_label("Viết ghi chú")).to_have_value("Viết dở thì hết phiên")
    page.get_by_role("button", name="Lưu", exact=True).click()
    expect(page.locator(".prose").first).to_have_text("Viết dở thì hết phiên")


def test_signing_out_leaves_nothing_behind(sign_up: SignUp) -> None:
    page = sign_up(FRIEND)
    page.goto("/notes")
    page.locator("main textarea").fill("Máy dùng chung")
    page.goto("/account")
    # Nói trước là còn chữ chưa lưu, vì đăng xuất thì chữ đó mất.
    expect(page.get_by_text("Thẻ này còn chữ viết dở chưa lưu.")).to_be_visible()
    page.get_by_role("button", name="Đăng xuất máy này").click()
    expect(page.get_by_label("Vào bằng email của bạn")).to_be_visible()
    assert page.evaluate(REMEMBERED) == []


def test_words_of_one_person_never_reach_the_next(site: Site, sign_up: SignUp) -> None:
    page = sign_up(FRIEND)
    page.goto("/notes/new")
    page.get_by_label("Viết ghi chú").fill("Của riêng tôi")
    # Hết phiên chứ không bấm đăng xuất, rồi người khác vào trên cùng máy.
    page.context.clear_cookies()
    page.goto("/login")
    give_email(site, page, OTHER)
    page.goto("/notes/new")
    expect(page.get_by_label("Viết ghi chú")).to_have_value("")
    assert [key for key in page.evaluate(REMEMBERED) if key.startswith("nhap:")] == []


def test_an_old_tab_cannot_write_into_another_account(site: Site, sign_up: SignUp) -> None:
    old = sign_up(FRIEND)
    old.goto("/notes/new")
    old.get_by_label("Viết ghi chú").fill("Chữ của người thứ nhất")
    new = old.context.new_page()
    new.goto("/account")
    new.get_by_role("button", name="Đăng xuất máy này").click()
    give_email(site, new, OTHER)
    # Thẻ cũ vẫn mở trang của người trước, nhưng trình duyệt giờ là của người sau.
    old.get_by_role("button", name="Lưu", exact=True).click()
    expect(old.get_by_text("Trình duyệt này đã đăng nhập tài khoản khác")).to_be_visible()
    expect(old.get_by_label("Viết ghi chú")).to_have_value("Chữ của người thứ nhất")
    new.goto("/notes")
    expect(new.get_by_text("Chưa có ghi chú nào.")).to_be_visible()


def test_days_follow_the_place_you_are_in(site: Site, visit: Visit) -> None:
    """Ở California lúc này vẫn còn là hôm trước, dù máy chủ đặt ở đâu."""
    page = visit(zone="America/Los_Angeles")
    assert site.clock.current.isoformat().startswith("2026-01-01T05:00")
    page.get_by_label("Chuyện gì cứ lặp lại với bạn?").fill("Ngủ muộn")
    page.get_by_role("button", name="Bắt đầu").click()
    give_email(site, page, FRIEND)
    page.get_by_label(BEFORE).fill("Xem phim")
    page.get_by_role("button", name="Lưu và đi tiếp").click()
    expect(page.locator(".timeline summary")).to_contain_text("21:00, 31/12/2025")


def test_visitors_are_counted_live(site: Site, sign_up: SignUp, visit: Visit) -> None:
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


def test_the_dashboard_follows_who_is_here(site: Site, sign_up: SignUp) -> None:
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


def test_a_new_person_finds_their_way(site: Site, sign_up: SignUp) -> None:
    page = sign_up(FRIEND)
    # Trang đầu tiên sau khi vào chỉ hỏi một câu.
    expect(page.get_by_role("heading", level=1)).to_have_text("Chuyện gì cứ lặp lại với bạn?")
    # Ví dụ đã đi hết cả bốn chặng, để thấy trước là sẽ tới đâu.
    page.get_by_role("button", name="Xem một ví dụ làm sẵn").click()
    expect(page.locator(".path .done")).to_have_count(4)
    expect(page.get_by_role("heading", name="Có tác dụng rồi.")).to_be_visible()
    page.get_by_role("link", name="Vấn đề", exact=True).click()
    page.get_by_label("Còn chuyện gì khác cứ lặp lại?").fill("Hết tiền")
    page.get_by_role("button", name="Bắt đầu", exact=True).click()
    page.get_by_label(BEFORE).fill("Đi ăn với bạn")
    page.get_by_role("button", name="Lưu và đi tiếp").click()
    expect(page.locator(".path [aria-current]")).to_have_text("Tìm nguyên nhân")

    page.get_by_role("link", name="Nhắn admin").click()
    page.get_by_label("Bạn gặp chuyện gì").fill("Chào admin")
    page.get_by_role("button", name="Gửi").click()
    expect(page.locator("main").get_by_role("status")).to_contain_text("Đã gửi")
    assert [reply_to for reply_to, _ in site.mailer.letters] == [FRIEND]


def test_leave_for_good(site: Site, sign_up: SignUp) -> None:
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
