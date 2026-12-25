import re
import runpy
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from systhink.domain.quick_fix import MAX_AMOUNT
from systhink.domain.text import MAX_TITLE_LENGTH
from systhink.web import main
from systhink.web.api import MAX_NOTE
from systhink.web.markdown import render
from tests.support import ROOT, FakeClock, build_test_app, tracked_engine


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def client(tmp_path: Path, clock: FakeClock) -> Iterator[TestClient]:
    with TestClient(build_test_app(tmp_path / "app.db", clock)) as client:
        yield client


def problem(client: TestClient, title: str = "Hết tiền") -> str:
    return str(client.post("/api/problems", json={"title": title}).json()["id"])


# API


def test_create_then_read(client: TestClient) -> None:
    created = client.post("/api/problems", json={"title": " Hết  tiền "})
    assert created.status_code == 201
    assert created.json() == {
        "id": "id-1",
        "title": "Hết tiền",
        "created_at": "2026-01-01T05:00:01Z",
        "purpose": "",
        "closed_at": None,
    }
    assert client.get("/api/problems/id-1").json()["problem"] == created.json()


def test_list_is_newest_first(client: TestClient) -> None:
    for title in ("một", "hai", "ba"):
        problem(client, title)
    titles = [view["problem"]["title"] for view in client.get("/api/problems").json()]
    assert titles == ["ba", "hai", "một"]


@pytest.mark.parametrize("title", ["   ", "\x00", "\x85"])  # hai ca sau do fuzz tìm ra
def test_blank_title_is_rejected_and_not_stored(client: TestClient, title: str) -> None:
    response = client.post("/api/problems", json={"title": title})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "title"]
    assert client.get("/api/problems").json() == []


def test_errors_say_why(client: TestClient) -> None:
    missing = client.get("/api/problems/khong-co")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Không tìm thấy. Có thể nó đã bị xóa."}
    url = f"/api/problems/{problem(client)}/close"
    assert client.post(url).status_code == 200
    again = client.post(url)
    assert again.status_code == 409
    assert again.json() == {"detail": "Vấn đề này đã đóng rồi."}


@pytest.mark.parametrize(
    "bad", [{"level": "3"}, {"level": True}, {"level": 5}, {"review_after_days": 0}, {"la": 1}]
)
def test_api_is_strict_about_types(client: TestClient, bad: dict[str, object]) -> None:
    body = {"action": "x", "level": 3, "review_after_days": 5}
    url = f"/api/problems/{problem(client)}/changes"
    assert client.post(url, json=body | bad).status_code == 422
    assert client.post(url, json=body).status_code == 201


def test_api_covers_every_step(client: TestClient, clock: FakeClock) -> None:
    pid = problem(client)
    base = f"/api/problems/{pid}"
    assert client.put(f"{base}/purpose", json={"purpose": "a"}).json()["purpose"] == "a"
    when = "2025-12-31T23:00:00+07:00"
    event = client.post(f"{base}/events", json={"occurred_at": when}).json()
    assert event["occurred_at"] == when
    text = {"what": "a", "just_before": "b"}
    assert client.put(f"/api/events/{event['id']}", json=text).json().items() >= text.items()
    assert client.delete(f"/api/events/{event['id']}").status_code == 204
    assert client.delete(f"/api/events/{event['id']}").status_code == 404

    plan = {"action": "x", "level": 1, "review_after_days": 1}
    change = client.post(f"{base}/changes", json=plan).json()
    url = f"/api/changes/{change['id']}"
    assert client.put(f"{url}/check-ins/2026-01-01", json={"done": True}).json()["done"] is True
    clock.skip(1)
    judged = client.post(f"{url}/review", json={"outcome": "failed"}).json()
    assert judged["outcome"] == "failed"

    use = client.post(f"{base}/quick-fixes", json={"used_on": "2026-01-01"}).json()
    assert client.delete(f"/api/quick-fixes/{use['id']}").status_code == 204

    note = client.post("/api/notes", json={"body": "a"}).json()
    url = f"/api/notes/{note['id']}"
    assert client.put(url, json={"body": "b", "lesson": 2}).json()["body"] == "b"
    assert client.get(url).json()["lesson"] == 2
    assert [n["id"] for n in client.get("/api/notes?q=B&lesson=2").json()] == [note["id"]]
    assert client.post("/api/import", json=client.get("/api/export").json()).status_code == 409
    assert client.delete(url).status_code == 204
    assert client.post("/api/import", json={}).status_code == 409


