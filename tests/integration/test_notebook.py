"""Ghi chú nối với nhau, và mang qua lại với Obsidian."""

import io
import json
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from unicodedata import normalize

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from systhink.domain.errors import RuleViolationError
from systhink.domain.note import LESSONS
from systhink.domain.wiki import code_of
from systhink.services.journal import Journal, NoteDraft
from systhink.services.notebook import FOUND, PER_PAGE, Notebook
from systhink.web import vault
from systhink.web.api import MAX_NOTE
from systhink.web.app import create_app
from systhink.web.assets import STATIC
from systhink.web.markdown import marked
from systhink.web.notebook import numbers
from systhink.web.vault import Upload, pack, unpack
from tests.support import FakeClock, build_journal


@pytest.fixture
def journal(tmp_path: Path) -> Journal:
    return build_journal(tmp_path / "app.db")


@pytest.fixture
def client(journal: Journal) -> TestClient:
    return TestClient(create_app(journal, ["testserver"]), follow_redirects=False)


def sky(page: str) -> tuple[list[str], list[list[int]]]:
    """Tên các ngôi sao và các tia sáng mà trang đưa cho JavaScript vẽ."""
    found = re.search(r'<script type="application/json">(.*?)</script>', page, re.DOTALL)
    assert found
    picture = json.loads(found[1])
    assert all(star["peek"] == f"{star['url']}/peek" for star in picture["stars"])
    return [star["name"] for star in picture["stars"]], picture["rays"]


def named_on(page: str) -> list[str]:
    """Tên các ghi chú trong danh sách của một trang."""
    names = re.findall(r'<h3><a href="/notes/[^"]+" data-peek="[^"]+">(.*?)</a></h3>', page)
    return [re.sub(r"</?mark>", "", name) for name in names]


def write(journal: Journal, title: str, body: str) -> str:
    return journal.write_note(NoteDraft(body, title=title)).id


# Tên và liên kết


def test_names_are_unique_and_renaming_moves_links(journal: Journal) -> None:
    first = write(journal, "Độ trễ", "tự nhắc [[Độ trễ]]")
    second = write(journal, "Vòng lặp", "xem [[độ trễ|cái này]] và `[[Độ trễ]]`")
    before = journal.note(second)
    with pytest.raises(RuleViolationError, match="Đã có ghi chú tên"):
        write(journal, "ĐỘ  TRỄ", "x")
    with pytest.raises(RuleViolationError, match="Đã có ghi chú tên"):
        journal.rewrite_note(first, "x", None, "vòng lặp")
    renamed = journal.rewrite_note(first, journal.note(first).body, None, "Chờ đợi")
    assert (renamed.title, renamed.body) == ("Chờ đợi", "tự nhắc [[Chờ đợi]]")
    after = journal.note(second)
    assert after.body == "xem [[Chờ đợi|cái này]] và `[[Độ trễ]]`"
    # Người dùng không sửa ghi chú này, nên nó không nhảy lên thành mới sửa.
    assert after.updated_at == before.updated_at
    # Bỏ trống tên hoặc giữ nguyên tên thì không đụng tới ghi chú khác.
    assert journal.rewrite_note(first, "x", None).title == "Chờ đợi"
    assert journal.rewrite_note(first, "x", None, "").title == ""
    assert journal.note(second) == after
    assert write(journal, "", "a") != write(journal, "", "a")


def test_pages_follow_links_both_ways(client: TestClient) -> None:
    client.post("/notes", data={"title": "Độ trễ", "body": "# Vì sao\nchờ"})
    client.post("/notes", data={"title": "Lương", "body": "[[Độ trễ#Vì sao]] và [[Chưa viết]]"})
    page = client.get("/notes/id-2").text
    assert 'href="/notes/id-1#muc-vi-sao"' in page
    assert f'href="/notes/new?link={code_of("Chưa viết")}" class="missing"' in page
    back = client.get("/notes/id-1").text
    assert 'id="muc-vi-sao"' in back
    assert '<a href="/notes/id-2"><strong>Lương</strong></a>' in back
    assert sky(back) == (["Độ trễ", "Lương"], [[1, 0]])
    assert client.get("/api/notes/id-1/mentions").json()[0]["note"]["title"] == "Lương"
    assert client.get("/api/notes/zz/mentions").status_code == 404

    # Mở liên kết chưa có ghi chú thì chỉ thấy form, chưa có gì được ghi.
    form = client.get(f"/notes/new?link={code_of('Chưa viết')}").text
    assert 'value="Chưa viết"' in form
    assert len(client.get("/api/notes").json()) == 2
    client.post("/notes", data={"title": "Chưa viết", "body": "giờ thì có"})
    assert 'href="/notes/id-3" class="wiki"' in client.get("/notes/id-2").text


