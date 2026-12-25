"""Khách chưa đăng nhập: đọc được mọi bài, không thấy gì của ai, được đếm mà không bị theo dõi."""

import re
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event

from systhink.domain.member import Guest
from systhink.domain.note import LESSONS
from systhink.services import access as rules
from systhink.services.access import OWNER, NotAllowedError, Person
from systhink.web.login import GUEST_PATHS
from systhink.web.place import Place, address_of, place_of
from tests.support import OWNER_EMAIL, Site, build_site

FRIEND = "ban@example.com"
OWNER_PERSON = Person(OWNER, OWNER_EMAIL)
READABLE = sorted(GUEST_PATHS - {"/here"})


@pytest.fixture
def site(tmp_path: Path) -> Site:
    return build_site(tmp_path / "app.db")


def visitor(site: Site) -> TestClient:
    return TestClient(site.app, base_url="https://testserver", follow_redirects=False)


def enter(site: Site, client: TestClient, email: str, lesson: str = "") -> str:
    """Đăng nhập từ một bài học. Trả về trang được đưa tới."""
    asked = client.post("/login", data={"email": email, "lesson": lesson})
    page = client.get(asked.headers["location"]).text
    [kept] = re.findall(r'name="lesson" value="(.*?)"', page)
    code = site.mailer.sent[-1][1]
    entered = client.post("/login/code", data={"code": code, "lesson": kept})
    return entered.headers["location"]


# Đọc


@pytest.mark.parametrize("number", LESSONS)
def test_every_lesson_is_a_whole_lesson(site: Site, number: int) -> None:
    page = visitor(site).get(f"/lessons/{number}").text
    [lesson] = re.findall(r'<article class="lesson">(.*?)</article>', page, re.S)
    words = re.sub(r"<svg.*?</svg>|<[^>]+>", " ", lesson, flags=re.S).split()
    assert len(words) > 200
    assert lesson.count("<h2>") >= 1
    assert "<lesson-toy" in lesson
    assert "Quy tắc." in lesson
    for figure in re.findall(r"<svg[^>]*>", lesson):
        # Người dùng trình đọc màn hình cũng biết hình nói gì.
        [described] = re.findall(r'role="img" aria-label="([^"]+)"', figure)
        assert len(described) > 40
    assert f'href="/login?lesson={number}"' in page
    assert "<textarea" not in page or number == 8


def test_the_front_page_says_what_the_app_is_for(site: Site) -> None:
    """Người lạ chỉ nhìn vài giây: một câu hỏi, một ô để gõ, một vòng lặp để thử, ba bước."""
    page = visitor(site).get("/").text
    assert re.findall(r"<h1>(.*?)</h1>", page) == [
        "Tháng nào cũng hết tiền, đêm nào cũng ngủ muộn?"
    ]
    [form] = re.findall(r'<form class="card capture".*?</form>', page, re.S)
    assert (form.count("<input"), form.count("<button")) == (1, 1)
    # Ô không có tên thì trình duyệt không gửi nó đi đâu, kể cả khi JavaScript hỏng.
    assert " name=" not in form
    assert "<loop-demo" in page
    [steps] = re.findall(r'<ol class="three">(.*?)</ol>', page, re.S)
    told = re.findall(r"<strong>(.*?)</strong>", steps)
    assert told == ["Ghi lại", "Tìm nguyên nhân", "Thử một thay đổi nhỏ"]
    assert 'href="/lessons/1"' in page


def test_a_visitor_sees_nothing_of_anyone(site: Site) -> None:
    owner = visitor(site)
    enter(site, owner, OWNER_EMAIL)
    owner.post("/api/problems", json={"title": "BIMAT"})
    for number in LESSONS:
        owner.post(
            "/api/notes", json={"body": "BIMAT", "lesson": number, "title": f"BIMAT{number}"}
        )
    assert "BIMAT" in owner.get("/lessons/3").text
    client = visitor(site)
    for path in READABLE:
        page = client.get(path)
        assert page.status_code == 200
        assert "BIMAT" not in page.text
        assert "tim-nhanh" not in page.text
        for private in ('href="/notes"', 'href="/data"', 'href="/admin"', 'href="/account"'):
            assert private not in page.text


@pytest.mark.parametrize(
    "path", ["/khong-co", "/lesson/5", "/notes/graph/xa", "/a/b/c", "//", "/%00"]
)
def test_a_wrong_address_is_explained_not_locked(site: Site, path: str) -> None:
    answer = visitor(site).get(f"https://testserver{path}")
    assert answer.status_code == 404
    assert "Không có trang này" in answer.text
    assert '<a class="brand" href="/">' in answer.text


def test_one_slash_too_many_still_opens_the_page(site: Site) -> None:
    guest = visitor(site)
    for path in ("/lessons/", "/lessons/5/", "/simulate/?x=1", "/notes/"):
        right = path.partition("?")[0].rstrip("/")
        assert guest.get(path).headers["location"] == right
    # Đã chỉ đúng địa chỉ, nhưng trang bị khóa thì vẫn bị khóa.
    assert guest.get("/notes").headers["location"] == "/login"


