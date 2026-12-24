import smtplib
from collections.abc import Mapping
from datetime import timedelta
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from systhink.adapters.mail import GmailMailer
from systhink.ports import MailError
from systhink.services.access import (
    MAX_ATTEMPTS,
    MAX_CODES,
    OWNER,
    NotAllowedError,
    Person,
)
from systhink.web.login import ASKED, COOKIE, OPEN_PATHS, current_user
from systhink.web.main import LOGIN_SETTINGS, build
from tests.support import OWNER_EMAIL, Site, build_site

FRIEND = "ban@example.com"
OWNER_PERSON = Person(OWNER, OWNER_EMAIL)


@pytest.fixture
def site(tmp_path: Path) -> Site:
    return build_site(tmp_path / "app.db")


def visitor(site: Site) -> TestClient:
    return TestClient(site.app, base_url="https://testserver", follow_redirects=False)


def signed_in(site: Site, email: str) -> TestClient:
    client = visitor(site)
    assert client.post("/login", data={"email": email}).headers["location"] == "/login/code"
    to, code = site.mailer.sent[-1]
    assert to == email
    assert client.post("/login/code", data={"code": code}).headers["location"] == "/"
    return client


def with_friend(site: Site) -> TestClient:
    site.access.add_member(OWNER_PERSON, FRIEND)
    return signed_in(site, FRIEND)


# Khóa mọi trang


def test_every_address_is_locked_unless_listed(site: Site) -> None:
    """Duyệt mọi route đang có, nên route thêm sau này cũng nằm trong test."""
    client, seen = visitor(site), 0
    for path, methods in _routes(site):
        for method in methods:
            response = client.request(method, path.replace("{", "").replace("}", ""))
            if path in OPEN_PATHS:
                continue
            seen += 1
            expected = 401 if path.startswith("/api/") else 303
            assert response.status_code == expected, (method, path)
            assert response.headers.get("location", "/login") == "/login"
    assert seen > 40


def _routes(site: Site) -> list[tuple[str, set[str]]]:
    found: list[tuple[str, set[str]]] = []

    def walk(routes: list[Any]) -> None:
        for route in routes:
            if inner := getattr(route, "original_router", None):
                walk(inner.routes)
            elif isinstance(route, APIRoute) or hasattr(route, "methods"):
                found.append((route.path, route.methods))

    walk(site.app.routes)
    return found


@pytest.mark.parametrize("path", ["/static/../data", "/static", "/login/", "//login", "/Login"])
def test_near_misses_are_locked(site: Site, path: str) -> None:
    response = visitor(site).get(path)
    assert response.status_code in {303, 307, 400, 404}
    assert "Ghi lại" not in response.text


# Mã đăng nhập


def test_sign_in_and_out(site: Site) -> None:
    client = signed_in(site, OWNER_EMAIL)
    assert client.get("/api/problems").status_code == 200
    assert OWNER_EMAIL in client.get("/data").text
    site.clock.skip(29)
    assert client.get("/").status_code == 200
    client.post("/logout")
    assert client.get("/").status_code == 303

    client = signed_in(site, OWNER_EMAIL)
    site.clock.skip(30)
    assert client.get("/").status_code == 303


def test_cookies_are_protected(site: Site) -> None:
    client = visitor(site)
    asked = client.post("/login", data={"email": OWNER_EMAIL})
    entered = client.post("/login/code", data={"code": site.mailer.sent[-1][1]})
    for response, name in ((asked, ASKED), (entered, COOKIE)):
        cookie = response.headers["set-cookie"].lower()
        assert cookie.startswith(name)
        assert all(flag in cookie for flag in ["httponly", "secure", "samesite=lax"])


def test_a_stranger_sees_the_same_answer_but_gets_no_mail(site: Site) -> None:
    known, stranger = visitor(site), visitor(site)
    first = known.post("/login", data={"email": OWNER_EMAIL})
    second = stranger.post("/login", data={"email": "la@example.com"})
    assert (first.status_code, first.headers["location"]) == (
        second.status_code,
        second.headers["location"],
    )
    assert [email for email, _ in site.mailer.sent] == [OWNER_EMAIL]
    # Có đúng mã của người khác cũng vô ích, vì trình duyệt này không phải bên đã xin nó.
    code = site.mailer.sent[-1][1]
    assert stranger.post("/login/code", data={"code": code}).status_code == 401
    assert visitor(site).post("/login/code", data={"code": code}).status_code == 401
    assert known.post("/login/code", data={"code": f" {code} "}).status_code == 303


def test_a_code_works_once_and_only_for_ten_minutes(site: Site) -> None:
    request = site.access.request_code(OWNER_EMAIL)
    code = site.mailer.sent[-1][1]
    assert site.access.sign_in(request, code)
    assert site.access.sign_in(request, code) is None

    late = site.access.request_code(OWNER_EMAIL)
    site.clock.current += timedelta(minutes=10)
    assert site.access.sign_in(late, site.mailer.sent[-1][1]) is None


