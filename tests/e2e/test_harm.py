"""Viết dữ liệu độc vào mọi chỗ rồi mở từng trang bằng trình duyệt thật.

Test ở lớp security chỉ đọc HTML. Ở đây còn có JavaScript: nhãn của cảnh 3D, tên sao, ô xem nhanh
và ô tìm.
"""

import pytest
from playwright.sync_api import Page, expect

# Chạy được ở đâu thì để lại dấu ở đó. Mỗi kiểu nhắm vào một chỗ khác nhau của trang.
HARM = [
    "<img src=x onerror=pwned()>",
    '"><script>pwned()</script>',
    "'\"onmouseover=pwned() x='",
    "</script><script>pwned()</script>",
    "<svg/onload=pwned()>",
    "[x](javascript:pwned())",
]
FOUND = """() => [...document.querySelectorAll(
  "script:not([src]):not([type='application/json']), iframe, object, embed, img, main svg[onload]"
)].concat([...document.querySelectorAll("*")].filter((it) => [...it.attributes].some(
  ({ name, value }) => name.startsWith("on") || /^\\s*javascript:/i.test(value)
))).map((it) => it.outerHTML.slice(0, 120))"""


@pytest.fixture
def watched(page: Page) -> Page:
    """Trình duyệt chặn script lạ và báo ra console, nên conftest cũng bắt được lần thử hỏng."""
    page.add_init_script("window.ran = []; window.pwned = () => window.ran.push(location.pathname)")
    page.emulate_media(reduced_motion="no-preference")
    return page


def clean(page: Page) -> None:
    assert page.evaluate("window.ran") == []
    assert page.evaluate(FOUND) == []


def make(page: Page, path: str, **body: object) -> str:
    answer = page.request.post(f"/api{path}", data=body)
    assert answer.status == 201, answer.text()
    made: str = answer.json()["id"]
    return made


@pytest.mark.parametrize("harm", HARM, ids=range(len(HARM)))
def test_harmful_text_is_only_text(watched: Page, harm: str) -> None:
    problem = make(watched, "/problems", title=harm)
    make(watched, f"/problems/{problem}/events", what=harm, just_before=harm)
    make(watched, f"/problems/{problem}/changes", action=harm, level=1, review_after_days=14)
    make(watched, f"/problems/{problem}/quick-fixes", used_on="2026-01-01", amount=5)
    # Tên một mục dài tối đa 60 ký tự.
    first = make(watched, f"/problems/{problem}/map/nodes", name=harm, stock=True)
    second = make(watched, f"/problems/{problem}/map/nodes", name=f"2{harm}")
    link = {"source_id": first, "target_id": second, "relation": "more"}
    make(watched, f"/problems/{problem}/map/links", **link)
    # Tên ghi chú không nhận những ký tự có nghĩa riêng trong [[liên kết]].
    name = harm.translate(str.maketrans("", "", "[]|#^"))
    body = f"{harm}\n\n[[{harm}]] #{harm}\n\n| {harm} |\n| - |\n| {harm} |\n"
    note = make(watched, "/notes", title=name, body=body)
    make(watched, f"/map/nodes/{first}/pins", note_id=note)

    for path in (
        *("/", "/systems", "/notes", "/data", f"/problems/{problem}", f"/notes/{note}"),
        *(f"/notes/{note}/edit", f"/problems/{problem}/map?node={first}"),
    ):
        watched.goto(path)
        clean(watched)

    # Bầu trời ghi chú, rồi chạm một ngôi sao để xem nhanh.
    watched.goto("/notes/graph")
    star = watched.locator(f'note-sky a[href="/notes/{note}"]')
    expect(star).to_have_text(name)
    star.dispatch_event("click")
    look = watched.get_by_role("dialog", name="Xem nhanh")
    expect(look.get_by_role("heading", level=2)).to_have_text(name)
    clean(watched)

    # Cảnh 3D vẽ tên bằng JavaScript.
    watched.goto(f"/problems/{problem}/map")
    scene = watched.locator("anime-map")
    expect(scene).to_have_attribute("data-state", "3d")
    expect(scene.locator(f'.name3d[data-node="{first}"]')).to_contain_text(harm)
    clean(watched)

    # Ô tìm nhanh, và gợi ý khi gõ [[ trong ghi chú.
    watched.goto("/notes/new")
    watched.keyboard.press("Control+k")
    finder = watched.locator("#tim-nhanh")
    finder.get_by_role("searchbox").fill(name)
    expect(finder.locator(f'a[href="/notes/{note}"]')).to_have_text(name)
    clean(watched)
    watched.keyboard.press("Escape")
    area = watched.get_by_label("Viết ghi chú")
    area.press_sequentially(f"[[{name[:4]}")
    watched.locator(".names button", has_text=name).first.click()
    expect(area).to_have_value(f"[[{name}]]")
    clean(watched)
    # Trả chỗ cho lần thử sau: cùng lúc chỉ có 3 thay đổi đang chạy.
    assert watched.request.delete(f"/api/problems/{problem}").ok