def test_reading_as_a_visitor_never_asks_the_database(site: Site) -> None:
    client, asked = visitor(site), []

    def spy(_c: Any, _cursor: Any, statement: str, _p: Any, _context: Any, _m: Any) -> None:
        asked.append(statement)

    event.listen(Engine, "after_cursor_execute", spy)
    try:
        for path in READABLE:
            client.get(path)
        assert asked == []
        client.get("/here")
        touched = [s for s in asked if s.startswith(("SELECT", "INSERT", "UPDATE", "DELETE"))]
        assert touched
        assert all("guest" in statement for statement in touched)
    finally:
        event.remove(Engine, "after_cursor_execute", spy)


def test_the_bottleneck_form_works_for_visitors(site: Site) -> None:
    answer = visitor(site).post("/lessons/8", data={"steps": "Sơ chế 40\nBếp nướng 15"})
    assert "Nút thắt: Bếp nướng" in answer.text


# Đăng nhập rồi quay lại đúng bài


def test_signing_in_returns_to_the_lesson(site: Site) -> None:
    client = visitor(site)
    assert 'value="7"' in client.get("/login?lesson=7").text
    assert enter(site, client, FRIEND, "7") == "/lessons/7#ghi-chu"
    assert "Lưu ghi chú" in client.get("/lessons/7").text


@pytest.mark.parametrize(
    "bad", ["0", "18", "07", "1/../../data", "//evil.example", "1\r\nx: y", ""]
)
def test_nobody_can_choose_where_a_sign_in_leads(site: Site, bad: str) -> None:
    client = visitor(site)
    assert "evil" not in client.get("/login", params={"lesson": bad}).text
    assert enter(site, client, FRIEND, bad) == "/"


# Chuyện đã gõ trước khi có tài khoản


def bring(site: Site, client: TestClient, **kept: str) -> str:
    """Đăng nhập với những gì trình duyệt đang giữ hộ. Trả về trang được đưa tới."""
    client.post("/login", data={"email": FRIEND})
    entered = client.post("/login/code", data={"code": site.mailer.sent[-1][1], **kept})
    return entered.headers["location"]


def test_the_story_is_already_there_after_signing_in(site: Site) -> None:
    client = visitor(site)
    page = client.get(bring(site, client, story=" Hết  tiền ")).text
    assert "<h1>Hết tiền</h1>" in page
    assert "Lần gần nhất, ngay trước đó có gì?" in page
    [saved] = client.get("/api/problems").json()
    assert (saved["problem"]["title"], len(saved["events"])) == ("Hết tiền", 1)


def test_a_wrong_code_saves_no_story(site: Site) -> None:
    client = visitor(site)
    client.post("/login", data={"email": FRIEND})
    wrong = client.post("/login/code", data={"code": "00000000", "story": "Hết tiền"})
    assert (wrong.status_code, "Hết tiền" in wrong.text) == (401, False)
    # Trình duyệt vẫn giữ chuyện đó, nên lần gõ đúng gửi nó lên lại.
    assert bring(site, client, story="Hết tiền").startswith("/problems/")
    assert len(client.get("/api/problems").json()) == 1


@pytest.mark.parametrize("story", ["", "  ", "\u200b", "a" * 201])
def test_a_story_that_cannot_be_kept_does_not_stop_anyone(site: Site, story: str) -> None:
    client = visitor(site)
    assert bring(site, client, story=story) == "/"
    assert client.get("/api/problems").json() == []


@pytest.mark.parametrize(
    ("back", "place"),
    [
        ("/notes?page=2", "/notes?page=2"),
        ("/problems/id-1/map?node=id-3", "/problems/id-1/map?node=id-3"),
        ("/", "/"),
        *[(bad, "/") for bad in ("https://evil.example", "//evil.example", "/\\evil.example")],
        *[(bad, "/") for bad in ("javascript:alert(1)", "/a b", "/notes\r\nx: y", "/%2f/evil")],
    ],
)
def test_signing_in_again_returns_to_the_same_page(site: Site, back: str, place: str) -> None:
    assert bring(site, visitor(site), back=back) == place


def test_a_lost_session_is_told_only_when_something_was_being_saved(site: Site) -> None:
    client = visitor(site)
    for answer, told in (
        (client.get("/notes"), False),
        (client.post("/notes", data={"body": "x"}), True),
    ):
        page = client.get(answer.headers["location"]).text
        assert ("Bạn đã đăng xuất nên chưa lưu được." in page) is told


# Đếm


def here(site: Site, network: str = "1.1.1.1", agent: str = "Firefox") -> int:
    site.access.guest_here(network, agent)
    return site.access.guests_online(OWNER_PERSON)