def test_guessing_runs_out(site: Site) -> None:
    request = site.access.request_code(OWNER_EMAIL)
    for _ in range(MAX_ATTEMPTS):
        assert site.access.sign_in(request, "99999999") is None
    assert site.access.sign_in(request, site.mailer.sent[-1][1]) is None


def test_only_a_few_mails_an_hour(site: Site) -> None:
    for _ in range(MAX_CODES + 3):
        assert site.access.request_code(OWNER_EMAIL)
    assert len(site.mailer.sent) == MAX_CODES
    site.clock.current += timedelta(hours=1)
    site.access.request_code(OWNER_EMAIL)
    assert len(site.mailer.sent) == MAX_CODES + 1


def test_mail_problems_and_bad_addresses_are_explained(site: Site) -> None:
    client = visitor(site)
    assert client.post("/login", data={"email": "không phải email"}).status_code == 409
    site.mailer.broken = True
    response = client.post("/login", data={"email": OWNER_EMAIL})
    assert (response.status_code, "Không gửi được thư." in response.text) == (502, True)


def test_another_site_cannot_submit_the_login_form(site: Site) -> None:
    headers = {"sec-fetch-site": "cross-site"}
    response = visitor(site).post("/login", data={"email": OWNER_EMAIL}, headers=headers)
    assert (response.status_code, site.mailer.sent) == (403, [])


@given(
    st.text()
    | st.tuples(st.sampled_from([OWNER, "id-1"]), st.integers(), st.text()).map(
        lambda t: f"{t[0]}.{t[1]}.{t[2]}"
    )
)
def test_made_up_sessions_never_open(site_once: Site, session: str) -> None:
    assert site_once.access.person_of(session) is None


@given(st.data())
def test_changing_one_character_breaks_a_session(site_once: Site, data: st.DataObject) -> None:
    session = site_once.access.session_for(OWNER_PERSON)
    place = data.draw(st.integers(0, len(session) - 1))
    changed = session[:place] + data.draw(st.characters()) + session[place + 1 :]
    assert (site_once.access.person_of(changed) is not None) == (changed == session)


@pytest.fixture(scope="module")
def site_once(tmp_path_factory: pytest.TempPathFactory) -> Site:
    return build_site(tmp_path_factory.mktemp("site") / "app.db")


# Quyền của chủ app


def test_only_the_owner_manages_people(site: Site) -> None:
    owner, friend = signed_in(site, OWNER_EMAIL), with_friend(site)
    assert FRIEND in owner.get("/members").text
    assert "/members" in owner.get("/data").text
    assert "/members" not in friend.get("/data").text
    assert friend.get("/members").status_code == 403
    assert friend.post("/members", data={"email": "x@example.com"}).status_code == 403
    [member] = site.access.members(OWNER_PERSON)
    assert friend.post(f"/members/{member.id}/remove").status_code == 403
    assert friend.get("/").status_code == 200
    for action in (
        site.access.members,
        lambda who: site.access.add_member(who, "x@example.com"),
        lambda who: site.access.remove_member(who, member.id),
    ):
        with pytest.raises(NotAllowedError):
            action(Person(member.id, FRIEND))


def test_adding_people(site: Site) -> None:
    owner = signed_in(site, OWNER_EMAIL)
    assert owner.post("/members", data={"email": " Ban@Example.com "}).status_code == 303
    assert [m.email for m in site.access.members(OWNER_PERSON)] == [FRIEND]
    for email, reason in (
        (FRIEND, "đã có trong danh sách"),
        (OWNER_EMAIL, "chủ app"),
        ("hỏng", "không hợp lệ"),
    ):
        response = owner.post("/members", data={"email": email})
        assert (response.status_code, reason in response.text) == (409, True)


def test_removing_someone_locks_them_out_at_once_but_keeps_their_data(site: Site) -> None:
    owner, friend = signed_in(site, OWNER_EMAIL), with_friend(site)
    friend.post("/problems", data={"title": "Của bạn tôi"})
    waiting = site.access.request_code(FRIEND)
    code = site.mailer.sent[-1][1]
    [member] = site.access.members(OWNER_PERSON)
    owner.post(f"/members/{member.id}/remove")
    assert friend.get("/").status_code == 303
    assert site.access.sign_in(waiting, code) is None
    sent = len(site.mailer.sent)
    site.access.request_code(FRIEND)
    assert len(site.mailer.sent) == sent
    assert owner.post(f"/members/{member.id}/remove").status_code == 303

    owner.post("/members", data={"email": FRIEND})
    # Phiên cũ không sống lại. Phải xin mã mới.
    assert friend.get("/").status_code == 303
    assert "Của bạn tôi" in signed_in(site, FRIEND).get("/").text


# Dữ liệu riêng của từng người


