import re
import smtplib
from collections.abc import Mapping
from dataclasses import replace
from datetime import timedelta
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine, event

from systhink.adapters import database
from systhink.adapters.mail import GmailMailer
from systhink.domain.member import (
    LoginCode,
    LoginSession,
    Member,
    OwnerMail,
    SignUp,
    Standing,
    Usage,
)
from systhink.ports import MailError
from systhink.services import access as rules
from systhink.services.access import OWNER, NotAllowedError, Person
from systhink.web.assets import STATIC
from systhink.web.limits import MAX_BODY
from systhink.web.login import (
    ASKED,
    COOKIE,
    GUEST_PATHS,
    OPEN_PATHS,
    cookie_name,
    current_user,
)
from systhink.web.main import LOGIN_SETTINGS, build
from tests.support import OWNER_EMAIL, Site, build_site

FRIEND = "ban@example.com"
OWNER_PERSON = Person(OWNER, OWNER_EMAIL)
SESSION_COOKIE = cookie_name(COOKIE, secure=True)


@pytest.fixture
def site(tmp_path: Path) -> Site:
    return build_site(tmp_path / "app.db")


def members(site: Site) -> list[Member]:
    return [row.member for row in site.access.overview(OWNER_PERSON).rows]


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
            if path in OPEN_PATHS | GUEST_PATHS | {"/lessons/{number}"}:
                continue
            seen += 1
            expected = 401 if path.startswith("/api/") else 303
            assert response.status_code == expected, (method, path)
            # Đang gửi thứ gì đó mà chưa đăng nhập thì trang đăng nhập nói là chưa lưu được.
            place = "/login" if method in {"GET", "HEAD"} else "/login?lost=1"
            assert response.headers.get("location", place) == place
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


NEAR_MISSES = [
    *("/static/../data", "/static", "/login/", "//login", "/Login", "/data/", "//data"),
    *("/lessons/", "/lessons/0", "/lessons/18", "/lessons/01", "/lessons/1/", "/lessons//1"),
    *("/lessons/1/../../data", "/lessons/1%2f..%2f..%2fdata", "/here/", "/simulate/"),
]


@pytest.mark.parametrize("path", NEAR_MISSES)
def test_near_misses_are_locked(site: Site, path: str) -> None:
    # Địa chỉ viết đủ, vì "//login" viết trống thì thành một tên miền chứ không phải đường dẫn.
    response = visitor(site).get(f"https://testserver{path}")
    assert response.status_code in {303, 307, 400, 404}
    assert "Ghi lại" not in response.text


# Mã đăng nhập


def test_sign_in_and_out(site: Site) -> None:
    client = signed_in(site, OWNER_EMAIL)
    assert client.get("/api/problems").status_code == 200
    assert OWNER_EMAIL in client.get("/data").text
    site.clock.skip(29)
    assert client.get("/notes").status_code == 200
    client.post("/logout")
    assert client.get("/notes").status_code == 303

    client = signed_in(site, OWNER_EMAIL)
    site.clock.skip(30)
    assert client.get("/notes").status_code == 303


def test_a_session_lasts_while_it_is_used_but_not_forever(site: Site) -> None:
    client = signed_in(site, OWNER_EMAIL)
    for _ in range(8):
        site.clock.skip(20)
        assert client.get("/notes").status_code == 200
    # Dùng đều tới đâu thì sau nửa năm cũng phải chứng minh lại là mình.
    site.clock.skip(19)
    assert client.get("/notes").status_code == 200
    site.clock.skip(1)
    assert client.get("/notes").status_code == 303


def test_someone_whose_session_ran_out_is_told_nothing_is_lost(site: Site) -> None:
    for page in ("/notes", "/"):
        client = signed_in(site, OWNER_EMAIL)
        site.clock.skip(30)
        assert client.get(page).headers["location"] == "/login?away=1"
        # Nói một lần là đủ. Lần sau thì như với mọi khách.
        assert SESSION_COOKIE not in client.cookies
        assert client.get("/notes").headers["location"] == "/login"
        assert client.get("/").status_code == 200
    assert "Vào lại là thấy mọi thứ như cũ." in visitor(site).get("/login?away=1").text
    assert "Vào lại" not in visitor(site).get("/login").text


def test_an_old_tab_cannot_save_into_another_account(site: Site) -> None:
    """Hai người dùng chung một trình duyệt, và thẻ của người trước vẫn còn mở."""

    def who_is_on(page: str) -> str:
        [who] = re.findall(r'data-who="([^"]+)"', page)
        return str(who)

    client = signed_in(site, OWNER_EMAIL)
    before = who_is_on(client.get("/").text)
    client.post("/logout")
    client.post("/login", data={"email": FRIEND})
    client.post("/login/code", data={"code": site.mailer.sent[-1][1]})
    now = who_is_on(client.get("/").text)
    assert before != now
    refused = client.post("/notes", data={"body": "của người trước"}, headers={"x-who": before})
    assert (refused.status_code, refused.headers["x-who"]) == (409, "other")
    assert "đã đăng nhập tài khoản khác" in refused.text
    assert client.get("/api/notes").json() == []
    # Chỉ xem thì không hại gì. Trang vẽ ra là trang của người đang đăng nhập.
    assert who_is_on(client.get("/notes", headers={"x-who": before}).text) == now
    assert client.post("/notes", data={"body": "x"}, headers={"x-who": now}).status_code == 303


