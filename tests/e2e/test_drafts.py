"""Chữ viết dở: không mất khi tải lại hay bấm nhầm, và chỉ biến mất khi đã lưu."""

from playwright.sync_api import Dialog, Page, expect

from tests.e2e.steps import BEFORE, record, write

KEPT = "() => Object.keys(sessionStorage).filter((key) => key.startsWith('nhap:'))"


def test_words_wait_until_they_are_saved(page: Page) -> None:
    area, unsaved = page.get_by_label("Viết ghi chú"), page.get_by_text("Chưa lưu", exact=True)
    page.goto("/notes/new")
    expect(unsaved).to_be_hidden()
    area.fill("Viết được nửa câu")
    expect(unsaved).to_be_visible()
    page.get_by_role("link", name="Bài học", exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_have_text("17 bài học")

    page.goto("/notes/new")
    expect(area).to_have_value("Viết được nửa câu")
    # Nói rõ là chưa lưu, để không ai tưởng chữ này đã nằm trên máy chủ.
    expect(page.locator(".draft")).to_contain_text("Chữ bạn viết dở, chưa lưu.")
    page.get_by_role("button", name="Lưu", exact=True).click()
    expect(page.locator(".prose").first).to_have_text("Viết được nửa câu")
    assert page.evaluate(KEPT) == []
    page.goto("/notes/new")
    expect(area).to_have_value("")


def test_words_can_be_dropped(page: Page) -> None:
    record(page, "Bỏ chữ viết dở")
    page.get_by_label(BEFORE).fill("Nhớ nhầm")
    page.reload()
    expect(page.get_by_label(BEFORE)).to_have_value("Nhớ nhầm")
    page.get_by_role("button", name="Bỏ đi").click()
    expect(page.get_by_label(BEFORE)).to_have_value("")
    page.reload()
    expect(page.get_by_label(BEFORE)).to_have_value("")
    expect(page.locator(".draft")).to_have_count(0)


def test_an_unfinished_edit_is_easy_to_find_again(page: Page) -> None:
    write(page, "Đang sửa dở", "bản đã lưu")
    page.get_by_role("link", name="Sửa", exact=True).click()
    page.get_by_label("Viết ghi chú").fill("bản đang sửa")
    page.go_back()
    # Trang chỉ đọc cho xem bản đã lưu, và nói là còn chữ chưa lưu.
    expect(page.locator(".prose").first).to_have_text("bản đã lưu")
    page.get_by_role("link", name="Viết tiếp").click()
    expect(page.get_by_label("Viết ghi chú")).to_have_value("bản đang sửa")


def test_the_browser_asks_before_closing_over_unsaved_words(page: Page) -> None:
    asked: list[str] = []

    def stay(dialog: Dialog) -> None:
        asked.append(dialog.type)
        dialog.accept()

    page.on("dialog", stay)
    page.goto("/notes/new")
    # Trình duyệt chỉ hỏi khi người dùng đã chạm vào trang.
    page.get_by_label("Viết ghi chú").click()
    page.keyboard.type("Chưa kịp lưu")
    page.reload()
    assert asked == ["beforeunload"]
    # Lưu rồi thì đi đâu cũng không bị hỏi.
    page.get_by_role("button", name="Lưu", exact=True).click()
    expect(page.locator(".prose").first).to_have_text("Chưa kịp lưu")
    page.reload()
    assert asked == ["beforeunload"]


def test_two_tabs_editing_one_note_keep_both(page: Page) -> None:
    write(page, "Hai thẻ cùng sửa", "bản đầu")
    page.get_by_role("link", name="Sửa", exact=True).click()
    area = page.get_by_label("Viết ghi chú")
    expect(area).to_have_value("bản đầu")
    other = page.context.new_page()
    other.goto(page.url)
    other.get_by_label("Viết ghi chú").fill("sửa ở thẻ kia")
    other.get_by_role("button", name="Lưu", exact=True).click()
    expect(other.locator(".prose").first).to_have_text("sửa ở thẻ kia")
    other.close()

    area.fill("sửa ở thẻ này")
    page.get_by_role("button", name="Lưu", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("vừa được sửa ở nơi khác")
    expect(area).to_have_value("sửa ở thẻ này")
    page.get_by_role("button", name="Lưu", exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Hai thẻ cùng sửa (2)")
    expect(page.locator(".prose").first).to_have_text("sửa ở thẻ này")
    assert page.evaluate(KEPT) == []
    page.goto("/notes")
    first = page.locator(".note", has=page.get_by_role("link", name="Hai thẻ cùng sửa", exact=True))
    expect(first.locator(".brief")).to_have_text("sửa ở thẻ kia")
