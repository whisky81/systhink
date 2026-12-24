"""Ghi chú nối với nhau, và mang qua lại với Obsidian."""

import io
import json
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from systhink.domain.errors import RuleViolationError
from systhink.domain.wiki import code_of
from systhink.services.journal import Journal, NoteDraft
from systhink.services.notebook import FOUND, SHOWN, Notebook
from systhink.web import vault
from systhink.web.api import MAX_NOTE
from systhink.web.app import create_app
from systhink.web.assets import STATIC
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
    assert ["<p>một" in page, "<p>hai" in page, "<p>ba" in page] == [True, True, False]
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
    assert client.get("/notes/search").headers["location"] == "/notes"


def test_long_lists_are_cut(journal: Journal, client: TestClient) -> None:
    for number in range(SHOWN + 1):
        write(journal, f"Số {number}", "x")
    page = client.get("/notes").text
    assert page.count('<article class="note">') == SHOWN
    assert f"{SHOWN} ghi chú mới nhất trong {SHOWN + 1}" in page
    assert len(Notebook(journal).named("so")) == FOUND


def test_todays_note_is_opened_not_duplicated(tmp_path: Path) -> None:
    clock = FakeClock()
    notebook = Notebook(build_journal(tmp_path / "app.db", clock))
    first = notebook.open_today()
    assert first.title == "2026-01-01"
    assert notebook.open_today() == first
    clock.skip(1)
    assert notebook.open_today().title == "2026-01-02"
    client = TestClient(create_app(notebook.journal, ["testserver"]), follow_redirects=False)
    assert client.post("/notes/today").headers["location"] == "/notes/id-2/edit"
    # Mở địa chỉ thì không tạo gì, chỉ về danh sách.
    assert client.get("/notes/today").headers["location"] == "/notes"


def find(client: TestClient, query: str, *, names: bool = False) -> Response:
    return client.post("/notes/find", data={"q": query, "names": str(names)})


def test_find_quickly(client: TestClient) -> None:
    client.post("/notes", data={"title": "Tiền nhà", "body": "x"})
    client.post("/notes", data={"title": "Nhà mới", "body": "x"})
    client.post("/problems", data={"title": "Nhà dột"})
    found = find(client, "nha").text
    assert found.index("Nhà mới") < found.index("Tiền nhà") < found.index("Nhà dột")
    assert "Viết ghi chú “nha”" in found
    assert "Viết ghi chú" not in find(client, "NHÀ MỚI").text
    names = find(client, "<b>", names=True).text
    assert 'data-title="&lt;b&gt;"' in names
    assert "Tiền nhà" in find(client, " ", names=True).text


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
    f"{STATIC}/notes.js",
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
        assert not [value for _, name, value in reader.seen if value.startswith("javascript")]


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
    assert client.post("/data/notes", files=files).headers["location"] == "/notes"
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