def test_a_refused_note_keeps_what_was_typed(client: TestClient) -> None:
    client.post("/notes", data={"title": "A", "body": "x"})
    client.post("/notes", data={"title": "B", "body": "x"})
    for url in ("/notes", "/notes/id-2"):
        for title, reason in (("a", "Đã có ghi chú tên"), ("[x]", "không dùng được")):
            answer = client.post(url, data={"title": title, "body": "công viết"})
            assert (answer.status_code, reason in answer.text) == (409, True)
            assert ">công viết</textarea>" in answer.text


def test_tags(client: TestClient) -> None:
    client.post("/notes", data={"body": "một #tiền/nợ và #tiền"})
    client.post("/notes", data={"body": "hai #tiền/nợ"})
    client.post("/notes", data={"body": "ba #nhà"})
    page = client.get(f"/notes?tag={code_of('Tiền')}").text
    assert named_on(page) == ["hai #tiền/nợ", "một #tiền/nợ và #tiền"]
    assert "Đang xem thẻ <strong>#tiền</strong>" in page
    assert f'href="/notes?tag={code_of("tiền/nợ")}"' in page
    assert "Không có ghi chú nào khớp" in client.get("/notes?tag=zz").text


def test_what_people_write_never_reaches_an_address(client: TestClient) -> None:
    """Địa chỉ trang nằm lại trong log máy chủ, mà log thì chủ app đọc được."""
    client.post("/notes", data={"title": "BIMAT", "body": "#BIMAT [[BIMAT]] [[BIMAT hai]]"})
    client.post("/problems", data={"title": "BIMAT"})
    for path in ("/", "/notes", "/notes/id-1", "/notes/graph", "/problems/id-2", "/lessons/8"):
        reader = TagReader()
        reader.feed(client.get(path).text)
        for tag, name, value in reader.seen:
            assert (
                name not in {"href", "action", "hx-get", "hx-post"} or "bimat" not in value.lower()
            )
            # Form GET đưa mọi ô đã điền lên địa chỉ.
            assert (tag, name, value) != ("form", "method", "get")
    # Trang kết quả có một địa chỉ chung. Chữ đang tìm chỉ nằm trong trình duyệt của người tìm.
    for asked in ({"q": "BIMAT"}, {"q": "BIMAT", "page": "2"}):
        found = client.post("/notes/search", data=asked, headers={"hx-request": "true"})
        assert found.headers["hx-push-url"] == "/notes/search"
    assert client.get("/notes/search").status_code == 200


def test_long_lists_are_split_into_pages(journal: Journal, client: TestClient) -> None:
    count = 2 * PER_PAGE + 1
    for number in range(count):
        write(journal, f"Số {number}", "x #lẻ" if number % 2 else "x")
    newest_first = [f"Số {number}" for number in reversed(range(count))]
    first = client.get("/notes").text
    assert named_on(first) == newest_first[:PER_PAGE]
    assert named_on(client.get("/notes?page=2").text) == newest_first[PER_PAGE : 2 * PER_PAGE]
    # Trang không có, ví dụ vì vừa xóa ghi chú cuối cùng của nó, thì thành trang cuối.
    for page in ("3", "4", "9999"):
        assert named_on(client.get(f"/notes?page={page}").text) == ["Số 0"]
    for page in ("0", "-1", "x", "99999", "٣"):
        assert named_on(client.get(f"/notes?page={page}").text) == newest_first[:PER_PAGE]
    assert 'href="/notes?page=3#danh-sach">3</a>' in first
    assert '<strong aria-current="page">1</strong>' in first
    # Đang xem một thẻ thì các trang sau vẫn là của thẻ đó.
    odd = f"/notes?tag={code_of('lẻ')}"
    assert named_on(client.get(odd).text) == newest_first[1::2]
    assert "Các trang" not in client.get(odd).text
    assert len(Notebook(journal).find("so")) == FOUND


