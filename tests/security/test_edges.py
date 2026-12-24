"""Những chỗ ở rìa mà kẻ phá hay thử trước: app đang hỏng, file tĩnh, cách gọi lạ, đường tới
database."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from systhink.adapters.database import make_engine
from systhink.web.app import create_app
from systhink.web.limits import MAX_BODY
from systhink.web.shield import HEADERS, ONLY_HTTPS
from tests.security.world import AN, SAME_SITE, addresses, browser, build_world, sign_in
from tests.support import ENGINES, Site, build_journal, build_site

ARMOUR = {**HEADERS, **ONLY_HTTPS, "cache-control": "no-store"}
SECRET = "postgresql://chu:mat-khau@db.example/ghi-chu"


@pytest.fixture
def site(tmp_path: Path) -> Iterator[Site]:
    yield build_site(tmp_path / "app.db")
    ENGINES.pop().dispose()


def unarmoured(client: TestClient, method: str, path: str, **sent: object) -> dict[str, str]:
    """Những header bảo vệ bị thiếu trong câu trả lời."""
    told = client.request(method, path, **sent).headers
    return {name: told.get(name, "") for name, value in ARMOUR.items() if told.get(name) != value}


def test_a_broken_app_apologizes_and_tells_nothing(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    an = sign_in(site, AN)

    def broken(*_: object) -> None:
        raise RuntimeError(f"không nối được {SECRET}")

    monkeypatch.setattr(type(site.access), "sessions", broken)
    page = an.get("/account")
    assert (page.status_code, "App gặp lỗi" in page.text) == (500, True)
    assert not {"mat-khau", "RuntimeError", "Traceback"} & set(page.text.replace(":", " ").split())
    assert SECRET not in page.text
    assert unarmoured(an, "GET", "/account") == {}
    # Người dùng không thấy lỗi, nhưng máy chủ thì phải thấy để ghi vào log.
    with (
        TestClient(site.app, base_url="https://testserver", cookies=dict(an.cookies)) as strict,
        pytest.raises(RuntimeError, match="không nối được"),
    ):
        strict.get("/account")


def test_a_broken_api_answers_in_json(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    an = sign_in(site, AN)

    def broken(*_: object) -> None:
        raise RuntimeError(SECRET)

    monkeypatch.setattr("systhink.services.journal.Journal.problems", broken)
    answer = an.get("/api/problems")
    assert answer.status_code == 500
    assert list(answer.json()) == ["detail"]
    assert SECRET not in answer.text


@pytest.mark.parametrize(
    ("method", "path", "sent", "status"),
    [
        ("GET", "/khong-co-trang-nay", {}, 404),
        ("GET", "/lessons/99", {}, 303),
        ("GET", "/static/x/khong-co.js", {}, 404),
        ("DELETE", "/login", {}, 405),
        ("GET", "/login", {"headers": {"host": "evil.example"}}, 400),
        ("POST", "/login", {"headers": {"content-length": str(MAX_BODY + 1)}}, 413),
        ("POST", "/login", {"headers": {"sec-fetch-site": "cross-site"}}, 403),
        ("POST", "/simulate", {"data": {"income": "chữ"}}, 422),
    ],
)
def test_refusals_are_armoured_too(
    site: Site, method: str, path: str, sent: dict[str, object], status: int
) -> None:
    visitor = browser(site)
    assert visitor.request(method, path, **sent).status_code == status
    missing = unarmoured(visitor, method, path, **sent)
    # File tĩnh thì trình duyệt được giữ bản sao.
    assert set(missing) <= ({"cache-control"} if path.startswith("/static/") else set())


@pytest.mark.parametrize(
    "up", ["..", "%2e%2e", "..%2f", "%2e%2e%2f", "..%5c", "....", "%252e%252e"]
)
def test_static_files_never_lead_out_of_their_folder(site: Site, up: str) -> None:
    visitor = browser(site)
    for depth in range(1, 9):
        for name in ("app.py", "main.py", "etc/passwd", "pyproject.toml", "app.db"):
            for start in ("/static/x/", "/static/x/3d/", "/static/"):
                answer = visitor.get(start + f"{up}/" * depth + name)
                # 303 và 307: phần ".." đã được bỏ trước khi tới app, nên đây là một địa chỉ khác,
                # đang bị khóa hoặc thiếu dấu "/" ở cuối.
                assert answer.status_code in {303, 307, 404}, answer.url


@pytest.mark.parametrize("method", ["TRACE", "CONNECT", "PROPFIND", "PUT", "PATCH", "X-LA"])
def test_unusual_methods_do_nothing(site: Site, method: str) -> None:
    an, visitor = sign_in(site, AN), browser(site)
    for path in (
        "/",
        "/login",
        "/notes",
        "/account",
        "/api/problems",
        "/healthz",
        "/static/x/app.css",
    ):
        for who in (an, visitor):
            assert who.request(method, path, headers=SAME_SITE).status_code in {303, 401, 403, 405}


def test_reloading_the_address_of_a_form_is_never_a_dead_end(tmp_path: Path) -> None:
    """Gửi form mà bị báo lỗi thì thanh địa chỉ còn địa chỉ của form. Bấm tải lại là mở nó ra."""
    world = build_world(tmp_path / "world.db")
    forms = [one for one in addresses(world.site) if one.method == "POST" and not one.is_json]
    assert len(forms) > 40
    for form in forms:
        person = world.people["chủ app" if form.path.startswith("/admin") else "An"]
        address = form.path.format_map(world.ids)
        page = person.get(address, headers=SAME_SITE, follow_redirects=True)
        assert (str(form), page.status_code) == (str(form), 200)
        above = page.url.path.rstrip("/")
        assert address.startswith(above)
    ENGINES.pop().dispose()


def test_a_method_cannot_be_smuggled_in_a_header(site: Site) -> None:
    an = sign_in(site, AN)
    made = an.post("/api/problems", json={"title": "Nợ"}).json()["id"]
    for name in ("x-http-method-override", "x-http-method", "x-method-override"):
        an.get(f"/problems/{made}/delete", headers={name: "DELETE"})
        an.post(f"/problems/{made}", headers={name: "DELETE"}, params={"_method": "DELETE"})
    assert an.get(f"/problems/{made}").status_code == 200


@pytest.mark.parametrize("opening", ['{"a":', "["])
def test_json_as_deep_as_a_well(site: Site, opening: str) -> None:
    an = sign_in(site, AN)
    deep = (opening * 200_000).encode()
    for path in ("/api/problems", "/api/import"):
        answer = an.post(path, content=deep, headers={"content-type": "application/json"})
        assert answer.status_code in {400, 422}, path
    file = {"file": ("a.json", deep, "application/json")}
    assert an.post("/data/import", files=file).status_code in {409, 422}


def test_numbers_and_words_that_no_form_can_send(site: Site) -> None:
    an = sign_in(site, AN)
    for body in (b'{"title": 1e999}', b'{"title": NaN}', b'{"title": "\\ud800"}', b"\xff\xfe{}"):
        answer = an.post(
            "/api/problems", content=body, headers={"content-type": "application/json"}
        )
        assert answer.status_code in {400, 409, 422}, body
        json.loads(answer.text)


@pytest.mark.parametrize(
    ("address", "mode"),
    [
        ("postgres://u:p@ep-x.neon.tech/db", "require"),
        ("postgresql://u:p@db/db?application_name=x", "require"),
        # Đã ghi rõ thì giữ nguyên.
        ("postgresql://u:p@ep-x.neon.tech/db?sslmode=verify-full", "verify-full"),
        ("postgresql://u:p@127.0.0.1:5432/db", None),
        ("postgresql://u:p@localhost/db", None),
    ],
)
def test_the_road_to_the_database_is_encrypted(address: str, mode: str | None) -> None:
    engine = make_engine(address)
    assert engine.url.query.get("sslmode") == mode
    # In ra thì mật khẩu bị che.
    assert ":p@" not in repr(engine)
    engine.dispose()


def test_an_app_without_sign_in_only_answers_this_machine(tmp_path: Path) -> None:
    """Chạy trên máy của bạn thì không đòi đăng nhập, nên trang lạ không được gọi tới nó.

    Kẻ phá trỏ tên miền của họ về 127.0.0.1 để trình duyệt của bạn gọi giúp. Khi đó Host lộ ra.
    """
    app = create_app(build_journal(tmp_path / "app.db"), ["127.0.0.1", "localhost"])
    client = TestClient(app, base_url="http://127.0.0.1:8000", follow_redirects=False)
    assert client.get("/api/problems").status_code == 200
    for host in ("evil.example", "127.0.0.1.evil.example", "localhost.evil.example", ""):
        assert client.get("/api/problems", headers={"host": host}).status_code == 400
    ENGINES.pop().dispose()