def test_cookies_are_protected(site: Site) -> None:
    client = visitor(site)
    asked = client.post("/login", data={"email": OWNER_EMAIL})
    entered = client.post("/login/code", data={"code": site.mailer.sent[-1][1]})
    given = [
        cookie.lower()
        for response in (asked, entered)
        for cookie in response.headers.get_list("set-cookie")
    ]
    # Xin mã thì được một cookie. Vào được thì có phiên, và cookie kia bị xóa.
    names = [cookie.partition("=")[0] for cookie in given]
    assert names == [f"__host-{name}" for name in (ASKED, COOKIE, ASKED)]
    for cookie in given:
        flags = set(cookie.split("; ")[1:])
        assert {"httponly", "secure", "samesite=lax", "path=/"} <= flags
        assert "domain" not in cookie


def test_a_code_only_works_in_the_browser_that_asked(site: Site) -> None:
    mine, other = visitor(site), visitor(site)
    mine.post("/login", data={"email": OWNER_EMAIL})
    code = site.mailer.sent[-1][1]
    assert visitor(site).post("/login/code", data={"code": code}).status_code == 401
    other.post("/login", data={"email": "la@example.com"})
    assert other.post("/login/code", data={"code": code}).status_code == 401
    assert mine.post("/login/code", data={"code": f" {code} "}).status_code == 303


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
    for _ in range(rules.MAX_ATTEMPTS):
        assert site.access.sign_in(request, "99999999") is None
    assert site.access.sign_in(request, site.mailer.sent[-1][1]) is None


def test_the_owner_hears_about_guessing_once_a_day(site: Site) -> None:
    owner = signed_in(site, OWNER_EMAIL)

    def guess(times: int) -> None:
        for at in range(times):
            if at % rules.MAX_ATTEMPTS == 0:
                request = site.access.request_code(f"ban{at}@example.com", f"mạng {at}")
            assert site.access.sign_in(request, "99999999") is None

    warning = "đang dò mã đăng nhập"
    guess(rules.MANY_WRONG_CODES - 1)
    assert warning not in owner.get("/admin").text
    assert site.mailer.notices == []
    guess(1)
    assert warning in owner.get("/admin").text
    told = [(OWNER_EMAIL, "systhink: nhiều lần gõ sai mã đăng nhập")]
    assert site.mailer.notices == told
    # Dò tiếp thì vẫn chỉ một thư. Nếu không, chính lời báo lại dội bom hộp thư.
    guess(10)
    assert site.mailer.notices == told
    assert site.access.overview(OWNER_PERSON).wrong_codes_today == rules.MANY_WRONG_CODES + 10
    # Gõ đúng thì không tính là sai.
    signed_in(site, OWNER_EMAIL)
    assert site.access.overview(OWNER_PERSON).wrong_codes_today == rules.MANY_WRONG_CODES + 10
    site.clock.skip(1)
    owner = signed_in(site, OWNER_EMAIL)
    assert warning not in owner.get("/admin").text
    # Thư báo hỏng thì người đăng nhập vẫn chỉ thấy "mã không đúng".
    site.mailer.broken, asked = False, site.access.request_code(OWNER_EMAIL)
    guess(rules.MANY_WRONG_CODES - 1)
    site.mailer.broken = True
    assert site.access.sign_in(asked, "99999999") is None


# Chống gửi thư rác


def ask(site: Site, count: int, email: str, source: str) -> int:
    """Số thư thật sự được gửi sau count lần xin."""
    before = len(site.mailer.sent)
    for number in range(count):
        site.access.request_code(email.format(number), source.format(number))
    return len(site.mailer.sent) - before


def test_only_a_few_mails_an_hour_to_one_address(site: Site) -> None:
    assert ask(site, 9, OWNER_EMAIL, "ke-xau") == rules.MAX_PER_PAIR
    # Kẻ xấu ở một mạng khác không làm chủ app hết lượt.
    assert ask(site, 1, OWNER_EMAIL, "nha") == 1
    # Nhưng hộp thư cũng không bị dội bom từ nhiều mạng.
    assert ask(site, 30, OWNER_EMAIL, "mang-{}") == rules.MAX_PER_EMAIL - rules.MAX_PER_PAIR - 1
    site.clock.current += timedelta(hours=1)
    assert ask(site, 9, OWNER_EMAIL, "ke-xau") == rules.MAX_PER_PAIR


def test_strangers_cannot_use_up_the_mail_of_members(site: Site) -> None:
    site.access.add_member(OWNER_PERSON, FRIEND)
    assert ask(site, 30, "la{}@example.com", "ke-xau") == rules.MAX_STRANGERS_PER_SOURCE
    more = rules.MAX_STRANGERS_A_DAY - rules.MAX_STRANGERS_PER_SOURCE
    assert ask(site, 90, "nua{}@example.com", "mang-{}") == more
    assert ask(site, 1, FRIEND, "nha") == ask(site, 1, OWNER_EMAIL, "nha") == 1
    site.clock.current += timedelta(hours=23)
    assert ask(site, 1, "mai@example.com", "nha") == 0
    site.clock.current += timedelta(hours=1)
    assert ask(site, 1, "mai@example.com", "nha") == 1