def test_docs_page_still_works(client: TestClient) -> None:
    assert "content-security-policy" not in client.get("/docs").headers


# Trang


def line(text: str) -> str:
    """Trang thành một dòng chữ: bỏ thẻ và gộp khoảng trắng, như người đọc nhìn thấy."""
    return " ".join(re.sub(r"<[^>]*>", " ", text).split())


def test_every_page_of_a_full_round(client: TestClient, clock: FakeClock) -> None:
    page = "/problems/id-1"
    first = client.post("/problems", data={"title": "Hết tiền"})
    # Ngày đầu tiên chỉ có một câu hỏi, và nó hỏi về đúng lần vừa ghi.
    assert first.url.path == page
    assert "Lần gần nhất, ngay trước đó có gì?" in first.text
    assert first.text.count("<section") == 2
    assert "Đã xảy ra 1 lần" in client.get("/").text
    # Vừa bấm "Lại xảy ra" thì hỏi ngay về lần đó, khi người ta còn nhớ.
    noted = client.post(f"{page}/again")
    assert "Đã ghi lúc 12:00, 01/01/2026" in noted.text
    assert "Đã 2 lần rồi" in client.get(page).text
    old = {"occurred_at": "2025-12-01T08:30", "just_before": "nhận lương"}
    text = client.post(f"{page}/events", data=old).text
    assert "08:30, 01/12/2025" in text
    assert "Đã 3 lần rồi" in text
    for event in re.findall(rf'action="{page}/events/([\w-]+)"', text):
        text = client.post(f"{page}/events/{event}", data={"just_before": "nhận lương"}).text
    assert "lần rồi. Ghi nốt" not in text

    plan = {"action": "Chuyển tự động", "review_after_days": "10"}
    text = client.post(f"{page}/changes", data=plan).text
    assert "Đang thử: Chuyển tự động" in text
    assert "Mỗi ngày trả lời một câu, tới 11/01/2026 app sẽ hỏi có đỡ không." in text
    assert "Có tác dụng" not in text
    change = re.search(r"changes/([\w-]+)/check-in", text)
    assert change is not None
    url = f"{page}/changes/{change[1]}"
    checked = client.post(
        f"{url}/check-in", data={"day": "2026-01-01", "done": "true", "back": "home"}
    )
    assert checked.url.path == "/"
    assert 'value="true" aria-pressed="true"' in checked.text
    assert "Xong hôm nay. Đã làm 1 ngày, tới 11/01/2026 app sẽ hỏi có đỡ không." in checked.text
    clock.skip(10)
    assert "Tới hẹn rồi: có tác dụng không?" in client.get("/").text
    due = client.get(page).text
    assert "Bạn đã làm 1 trong 10 ngày." in due
    # Có số để nhìn thì mới chấm được, thay vì nhớ lại bằng cảm giác.
    assert "10 ngày vừa rồi không xảy ra lần nào 10 ngày trước khi thử xảy ra 2 lần" in line(due)
    text = client.post(f"{url}/review", data={"outcome": "worked", "learned": "tốt"}).text
    assert "Có tác dụng rồi." in text
    assert 'aria-current="step"' not in text
    assert "Có tác dụng, xem bước cuối" in client.get("/").text
    assert "Chuyển tự động làm 1 ngày tốt" in line(text)

    note = {"body": "**đậm**", "lesson": "6", "problem_id": "id-1"}
    text = client.post("/notes", data=note).text
    assert "<strong>đậm</strong>" in text
    assert "Bài 6: Độ trễ" in text
    text = client.post(f"{page}/purpose", data={"purpose": "Ngủ ngon"}).text
    assert "Ngủ ngon" in text
    assert "Đã đóng" in client.post(f"{page}/close").text
    assert "Đã đóng (1)" in client.get("/").text

    markdown = client.get("/data/systhink.md").text
    for part in (
        "## Hết tiền (đã đóng)",
        "Mục đích: Ngủ ngon",
        "- 01/12/2025 08:30: …\n  - Ngay trước đó: nhận lương",
        "- Thay đổi: Chuyển tự động\n  - 01/01/2026 → 11/01/2026, 1 ngày, Có tác dụng\n"
        "  - Học được: tốt",
        "Bài 6: Độ trễ, Hết tiền\n\n**đậm**",
    ):
        assert part in markdown