def test_nobody_can_reach_the_data_of_another(site: Site) -> None:
    owner, friend = signed_in(site, OWNER_EMAIL), with_friend(site)
    pid = owner.post("/api/problems", json={"title": "Bí mật", "happened_now": True}).json()["id"]
    note = owner.post("/api/notes", json={"body": "riêng tư", "problem_id": pid}).json()["id"]
    node = owner.post(f"/api/problems/{pid}/map/nodes", json={"name": "Nợ"}).json()["id"]
    before = owner.get("/data/systhink.json").text

    assert friend.get("/api/problems").json() == []
    assert friend.get("/api/notes").json() == []
    mine = friend.post("/api/problems", json={"title": "Của tôi"}).json()["id"]
    for method, path, body in (
        ("GET", f"/api/problems/{pid}", None),
        ("GET", f"/problems/{pid}", None),
        ("GET", f"/problems/{pid}/map", None),
        ("GET", f"/api/notes/{note}", None),
        ("DELETE", f"/api/notes/{note}", None),
        ("POST", f"/api/problems/{pid}/events", {}),
        ("POST", "/api/notes", {"body": "x", "problem_id": pid}),
        (
            "POST",
            f"/api/problems/{mine}/map/links",
            {"source_id": node, "target_id": node, "relation": "more"},
        ),
    ):
        response = friend.request(method, path, json=body)
        assert response.status_code == 404, (method, path)
        assert "Bí mật" not in response.text
    assert owner.get("/data/systhink.json").text == before


def test_two_people_can_import_the_same_file(site: Site) -> None:
    owner, friend = signed_in(site, OWNER_EMAIL), with_friend(site)
    pid = owner.post("/api/problems", json={"title": "Chung", "happened_now": True}).json()["id"]
    file = owner.get("/data/systhink.json").content
    assert friend.post("/data/import", files={"file": file}).status_code == 303
    friend.post(f"/api/problems/{pid}/events", json={"what": "của bạn"})
    assert len(friend.get(f"/api/problems/{pid}").json()["events"]) == 2
    assert len(owner.get(f"/api/problems/{pid}").json()["events"]) == 1


def test_forgetting_to_say_who_is_an_error() -> None:
    with pytest.raises(LookupError):
        current_user()


# Email


class FakeSmtp:
    seen: list[Any]
    fails = False

    def __init__(self, host: str, port: int, **_: Any) -> None:
        type(self).seen = [(host, port)]

    def __enter__(self) -> "FakeSmtp":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def login(self, user: str, password: str) -> None:
        if self.fails:
            raise smtplib.SMTPAuthenticationError(535, b"sai mat khau")
        self.seen.append((user, password))

    def send_message(self, message: EmailMessage) -> None:
        self.seen.append(message)


def test_gmail(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSmtp)
    mailer = GmailMailer("toi@gmail.com", "abcd efgh ijkl mnop")
    assert "abcd" not in repr(mailer)
    mailer.send_code(FRIEND, "01234567")
    server, login, message = FakeSmtp.seen
    assert server == ("smtp.gmail.com", 465)
    assert login == ("toi@gmail.com", "abcdefghijklmnop")
    assert message["To"] == FRIEND
    assert "01234567" not in message["Subject"]
    assert "01234567" in message.get_content()
    monkeypatch.setattr(FakeSmtp, "fails", True)
    with pytest.raises(MailError):
        mailer.send_code(FRIEND, "01234567")


# Cấu hình

LOGIN = dict.fromkeys(LOGIN_SETTINGS, "chu@example.com") | {"SYSTHINK_SECRET": "x" * 32}


@pytest.mark.parametrize(
    ("settings", "reason"),
    [
        ({"SYSTHINK_HOSTS": "127.0.0.1,a.example"}, "SYSTHINK_OWNER_EMAIL"),
        ({"SYSTHINK_SECRET": "x" * 32}, "SYSTHINK_GMAIL"),
        ({"VERCEL": "1", "DATABASE_URL": "postgresql://x/y"}, "SYSTHINK_SECRET"),
        (LOGIN | {"VERCEL": "1"}, "Postgres"),
    ],
)
def test_refuses_to_start_half_configured(
    tmp_path: Path, settings: Mapping[str, str], reason: str
) -> None:
    with pytest.raises(RuntimeError, match=reason):
        build({"SYSTHINK_DB": str(tmp_path / "x.db"), **settings})


@pytest.mark.parametrize("change", [{"SYSTHINK_SECRET": "ngắn"}, {"SYSTHINK_OWNER_EMAIL": "x"}])
def test_refuses_weak_settings(tmp_path: Path, change: Mapping[str, str]) -> None:
    with pytest.raises(ValueError, match=r"SYSTHINK_SECRET|email"):
        build({"SYSTHINK_DB": str(tmp_path / "x.db"), **LOGIN, **change})


def test_vercel_answers_on_its_own_host_names() -> None:
    settings = {
        "VERCEL": "1",
        "DATABASE_URL": "postgres://u:p@127.0.0.1:1/x",
        "VERCEL_URL": "systhink-abc.vercel.app",
        "VERCEL_PROJECT_PRODUCTION_URL": "systhink.vercel.app",
    }
    app = build(LOGIN | settings)
    for host, status in (
        ("systhink.vercel.app", 200),
        ("systhink-abc.vercel.app", 200),
        ("ke-gia.example", 400),
    ):
        assert TestClient(app, base_url=f"https://{host}").get("/login").status_code == status
