"""Đổ dữ liệu độc vào mọi ô của mọi form, rồi mở mọi trang xem có chỗ nào hỏng hoặc chạy nó."""

from collections.abc import Iterator
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests.security.world import SAME_SITE, Address, World, addresses, build_world
from tests.support import ENGINES

POISON = [
    # Chèn HTML và script
    *("<pwned>", '"><pwned>', "'><pwned>", "</script><pwned>", "</textarea><pwned>", "--><pwned>"),
    *('" pwned="1', "' pwned='1", "x onpwned=1", '\\"><pwned>', "&lt;pwned&gt;"),
    *("[x](javascript:pwned())", "[x](data:text/html,<pwned>)", "<https://evil.example/<pwned>>"),
    *("![x](https://evil.example/a.png)", "[[<pwned>|<pwned>]]", "[[a#<pwned>]]", "#<pwned>"),
    *("| a |\n| - |\n| <pwned> |", "```<pwned>\n<pwned>\n```", "# <pwned>\n\n<pwned>"),
    # Chèn vào mẫu trang, vào câu dịch, vào SQL
    *("{{7*'pwned'}}", "{% include 'base.html' %}", "{pwned}", "{0.__class__}", "%(pwned)s"),
    *("' OR '1'='1", "'; DROP TABLE note; --", "%' ESCAPE '", "\\"),
    # Ra khỏi thư mục, chèn header, và những ký tự mà máy đọc khác người
    *("../../../../etc/passwd", "..\\..\\x", "x\r\nset-cookie: pwned=1", "\x00", "a\x00b"),
    *("\u202epwned", "\u200b", "\ufeff", "ﬁ", "İ", "٣", "é" * 200),
    # Số quá lớn, và chữ ở chỗ của số
    *("-1", "0", "1e999", "NaN", "99999999999999999999999", "9999-12-31", "0001-01-01", "true"),
    *("", " ", "a" * 5_000),
]
TEXT = st.sampled_from(POISON) | st.text(max_size=40).map(
    # Trình duyệt không gửi được nửa ký tự.
    lambda text: text.encode("utf-8", "replace").decode()
)
# Những ô người dùng viết chữ tự do. Các ô khác là mã, số, ngày hoặc một lựa chọn trong danh sách.
FREE = {"title", "name", "body", "what", "just_before", "purpose", "action", "when", "easier"}
FREE |= {"slack", "learned", "q", "steps", "text"}
# Hai thứ cùng tên thì app từ chối cái sau, nên mỗi lần thử có thêm một con số.
NAMED = {"title", "name"}


