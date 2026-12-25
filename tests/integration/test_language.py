"""Chín ngôn ngữ: đúng người đọc đúng tiếng, và không trang nào còn sót câu chưa dịch."""

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, inspect, select

from systhink.domain.language import CODES
from systhink.web.assets import FOLDER, FOREVER, STATIC
from systhink.words import LANGUAGES
from tests.support import ENGINES, OWNER_EMAIL, Site, build_site, build_test_app

COOKIE = "systhink_language"
COUNTRY = "x-vercel-ip-country"
FOREIGN = [code for code in CODES if code != "vi"]
# Chữ cái chỉ tiếng Việt mới có.
VIETNAMESE = re.compile(r"[ăđơưĩũĂĐƠƯĨŨ\u1ea0-\u1ef9]")
# Danh sách ngôn ngữ viết tên từng ngôn ngữ bằng chính chữ của nó, nên không tính.
MENU = re.compile(r'<form id="ngon-ngu".*?</form>', re.S)


@pytest.fixture
def site(tmp_path: Path) -> Site:
    return build_site(tmp_path / "app.db", country_header=COUNTRY)


def visitor(site: Site, country: str = "", accepted: str = "") -> TestClient:
    headers = {COUNTRY: country, "accept-language": accepted}
    return TestClient(
        site.app, base_url="https://testserver", follow_redirects=False, headers=headers
    )


def sign_in(site: Site, client: TestClient, email: str) -> None:
    client.post("/login", data={"email": email})
    client.post("/login/code", data={"code": site.mailer.sent[-1][1]})


def tag_of(page: str) -> str:
    [tag] = re.findall(r'<html lang="(.*?)">', page)
    return str(tag)


def offers(page: str) -> list[str]:
    return re.findall(r'<form class="offer".*?<span lang="(.*?)">', page, re.S)


def assert_translated(page: str, code: str) -> None:
    assert tag_of(page) == LANGUAGES[code].tag
    text = MENU.sub("", page)
    assert VIETNAMESE.findall(text) == [], text[max(0, VIETNAMESE.search(text).start() - 80) :][
        :200
    ]  # type: ignore[union-attr]
    # Chỗ trống chưa được điền.
    assert re.findall(r"\{[a-z_]+\}", text) == []


# Chọn ngôn ngữ


@pytest.mark.parametrize(
    ("country", "accepted", "language", "offered"),
    [
        ("VN", "vi-VN,vi;q=0.9,en;q=0.8", "vi", []),
        ("JP", "", "ja", []),
        ("DE", "vi-VN,vi;q=0.9", "de", ["vi"]),
        ("VN", "ko-KR", "vi", ["ko"]),
        ("TH", "th-TH", "en", []),
    ],
)
def test_the_country_decides_and_the_browser_may_ask(
    site: Site, country: str, accepted: str, language: str, offered: list[str]
) -> None:
    client = visitor(site, country, accepted)
    for path in ("/", "/lessons/3", "/login"):
        page = client.get(path).text
        assert tag_of(page) == LANGUAGES[language].tag
        assert offers(page) == offered


def test_the_offer_is_written_for_the_person_who_needs_it(site: Site) -> None:
    page = visitor(site, "DE", "vi").get("/lessons").text
    [offer] = re.findall(r'<form class="offer".*?</form>', page, re.S)
    assert "Đọc trang này bằng tiếng Việt?" in offer
    page = visitor(site, "VN", "ja").get("/lessons").text
    [offer] = re.findall(r'<form class="offer".*?</form>', page, re.S)
    assert VIETNAMESE.search(offer.replace("Tiếng Việt", "")) is None


@pytest.mark.parametrize("answer", ["de", "vi"])
def test_an_answered_offer_does_not_come_back(site: Site, answer: str) -> None:
    client = visitor(site, "DE", "vi")
    assert offers(client.get("/lessons/3").text) == ["vi"]
    chosen = client.post("/language", data={"language": answer, "back": "/lessons/3"})
    assert (chosen.status_code, chosen.headers["location"]) == (303, "/lessons/3")
    page = client.get("/lessons/3").text
    assert (tag_of(page), offers(page)) == (LANGUAGES[answer].tag, [])


def test_the_country_header_counts_only_where_it_can_be_trusted(tmp_path: Path) -> None:
    client = TestClient(build_test_app(tmp_path / "app.db"))
    # Không có trình duyệt nào nói gì, nên là tiếng Việt, dù có người tự ghi header.
    assert tag_of(client.get("/", headers={COUNTRY: "JP", "accept-language": ""}).text) == "vi"
    assert tag_of(client.get("/", headers={COUNTRY: "JP", "accept-language": "de"}).text) == "de"


def test_the_choice_is_kept_for_a_year_and_out_of_reach_of_scripts(site: Site) -> None:
    kept = visitor(site).post("/language", data={"language": "fr"}).headers["set-cookie"]
    assert kept.startswith(f"__Host-{COOKIE}=fr;")
    for part in ("HttpOnly", "Max-Age=31536000", "Path=/", "SameSite=lax", "Secure"):
        assert part in kept


@pytest.mark.parametrize("language", ["", "xx", "VI", "../de", "vi; Path=/x"])
def test_only_languages_we_have_are_kept(site: Site, language: str) -> None:
    response = visitor(site).post("/language", data={"language": language, "back": "/"})
    assert response.status_code == 303
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize("back", ["/", "/lessons/17", "/problems/id-1/map", "/notes/new"])
def test_changing_language_stays_on_the_same_page(site: Site, back: str) -> None:
    response = visitor(site).post("/language", data={"language": "en", "back": back})
    assert response.headers["location"] == back