def test_visitors_are_counted_apart_from_people(site: Site) -> None:
    owner, guest = visitor(site), visitor(site)
    enter(site, owner, OWNER_EMAIL)
    owner.get("/notes")
    for agent in ("Firefox", "Chrome", "Firefox"):
        assert guest.get("/here", headers={"user-agent": agent}).status_code == 204
    owner.get("/here")
    panel = " ".join(owner.get("/admin/live").text.split())
    assert "<strong>1</strong> người dùng" in panel
    assert "<strong>2</strong> khách chưa đăng nhập" in panel
    assert "set-cookie" not in guest.get("/here").headers
    site.clock.current += rules.ONLINE
    assert site.access.guests_online(OWNER_PERSON) == 0


def test_a_visitor_cannot_be_recognised(site: Site) -> None:
    def rows() -> list[Guest]:
        return list(site.access.guests.all(Guest))

    assert here(site, "203.0.113.7", "Trình duyệt lạ") == 1
    [today] = rows()
    assert "203.0.113" not in repr(today)
    assert "lạ" not in repr(today)
    site.clock.skip(1)
    assert here(site, "203.0.113.7", "Trình duyệt lạ") == 1
    # Người cũ, trình duyệt cũ, nhưng chữ ký đã khác, và dòng của hôm qua đã được dọn.
    [tomorrow] = rows()
    assert {tomorrow.id, tomorrow.source}.isdisjoint({today.id, today.source})


def test_a_visitor_is_not_written_at_every_beat(site: Site) -> None:
    site.clock.step = timedelta(0)
    here(site)
    written: list[str] = []

    def spy(_c: Any, _cursor: Any, statement: str, _p: Any, _context: Any, _m: Any) -> None:
        if not statement.startswith("SELECT"):
            written.append(statement)

    event.listen(Engine, "after_cursor_execute", spy)
    try:
        here(site)
        assert [s for s in written if s.startswith(("INSERT", "UPDATE", "DELETE"))] == []
        site.clock.current += rules.MARK_EVERY
        assert here(site) == 1
        assert [s.split()[0] for s in written if s.startswith(("INSERT", "UPDATE"))] == ["UPDATE"]
    finally:
        event.remove(Engine, "after_cursor_execute", spy)


def test_fake_visitors_cannot_fill_the_database(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    site.clock.step = timedelta(0)
    counts = [here(site, "ke-xau", f"máy {number}") for number in range(15)]
    assert counts[-1] == rules.MAX_GUESTS_PER_SOURCE
    assert here(site, "nha", "Firefox") == rules.MAX_GUESTS_PER_SOURCE + 1
    monkeypatch.setattr(rules, "MAX_GUESTS", 12)
    assert [here(site, f"mạng {number}") for number in range(9)][-1] == 12
    # Chỗ trống lại khi khách cũ đã đi.
    site.clock.current += rules.ONLINE
    assert here(site, "nha", "Chrome") == 1


def test_only_the_owner_sees_the_count(site: Site) -> None:
    with pytest.raises(NotAllowedError):
        site.access.guests_online(Person("ai do", FRIEND))
    client = visitor(site)
    enter(site, client, FRIEND)
    assert client.get("/admin/live").status_code == 403


# App chạy ở đâu

NEON = "postgresql://a:matkhau@ep-x-1-pooler.{}.aws.neon.tech/db?sslmode=require"


@pytest.mark.parametrize(
    ("app", "database", "place", "apart"),
    [
        ("sin1", NEON.format("ap-southeast-1"), Place("sin1", "ap-southeast-1"), False),
        ("sin1", NEON.format("c-2.us-east-1"), Place("sin1", "us-east-1"), True),
        ("", NEON.format("us-east-1"), Place("", "us-east-1"), False),
        ("sin1", "postgresql://a:matkhau@db.example.com/x", Place("sin1", ""), False),
        ("moi1", NEON.format("mars-1"), Place("moi1", "mars-1"), False),
        ("", "", Place(), False),
    ],
)
def test_where_the_app_runs(app: str, database: str, place: Place, apart: bool) -> None:
    found = place_of({"VERCEL_REGION": app, "DATABASE_URL": database})
    assert (found, found.apart) == (place, apart)
    assert "matkhau" not in repr(found)


def test_the_new_database_wins() -> None:
    old, new = NEON.format("us-east-1"), NEON.format("ap-southeast-1")
    both = {"DATABASE_URL": old, "NEW_DATABASE_URL": new}
    assert place_of(both).database == "ap-southeast-1"
    assert (address_of(both), address_of(both, ""), address_of(both, "NEW_")) == (new, old, new)
    straight = both | {"DATABASE_URL_UNPOOLED": "cũ", "NEW_DATABASE_URL_UNPOOLED": "mới"}
    assert (address_of(straight, direct=True), address_of(straight)) == ("mới", new)
    assert address_of(straight, "", direct=True) == "cũ"
    assert address_of({}, direct=True) == ""


def test_place_names() -> None:
    place = Place("sin1", "us-east-1")
    assert (place.app_name, place.database_name) == (
        "Singapore (sin1)",
        "Washington (us-east-1)",
    )
    assert Place("moi1").app_name == "moi1"