class Inspector(HTMLParser):
    """Đọc trang như trình duyệt đọc, và tìm những gì app không hề viết ra."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        names = dict(attrs)
        if tag in {"pwned", "iframe", "object", "embed", "base", "img"}:
            self.found.append(f"<{tag}>")
        data = names.get("type") == "application/json"
        if tag == "script" and not data and not (names.get("src") or "").startswith("/static/"):
            self.found.append("script lạ")
        self.found += [f"{tag} {name}" for name in names if name.startswith(("on", "pwned"))]
        for name in ("href", "src", "action", "formaction"):
            goes = (names.get(name) or "/").strip().lower()
            if not goes.startswith(("/", "#", "https://", "http://", "mailto:", "?")):
                self.found.append(f"{tag} {name}={goes[:40]}")


def dangers(page: str) -> list[str]:
    inspector = Inspector()
    inspector.feed(page)
    return inspector.found


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[World]:
    yield build_world(tmp_path_factory.mktemp("app") / "app.db")
    ENGINES.pop().dispose()


def test_the_inspector_sees_what_it_should() -> None:
    assert dangers('<p>ổn</p><a href="/x">x</a><script src="/static/a.js"></script>') == []
    for bad in (
        "<pwned>",
        "<a onclick=x>",
        "<a href=' javascript:x'>",
        "<script>x</script>",
        "<script src=//evil.example></script>",
        "<img src=x>",
    ):
        assert dangers(bad), bad


@pytest.mark.parametrize("poison", POISON, ids=range(len(POISON)))
def test_poison_never_runs_and_never_breaks_a_page(world: World, poison: str) -> None:
    """Từng chữ độc, vào mọi ô viết chữ của mọi form, rồi mở lại mọi trang."""
    world.start_again()
    forms = _forms(world)
    # Xóa rồi thì không còn gì để mở lại, nên nút xóa bấm sau cùng.
    removing = [address for address in forms if address.path.endswith("/delete")]
    _fill([address for address in forms if address not in removing], world, poison)
    shown = 0
    for path in _pages(world):
        page = world.people["An"].get(path, headers=SAME_SITE)
        check(page, path)
        shown += page.status_code == 200 and "pwned" in page.text
    _fill(removing, world, poison)
    # Đối chứng: chữ độc có vào tới database, và trang hiện nó ra đúng như đã gõ.
    assert shown >= 8 or "pwned" not in poison


@pytest.mark.parametrize("poison", POISON[::3], ids=range(0, len(POISON), 3))
def test_poison_in_a_choice_never_breaks_a_page(world: World, poison: str) -> None:
    """Từng ô chọn sẵn của mọi form: mã, số, ngày. Trình duyệt không cho gõ, kẻ phá thì gõ được."""
    world.start_again()
    for address in _forms(world):
        for name in {one.name for one in address.fields} - FREE:
            check(world.ask("An", address, **{name: poison}), (address, name))


@given(at=st.integers(0, 10**6), texts=st.lists(TEXT, min_size=1, max_size=4))
def test_random_words_never_break_a_page(world: World, at: int, texts: list[str]) -> None:
    forms = _forms(world)
    address = forms[at % len(forms)]
    names = [one.name for one in address.fields]
    check(world.ask("An", address, **dict(zip(names, texts, strict=False))), address)


def _fill(forms: list[Address], world: World, poison: str) -> None:
    for at, address in enumerate(forms):
        names = [one.name for one in address.fields if one.name in FREE]
        body = {name: f"{poison}{at}" if name in NAMED else poison for name in names}
        check(world.ask("An", address, **body), address)


def _forms(world: World) -> list[Address]:
    return [a for a in addresses(world.site) if a.fields and not a.is_json]


def _pages(world: World) -> list[str]:
    at = f"/problems/{world.ids['problem_id']}"
    node, note = world.ids["node_id"], world.ids["note_id"]
    return [
        *("/", "/systems", "/notes", "/notes/graph", "/account", "/data/systhink.md"),
        *(at, f"{at}/map", f"{at}/map?node={node}", f"{at}/map/nodes/{node}/peek"),
        *(f"/notes/{note}", f"/notes/{note}/peek", f"/notes/{note}/edit"),
    ]


def check(answer: Any, what: object) -> None:
    assert answer.status_code < 500, what
    assert "pwned" not in " ".join(answer.headers), what
    assert answer.headers.get("location", "/").startswith("/"), what
    assert not answer.headers.get("location", "/").startswith("//"), what
    if answer.headers.get("content-type", "").startswith("text/html"):
        assert dangers(answer.text) == [], what


@given(at=st.integers(0, 10**6), text=TEXT, query=TEXT)
def test_strange_addresses_never_break_a_page(world: World, at: int, text: str, query: str) -> None:
    """Chữ độc nằm ngay trên địa chỉ, ở chỗ của mã và của câu hỏi."""
    known = addresses(world.site)
    address = known[at % len(known)]
    path = "/".join(
        quote(text, safe="") if part.startswith("{") else part for part in address.path.split("/")
    )
    for who in ("An", "khách"):
        answer = world.people[who].request(
            address.method,
            path,
            headers=SAME_SITE,
            params=dict.fromkeys(("node", "loop", "tag", "link", "lesson", "change"), query),
        )
        check(answer, address)


HEADER = st.text(st.characters(min_codepoint=32, max_codepoint=126), max_size=60)
HEADER_POISON = st.sampled_from(
    [
        *("http://[", "null", "//", "a" * 8_000, "*/*;q=x", ",,,;;;", "-1", "0x10", "chunked"),
        *("application/json", "multipart/form-data", "text/html; charset=pwned", "vi;q=9999"),
        *("__Host-systhink_session=.;x", '="', "__Host-systhink_session=a.b"),
    ]
)
NAMES = ["origin", "host", "cookie", "accept-language", "user-agent", "content-type", "range"]
NAMES += ["x-real-ip", "x-forwarded-host", "x-http-method-override", "referer", "accept"]


@given(
    at=st.integers(0, 10**6),
    headers=st.dictionaries(st.sampled_from(NAMES), HEADER | HEADER_POISON, max_size=4),
)
def test_strange_headers_never_break_a_page(world: World, at: int, headers: dict[str, str]) -> None:
    known = addresses(world.site)
    address = known[at % len(known)]
    path = address.path.format_map(world.ids)
    answer = world.people["An"].request(address.method, path, headers=headers, content=b"a=1")
    check(answer, (address, headers))
