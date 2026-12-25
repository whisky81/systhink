from datetime import UTC, date, datetime
from time import process_time

import pytest
from hypothesis import given
from hypothesis import strategies as st

from systhink.domain.errors import RuleViolationError
from systhink.domain.note import Note
from systhink.domain.wiki import (
    BRIEF,
    CONTEXT,
    HEADLINE,
    MAX_RAYS,
    MAX_STARS,
    RESERVED,
    SHORT,
    Tag,
    brief,
    clean_note_title,
    code_of,
    count_tags,
    daily_title,
    graph_of,
    has_tag,
    key,
    links_in,
    mentions_of,
    name_from,
    name_of,
    retarget,
    tags_in,
    without_code,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
# Bảng chữ nhỏ và nhiều dấu, để những ca khó xuất hiện thường xuyên.
MESSY = st.text(alphabet="[]|#`~aA\n -é", max_size=60)
NAMES = st.text(alphabet="abc é", min_size=1, max_size=5).filter(str.strip)


def note(id_: str, title: str = "", body: str = "x") -> Note:
    return Note(id_, body, NOW, NOW, title=title)


def test_titles() -> None:
    assert [clean_note_title(raw) for raw in ("", " \x00\n", "  Độ   trễ ")] == ["", "", "Độ trễ"]
    for mark in RESERVED:
        with pytest.raises(RuleViolationError):
            clean_note_title(f"a{mark}b")


def test_keys_ignore_case_and_spacing_but_not_accents() -> None:
    assert key("  Tiền\u0300  NHÀ ") == key("tiền\u0300 nhà")
    assert key("e\u0301") == key("É")
    assert key("Nợ") != key("Nở")


@pytest.mark.parametrize(
    ("title", "body", "name"),
    [
        ("Tên", "x", "Tên"),
        ("", "## **Độ trễ** là [[gì]]\nhai", "Độ trễ là gì"),
        ("", "> - _Nợ_ snake_case, COVID-19 #tiền [[A#x|b]].", "Nợ snake_case, COVID-19 #tiền b."),
        ("", "```", "…"),
        ("", "a" * SHORT, "a" * SHORT),
        ("", "a" * (SHORT + 1), "a" * SHORT + "…"),
        # Cắt ở khoảng trắng, để tên không dừng giữa một từ.
        ("", "chữ " * 30, "chữ " * 14 + "chữ…"),
    ],
)
def test_names(title: str, body: str, name: str) -> None:
    assert name_of(note("n", title, body)) == name


@pytest.mark.parametrize(
    ("title", "body", "lines"),
    [
        ("Tên", "# Một\n\n**hai**\nba", "Một hai ba"),
        # Không có tên thì dòng đầu đứng làm tên, nên không nhắc lại.
        ("", "một\nhai", "hai"),
        ("", "một", ""),
        # Tên bị cắt thì đọc tiếp từ đúng chỗ đó.
        ("", "a" * (HEADLINE + 1), "…a"),
        ("", "chữ " * 35 + "hết", "…hết"),
        ("Tên", "chữ " * 99, "chữ " * 54 + "chữ…"),
    ],
)
def test_the_first_lines(title: str, body: str, lines: str) -> None:
    assert brief(note("n", title, body)) == lines


def test_a_search_shows_the_lines_that_match() -> None:
    deep = note("n", "Tên", "mở đầu " * 40 + "chỗ này có Nợ Thẻ nằm sâu " + "kết " * 80)
    assert "Nợ Thẻ" not in brief(deep)
    found = brief(deep, "the no")
    assert found.startswith("…")
    assert "chỗ này có Nợ Thẻ nằm sâu kết" in found
    # Chữ đã thấy ngay ở mấy dòng đầu, hoặc không có, thì vẫn đọc từ đầu.
    assert brief(deep, "đầu") == brief(deep, "xyz") == brief(deep)
    # Một từ dài hơn cả đoạn trích thì đọc từ đầu từ đó.
    assert brief(note("n", "Tên", "a" * 300 + "b"), "b").startswith("a")


@given(MESSY.filter(str.strip), st.text(max_size=5))
def test_the_first_lines_are_one_short_line(body: str, query: str) -> None:
    lines = brief(note("n", "Tên", body), query)
    assert "\n" not in lines
    assert len(lines) <= BRIEF + 2


@pytest.mark.parametrize(
    ("body", "links"),
    [
        ("[[A]] [[b|chữ]] [[C#mục]] [[d#e|f]] [[ a ]]", ("a", "b", "c", "d")),
        ("[[]] [[a\nb]] [a] [[#x]] [[|x]]", ()),
        ("`[[a]]` [[b]] ``[[c]] ` [[d]]`` [[e]]", ("b", "e")),
        ("` [[a]] `` [[b]]", ("a", "b")),
        ("```py\n[[a]]\n```\n[[b]]", ("b",)),
        ("~~~~\n[[a]]\n~~~\n[[b]]\n~~~~ x\n[[c]]\n~~~~~\n[[d]]", ("d",)),
        ("```\n[[a]]", ()),
        ("    ```\n[[a]]", ("a",)),
    ],
)
def test_links(body: str, links: tuple[str, ...]) -> None:
    assert links_in(body) == links


@pytest.mark.parametrize(
    ("body", "tags"),
    [
        ("#Tiền/nợ #tiền/Nợ và #a-b_c, #x/", ("tiền/nợ", "a-b_c", "x")),
        ("#12 a#b http://x/#c &#d; ##e # f", ()),
        ("[[Tên#mục]] `#a` #b", ("b",)),
        ("#e\u0301t", ("ét",)),
        ("(#a) #1b", ("a", "1b")),
    ],
)
def test_tags(body: str, tags: tuple[str, ...]) -> None:
    assert tags_in(body) == tags


def test_a_parent_tag_includes_its_children() -> None:
    child = note("n", body="#tiền/nợ")
    assert [has_tag(child, tag) for tag in ("TIỀN", "tiền/nợ", "tiề", "nợ")] == [
        True,
        True,
        False,
        False,
    ]
    notes = [child, note("m", body="#b #a #tiền/nợ")]
    assert count_tags(notes) == (Tag("tiền/nợ", 2), Tag("a", 1), Tag("b", 1))


def test_retarget() -> None:
    body = "[[Cũ]] [[cũ#mục|chữ]] [[ CŨ |]] [[khác]] `[[Cũ]]`"
    assert retarget(body, {"cũ": "Mới"}) == "[[Mới]] [[Mới#mục|chữ]] [[Mới|]] [[khác]] `[[Cũ]]`"
    assert retarget("[[Cũ]] [[Cũ|x]]", {"cũ": "Mới"}, str) == "[[Mới|Cũ]] [[Mới|x]]"
    # Đổi chỗ cho nhau được, vì mọi tên đổi cùng lúc.
    assert retarget("[[a]] [[b]]", {"a": "b", "b": "a"}) == "[[b]] [[a]]"


@given(MESSY)
def test_masking_code_moves_nothing(body: str) -> None:
    masked = without_code(body)
    assert len(masked) == len(body)
    assert all(new in {old, " "} for old, new in zip(body, masked, strict=True))
    assert without_code(masked) == masked


@given(st.lists(NAMES | MESSY.map(lambda t: f"[[{t}]]"), max_size=6).map(" ".join), NAMES, NAMES)
def test_renaming_moves_every_link(body: str, old: str, new: str) -> None:
    before, after = links_in(body), links_in(retarget(body, {key(old): new}))
    assert after == tuple(dict.fromkeys(key(new) if k == key(old) else k for k in before))
    if key(old) not in before:
        assert retarget(body, {key(old): new}) == body


@pytest.mark.parametrize(
    "piece", ["[[", "`", "[[a|", "#1", "``` ", "[[a]]", "#a/", "` `` ", "\n```", "[[a#"]
)
def test_hostile_notes_do_not_freeze_the_app(piece: str) -> None:
    """Đo bằng thời gian CPU với biên rất rộng: cách làm bậc hai sẽ mất hàng phút."""
    body = piece * (50_000 // len(piece))
    start = process_time()
    links_in(body)
    tags_in(body)
    retarget(body, {"a": "b"})
    brief(note("n", "", body), "a [")
    assert process_time() - start < 5


def test_mentions() -> None:
    target = note("t", "Độ trễ", "[[độ trễ]]")
    long_line = "a" * 200 + " [[Độ trễ]] " + "b" * 200
    notes = [
        target,
        note("a", "A", "một\nhai [[độ TRỄ|x]]\nba [[độ trễ]]"),
        note("b", "B", "[[khác]]"),
        note("c", "C", long_line),
        note("d", "D", "[[Độ trễ]] " + "b" * 200),
        note("e", "E", "a" * 200 + "[[Độ trễ]]"),
    ]
    found = mentions_of(target, notes)
    assert [m.note.id for m in found] == ["a", "c", "d", "e"]
    lines = [m.line for m in found]
    assert lines[0] == "hai [[độ TRỄ|x]]"
    assert all("[[Độ trễ]]" in line and len(line) <= CONTEXT + 2 for line in lines[1:])
    assert [(line[0] == "…", line[-1] == "…") for line in lines[1:]] == [
        (True, True),
        (False, True),
        (True, False),
    ]
    assert mentions_of(note("t", "", "x"), notes) == ()


def test_graph() -> None:
    notes = [
        note("a", "A", "[[b]] [[a]] [[không có]]"),
        note("b", "B", "[[c]] [[a]]"),
        note("c", "C"),
        note("d", "D"),
    ]
    whole = graph_of(notes)
    assert [n.id for n in whole.notes] == ["b", "a", "c", "d"]
    assert whole.links == (("a", "b"), ("b", "c"), ("b", "a"))
    near = graph_of(notes, notes[2])
    assert ([n.id for n in near.notes], near.links, near.hidden) == (["c", "b"], (("b", "c"),), 0)
    assert graph_of([]).notes == ()


def test_a_big_graph_keeps_the_most_connected_notes() -> None:
    names = [f"n{i}" for i in range(MAX_STARS + 5)]
    everyone = " ".join(f"[[{name}]]" for name in names)
    notes = [note(name, name, everyone if i > MAX_STARS else "x") for i, name in enumerate(names)]
    graph = graph_of(notes)
    assert (len(graph.notes), graph.hidden) == (MAX_STARS, 5)
    assert {n.id for n in notes[MAX_STARS + 1 :]} <= {n.id for n in graph.notes}
    # Cùng ít nối như nhau thì ghi chú cũ nhường chỗ cho ghi chú mới.
    assert {n.id for n in notes} - {n.id for n in graph.notes} == {"n0", "n1", "n2", "n3", "n4"}
    assert [n.id for n in graph.notes[4:7]] == ["n5", "n6", "n7"]
    # Bốn ghi chú nối với tất cả, trừ chính nó.
    assert len(graph.links) == 4 * (MAX_STARS - 1)
    assert len(graph_of([note(n, n, everyone) for n in names]).links) == MAX_RAYS


def test_codes_hide_names_but_lead_back() -> None:
    notes = [note("a", "A", "x"), note("b", "B", "#Tiền/nợ [[Chưa  Viết]] `[[mã]]`")]
    assert "tiền" not in code_of("tiền")
    assert name_from(code_of("TIỀN/nợ"), notes) == "tiền/nợ"
    assert name_from(code_of("chưa viết"), notes) == "Chưa  Viết"
    assert name_from(code_of("mã"), notes) is None


def test_daily_title() -> None:
    assert daily_title(date(2026, 1, 9)) == "2026-01-09"
