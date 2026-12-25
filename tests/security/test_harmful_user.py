"""Thử mọi địa chỉ của app bằng mọi vai, với mã thật của những thứ thuộc về An.

Mỗi lần thử bắt đầu từ cùng một database, nên lần trước không che lỗi của lần sau.
"""

from collections.abc import Iterator
from dataclasses import dataclass

import pytest

from systhink.web.login import GUEST_PATHS, OPEN_PATHS
from systhink.web.shield import HEADERS, ONLY_HTTPS
from tests.security.world import AN, MARK, Address, Rows, World, addresses, build_world, rows
from tests.support import ENGINES

OTHERS = ("khách", "Bình", "chủ app")
# Chỉ chủ app mở được, và đúng việc của họ là đổi quyền của người khác.
ADMIN = "/admin"
FOREIGN = [
    {"sec-fetch-site": "cross-site"},
    {"sec-fetch-site": "same-site"},
    {"origin": "https://evil.example"},
    {"origin": "null"},
    {"origin": "http://["},
]


@dataclass(frozen=True)
class Try:
    who: str
    address: Address
    status: int
    headers: dict[str, str]
    text: str
    after: Rows

    def __str__(self) -> str:
        return f"{self.who} → {self.address}: {self.status}"


@dataclass(frozen=True)
class Report:
    world: World
    before: Rows
    honest: list[Try]
    harmful: list[Try]
    forged: list[Try]

    @property
    def every(self) -> list[Try]:
        return [*self.honest, *self.harmful, *self.forged]


@pytest.fixture(scope="module")
def report(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Report]:
    world = build_world(tmp_path_factory.mktemp("app") / "app.db")
    before, known = rows(world.engine), addresses(world.site)

    def attempt(who: str, address: Address, headers: dict[str, str] | None = None) -> Try:
        world.start_again()
        answer = world.ask(who, address, headers)
        told = dict(answer.headers)
        return Try(who, address, answer.status_code, told, answer.text, rows(world.engine))

    writes = [address for address in known if not address.reads]
    yield Report(
        world,
        before,
        honest=[attempt("An", address) for address in known],
        harmful=[attempt(who, address) for address in known for who in OTHERS],
        forged=[
            attempt("An", address, FOREIGN[at % len(FOREIGN)]) for at, address in enumerate(writes)
        ],
    )
    ENGINES.pop().dispose()


def what_an_has(found: Rows, world: World) -> Rows:
    """Mọi dòng An viết ra, và những dòng nói về chính An trong phần đăng nhập."""
    an = world.ids["member_id"]
    return {
        table: [
            row
            for row in content
            if row["user_id"] == an or row.get("person_id") == an or row.get("email") == AN
        ]
        for table, content in found.items()
    }


def test_every_address_was_tried(report: Report) -> None:
    assert len(report.honest) > 100
    assert len(report.harmful) == len(OTHERS) * len(report.honest)
    # Kẻ phá vẫn đang đăng nhập cho tới lần thử cuối.
    signed_in = {
        one.who for one in report.harmful if one.status == 200 and one.address.path == "/account"
    }
    assert signed_in == {"Bình", "chủ app"}
    # An thật sự có dữ liệu ở mọi bảng, nếu không thì các test dưới đây chẳng nói lên điều gì.
    mine = what_an_has(report.before, report.world)
    empty = {table for table, content in mine.items() if not content}
    assert empty == {"sign_up_rule", "owner_mail"}


def test_an_can_use_everything(report: Report) -> None:
    """Request nào cũng hợp lệ. Nhờ vậy, khi kẻ phá bị từ chối thì là vì họ không phải An."""
    allowed = {
        "GET /login/waiting": 200,
        # Hệ thống mẫu chỉ mở được khi chưa vẽ gì.
        "POST /problems/{problem_id}/map/sample": 409,
        # Mã đăng nhập điền bừa, và chỉ app trống mới nhập được file.
        "POST /login/code": 401,
        "POST /api/import": 409,
        "POST /data/import": 409,
        # Gõ email của người khác thì không xóa được tài khoản của mình.
        "POST /account/delete": 409,
        # Một thay đổi đang chạy: chưa tới ngày chấm, chưa đóng được, chưa thử thêm cái nữa.
        "POST /api/problems/{problem_id}/close": 409,
        "POST /problems/{problem_id}/close": 409,
        "POST /api/problems/{problem_id}/changes": 409,
        "POST /problems/{problem_id}/changes": 409,
        "POST /api/changes/{intervention_id}/review": 409,
        "POST /problems/{problem_id}/changes/{change_id}/review": 409,
    }
    wrong = []
    for one in report.honest:
        expected = 403 if one.address.path.startswith(ADMIN) else allowed.get(str(one.address), 0)
        if one.status != expected and (expected or one.status >= 400):
            wrong.append(str(one))
    assert wrong == []


def test_nobody_else_sees_a_word_of_it(report: Report) -> None:
    leaks = [str(one) for one in report.harmful if MARK in one.text + str(one.headers)]
    assert leaks == []


def test_nobody_else_changes_a_thing(report: Report) -> None:
    mine = what_an_has(report.before, report.world)
    for one in report.harmful:
        left = what_an_has(one.after, report.world)
        if one.who == "chủ app" and one.address.path.startswith(ADMIN):
            # Chủ app khóa được một người, nhưng dữ liệu của người đó vẫn nguyên.
            left |= {table: mine[table] for table in ("member", "login_session")}
        assert left == mine, one


def test_a_visitor_only_reaches_the_public_part(report: Report) -> None:
    for one in report.harmful:
        public = OPEN_PATHS | GUEST_PATHS | {"/lessons/{number}"}
        if one.who == "khách" and one.address.path not in public:
            expected = 401 if one.address.is_json else 303
            assert one.status == expected, one
            place = "/login" if one.address.reads else "/login?lost=1"
            assert one.headers.get("location", place) == place
            assert one.after == report.before, one


def test_forms_on_other_sites_do_nothing(report: Report) -> None:
    for one in report.forged:
        assert (one.status, one.after == report.before) == (403, True), one


def test_looking_never_changes_anything(report: Report) -> None:
    for one in report.every:
        if one.address.reads:
            assert one.after == report.before, one


def test_every_answer_carries_the_armour(report: Report) -> None:
    for one in report.every:
        for name, value in {**HEADERS, **ONLY_HTTPS, "cache-control": "no-store"}.items():
            assert one.headers.get(name) == value, (str(one), name)


def test_nothing_breaks(report: Report) -> None:
    assert [str(one) for one in report.every if one.status >= 500] == []
