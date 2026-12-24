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


def test_every_page_of_a_full_round(client: TestClient, clock: FakeClock) -> None:
    home = client.post("/problems", data={"title": "Hết tiền"})
    assert "Đã xảy ra 1 lần" in home.text
    page = "/problems/id-1"
    assert "đã lặp lại 2 lần" in client.post(f"{page}/again").text
    old = {"occurred_at": "2025-12-01T08:30", "just_before": "nhận lương"}
    text = client.post(f"{page}/events", data=old).text
    assert "08:30, 01/12/2025" in text
    assert "đã lặp lại 3 lần" in text
    for event in re.findall(rf'action="{page}/events/([\w-]+)"', text):
        text = client.post(f"{page}/events/{event}", data={"just_before": "nhận lương"}).text
    assert "đã lặp lại" not in text

    plan = {"action": "Chuyển tự động", "level": "3", "review_after_days": "10", "one_time": "true"}
    text = client.post(f"{page}/changes", data=plan).text
    assert "từ 11/01/2026 mới chấm" in text
    assert "Có tác dụng" not in text
    change = re.search(r"changes/([\w-]+)/check-in", text)
    assert change is not None
    url = f"{page}/changes/{change[1]}"
    checked = client.post(
        f"{url}/check-in", data={"day": "2026-01-01", "done": "true", "back": "home"}
    )
    assert checked.url.path == "/"
    assert 'value="true" aria-pressed="true"' in checked.text
    clock.skip(10)
    assert "Tới hẹn rồi" in client.get("/").text
    text = client.post(f"{url}/review", data={"outcome": "worked", "learned": "tốt"}).text
    assert "Có tác dụng rồi!" in text
    assert 'aria-current="step"' not in text
    assert "Có tác dụng, xem bước cuối" in client.get("/").text
    assert "làm 1 ngày" in text

    for day, amount in (("2025-11-01", "1000"), ("2025-12-20", "2000"), ("2026-01-05", "3000")):
        text = client.post(f"{page}/quick-fixes", data={"used_on": day, "amount": amount}).text
    assert "ngày càng dày và ngày càng nhiều" in text
    assert "3.000" in text
    use = re.search(r"quick-fixes/([\w-]+)/delete", text)
    assert use is not None
    assert "3.000" not in client.post(f"{page}/quick-fixes/{use[1]}/delete").text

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
        "- Thay đổi: Chuyển tự động\n  - Quy tắc, 01/01/2026 → 11/01/2026, 1 ngày, Có tác dụng\n"
        "  - Học được: tốt",
        "Bài 6: Độ trễ, Hết tiền\n\n**đậm**",
    ):
        assert part in markdown


def test_event_can_be_deleted_from_its_page(client: TestClient) -> None:
    pid = problem(client)
    event = client.post(f"/api/problems/{pid}/events", json={"what": "nhầm"}).json()["id"]
    page = f"/problems/{pid}"
    assert ">nhầm</textarea>" in client.get(page).text
    assert "nhầm" not in client.post(f"{page}/events/{event}/delete").text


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
    plan = {"action": "Giữ chữ này", "level": "1", "review_after_days": "5"}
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
    plan = {"action": "Giữ chữ này", "level": "1", "review_after_days": "5", "when": "sáng"}
    page = client.post(f"/problems/{problem(client)}/changes", data=plan)
    assert "Đang có 3 thay đổi" in page.text
    assert 'value="Giữ chữ này"' in page.text
    assert 'value="sáng"' in page.text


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
    assert len(signals) == 8
    for name, day, dusk in signals:
        assert default[name] == (day, dusk), name
    assert f'?? ["{default["page"][0]}", "{default["page"][1]}", "{default["go"][0]}"]' in js