def test_one_network_cannot_ask_for_many_members(site: Site) -> None:
    for number in range(30):
        site.access.add_member(OWNER_PERSON, f"ban{number}@example.com")
    assert ask(site, 30, "ban{}@example.com", "ke-xau") == rules.MAX_PER_SOURCE


def test_the_waiting_list_cannot_grow_forever(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    site.access.set_sign_up(OWNER_PERSON, SignUp.APPROVAL)
    monkeypatch.setattr(rules, "MAX_WAITING", 1)
    register(site, FRIEND)
    assert ask(site, 1, "la@example.com", "") == 0
    assert ask(site, 1, FRIEND, "") == 1


@pytest.mark.parametrize(
    ("header", "first", "second", "same"),
    [
        (None, "1.1.1.1", "2.2.2.2", True),  # khách tự bịa header: bỏ qua
        ("x-real-ip", "1.1.1.1", "2.2.2.2", False),
        ("x-real-ip", "2001:db8::1", "2001:db8::ffff:2", True),
        ("x-real-ip", "2001:db8::1", "2001:db8:0:1::1", False),
        ("x-real-ip", "rác", "rác khác", True),
    ],
)
def test_who_is_asking(
    tmp_path: Path, header: str | None, first: str, second: str, same: bool
) -> None:
    site = build_site(tmp_path / "app.db", ip_header=header)
    client = visitor(site)
    for address in [first] * rules.MAX_PER_PAIR + [second]:
        client.post("/login", data={"email": OWNER_EMAIL}, headers={"x-real-ip": address.encode()})
    assert len(site.mailer.sent) == rules.MAX_PER_PAIR + (not same)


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


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"origin": "https://testserver"}, 303),
        ({"origin": "https://ke-gia.example"}, 403),
        ({"origin": "null"}, 403),
        ({"origin": "https://testserver", "sec-fetch-site": "same-site"}, 403),
        ({"origin": "https://testserver.ke-gia.example"}, 403),
    ],
)
def test_older_browsers_are_protected_too(
    site: Site, headers: Mapping[str, str], status: int
) -> None:
    response = visitor(site).post("/login", data={"email": OWNER_EMAIL}, headers=headers)
    assert response.status_code == status


# Đăng ký


def register(site: Site, email: str) -> str | None:
    request = site.access.request_code(email)
    try:
        return site.access.sign_in(request, site.mailer.sent[-1][1])
    except rules.WaitingError:
        return None


def standing(site: Site, email: str) -> Standing | None:
    everyone = members(site)
    return next((m.standing for m in everyone if m.email == email), None)


def test_anyone_with_a_mailbox_gets_in_at_once(site: Site) -> None:
    newcomer = visitor(site)
    newcomer.post("/login", data={"email": FRIEND})
    # Mở đăng ký không có nghĩa là bỏ bước chứng minh hộp thư.
    assert newcomer.post("/login/code", data={"code": "99999999"}).status_code == 401
    assert standing(site, FRIEND) is None
    entered = newcomer.post("/login/code", data={"code": site.mailer.sent[-1][1]})
    assert entered.headers["location"] == "/"
    assert newcomer.get("/notes").status_code == 200
    assert newcomer.get("/admin").status_code == 403
    assert standing(site, FRIEND) is Standing.ACTIVE
    assert site.mailer.notices == []


def test_a_newcomer_waits_for_the_owner(site: Site) -> None:
    newcomer, owner = visitor(site), signed_in(site, OWNER_EMAIL)
    owner.post("/admin/rule", data={"mode": "approval"})
    newcomer.post("/login", data={"email": FRIEND})
    # Chưa nhập đúng mã thì chưa chứng minh được gì, nên chưa có ai trong danh sách.
    assert newcomer.post("/login/code", data={"code": "99999999"}).status_code == 401
    assert standing(site, FRIEND) is None
    entered = newcomer.post("/login/code", data={"code": site.mailer.sent[-1][1]})
    assert entered.headers["location"] == "/login/waiting"
    assert SESSION_COOKIE not in newcomer.cookies
    assert newcomer.get("/login/waiting").status_code == 200
    assert newcomer.get("/notes").status_code == 303
    assert site.mailer.notices == [(OWNER_EMAIL, "Có người xin vào systhink")]

    # Xin lại nhiều lần cũng chỉ là một yêu cầu, và chủ app chỉ nhận một thư.
    assert register(site, FRIEND) is None
    assert len(site.mailer.notices) == 1
    page = owner.get("/admin").text
    assert "Đang chờ bạn duyệt (1)" in page
    [member] = members(site)
    for _ in range(2):
        assert owner.post(f"/admin/people/{member.id}/approve").status_code == 303
    assert site.mailer.notices[1:] == [(FRIEND, "Bạn vào được systhink rồi")]
    assert signed_in(site, FRIEND).get("/notes").status_code == 200


