"""Bài học trên màn hình điện thoại: chữ trong hình đọc được, và hình nào cũng kéo thử được."""

import pytest
from playwright.sync_api import Locator, Page, expect

from tests.e2e.steps import spills, too_wide

LESSONS = range(1, 18)


@pytest.fixture
def phone(page: Page) -> Page:
    page.set_viewport_size({"width": 390, "height": 780})
    return page


def push(toy: Locator, name: str, key: str) -> None:
    """Kéo một thanh tới tận cùng bằng bàn phím, như người không dùng chuột."""
    toy.get_by_role("slider", name=name).press(key)


@pytest.mark.parametrize("width", [320, 390, 1280])
def test_words_stay_inside_their_pictures(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    wrong: list[str] = []
    for number in LESSONS:
        page.goto(f"/lessons/{number}")
        wrong += [f"bài {number}: {found}" for found in spills(page)]
        if extra := too_wide(page):
            wrong.append(f"bài {number}: trang rộng thừa {extra} pixel")
    assert wrong == []


def test_words_stay_inside_while_playing(phone: Page) -> None:
    """Đẩy mọi thanh tới cả hai đầu và bấm mọi nút của cả 17 hình."""
    wrong: list[str] = []
    for number in LESSONS:
        phone.goto(f"/lessons/{number}")
        toy = phone.locator("lesson-toy")
        said = toy.locator("output")
        expect(said).not_to_be_empty()
        answers = [said.text_content()]

        def look(*, after: str, lesson: int = number, heard: list[str | None] = answers) -> None:
            heard.append(phone.locator("lesson-toy output").text_content())
            wrong.extend(f"bài {lesson}, {after}: {found}" for found in spills(phone))

        for slider in toy.locator("input").all():
            for key in ("End", "Home"):
                slider.press(key)
                look(after=key)
        for button in toy.locator("button").all():
            if button.is_enabled():
                button.click()
                look(after="bấm nút")
        if len(set(answers)) == 1:
            # Hình có dòng thời gian thì trả lời ở khung hình sau, nên đợi nó.
            expect(said).not_to_have_text(answers[0] or "")
    assert wrong == []


# Một con số đã tính tay cho mỗi hình có số.
@pytest.mark.parametrize(
    ("number", "moves", "answer"),
    [
        (4, [("Lãi mỗi năm", "Home")], "Lãi 0%: sau 30 năm được 10 triệu."),
        (4, [("Lãi mỗi năm", "End")], "Lãi 12%: sau 30 năm được 300 triệu"),
        (9, [("Dời điểm tựa", "End")], "Đẩy 10 ký nâng được 55 ký."),
        (10, [("Làm mỗi tuần", "End")], "một năm được 364 lần"),
        (11, [("Số bước phải đi", "Home")], "khoảng 8 trong 10 buổi tối"),
        (12, [("Lãi thẻ mỗi tháng", "Home")], "tháng 6 vẫn thiếu 6 triệu"),
        (13, [("Lịch đã kín", "End")], "tràn ra 25%"),
        (14, [("Tự chuyển đi ngày nhận lương", "End")], "Một năm sau Tom có 7.200 đô"),
        (15, [("Chờ khách duyệt", "Home")], "Một dự án mất 4 ngày. Rút khâu chờ 6 ngày"),
    ],
)
def test_toys_know_the_answer(
    phone: Page, number: int, moves: list[tuple[str, str]], answer: str
) -> None:
    phone.goto(f"/lessons/{number}")
    toy = phone.locator("lesson-toy")
    for name, key in moves:
        push(toy, name, key)
    expect(toy.locator("output")).to_contain_text(answer)


def test_the_kitchen_teaches_the_bottleneck(phone: Page) -> None:
    phone.goto("/lessons/8")
    toy = phone.locator("lesson-toy")
    for _ in range(3):
        toy.get_by_role("button", name="Nướng +10").click()
    for name in ("Sơ chế +10", "Bày món +10"):
        toy.get_by_role("button", name=name).click()
    expect(toy.locator("output")).to_contain_text("40 suất, nhiều nhất có thể.")
    expect(toy.get_by_role("button", name="Ướp +10")).to_be_disabled()
    toy.get_by_role("button", name="Làm lại").click()
    expect(toy.locator("output")).to_contain_text("Bạn có 5 lần nâng cấp.")


def test_read_lessons_are_marked(phone: Page) -> None:
    phone.goto("/lessons")
    expect(phone.locator(".trail .read")).to_have_count(0)
    phone.locator(".trail a").first.click()
    phone.locator("lesson-end").scroll_into_view_if_needed()
    phone.get_by_role("link", name="Bài học", exact=True).click()
    expect(phone.locator(".trail .read")).to_have_count(1)