@pytest.mark.parametrize(
    ("page", "pages", "shown"),
    [
        (1, 1, [1]),
        (2, 3, [1, 2, 3]),
        (1, 9, [1, 2, 0, 9]),
        (5, 9, [1, 0, 4, 5, 6, 0, 9]),
        (9, 9, [1, 0, 8, 9]),
    ],
)
def test_page_numbers_leave_out_the_middle(page: int, pages: int, shown: list[int]) -> None:
    assert numbers(page, pages) == shown


def test_the_list_shows_only_the_first_lines(client: TestClient) -> None:
    body = "# Đầu đề\n\n**đậm** và [[Tiền|khoản tiền]]. " + "chữ " * 200 + "HẾT"
    client.post("/notes", data={"title": "Dài", "body": body})
    page = client.get("/notes").text
    assert '<p class="brief">Đầu đề đậm và khoản tiền. chữ chữ' in page
    assert "HẾT" not in page
    # Bấm vào thì xem được ngay, vì phần đầu của ghi chú đã đi kèm trang.
    held = '<template data-of="/notes/id-1/peek" data-name="Dài"><h1 id="muc-dau-de">Đầu đề</h1>'
    assert held in page
    assert "HẾT" in client.get("/notes/id-1/peek").text


def test_notes_of_one_lesson_or_one_problem(client: TestClient) -> None:
    client.post("/problems", data={"title": "Nợ"})
    for number in range(5):
        client.post("/notes", data={"title": f"Bài {number}", "body": "x", "lesson": 3})
        client.post("/notes", data={"title": f"Nợ {number}", "body": "x", "problem_id": "id-1"})
    newest = [str(number) for number in reversed(range(5))]
    # Trang của bài và của vấn đề chỉ hiện vài ghi chú mới nhất, kèm đường tới phần còn lại.
    for url, name, rest in (
        ("/lessons/3", "Bài", "/notes?lesson=3"),
        ("/problems/id-1", "Nợ", "/notes?problem=id-1"),
    ):
        page = client.get(url).text
        assert named_on(page) == [f"{name} {number}" for number in newest[:3]]
        assert f'href="{rest}#danh-sach">Xem cả 5 ghi chú</a>' in page
        assert named_on(client.get(rest).text) == [f"{name} {number}" for number in newest]
    assert f"Ghi chú của bài “{LESSONS[3]}”" in client.get("/notes?lesson=3").text
    assert "Ghi chú của vấn đề “Nợ”" in client.get("/notes?problem=id-1").text
    assert "Không có ghi chú nào khớp" in client.get("/notes?problem=zz").text
    # Bài không có thật thì xem tất cả.
    assert len(named_on(client.get("/notes?lesson=99").text)) == PER_PAGE


def test_search_keeps_its_words_and_its_place(journal: Journal, client: TestClient) -> None:
    for number in range(PER_PAGE + 2):
        write(journal, f"Nợ {number}", "x")
    write(journal, "Khác", "x")
    found = client.post("/notes/search", data={"q": " no "}).text
    assert f"Tìm thấy {PER_PAGE + 2} ghi chú" in found
    # Chữ đang tìm không lên địa chỉ, nên trang sau là một nút của form.
    assert '<button class="quiet" name="page" value="2">2</button>' in found
    assert '<input type="hidden" name="q" value="no">' in found
    second = client.post("/notes/search", data={"q": "no", "page": 2}).text
    assert named_on(second) == ["Nợ 1", "Nợ 0"]
    # Xóa trong kết quả tìm kiếm thì vẫn thấy kết quả đó, trừ ghi chú vừa xóa.
    asked = {"hx-request": "true", "hx-current-url": "http://testserver/notes/search"}
    here = {"q": "no", "page": 2}
    left = client.post("/notes/id-1/delete", data=here, headers=asked)
    # Đang ở đúng trang kết quả rồi thì không thêm một bước vào nút quay lại.
    assert (left.headers["hx-push-url"], named_on(left.text)) == ("false", ["Nợ 1"])
    # Không có JavaScript thì về danh sách. Tìm bằng ô trống là xem tất cả.
    assert client.post("/notes/id-2/delete", data=here).headers["location"] == "/notes"
    assert "Khác" in named_on(client.post("/notes/search", data={"q": " "}).text)


