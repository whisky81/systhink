from playwright.sync_api import Page, expect


def record(page: Page, title: str) -> None:
    page.goto("/")
    page.get_by_label("Chuyện gì vừa hỏng?").fill(title)
    page.get_by_role("button", name="Ghi lại").click()
    expect(page.get_by_role("link", name=title).first).to_be_visible()