def test_a_refused_person_gets_no_more_mail_and_is_not_told(site: Site) -> None:
    site.access.set_sign_up(OWNER_PERSON, SignUp.APPROVAL)
    register(site, FRIEND)
    waiting = site.access.request_code(FRIEND)
    code = site.mailer.sent[-1][1]
    [member] = members(site)
    site.access.block(OWNER_PERSON, member.id)
    assert site.access.sign_in(waiting, code) is None
    assert ask(site, 1, FRIEND, "") == 0
    known, blocked = (
        visitor(site).post("/login", data={"email": email}) for email in (OWNER_EMAIL, FRIEND)
    )
    assert (known.status_code, known.headers["location"], known.text) == (
        blocked.status_code,
        blocked.headers["location"],
        blocked.text,
    )
    site.access.approve(OWNER_PERSON, member.id)
    assert register(site, FRIEND)


def test_the_owner_chooses_who_may_register(site: Site) -> None:
    owner = signed_in(site, OWNER_EMAIL)
    owner.post("/admin/rule", data={"mode": "approval"})
    register(site, FRIEND)
    owner.post("/admin/rule", data={"mode": "open"})
    assert register(site, "moi@example.com")
    # Người đang chờ thì lần đăng nhập kế tiếp là vào được.
    assert register(site, FRIEND)
    owner.post("/admin/rule", data={"mode": "closed"})
    assert ask(site, 1, "la@example.com", "") == 0
    assert register(site, FRIEND)
    assert owner.post("/admin/rule", data={"mode": "bậy"}).status_code == 422
    assert site.access.overview(OWNER_PERSON).mode is SignUp.CLOSED


def test_closing_registration_stops_codes_already_sent(site: Site) -> None:
    request = site.access.request_code(FRIEND)
    site.access.set_sign_up(OWNER_PERSON, SignUp.CLOSED)
    with pytest.raises(rules.WaitingError):
        site.access.sign_in(request, site.mailer.sent[-1][1])


def test_registering_still_works_when_the_notice_cannot_be_sent(site: Site) -> None:
    site.access.set_sign_up(OWNER_PERSON, SignUp.APPROVAL)
    request = site.access.request_code(FRIEND)
    site.mailer.broken = True
    with pytest.raises(rules.WaitingError):
        site.access.sign_in(request, site.mailer.sent[-1][1])
    [member] = members(site)
    site.access.approve(OWNER_PERSON, member.id)
    assert standing(site, FRIEND) is Standing.ACTIVE


def test_nobody_can_register_as_the_owner(site: Site) -> None:
    """Email chủ app chỉ mở được bằng mã gửi tới chính hộp thư đó, và không thành người thường."""
    for spelling in (OWNER_EMAIL.upper(), f" {OWNER_EMAIL} "):
        site.access.request_code(spelling)
        assert site.mailer.sent[-1][0] == OWNER_EMAIL
    for other in ("chu@example.com.ke-gia.example", "chu+1@example.com", "xchu@example.com"):
        session = register(site, other)
        assert session
        person = site.access.person_of(session)
        assert person
        assert not person.is_owner
    assert standing(site, OWNER_EMAIL) is None


# Phiên


@given(st.text() | st.tuples(st.just("id-2"), st.text()).map(".".join))
def test_made_up_sessions_never_open(site_once: Site, session: str) -> None:
    assert site_once.access.person_of(session) is None


@given(st.data())
def test_changing_one_character_breaks_a_session(site_once: Site, data: st.DataObject) -> None:
    session = register_once(site_once)
    place = data.draw(st.integers(0, len(session) - 1))
    changed = session[:place] + data.draw(st.characters()) + session[place + 1 :]
    assert (site_once.access.person_of(changed) is not None) == (changed == session)


OPENED: dict[int, str] = {}


def register_once(site: Site) -> str:
    if id(site) not in OPENED:
        session = register(site, OWNER_EMAIL)
        assert session
        OPENED[id(site)] = session
    return OPENED[id(site)]


def test_the_database_alone_does_not_open_the_app(site: Site) -> None:
    client = signed_in(site, OWNER_EMAIL)
    asked = site.access.request_code(OWNER_EMAIL)
    code, session = site.mailer.sent[-1][1], client.cookies[SESSION_COOKIE]
    token = session.partition(".")[2]
    store = site.access.store
    stored = repr([*store.all(LoginSession), *store.all(LoginCode)])
    assert asked in stored
    assert code not in stored
    assert token not in stored


def test_signing_out_ends_the_session_itself(site: Site) -> None:
    client = signed_in(site, OWNER_EMAIL)
    stolen = client.cookies[SESSION_COOKIE]
    assert client.post("/logout").headers["location"] == "/login"
    thief = visitor(site)
    thief.cookies.set(SESSION_COOKIE, stolen)
    assert thief.get("/notes").status_code == 303