def test_event_can_be_deleted_from_its_page(client: TestClient) -> None:
    pid = problem(client)
    client.post(f"/api/problems/{pid}/events", json={"just_before": "x"})
    event = client.post(f"/api/problems/{pid}/events", json={"what": "ghi lộn"}).json()["id"]
    page = f"/problems/{pid}"
    assert ">ghi lộn</textarea>" in client.get(page).text
    assert "ghi lộn" not in client.post(f"{page}/events/{event}/delete").text


def test_notes_pages(client: TestClient) -> None:
    client.post("/notes", data={"body": "Độ trễ", "lesson": ""})
    client.post("/notes", data={"body": "Nút thắt", "lesson": "8"})
    assert (
        "Nút thắt"
        not in client.post("/notes/search", data={"q": "do tre", "lesson": ""}).text.split(
            "</form>"
        )[-1]
    )
    assert "Độ trễ" not in client.get("/notes?lesson=8").text.split("</form>")[-1]
    assert "Không có ghi chú nào khớp" in client.post("/notes/search", data={"q": "zzz"}).text
    assert client.get("/notes?lesson=abc").status_code == 200
    assert ">Độ trễ</textarea>" in client.get("/notes/id-1/edit").text
    assert "Đã sửa" in client.post("/notes/id-1", data={"body": "Đã sửa", "lesson": "1"}).text
    assert "Đã sửa" not in client.post("/notes/id-1/delete").text


def test_a_change_that_failed_is_a_clue(client: TestClient, clock: FakeClock) -> None:
    pid = problem(client)
    plan = {"action": "Ngủ sớm", "level": 1, "review_after_days": 1}
    change = client.post(f"/api/problems/{pid}/changes", json=plan).json()["id"]
    client.post(f"/problems/{pid}/events", data={"just_before": "x"})
    client.post(f"/problems/{pid}/map/sample", data={"key": "tom"})
    clock.skip(1)
    text = client.post(
        f"/problems/{pid}/changes/{change}/review", data={"outcome": "failed", "learned": ""}
    ).text
    assert "Lần trước không tác dụng, thử chỗ khác" in text


def test_quick_fixes_that_grow_are_a_warning(client: TestClient, clock: FakeClock) -> None:
    clock.skip(5)
    page = f"/problems/{problem(client)}"
    # Hai công cụ ít người cần nằm gọn trong một dòng, và chỉ khi chuyện đã lặp lại.
    client.post(f"{page}/again")
    assert 'id="dao-sau"' not in client.get(page).text
    client.post(f"{page}/again")
    assert 'id="dao-sau"' in client.get(page).text
    for day, amount in (
        ("2025-11-01", "1000"),
        ("2025-12-01", "2000"),
        ("2025-12-20", "3000"),
        ("2026-01-05", "4000"),
    ):
        text = client.post(f"{page}/quick-fixes", data={"used_on": day, "amount": amount}).text
    assert "ngày càng dày và ngày càng nhiều" in text
    assert "4.000" in text
    use = re.search(r"quick-fixes/([\w-]+)/delete", text)
    assert use is not None
    assert "4.000" not in client.post(f"{page}/quick-fixes/{use[1]}/delete").text
    # Đã dùng tới thì nó thành một phần riêng của trang.
    assert 'id="sua-nhanh"' in text


