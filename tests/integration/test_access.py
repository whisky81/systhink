from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from systhink.domain.errors import RuleViolationError
from systhink.services.access import (
    COST,
    MAX_FAILURES,
    MAX_PASSWORD,
    Access,
    TooManyAttemptsError,
    hash_password,
)
from systhink.web.app import create_app
from systhink.web.login import COOKIE, OPEN_PATHS
from systhink.web.main import build
from tests.support import FakeClock, build_journal

PASSWORD = "nước chảy đá mòn"
# Tham số rẻ để test chạy nhanh. Chuỗi băm mang theo tham số của chính nó.
CHEAP = hash_password(PASSWORD, b"muoi", (2, 1, 1))


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def client(tmp_path: Path, clock: FakeClock) -> TestClient:
    journal = build_journal(tmp_path / "app.db", clock)
    app = create_app(journal, ["testserver"], Access(CHEAP, clock), https=True)
    return TestClient(app, base_url="https://testserver", follow_redirects=False)


def test_every_address_is_locked_unless_listed(client: TestClient) -> None:
    """Duyệt mọi route đang có, nên route thêm sau này cũng nằm trong test."""
    seen = 0
    for path, methods in _routes(client):
        for method in methods:
            response = client.request(method, path.replace("{", "").replace("}", ""))
            if path in OPEN_PATHS:
                continue
            seen += 1
            expected = 401 if path.startswith("/api/") else 303
            assert response.status_code == expected, (method, path)
            assert response.headers.get("location", "/login") == "/login"
    assert seen > 40


def _routes(client: TestClient) -> list[tuple[str, set[str]]]:
    found: list[tuple[str, set[str]]] = []

    def walk(routes: list[object]) -> None:
        for route in routes:
            if inner := getattr(route, "original_router", None):
                walk(inner.routes)
            elif isinstance(route, APIRoute) or hasattr(route, "methods"):
                found.append((route.path, route.methods))  # type: ignore[union-attr]

    walk(client.app.routes)  # type: ignore[attr-defined]
    return found


@pytest.mark.parametrize("path", ["/static/../data", "/static", "/login/", "//login", "/Login"])
def test_near_misses_are_locked(client: TestClient, path: str) -> None:
    assert client.get(path).status_code in {303, 400, 404, 307}
    assert "Ghi lại" not in client.get(path).text


def test_sign_in_and_out(client: TestClient, clock: FakeClock) -> None:
    assert client.get("/login").status_code == 200
    assert "Vấn đề" not in client.get("/login").text
    assert client.post("/login", data={"password": "sai"}).status_code == 401
    response = client.post("/login", data={"password": PASSWORD})
    assert response.headers["location"] == "/"
    cookie = response.headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ["httponly", "secure", "samesite=lax"])
    assert client.get("/").status_code == 200
    assert client.get("/api/problems").status_code == 200
    clock.skip(29)
    assert client.get("/").status_code == 200
    clock.skip(1)
    assert client.get("/").status_code == 303

    client.post("/login", data={"password": PASSWORD})
    assert "Đăng xuất" in client.get("/data").text
    client.post("/logout")
    assert client.get("/").status_code == 303


def test_another_site_cannot_submit_the_login_form(client: TestClient) -> None:
    headers = {"sec-fetch-site": "cross-site"}
    response = client.post("/login", data={"password": PASSWORD}, headers=headers)
    assert response.status_code == 403


def test_too_many_guesses(client: TestClient, clock: FakeClock) -> None:
    for _ in range(MAX_FAILURES):
        assert client.post("/login", data={"password": "sai"}).status_code == 401
    # Đúng mật khẩu cũng phải đợi, nếu không kẻ dò biết được mình đã đoán trúng.
    assert client.post("/login", data={"password": PASSWORD}).status_code == 429
    clock.skip(1)
    assert client.post("/login", data={"password": PASSWORD}).status_code == 303


def test_one_person_guessing_does_not_lock_another() -> None:
    access = Access(CHEAP, FakeClock())
    for _ in range(MAX_FAILURES):
        assert access.sign_in("sai", "kẻ dò") is None
    with pytest.raises(TooManyAttemptsError):
        access.sign_in(PASSWORD, "kẻ dò")
    for _ in range(MAX_FAILURES + 1):
        assert access.sign_in(PASSWORD, "chủ nhà")


ACCESS = Access(CHEAP, FakeClock())


@given(st.text() | st.tuples(st.integers(), st.text()).map(lambda t: f"{t[0]}.{t[1]}"))
def test_made_up_sessions_never_open(session: str) -> None:
    assert not ACCESS.is_signed_in({COOKIE: session}, COOKIE)


@given(st.data())
def test_changing_one_character_breaks_a_session(data: st.DataObject) -> None:
    session = ACCESS.sign_in(PASSWORD, "x")
    assert session
    place = data.draw(st.integers(0, len(session) - 1))
    letter = data.draw(st.characters())
    changed = session[:place] + letter + session[place + 1 :]
    assert ACCESS.is_signed_in({COOKIE: changed}, COOKIE) == (changed == session)


def test_new_password_ends_old_sessions() -> None:
    clock = FakeClock()
    session = Access(CHEAP, clock).sign_in(PASSWORD, "x")
    assert session
    other = Access(hash_password(PASSWORD, b"muoi khac", (2, 1, 1)), clock)
    assert not other.is_signed_in({COOKIE: session}, COOKIE)


def test_passwords() -> None:
    for bad in ["ngắn quá", "x" * (MAX_PASSWORD + 1)]:
        with pytest.raises(RuleViolationError, match="12 tới 200"):
            hash_password(bad, b"x")
    assert Access(CHEAP, FakeClock()).sign_in("x" * (MAX_PASSWORD + 1), "x") is None
    real = Access(hash_password(PASSWORD, b"x" * 16), FakeClock())
    assert hash_password(PASSWORD, b"x").startswith(":".join(["scrypt", *map(str, COST)]))
    assert real.sign_in(PASSWORD, "x")


@pytest.mark.parametrize(
    "text",
    ["matkhau", "scrypt:2:1:1:xyz:00", "scrypt:3:1:1:00:00", "scrypt:2:1:1:00:", "a:2:1:1:00:00"],
)
def test_broken_hash_stops_the_app(text: str) -> None:
    with pytest.raises(ValueError, match="SYSTHINK_PASSWORD_HASH"):
        Access(text, FakeClock())


def test_refuses_to_go_public_without_a_password(tmp_path: Path) -> None:
    settings = {"SYSTHINK_DB": str(tmp_path / "x.db"), "SYSTHINK_HOSTS": "127.0.0.1,a.example"}
    with pytest.raises(RuntimeError, match="SYSTHINK_PASSWORD_HASH"):
        build(settings)
    build(settings | {"SYSTHINK_PASSWORD_HASH": CHEAP})
    build({"SYSTHINK_DB": str(tmp_path / "x.db")})