@pytest.mark.parametrize(
    "back",
    [
        *("https://evil.example", "//evil.example", "///evil.example", "/\\evil.example"),
        *("/%2f/evil.example", "javascript:alert(1)", "/lessons\n", "/lessons?next=//x", "evil"),
        *("/login/../..//evil.example", "/ /evil", "/\t/evil.example", "/lessons//evil"),
    ],
)
def test_changing_language_never_leads_to_another_site(site: Site, back: str) -> None:
    response = visitor(site).post("/language", data={"language": "en", "back": back})
    assert response.headers["location"] == "/"


def test_the_country_is_never_kept(site: Site) -> None:
    client = visitor(site, "ZW", "de")
    client.get("/lessons/3")
    client.get("/here")
    sign_in(site, client, OWNER_EMAIL)
    client.post("/example")
    engine = ENGINES[-1]
    tables = MetaData()
    tables.reflect(engine)
    assert len(tables.tables) == len(inspect(engine).get_table_names()) > 5
    with engine.connect() as connection:
        rows = [str(row) for t in tables.sorted_tables for row in connection.execute(select(t))]
    assert len(rows) > 10
    assert not [row for row in rows if "ZW" in row]


# Dịch đủ


def walk(client: TestClient, code: str) -> set[str]:
    """Bấm mọi liên kết, như một người muốn xem hết mọi thứ."""
    waiting, seen = ["/"], set()
    while waiting:
        path = waiting.pop()
        if path in seen:
            continue
        seen.add(path)
        response = client.get(path)
        if response.status_code == 303:
            waiting.append(response.headers["location"])
            continue
        assert response.status_code == 200, path
        kind = response.headers["content-type"]
        if kind.startswith("text/html"):
            assert_translated(response.text, code)
            links = re.findall(r'href="(/[^"#]*)', response.text)
            waiting += [link.replace("&amp;", "&") for link in links if "/static/" not in link]
        elif kind.startswith("text/"):
            assert VIETNAMESE.findall(response.text) == []
    return seen


@pytest.mark.parametrize("code", FOREIGN)
def test_no_page_is_left_in_vietnamese(site: Site, code: str) -> None:
    guest = visitor(site)
    guest.post("/language", data={"language": code})
    seen = walk(guest, code)
    assert {"/", "/login", "/simulate", "/lessons", "/lessons/17"} <= seen
    for path in ("/login/code", "/login/waiting"):
        assert_translated(guest.get(path).text, code)

    sign_in(site, guest, OWNER_EMAIL)
    assert guest.post("/example").status_code == 303
    # Có hai ghi chú nối với nhau thì bầu trời mới có gì để xem.
    for title, body in (("A", "[[B]]"), ("B", "x")):
        guest.post("/notes", data={"title": title, "body": body})
    seen = walk(guest, code)
    assert {"/admin", "/account", "/data", "/notes", "/notes/graph", "/systems"} <= seen
    assert "/data/systhink.md" in seen
    assert_translated(guest.get("/notes/new").text, code)
    assert [path for path in seen if re.fullmatch(r"/problems/[\w-]+/map", path)]
    assert VIETNAMESE.findall(guest.get("/admin/live").text) == []


@pytest.mark.parametrize("code", FOREIGN)
def test_mistakes_are_explained_in_the_same_language(site: Site, code: str) -> None:
    member = visitor(site)
    member.post("/language", data={"language": code})
    wrong_code = member.post("/login/code", data={"code": "00000000"})
    not_an_email = member.post("/login", data={"email": "không phải email".encode()})
    sign_in(site, member, "ban@example.com")
    member.post("/example")
    answers = {
        401: wrong_code,
        403: member.get("/admin"),
        404: member.get("/lessons/99"),
        409: member.post("/problems", data={"title": " "}),
        422: member.post("/simulate", data={"months": "x"}),
    }
    for status, answer in answers.items():
        assert answer.status_code == status
        assert_translated(answer.text, code)
    assert not_an_email.status_code == 409
    foreign = member.post("/example", headers={"sec-fetch-site": "cross-site"})
    assert (foreign.status_code, VIETNAMESE.findall(foreign.text)) == (403, [])


@pytest.mark.parametrize("code", FOREIGN)
def test_the_sign_in_mail_is_readable(site: Site, code: str) -> None:
    letters: list[tuple[str, str, str]] = []
    site.mailer.send = lambda *letter: letters.append(letter[:3])  # type: ignore[method-assign]
    client = visitor(site)
    client.post("/language", data={"language": code})
    client.post("/login", data={"email": "ban@example.com"})
    [(to, subject, text)] = letters
    assert to == "ban@example.com"
    assert VIETNAMESE.findall(subject + text) == []
    assert re.findall(r"\b\d{8}\b", text) == ["00000001"]


def test_the_owner_always_reads_vietnamese(site: Site) -> None:
    client = visitor(site, "JP")
    sign_in(site, client, "ban@example.com")
    client.post("/contact", data={"text": "こんにちは"})
    [(sender, text)] = site.mailer.letters
    assert sender == "ban@example.com"
    assert VIETNAMESE.search(text) is not None


@pytest.mark.parametrize("code", FOREIGN)
def test_the_words_of_the_scripts_are_served(site: Site, code: str) -> None:
    answer = visitor(site).get(f"{STATIC}/words/{code}.json")
    assert answer.headers["cache-control"] == FOREVER
    assert answer.json() == json.loads((FOLDER / f"words/{code}.json").read_text("utf-8"))