@pytest.mark.parametrize(
    ("page", "after"),
    [
        ("/notes?page=2", "/notes?page=2"),
        ("/notes?tag=0a1b&page=2", "/notes?tag=0a1b&page=2"),
        ("/lessons/3", "/lessons/3"),
        ("/notes/id-1", "/notes"),
        ("/notes/id-1/edit", "/notes"),
        ("/x//evil.example", "/notes"),
        ("//evil.example/a", "/notes"),
        ("/notes?q=riêng tư", "/notes"),
        ("https://[", "/notes"),
        ("", "/notes"),
    ],
)
def test_deleting_leaves_you_where_you_were(client: TestClient, page: str, after: str) -> None:
    client.post("/notes", data={"title": "A", "body": "x"})
    here = page if page.startswith("https:") or not page else f"http://testserver{page}"
    asked = {"hx-request": "true", "hx-current-url": here.encode()}
    gone = client.post("/notes/id-1/delete", headers=asked)
    assert (gone.status_code, gone.headers["location"]) == (303, after)
    assert client.get("/notes/id-1").status_code == 404


def test_a_note_deleted_elsewhere_gives_back_what_was_typed(client: TestClient) -> None:
    client.post("/notes", data={"title": "A", "body": "x"})
    # Bấm xóa hai lần, hay ở hai thẻ, thì điều người ta muốn vẫn là một.
    assert [client.post("/notes/id-1/delete").status_code for _ in range(2)] == [303, 303]
    answer = client.post("/notes/id-1", data={"title": "A", "body": "công viết"})
    assert (answer.status_code, "đã bị xóa ở nơi khác" in answer.text) == (409, True)
    assert ">công viết</textarea>" in answer.text
    # Bấm Lưu ở trang đó là ra một ghi chú mới, không gửi về địa chỉ đã mất.
    assert 'method="post" action="/notes"' in answer.text


def test_the_sky_is_offered_once_there_is_something_to_see(client: TestClient) -> None:
    client.post("/notes", data={"title": "A", "body": "x"})
    assert 'href="/notes/graph"' not in client.get("/notes").text
    client.post("/notes", data={"title": "B", "body": "[[A]]"})
    assert 'href="/notes/graph"' in client.get("/notes").text


def test_every_writing_box_knows_the_other_notes(client: TestClient) -> None:
    client.post("/notes", data={"title": '"><b>A', "body": "x"})
    client.post("/notes", data={"body": "không tên"})
    client.post("/notes", data={"title": "B", "body": "x"})
    known = '<option value="B"></option><option value="&#34;&gt;&lt;b&gt;A"></option></datalist>'
    for url in ("/notes", "/notes/new", "/notes/id-1/edit", "/lessons/3"):
        assert known in client.get(url).text


def test_todays_note_is_opened_not_duplicated(tmp_path: Path) -> None:
    clock = FakeClock()
    journal = build_journal(tmp_path / "app.db", clock)
    client = TestClient(create_app(journal, ["testserver"]), follow_redirects=False)
    # Mở ra xem rồi đi thì không để lại một ghi chú rỗng nào.
    fresh = client.post("/notes/today").text
    assert 'value="2026-01-01"' in fresh
    assert ">Chuyện gì xảy ra:\n\nNgay trước đó:\n\nMình nhận ra:</textarea>" in fresh
    assert journal.notes() == []
    client.post("/notes", data={"title": "2026-01-01", "body": "x"})
    assert client.post("/notes/today").headers["location"] == "/notes/id-1/edit"
    clock.skip(1)
    assert 'value="2026-01-02"' in client.post("/notes/today").text
    # Mở địa chỉ thì không tạo gì, chỉ về danh sách.
    assert client.get("/notes/today").headers["location"] == "/notes"


def test_a_note_edited_elsewhere_is_never_erased(client: TestClient) -> None:
    client.post("/notes", data={"title": "Nợ", "body": "bản đầu"})
    [seen] = re.findall(r'name="seen" value="([^"]+)"', client.get("/notes/id-1/edit").text)
    phone = {"title": "Nợ", "body": "sửa trên điện thoại", "seen": seen}
    assert client.post("/notes/id-1", data=phone).status_code == 303
    apart = client.post("/notes/id-1", data=phone | {"body": "sửa trên laptop"})
    assert (apart.status_code, "vừa được sửa ở nơi khác" in apart.text) == (409, True)
    # Bấm Lưu ở trang đó thì ra một ghi chú riêng, và chữ viết dở của bản gốc được dọn theo.
    assert 'action="/notes" data-instead="/notes/id-1"' in apart.text
    assert 'value="Nợ (2)"' in apart.text
    assert ">sửa trên laptop</textarea>" in apart.text
    assert apart.headers["hx-push-url"] == "/notes/id-1/edit"
    assert client.get("/api/notes/id-1").json()["body"] == "sửa trên điện thoại"
    # Trái luật ở lần lưu đầu thì lần sau vẫn nhớ người viết đã thấy bản nào.
    [seen] = re.findall(r'name="seen" value="([^"]+)"', client.get("/notes/id-1/edit").text)
    wrong = client.post("/notes/id-1", data=phone | {"title": "[x]", "seen": seen})
    assert f'name="seen" value="{seen}"' in wrong.text