def test_signing_out_other_devices(site: Site) -> None:
    phone, laptop, friend = (*(signed_in(site, OWNER_EMAIL) for _ in range(2)), with_friend(site))
    [newest, oldest] = site.access.sessions(OWNER_PERSON)
    [theirs] = site.access.sessions(site.access.person_of(friend.cookies[SESSION_COOKIE]))
    page = laptop.get("/account").text
    assert (page.count("máy này)"), "Thiết bị không rõ" in page) == (1, True)
    laptop.post(f"/account/sessions/{oldest.id}/end")
    assert (phone.get("/notes").status_code, laptop.get("/notes").status_code) == (303, 200)
    # Mã phiên của người khác thì không làm được gì.
    laptop.post(f"/account/sessions/{theirs.id}/end")
    assert friend.get("/notes").status_code == 200
    phone = signed_in(site, OWNER_EMAIL)
    laptop.post("/account/sessions/end")
    assert {phone.get("/notes").status_code, laptop.get("/notes").status_code} == {303}
    assert friend.get("/notes").status_code == 200
    assert newest.id != oldest.id


def test_old_sessions_are_cleaned_up(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rules, "MAX_SESSIONS", 3)
    opened = []
    for _ in range(5):
        opened.append(register(site, OWNER_EMAIL))
        site.clock.skip(1)
    alive = [site.access.person_of(session or "") is not None for session in opened]
    assert alive == [False, False, True, True, True]
    site.clock.skip(30)
    assert site.access.sessions(OWNER_PERSON) == []
    register(site, OWNER_EMAIL)
    assert len(site.access.store.all(LoginSession)) == 1


def test_a_new_owner_address_ends_the_old_owners_sessions(site: Site) -> None:
    session = register(site, OWNER_EMAIL)
    assert session
    assert replace(site.access, owner_email="moi@example.com").person_of(session) is None
    assert replace(site.access, secret="y" * 32).person_of(session) is None
    assert site.access.person_of(session)


@pytest.mark.parametrize(
    ("agent", "name"),
    [
        ("Mozilla/5.0 (Linux; Android 16) Chrome/160 Mobile Safari/537.36", "Chrome, Android"),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 19_0) Version/19 Safari/604.1", "Safari, iPhone"),
        ("Mozilla/5.0 (Windows NT 10.0) Chrome/160 Safari/537.36 Edg/160", "Edge, Windows"),
        ("<script>alert(1)</script>", "Thiết bị không rõ"),
    ],
)
def test_devices_have_readable_names(site: Site, agent: str, name: str) -> None:
    client = visitor(site)
    client.headers["user-agent"] = agent
    client.post("/login", data={"email": OWNER_EMAIL})
    client.post("/login/code", data={"code": site.mailer.sent[-1][1]})
    assert name in client.get("/account").text


# Lớp vỏ HTTP


def test_private_pages_are_never_stored(site: Site) -> None:
    client = signed_in(site, OWNER_EMAIL)
    for path in ("/", "/data/systhink.json", "/api/problems", "/login"):
        headers = client.get(path).headers
        assert headers["cache-control"] == "no-store"
        assert "max-age" in headers["strict-transport-security"]
        assert "camera=()" in headers["permissions-policy"]
        assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert "immutable" in client.get(f"{STATIC}/app.css").headers["cache-control"]
    assert '"historyCacheSize":0' in client.get("/").text


