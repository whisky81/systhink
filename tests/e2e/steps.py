"""Những bước mà nhiều test trình duyệt cùng đi."""

from pathlib import Path

from playwright.sync_api import Locator, Page, expect

from tests.support import Site

# Câu hỏi đầu tiên của một vấn đề, và câu hỏi đầu tiên của một hình vẽ.
BEFORE = "Lần gần nhất, ngay trước đó có gì?"
MIDDLE = "Nhìn vào đâu là biết chuyện này đang đỡ?"
# Chữ nằm ngoài khung hình, hoặc hai dòng chữ đè lên nhau.
SPILLS = (Path(__file__).parent / "spills.js").read_text(encoding="utf-8")


def record(page: Page, title: str) -> None:
    """Ghi một chuyện ở trang đầu. Xong thì đang ở trang của nó."""
    page.goto("/")
    page.locator("#title").fill(title)
    page.get_by_role("button", name="Bắt đầu", exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_have_text(title)


def open_sample(page: Page, title: str) -> Locator:
    """Một chuyện mới với hình mẫu có sáu mục."""
    record(page, title)
    page.get_by_role("link", name="Không nhớ, đi tiếp").click()
    page.get_by_text("Xem một hình mẫu trước").click()
    page.get_by_role("button", name="Mở mẫu").click()
    expect(page.locator(".node")).to_have_count(6)
    return page.locator("anime-map")


def add_first_item(page: Page, name: str) -> None:
    page.get_by_label(MIDDLE).fill(name)
    page.get_by_role("button", name="Tiếp", exact=True).click()
    expect(page.locator(".node", has_text=name)).to_be_visible()


def write(page: Page, title: str, body: str) -> None:
    page.goto("/notes/new")
    page.get_by_label("Tên", exact=True).fill(title)
    page.get_by_label("Viết ghi chú").fill(body)
    page.get_by_role("button", name="Lưu", exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_have_text(title)


def give_email(site: Site, page: Page, email: str) -> None:
    """Từ trang đăng nhập tới lúc đã vào. Gõ đủ tám số là trang tự gửi, không phải bấm gì."""
    page.get_by_label("Vào bằng email của bạn").fill(email)
    page.get_by_role("button", name="Gửi mã cho tôi").click()
    code = page.get_by_label("Mã 8 số")
    expect(code).to_be_focused()
    expect(page.get_by_text(f"Mở hộp thư {email}")).to_be_visible()
    assert site.mailer.sent[-1][0] == email
    code.fill(site.mailer.sent[-1][1])
    expect(code).to_have_count(0)


def spills(page: Page) -> list[str]:
    """Từng chỗ sai, viết ra để đọc được ngay."""
    found: list[str] = page.evaluate(SPILLS)
    return found


def until(page: Page, question: str) -> None:
    """Đợi tới khi câu trả lời là có. wait_for_function của Playwright cần eval, thứ CSP cấm."""
    for _ in range(100):
        if page.evaluate(question):
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"Đợi mãi không thấy: {question}")


def too_wide(page: Page) -> int:
    """Số pixel trang bị tràn ngang, sau khi mở hết những phần đang gập."""
    page.evaluate(
        "document.querySelectorAll('details').forEach((folded) => { folded.open = true; })"
    )
    extra: int = page.evaluate("document.documentElement.scrollWidth - innerWidth")
    return max(extra, 0)