def test_search_shows_where_it_matches(client: TestClient) -> None:
    body = "đầu " * 100 + "trả <b>nợ</b> thẻ <i>" + "cuối " * 100
    client.post("/notes", data={"title": "Lương", "body": body})
    found = client.post("/notes/search", data={"q": "NO the"}).text
    assert "trả &lt;b&gt;<mark>nợ</mark>&lt;/b&gt; <mark>thẻ</mark> &lt;i&gt;cuối" in found
    assert "<mark>Lương</mark>" in client.post("/notes/search", data={"q": "luong"}).text
    # Chữ chép từ máy Mac có dấu viết rời, và dấu đó không được rơi ra ngoài phần tô.
    assert marked(normalize("NFD", "trả nợ"), "no") == "trả <mark>nợ</mark>"


def find(client: TestClient, query: str) -> Response:
    return client.post("/notes/find", data={"q": query})


def test_find_quickly(client: TestClient) -> None:
    client.post("/notes", data={"title": "Tiền nhà", "body": "x"})
    client.post("/notes", data={"title": "Nhà mới", "body": "x"})
    client.post("/problems", data={"title": "Nhà dột"})
    found = find(client, "nha").text
    assert found.index("Nhà mới") < found.index("Tiền nhà") < found.index("Nhà dột")
    assert "Viết ghi chú “nha”" in found
    assert "Viết ghi chú" not in find(client, "NHÀ MỚI").text
    assert "Viết ghi chú “&lt;b&gt;”" in find(client, "<b>").text
    everything = find(client, " ").text
    assert "Tiền nhà" in everything
    assert "Viết ghi chú" not in everything


def test_find_says_where_a_problem_matches(client: TestClient) -> None:
    client.post("/problems", data={"title": "Hết tiền"})
    client.post("/problems/id-1/events", data={"just_before": "cãi nhau với sếp"})
    client.post("/problems/id-1/map/nodes", data={"name": "Ăn ngoài"})
    past = find(client, "cai nhau").text
    assert "<mark>cãi</mark> <mark>nhau</mark> với sếp" in past
    assert 'href="/problems/id-1"' in past
    # Khớp với một mục trong hình thì mở ra đúng hình đó.
    assert 'href="/problems/id-1/map"' in find(client, "an ngoai").text


def test_find_reads_the_notes_too_but_names_come_first(client: TestClient) -> None:
    for title, body in (("Chợ", "mua cá, tiền lẻ"), ("Hết tiền", "x"), ("Tiền nhà", "x")):
        client.post("/notes", data={"title": title, "body": body})
    found = find(client, "tien").text
    assert found.index("Tiền nhà") < found.index("Hết tiền") < found.index("Chợ")


def test_a_note_without_a_name_is_not_named_after_its_first_line(client: TestClient) -> None:
    """Lấy dòng đầu làm tên thì đầu trang nói lại y dòng đầu của ghi chú."""
    client.post("/notes", data={"body": "Hôm nay về muộn\nlại ăn ngoài"})
    for url in ("/notes/id-1", "/notes/id-1/peek"):
        page = client.get(url).text
        assert "<p>Hôm nay về muộn" in page
        assert "Ghi chú" in re.findall(r"<h[12]>(.*?)</h[12]>", page)
        assert "Hôm nay về muộn" not in re.findall(r"<h[12]>(.*?)</h[12]>", page)
    assert 'data-name="Ghi chú"' in client.get("/notes").text