def due_change(client: TestClient, clock: FakeClock, page: str, **plan: str) -> str:
    """Bắt đầu một thay đổi, chờ tới hẹn, rồi trả về địa chỉ của nó."""
    typed = {"action": "Ngủ sớm", "review_after_days": "3"} | plan
    text = client.post(f"{page}/changes", data=typed).text
    clock.skip(int(typed["review_after_days"]))
    [change] = set(re.findall(r"changes/([\w-]+)/", text))
    return f"{page}/changes/{change}"


def test_failing_twice_points_to_a_rule_instead_of_trying_harder(
    client: TestClient, clock: FakeClock
) -> None:
    """Người dùng chỉ trả lời hai câu: đổi gì, trong mấy ngày. App không bắt ai học bốn bậc."""
    page = f"/problems/{problem(client)}"
    for times in (1, 2, 3):
        url = due_change(client, clock, page)
        text = client.post(f"{url}/review", data={"outcome": "failed", "learned": ""}).text
        assert "Lần trước không tác dụng, thử chỗ khác" in text
        assert (f"Đã {times} lần chưa đỡ" in text) == (times > 1)
        assert 'name="level"' not in text
        # Chưa vẽ gì thì nhắc rằng vẽ ra sẽ dễ thấy chỗ khác.
        assert f'href="{page}/map">Bắt đầu vẽ</a>' in text


def test_a_change_never_done_starts_again_with_one_press(
    client: TestClient, clock: FakeClock
) -> None:
    page = f"/problems/{problem(client)}"
    url = due_change(client, clock, page)
    due = client.get(page).text
    # Đi bộ đủ ba ngày mà quên bấm cũng có. Vì vậy app hỏi lại chứ không tự chấm thay.
    assert "App chưa thấy ngày nào bạn làm" in due
    assert all(f'name="outcome" value="{one}"' in due for one in ("worked", "failed"))
    again = client.post(f"{url}/restart").text
    assert "Đang thử: Ngủ sớm" in again
    assert "tới 07/01/2026 app sẽ hỏi có đỡ không." in again
    # Đổi ý thì dừng hẳn, và dừng thì không bị coi là không tác dụng.
    stopped = client.post(f"{url}/review", data={"outcome": "abandoned"}).text
    assert "Việc tiếp theo: thử một thay đổi nhỏ" in stopped
    assert client.post(f"{url}/restart").status_code == 409


def test_something_done_once_is_asked_once(client: TestClient, clock: FakeClock) -> None:
    page = f"/problems/{problem(client)}"
    plan = {"action": "Đặt lệnh tự chuyển", "review_after_days": "5", "one_time": "true"}
    text = client.post(f"{page}/changes", data=plan).text
    assert "Bạn làm việc này chưa?" in text
    assert "Hôm nay có làm không?" not in text
    [url] = set(re.findall(r'action="([^"]+/check-in)"', text))
    text = client.post(url, data={"day": "2026-01-01", "done": "true"}).text
    assert "Bạn đã làm xong. Ngày 06/01/2026 app sẽ hỏi có đỡ không." in text
    assert "/check-in" not in text
    clock.skip(5)
    due = client.get(page).text
    # Đếm ngày của một việc chỉ làm một lần thì vô nghĩa.
    assert "ngày vừa rồi" in due
    assert "Bạn đã làm" not in due


def test_yesterday_can_still_be_answered(client: TestClient, clock: FakeClock) -> None:
    page = f"/problems/{problem(client)}"
    client.post(f"{page}/changes", data={"action": "x", "review_after_days": "5"})
    clock.skip(1)
    text = client.get("/").text
    assert text.index("Hôm nay có làm không?") < text.index("Còn hôm qua?")
    assert re.findall(r'name="day" value="([\d-]+)"', text) == ["2026-01-02", "2026-01-01"]
    [url] = set(re.findall(r'action="([^"]+/check-in)"', text))
    text = client.post(url, data={"day": "2026-01-01", "done": "false", "back": "home"}).text
    assert "Còn hôm qua?" not in text
    assert 'class="no"' in text