def test_the_api_description_is_not_public(site: Site) -> None:
    client = signed_in(site, OWNER_EMAIL)
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_huge_requests_are_refused_before_anyone_reads_them(site: Site) -> None:
    client = visitor(site)
    pieces = (b"x" * 1_000_000 for _ in range(MAX_BODY // 1_000_000 + 2))
    assert client.post("/login", content=pieces).status_code == 413
    for length in (str(MAX_BODY + 1), "nhiều".encode()):
        assert client.post("/login", headers={"content-length": length}).status_code == 413
    # Khai nhỏ mà gửi nhiều: transfer-encoding thắng, nên con số khai không được tính.
    pieces = (b"x" * 1_000_000 for _ in range(MAX_BODY // 1_000_000 + 2))
    both = {"content-length": "5", "transfer-encoding": "chunked"}
    assert client.post("/login", content=pieces, headers=both).status_code == 413
    email = f"email={OWNER_EMAIL.replace('@', '%40')}".encode()
    form = {"content-type": "application/x-www-form-urlencoded"}
    assert client.post("/login", content=iter([email]), headers=form).status_code == 303


@pytest.fixture(scope="module")
def site_once(tmp_path_factory: pytest.TempPathFactory) -> Site:
    return build_site(tmp_path_factory.mktemp("site") / "app.db")


# Quyền của chủ app


def test_only_the_owner_manages_people(site: Site) -> None:
    owner, friend = signed_in(site, OWNER_EMAIL), with_friend(site)
    assert FRIEND in owner.get("/admin").text
    assert "/admin" in owner.get("/data").text
    assert "/admin" not in friend.get("/data").text
    assert friend.get("/admin").status_code == 403
    assert friend.get("/admin/live").status_code == 403
    assert friend.post("/admin/people", data={"email": "x@example.com"}).status_code == 403
    [member] = members(site)
    for path in (
        f"/admin/people/{member.id}/block",
        f"/admin/people/{member.id}/approve",
        "/admin/rule",
    ):
        assert friend.post(path, data={"mode": "open"}).status_code == 403
    assert friend.get("/notes").status_code == 200
    for action in (
        site.access.overview,
        site.access.online,
        lambda who: site.access.add_member(who, "x@example.com"),
        lambda who: site.access.block(who, member.id),
        lambda who: site.access.approve(who, member.id),
        lambda who: site.access.set_sign_up(who, SignUp.OPEN),
    ):
        with pytest.raises(NotAllowedError):
            action(Person(member.id, FRIEND))


def test_adding_people(site: Site) -> None:
    owner = signed_in(site, OWNER_EMAIL)
    assert owner.post("/admin/people", data={"email": " Ban@Example.com "}).status_code == 303
    assert [m.email for m in members(site)] == [FRIEND]
    for email, reason in (
        (FRIEND, "đã có trong danh sách"),
        (OWNER_EMAIL, "chủ app"),
        ("hỏng", "không hợp lệ"),
    ):
        response = owner.post("/admin/people", data={"email": email})
        assert (response.status_code, reason in response.text) == (409, True)


def test_removing_someone_locks_them_out_at_once_but_keeps_their_data(site: Site) -> None:
    owner, friend = signed_in(site, OWNER_EMAIL), with_friend(site)
    friend.post("/problems", data={"title": "Của bạn tôi"})
    waiting = site.access.request_code(FRIEND)
    code = site.mailer.sent[-1][1]
    [member] = members(site)
    owner.post(f"/admin/people/{member.id}/block")
    assert friend.get("/notes").status_code == 303
    assert site.access.sign_in(waiting, code) is None
    sent = len(site.mailer.sent)
    site.access.request_code(FRIEND)
    assert len(site.mailer.sent) == sent
    assert owner.post(f"/admin/people/{member.id}/block").status_code == 303

    owner.post("/admin/people", data={"email": FRIEND})
    # Phiên cũ không sống lại. Phải xin mã mới.
    assert friend.get("/notes").status_code == 303
    assert "Của bạn tôi" in signed_in(site, FRIEND).get("/").text


# Rời đi


def test_leaving_takes_everything_and_nothing_of_others(site: Site) -> None:
    owner, phone, laptop = (
        signed_in(site, OWNER_EMAIL),
        with_friend(site),
        signed_in(site, FRIEND),
    )
    for client in (owner, phone):
        pid = client.post("/api/problems", json={"title": "Nợ", "happened_now": True}).json()["id"]
        client.post(f"/api/problems/{pid}/map/nodes", json={"name": "Lương"})
        client.post("/api/notes", json={"body": "riêng", "problem_id": pid})
    before = owner.get("/data/systhink.json").text
    [member] = members(site)

    for typed in ("", "hỏng", OWNER_EMAIL):
        assert phone.post("/account/delete", data={"email": typed}).status_code == 409
    assert "Nợ" in phone.get("/").text

    left = phone.post("/account/delete", data={"email": f" {FRIEND.upper()} "})
    assert (left.status_code, left.headers["location"]) == (303, "/login")
    assert {phone.get("/notes").status_code, laptop.get("/notes").status_code} == {303}
    assert members(site) == []
    assert member.id not in site.access.census.usage()
    assert owner.get("/data/systhink.json").text == before
    # Quay lại thì là người mới, bắt đầu từ trang trắng.
    assert signed_in(site, FRIEND).get("/api/problems").json() == []


def test_the_owner_cannot_leave_by_accident(site: Site) -> None:
    owner = signed_in(site, OWNER_EMAIL)
    assert "/account/delete" not in owner.get("/account").text
    assert owner.post("/account/delete", data={"email": OWNER_EMAIL}).status_code == 409
    assert owner.get("/notes").status_code == 200


# Trang quản trị: thấy số, không thấy chữ


def test_the_dashboard_counts_people_and_their_data(site: Site) -> None:
    owner, friend = signed_in(site, OWNER_EMAIL), with_friend(site)
    site.access.set_sign_up(OWNER_PERSON, SignUp.APPROVAL)
    register(site, "la@example.com")
    friend.post("/api/notes", json={"body": "mười ký tự"})
    pid = friend.post("/api/problems", json={"title": "Nợ"}).json()["id"]
    friend.post(f"/problems/{pid}/purpose", data={"purpose": "12345"})
    view = site.access.overview(OWNER_PERSON)
    [known, waiting] = view.rows
    assert (known.usage, waiting.usage, view.mine) == (Usage(2, 15), Usage(), Usage())
    assert (known.devices, waiting.devices, view.total.items) == (1, 0, 2)
    assert (view.codes_today, view.strangers_today, view.seen_this_week) == (3, 1, 1)
    page = owner.get("/admin").text
    assert "2 mục, 15 ký tự" in " ".join(page.split())
    site.clock.skip(8)
    view = site.access.overview(OWNER_PERSON)
    assert (view.codes_today, view.seen_this_week) == (0, 0)
    friend.get("/")
    assert site.access.overview(OWNER_PERSON).seen_this_week == 1


def test_who_is_here_right_now(site: Site) -> None:
    owner, phone, laptop = (
        signed_in(site, OWNER_EMAIL),
        with_friend(site),
        signed_in(site, FRIEND),
    )
    everyone = [owner, phone, laptop]
    # Đăng nhập xong mà chưa mở trang nào thì chưa tính.
    assert site.access.online(OWNER_PERSON) == []
    for client in everyone:
        client.get("/")
    assert site.access.online(OWNER_PERSON) == [
        rules.Online(OWNER_EMAIL, 1, is_owner=True),
        rules.Online(FRIEND, 2, is_owner=False),
    ]
    panel = " ".join(owner.get("/admin/live").text.split())
    assert "<strong>2</strong> người dùng" in panel
    assert f"{FRIEND}, 2 thiết bị" in panel
    assert "<html" not in panel

    # Chỉ một máy còn báo là đang mở. Máy kia đã đóng tab.
    for _ in range(3):
        site.clock.current += timedelta(seconds=30)
        assert (owner.get("/here").status_code, laptop.get("/here").content) == (204, b"")
    assert [one.devices for one in site.access.online(OWNER_PERSON)] == [1, 1]
    laptop.post("/logout")
    assert [one.email for one in site.access.online(OWNER_PERSON)] == [OWNER_EMAIL]


def test_being_here_is_not_written_on_every_request(site: Site) -> None:
    client = signed_in(site, OWNER_EMAIL)
    written: list[str] = []

    def spy(_c: Any, _cursor: Any, statement: str, _p: Any, _context: Any, _m: Any) -> None:
        if statement.startswith("UPDATE"):
            written.append(statement)

    event.listen(Engine, "after_cursor_execute", spy)
    try:
        for _ in range(5):
            client.get("/here")
        assert len(written) == 1
        site.clock.current += rules.MARK_EVERY
        client.get("/here")
        assert len(written) == 2
    finally:
        event.remove(Engine, "after_cursor_execute", spy)


# Nhắn chủ app


def test_people_can_write_to_the_owner(site: Site) -> None:
    owner, friend = signed_in(site, OWNER_EMAIL), with_friend(site)
    assert 'href="/contact"' in friend.get("/").text
    assert 'href="/contact"' not in owner.get("/").text
    page = friend.get("/contact").text
    # Địa chỉ của chủ app không hiện ra cho ai.
    assert OWNER_EMAIL not in page
    sent = friend.post("/contact", data={"text": " Nút \x00Sửa bị mờ\r\nxem giúp "})
    assert (sent.status_code, "Đã gửi" in sent.text, OWNER_EMAIL in sent.text) == (200, True, False)
    [(reply_to, text)] = site.mailer.letters
    assert reply_to == FRIEND
    assert f"{FRIEND} viết:\n\nNút Sửa bị mờ\nxem giúp\n" in text
    assert "Sửa" not in repr(site.access.store.all(OwnerMail))


def test_writing_to_the_owner_has_limits(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    friend = with_friend(site)
    for text in ("", "  ", "x" * (rules.MAX_MESSAGE + 1)):
        assert friend.post("/contact", data={"text": text}).status_code == 409
    answers = [friend.post("/contact", data={"text": "chào"}).status_code for _ in range(4)]
    assert answers == [200, 200, 200, 409]
    monkeypatch.setattr(rules, "MAX_MAILS_A_DAY", 4)
    others = [signed_in(site, f"ban{number}@example.com") for number in range(2)]
    refused = [other.post("/contact", data={"text": "giữ lại"}) for other in others]
    assert [answer.status_code for answer in refused] == [200, 409]
    # Hết lượt thì chữ đã gõ vẫn còn trong ô.
    assert "giữ lại" in refused[1].text
    site.clock.skip(1)
    site.mailer.broken = True
    assert friend.post("/contact", data={"text": "chào"}).status_code == 502
    site.mailer.broken = False
    assert friend.post("/contact", data={"text": "chào"}).status_code == 200


def test_the_dashboard_never_reads_what_people_wrote(site: Site) -> None:
    owner, friend = signed_in(site, OWNER_EMAIL), with_friend(site)
    pid = friend.post("/api/problems", json={"title": "BIMAT", "happened_now": True}).json()["id"]
    friend.post(f"/api/problems/{pid}/events", json={"what": "BIMAT", "just_before": "BIMAT"})
    friend.post(f"/api/problems/{pid}/map/nodes", json={"name": "BIMAT"})
    friend.post("/api/notes", json={"body": "BIMAT", "problem_id": pid})
    results: list[str] = []
    asked: list[str] = []

    def spy(_c: Any, cursor: Any, statement: str, _p: Any, _context: Any, _m: Any) -> None:
        if statement.startswith("SELECT"):
            asked.append(statement)
        results.extend(column[0] for column in cursor.description or ())

    event.listen(Engine, "after_cursor_execute", spy)
    try:
        page = owner.get("/admin")
        content = len(asked)
        site.access.census.usage()
    finally:
        event.remove(Engine, "after_cursor_execute", spy)
    assert page.status_code == 200
    assert "BIMAT" not in page.text
    # Không chỉ trang không hiện ra: database cũng không gửi về cột nào có chữ của họ.
    kinds = database.PARTS.values()
    [counting] = asked[content:]
    assert counting in asked[:content]
    assert counting.count("GROUP BY") == len(kinds)
    written = {c.name for kind in kinds for c in database.TABLES[kind].c} - {"id", "user_id", "seq"}
    assert not written & set(results)


# Dữ liệu riêng của từng người


def test_nobody_can_reach_the_data_of_another(site: Site) -> None:
    owner, friend = signed_in(site, OWNER_EMAIL), with_friend(site)
    pid = owner.post("/api/problems", json={"title": "Bí mật", "happened_now": True}).json()["id"]
    note = owner.post("/api/notes", json={"body": "riêng tư", "problem_id": pid}).json()["id"]
    node = owner.post(f"/api/problems/{pid}/map/nodes", json={"name": "Nợ"}).json()["id"]
    pin = owner.post(f"/api/map/nodes/{node}/pins", json={"note_id": note}).json()["id"]
    before = owner.get("/data/systhink.json").text

    assert friend.get("/api/problems").json() == []
    assert friend.get("/api/notes").json() == []
    mine = friend.post("/api/problems", json={"title": "Của tôi"}).json()["id"]
    my_note = friend.post("/api/notes", json={"body": "của tôi"}).json()["id"]
    my_node = friend.post(f"/api/problems/{mine}/map/nodes", json={"name": "Của tôi"}).json()["id"]
    for method, path, body in (
        ("GET", f"/api/problems/{pid}", None),
        ("DELETE", f"/api/problems/{pid}", None),
        ("GET", f"/problems/{pid}", None),
        ("GET", f"/problems/{pid}/map", None),
        ("GET", f"/problems/{pid}/map/nodes/{node}/peek", None),
        ("GET", f"/problems/{mine}/map/nodes/{node}/peek", None),
        ("GET", f"/api/notes/{note}", None),
        ("DELETE", f"/api/notes/{note}", None),
        # Gắn ghi chú của mình vào mục của người khác, hoặc ngược lại, đều là vượt rào.
        ("POST", f"/api/map/nodes/{node}/pins", {"note_id": my_note}),
        ("POST", f"/api/map/nodes/{my_node}/pins", {"note_id": note}),
        ("POST", "/api/notes", {"body": "x", "node_id": node}),
        ("DELETE", f"/api/map/pins/{pin}", None),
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


def test_one_person_cannot_fill_the_database(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(database, "MAX_ROWS", 3)
    owner, friend = signed_in(site, OWNER_EMAIL), with_friend(site)
    answers = [owner.post("/api/notes", json={"body": "x"}).status_code for _ in range(5)]
    assert answers == [201, 201, 201, 409, 409]
    assert friend.post("/api/notes", json={"body": "x"}).status_code == 201


def test_one_person_cannot_fill_the_disk(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(database, "MAX_CHARACTERS", 20)
    owner, friend = signed_in(site, OWNER_EMAIL), with_friend(site)
    note = owner.post("/api/notes", json={"body": "x" * 15}).json()["id"]
    assert owner.post("/api/notes", json={"body": "x" * 6}).status_code == 409
    # Sửa một ghi chú cho dài ra cũng là chiếm chỗ.
    longer = owner.post(f"/notes/{note}", data={"body": "x" * 21})
    assert (longer.status_code, "hết chỗ lưu" in longer.text) == (409, True)
    assert owner.get(f"/api/notes/{note}").json()["body"] == "x" * 15
    assert owner.post("/api/notes", json={"body": "x" * 5}).status_code == 201
    assert friend.post("/api/notes", json={"body": "x" * 20}).status_code == 201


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
    mailer = GmailMailer("toi@example.com", "abcd efgh ijkl mnop")
    assert "abcd" not in repr(mailer)
    mailer.send(FRIEND, "Tiêu đề", "Mã là 01234567", reply_to="ban2@example.com")
    server, login, message = FakeSmtp.seen
    assert server == ("smtp.gmail.com", 465)
    assert login == ("toi@example.com", "abcdefghijklmnop")
    assert message["To"] == FRIEND
    assert message["Reply-To"] == "ban2@example.com"
    assert message["Subject"] == "Tiêu đề"
    assert "01234567" in message.get_content()
    monkeypatch.setattr(FakeSmtp, "fails", True)
    with pytest.raises(MailError):
        mailer.send(FRIEND, "Tiêu đề", "Mã")


# Cấu hình

LOGIN = dict.fromkeys(LOGIN_SETTINGS, "chu@example.com") | {"SYSTHINK_SECRET": "x" * 32}


@pytest.mark.parametrize(
    ("settings", "reason"),
    [
        ({"SYSTHINK_HOSTS": "127.0.0.1,a.example"}, "SYSTHINK_OWNER_EMAIL"),
        ({"SYSTHINK_SECRET": "x" * 32}, "SYSTHINK_GMAIL"),
        ({"VERCEL": "1", "DATABASE_URL": "postgresql://u:p@x/y"}, "SYSTHINK_SECRET"),
        (LOGIN | {"VERCEL": "1", "DATABASE_URL": "postgresql://u@x/y"}, "OIDC"),
        (LOGIN | {"VERCEL": "1"}, "Postgres"),
        # Nối database mới mà đặt sai chữ đứng đầu thì phải nói, chứ không lặng lẽ dùng cái cũ.
        (LOGIN | {"VERCEL": "1", "SIN_DATABASE_URL": "postgresql://u:p@x/y"}, "Connection Name"),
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