def test_a_quick_look_at_a_note(client: TestClient) -> None:
    pid = client.post("/api/problems", json={"title": "Nợ"}).json()["id"]
    body = {"title": "A", "body": "**đậm** [[B]]", "lesson": 6, "problem_id": pid}
    note = client.post("/api/notes", json=body).json()["id"]
    other = client.post("/api/notes", json={"title": "B", "body": "về [[A]]"}).json()["id"]
    look = client.get(f"/notes/{note}/peek").text
    # Một mảnh trang, đủ để đọc hết ghi chú và đi tiếp mà không rời đồ thị.
    assert "<html" not in look
    assert "<strong>đậm</strong>" in look
    for link in (f"/notes/{note}", f"/notes/{note}/edit", f"/notes/{other}", "/lessons/6"):
        assert f'href="{link}"' in look
    assert f'href="/problems/{pid}"' in look
    assert client.get("/notes/khong-co/peek").status_code == 404


def test_preview_and_graph(client: TestClient) -> None:
    assert "Bầu trời còn trống" in client.get("/notes/graph").text
    client.post("/notes", data={"title": "A", "body": "[[B]]"})
    assert "Các ngôi sao chưa nối với nhau" in client.get("/notes/graph").text
    client.post("/notes", data={"title": "B", "body": "</script>"})
    page = client.get("/notes/graph").text
    assert sky(page) == (["A", "B"], [[0, 1]])
    assert "chưa nối" not in page
    # Không có JavaScript hay chỉ dùng bàn phím thì vẫn đi tới được từng ghi chú.
    assert page.count('<li><a href="/notes/id-') == 2
    preview = client.post("/notes/preview", data={"body": "[[a]] <script>x</script>"}).text
    assert 'href="/notes/id-1"' in preview
    assert "<script" not in preview
    assert len(client.get("/api/notes").json()) == 2