def test_when_it_comes_back_the_old_answer_is_offered_first(
    client: TestClient, clock: FakeClock
) -> None:
    page = f"/problems/{problem(client)}"
    url = due_change(client, clock, page, one_time="true")
    client.post(f"{url}/review", data={"outcome": "worked"})
    closed = client.post(f"{page}/close").text
    assert f'action="{page}/open"' in closed
    assert "Đã đóng" not in client.post(f"{page}/open").text
    clock.skip(2)
    client.post(f"{page}/again")
    text = client.get(page).text
    assert "Nó quay lại rồi" in text
    assert "Lần trước “Ngủ sớm” có tác dụng." in text
    assert 'required value="Ngủ sớm"' in text
    assert 'name="one_time" value="true" checked' in text


def test_the_event_just_noted_can_be_taken_back(client: TestClient) -> None:
    page = f"/problems/{problem(client)}"
    noted = client.post(f"{page}/again").text
    assert "Đã ghi lúc" in noted
    [erase] = re.findall(r'formaction="([^"]+/delete)"', noted)
    assert "Những lần đã xảy ra (0)" in client.post(erase).text
    # Mã lạ trên địa chỉ thì bỏ qua, trang vẫn mở như thường.
    assert "Đã ghi lúc" not in client.get(f"{page}?noted=khong-co").text


def test_when_it_happened_can_be_changed(client: TestClient) -> None:
    client.post("/problems", data={"title": "x"})
    page = "/problems/id-1"
    # Trang đầu tiên chỉ hỏi hôm nào, và giữ nguyên giờ đã ghi.
    text = client.post(f"{page}/events/id-2", data={"just_before": "a", "on": "2025-12-30"}).text
    assert "12:00, 30/12/2025" in text
    exact = {"just_before": "a", "occurred_at": "2025-12-29T07:15"}
    assert "07:15, 29/12/2025" in client.post(f"{page}/events/id-2", data=exact).text
    # Không đổi gì thì giữ nguyên cả giây.
    before = client.get("/api/problems/id-1").json()["events"]
    client.post(f"{page}/events/id-2", data=exact)
    assert client.get("/api/problems/id-1").json()["events"] == before
    late = client.post(f"{page}/events/id-2", data=exact | {"occurred_at": "2027-01-01T00:00"})
    assert late.status_code == 409
    gone = client.post(f"{page}/events/khong-co", data=exact)
    assert gone.status_code == 404


def test_a_late_event_keeps_what_was_typed(client: TestClient) -> None:
    page = f"/problems/{problem(client)}"
    typed = {"occurred_at": "2027-01-01T08:30", "just_before": "giữ chữ này"}
    refused = client.post(f"{page}/events", data=typed)
    assert refused.status_code == 409
    assert refused.text.count('role="alert">Sự kiện chưa xảy ra') == 1
    assert 'value="2027-01-01T08:30"' in refused.text
    assert ">giữ chữ này</textarea>" in refused.text


def test_a_problem_can_be_renamed(client: TestClient) -> None:
    page = f"/problems/{problem(client)}"
    assert "<h1>Ngủ muộn</h1>" in client.post(f"{page}/title", data={"title": "Ngủ muộn"}).text
    blank = client.post(f"{page}/title", data={"title": " "})
    assert (blank.status_code, "<h1>Ngủ muộn</h1>" in blank.text) == (409, True)


def test_when_nothing_comes_to_mind_the_road_goes_on(client: TestClient) -> None:
    client.post("/problems", data={"title": "Hay cáu"})
    page = "/problems/id-1"
    assert f'href="{page}/map">Không nhớ, đi tiếp</a>' in client.get(page).text
    client.post(f"{page}/map/nodes", data={"name": "Giờ ngủ"})
    tie = {"name": "Cà phê", "relation": "less", "other_id": "id-3"}
    client.post(f"{page}/map/ties", data=tie)
    assert "Việc tiếp theo: thử một thay đổi nhỏ" in client.get(page).text


FORM = re.compile(r"<form\b.*?</form>", re.S)
BUTTON = re.compile(r"<button\b[^>]*>")


