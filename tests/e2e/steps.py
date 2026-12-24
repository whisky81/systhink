from pathlib import Path

from playwright.sync_api import Page, expect

ASK = "Chuyện gì cứ lặp lại với bạn?"
# Chữ nằm ngoài khung hình, hoặc hai dòng chữ đè lên nhau.
SPILLS = (Path(__file__).parent / "spills.js").read_text(encoding="utf-8")


def record(page: Page, title: str) -> None:
    page.goto("/")
    page.get_by_label(ASK).fill(title)
    page.get_by_role("button", name="Ghi lại").click()
    expect(page.get_by_role("link", name=title).first).to_be_visible()


def write(page: Page, title: str, body: str) -> None:
    page.goto("/notes/new")
    page.get_by_label("Tên", exact=True).fill(title)
    page.get_by_label("Viết ghi chú").fill(body)
    page.get_by_role("button", name="Lưu", exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_have_text(title)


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