class TagReader(HTMLParser):
    """Đọc trang như trình duyệt: chữ có dạng thẻ nhưng đã thoát ký tự thì không tính."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: list[tuple[str, str, str]] = []
        self.scripts: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.seen += [(tag, name, value or "") for name, value in attrs] or [(tag, "", "")]
        if tag == "script":
            self.scripts.add(dict(attrs).get("src") or dict(attrs).get("type") or "")


SCRIPTS = {
    f"{STATIC}/htmx-2.0.11.min.js",
    f"{STATIC}/steady.js",
    f"{STATIC}/drafts.js",
    f"{STATIC}/loop.js",
    f"{STATIC}/theme.js",
    f"{STATIC}/notes.js",
    f"{STATIC}/writer.js",
    f"{STATIC}/paints.js",
    f"{STATIC}/sky.js",
    f"{STATIC}/toys.js",
    f"{STATIC}/3d/main.js",
    "application/json",
}
ATTACKS = [
    "[[x|<img src=x onerror=alert(1)>]]",
    '[[" onmouseover="alert(1)]]',
    "[[javascript:alert(1)]]",
    "[[</script><script>alert(1)</script>]]",
    "# <b id=tim-nhanh>",
]


@pytest.mark.parametrize("attack", ATTACKS)
def test_links_and_names_cannot_carry_scripts(client: TestClient, attack: str) -> None:
    title = attack.translate({ord(c): None for c in "[]|#^"})
    client.post("/notes", data={"title": title, "body": f"{attack} [[Kia]]"})
    client.post("/notes", data={"title": "Kia", "body": f"[[{title}]]"})
    for url in ("/notes", "/notes/id-1", "/notes/id-1/peek", "/notes/id-2", "/notes/graph", "/"):
        reader = TagReader()
        reader.feed(client.get(url).text)
        assert reader.scripts <= SCRIPTS
        assert not {"img", "b"} & {tag for tag, _, _ in reader.seen}
        assert not [name for _, name, _ in reader.seen if name.startswith("on")]
        # Ở ba chỗ này tên ghi chú chỉ là chữ để hiện ra, không phải địa chỉ để bấm vào.
        words = {("option", "value"), ("input", "value"), ("template", "data-name")}
        used = [value for tag, name, value in reader.seen if (tag, name) not in words]
        assert not [value for value in used if value.startswith("javascript")]


# Obsidian


def names_in(content: bytes) -> list[str]:
    return zipfile.ZipFile(io.BytesIO(content)).namelist()


def test_to_obsidian_and_back(journal: Journal, tmp_path: Path) -> None:
    write(journal, "Vì sao hết tiền?", "xem [[Độ trễ]]")
    journal.write_note(NoteDraft("về [[Vì sao hết tiền?]]", 6, title="Độ trễ"))
    write(journal, "Vì sao hết tiền-", "trùng tên file")
    write(journal, "", "ghi nhanh\nhai dòng")
    write(journal, "..", "tên chỉ có dấu chấm")
    content = pack(journal.export().notes)
    assert content == pack(journal.export().notes)
    assert names_in(content) == [
        "Vì sao hết tiền-.md",
        "Độ trễ.md",
        "Vì sao hết tiền- (2).md",
        "ghi nhanh.md",
        "Ghi chú.md",
    ]
    drafts = unpack([Upload("ghi-chu.zip", content)])
    other = build_journal(tmp_path / "other.db")
    assert other.import_notes(drafts) == 5
    back = {note.title: note for note in other.notes()}
    assert back["Độ trễ"].lesson == 6
    # Tên file phải khác tên thật, nên liên kết trỏ tới tên file mà vẫn hiện tên cũ.
    assert back["Độ trễ"].body == "về [[Vì sao hết tiền-|Vì sao hết tiền?]]"
    assert back["ghi nhanh"].body == "ghi nhanh\nhai dòng"


def test_importing_never_overwrites(journal: Journal, client: TestClient) -> None:
    write(journal, "A", "của tôi")
    files = [("files", ("a.md", b"m\xe1\xbb\x9bi")), ("files", ("A.md", b"n\xe1\xbb\xafa"))]
    assert client.post("/data/notes", files=files).headers["location"] == "/notes?added=2"
    assert "Đã thêm 2 ghi chú." in client.get("/notes?added=2").text
    # Địa chỉ gõ tay thì chỉ nhận một con số.
    assert "ghi chú nào mới" in client.get("/notes?added=0").text
    assert 'class="hint"' not in client.get("/notes?added=<b>").text
    found = [(note.title, note.body) for note in journal.notes()]
    assert found == [("A (3)", "nữa"), ("a (2)", "mới"), ("A", "của tôi")]


def test_what_obsidian_writes(journal: Journal) -> None:
    text = "---\ntags: [nợ]\nlesson: 99\n---\n[[thư mục/Con|x]] [[thư mục/]]\n"
    [draft] = unpack([Upload("Sổ\\tay #1.md", b"\xef\xbb\xbf" + text.encode())])
    assert draft.title == "tay -1"
    assert draft.lesson is None
    assert draft.body == "```yaml\ntags: [nợ]\n```\n[[Con|x]] [[thư mục/]]"
    long = "a" * 300
    drafts = unpack([Upload(f"{long}.md", b"x")] * 2)
    assert journal.import_notes(drafts) == 2
    assert [len(note.title) for note in journal.notes()] == [197, 200]
    journal.export()


def zipped(**files: bytes) -> bytes:
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as folder:
        for name, content in files.items():
            folder.writestr(name, content)
    return result.getvalue()


def test_tools_and_empty_files_are_skipped() -> None:
    folder = {
        ".obsidian/a.md": b"x",
        "__MACOSX/b.md": b"x",
        "c/d.md": b"x",
        "e.md": b"",
        "f.png": b"x",
    }
    assert [d.title for d in unpack([Upload("X.ZIP", zipped(**folder))])] == ["d"]


@pytest.mark.parametrize(
    ("name", "content", "reason"),
    [
        ("a.exe", b"x", "không phải file .md"),
        ("a.zip", b"khong phai zip", "Không đọc được"),
        ("a.zip", zipped(**{"a.md": b"x" * 1000})[:-40], "Không đọc được"),
        ("a.zip", zipped(**{"a.png": b"x"}), "Không thấy ghi chú"),
        ("a.zip", zipped(**{"a.md": b"\0" * (vault.MAX_UNPACKED + 9)}), "20 MB"),
        ("a.md", b"\xff\xfe", "UTF-8"),
        ("a.md", b"x" * (MAX_NOTE + 1), "dài hơn"),
        ("a.md", b" ", "Không thấy ghi chú"),
    ],
)
def test_bad_files_are_refused_whole(
    client: TestClient, name: str, content: bytes, reason: str
) -> None:
    files = [("files", ("tot.md", b"x")), ("files", (name, content))]
    if "Không thấy" in reason:
        files = files[1:]
    answer = client.post("/data/notes", files=files)
    assert (answer.status_code, reason in answer.text) == (409, True)
    assert client.get("/api/notes").json() == []


def test_too_many_files(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vault, "MAX_FILES", 2)
    assert len(unpack([Upload("a.md", b"x")] * 2)) == 2
    with pytest.raises(RuleViolationError, match="Tối đa 2"):
        unpack([Upload("a.md", b"x")] * 3)