def test_enter_never_deletes() -> None:
    """Đang gõ mà bấm Enter thì trình duyệt bấm hộ nút đầu tiên của form đó."""
    forms = [
        (file.name, form)
        for file in sorted((ROOT / "src/systhink/web/templates").rglob("*.html"))
        for form in FORM.findall(file.read_text(encoding="utf-8"))
    ]
    several = [(name, found) for name, form in forms if len(found := BUTTON.findall(form)) > 1]
    assert len(several) >= 5
    assert [name for name, buttons in several if "delete" in buttons[0]] == []


def test_page_errors_are_readable(client: TestClient) -> None:
    blank = client.post("/problems", data={"title": " "})
    assert blank.status_code == 409
    assert 'role="alert">Tên không được để trống.' in blank.text
    pid = problem(client)
    plan = {"action": "Giữ chữ này", "review_after_days": "5"}
    client.post(f"/problems/{pid}/changes", data=plan)
    second = client.post(f"/problems/{problem(client)}/close")
    assert second.status_code == 200
    again = client.post(f"/problems/{pid}/changes", data=plan)
    assert again.status_code == 409
    assert "đang có một thay đổi chạy dở" in again.text
    missing = client.get("/problems/%3Cb%3E")
    assert missing.status_code == 404
    assert "Không tìm thấy" in missing.text
    invalid = client.post(f"/problems/{pid}/changes", data={"action": "x"})
    assert invalid.status_code == 422
    assert "Có ô chưa điền" in invalid.text
    assert client.post("/notes", data={"body": "x", "problem_id": "zz"}).status_code == 404


def test_typed_plan_is_kept_when_a_rule_blocks_it(client: TestClient) -> None:
    for number in range(3):
        url = f"/api/problems/{problem(client, str(number))}/changes"
        client.post(url, json={"action": "x", "level": 1, "review_after_days": 5})
    plan = {"action": "Giữ chữ này", "review_after_days": "33", "one_time": "true", "when": "sáng"}
    page = client.post(f"/problems/{problem(client)}/changes", data=plan)
    assert "Đang có 3 thay đổi" in page.text
    for kept in ('value="Giữ chữ này"', 'value="33"', 'value="true" checked', 'value="sáng"'):
        assert kept in page.text


# Xuất và nhập


def test_file_round_trip(client: TestClient, tmp_path: Path) -> None:
    pid = problem(client)
    client.post(f"/api/problems/{pid}/events", json={"what": "a"})
    client.post(
        f"/api/problems/{pid}/changes", json={"action": "x", "level": 2, "review_after_days": 5}
    )
    download = client.get("/data/systhink.json")
    assert 'filename="systhink-2026-01-01.json"' in download.headers["content-disposition"]
    assert "Chỉ nhập được khi app đang trống" in client.get("/data").text
    with TestClient(build_test_app(tmp_path / "new.db")) as fresh:
        result = fresh.post("/data/import", files={"file": download.content})
        assert result.url.path == "/"
        assert fresh.get("/data/systhink.json").content == download.content
        assert fresh.post("/data/import", files={"file": download.content}).status_code == 409


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (b"", "lỗi ở 1:0."),
        (b"\xff", "lỗi ở 1:1."),
        (b'{"problems": [{"id": "a"}]}', "lỗi ở problems.0.title"),
        (
            b'{"notes": [{"id": "a", "body": "", "created_at": "2026-01-01T00:00:00Z", '
            b'"updated_at": "2026-01-01T00:00:00Z"}]}',
            "Ghi chú không được để trống",
        ),
        (
            b'{"problems": [{"id": "a", "title": "x", "created_at": "2026-01-01T00:00:00"}]}',
            "Có thời điểm thiếu múi giờ",
        ),
    ],
)
def test_bad_import_files(client: TestClient, content: bytes, reason: str) -> None:
    page = client.post("/data/import", files={"file": content})
    assert page.status_code == 409
    assert reason in page.text


def test_import_size_limit(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("systhink.web.pages.MAX_IMPORT_BYTES", 2)
    assert client.post("/data/import", files={"file": b"{}"}).url.path == "/"
    assert "File quá lớn" in client.post("/data/import", files={"file": b"{} "}).text


# An toàn


def test_text_cannot_become_html(client: TestClient) -> None:
    attack = "<script>alert(1)</script>"
    pid = problem(client, attack)
    client.post(f"/api/problems/{pid}/events", json={"just_before": attack, "what": attack})
    client.post("/api/notes", json={"body": attack, "problem_id": pid})
    for url in ("/", f"/problems/{pid}", "/notes"):
        page = client.get(url)
        assert "<script>alert" not in page.text
        assert "default-src 'self'" in page.headers["content-security-policy"]


@pytest.mark.parametrize(
    ("source", "html"),
    [
        ("[a](https://x.vn)", '<p><a href="https://x.vn" rel="noopener noreferrer">a</a></p>\n'),
        ("[a](javascript:alert)", "<p>[a](javascript:alert)</p>\n"),
        ("![a](https://x.vn/a.png)", "<p></p>\n"),
        ("~~a~~ `b`", "<p><s>a</s> <code>b</code></p>\n"),
    ],
)
def test_markdown(source: str, html: str) -> None:
    assert render(source) == html


@pytest.mark.parametrize("site", ["cross-site", "same-site"])
def test_cross_site_write_is_blocked(client: TestClient, site: str) -> None:
    headers = {"sec-fetch-site": site}
    assert client.post("/problems", data={"title": "x"}, headers=headers).status_code == 403
    assert client.get("/", headers=headers).status_code == 200
    assert client.get("/api/problems").json() == []


def test_unknown_host_is_blocked(client: TestClient) -> None:
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400


def test_real_wiring_keeps_data_between_restarts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "app.db"
    build_test_app(db)
    monkeypatch.setattr(main, "make_engine", tracked_engine)
    monkeypatch.setenv("SYSTHINK_DB", str(db))
    monkeypatch.setenv("SYSTHINK_HOSTS", "localhost")
    with TestClient(main.build(), base_url="http://localhost") as first:
        created = first.post("/api/problems", json={"title": "còn đây"}).json()
    with TestClient(main.build(), base_url="http://localhost") as second:
        assert second.get("/healthz").json() == {"status": "ok"}
        assert [view["problem"] for view in second.get("/api/problems").json()] == [created]


def test_the_largest_values_fit(client: TestClient) -> None:
    """SQLite nhận mọi độ dài. Postgres thì không, nên thử đúng ở giới hạn mà API cho phép."""
    pid = client.post("/api/problems", json={"title": "ậ" * MAX_TITLE_LENGTH}).json()["id"]
    use = {"used_on": "2026-01-01", "amount": MAX_AMOUNT}
    assert client.post(f"/api/problems/{pid}/quick-fixes", json=use).status_code == 201
    note = client.post("/api/notes", json={"body": "ậ" * MAX_NOTE})
    assert note.status_code == 201
    assert client.get("/api/problems/%00").status_code == 404


def test_vercel_entry_point(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYSTHINK_DB", str(tmp_path / "app.db"))
    monkeypatch.setattr("sys.path", [*sys.path])
    assert isinstance(runpy.run_path(str(ROOT / "app.py"))["app"], FastAPI)


def test_the_default_colours_are_the_same_in_both_files() -> None:
    """theme.js tính các bộ màu khác từ những màu đã viết trong app.css."""
    css, js = (
        (ROOT / "src/systhink/web/static" / name).read_text("utf-8")
        for name in ("app.css", "theme.js")
    )
    pair = r"light-dark\((#[0-9a-f]{6}), (#[0-9a-f]{6})\)"
    default = {name: (day, dusk) for name, day, dusk in re.findall(rf"--([a-z]+): {pair}", css)}
    signals = re.findall(r'(\w+): \["(#[0-9a-f]{6})", "(#[0-9a-f]{6})", [\d.]+\]', js)
    assert len(signals) == 6
    for name, day, dusk in signals:
        assert default[name] == (day, dusk), name
    assert f'?? ["{default["page"][0]}", "{default["page"][1]}", "{default["go"][0]}"]' in js
