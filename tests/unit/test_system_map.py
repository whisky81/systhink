import pytest

from systhink.domain.causal import Influence, Loop, LoopKind
from systhink.domain.errors import RuleViolationError
from systhink.domain.system_map import (
    SAMPLES,
    MapLink,
    MapNode,
    Relation,
    SystemMap,
    clean_name,
    read_map,
    turns,
)

MORE, LESS, FLOW = Relation.MORE, Relation.LESS, Relation.FLOW


def make(names: str, *links: tuple[str, Relation, str]) -> SystemMap:
    return SystemMap(
        tuple(MapNode(name, "p", f"tên {name}") for name in names),
        tuple(MapLink(f"l{i}", "p", a, b, how) for i, (a, how, b) in enumerate(links)),
    )


def sample(key: str) -> SystemMap:
    chosen = SAMPLES[key]
    return SystemMap(
        tuple(MapNode(name, "p", name, stock) for name, stock in chosen.nodes.items()),
        tuple(
            MapLink(f"l{i}", "p", a, b, how, late)
            for i, (a, how, b, late) in enumerate(chosen.links)
        ),
    )


@pytest.mark.parametrize(
    ("key", "loop"),
    [
        ("tiet-kiem", Loop(("Tiền tiết kiệm", "Nợ thẻ"), LoopKind.REINFORCING)),
        (
            "tom",
            Loop(("Tiền còn lại cuối tháng", "Cảm giác dư dả", "Chi tiêu"), LoopKind.BALANCING),
        ),
        (
            "anna",
            Loop(("Dự án chờ duyệt", "Cảm giác đang rảnh", "Dự án mới"), LoopKind.REINFORCING),
        ),
    ],
)
def test_samples_have_the_loop_the_lesson_describes(key: str, loop: Loop) -> None:
    reading = read_map(sample(key))
    assert reading.loops == (loop,)
    assert reading.complete


def test_flow_is_not_an_influence() -> None:
    """Vẽ theo hướng tiền chảy thì không được sinh ra vòng lặp (điểm dễ sai của bài 16)."""
    assert read_map(make("ab", ("a", FLOW, "b"), ("b", MORE, "a"))).loops == ()
    both = read_map(make("ab", ("a", FLOW, "b"), ("a", LESS, "b"), ("b", MORE, "a")))
    assert both.loops == (Loop(("a", "b"), LoopKind.BALANCING),)
    assert both.influence == (Influence("a", 1, 1), Influence("b", 1, 1))


def test_order_follows_creation_not_ids() -> None:
    reading = read_map(make("zma", ("z", MORE, "a"), ("a", MORE, "z")))
    assert reading.loops[0].nodes == ("z", "a")
    assert [item.node for item in reading.influence] == ["z", "a", "m"]


def test_incomplete_search_is_passed_on() -> None:
    names = "abcdefghi"
    links = [(a, MORE, b) for a in names for b in names if a != b][:60]
    assert not read_map(make(names, *links)).complete


@pytest.mark.parametrize(
    ("links", "message"),
    [
        ([("a", MORE, "x")], "Mũi tên phải nối hai mục có trong hệ thống này."),
        ([("a", FLOW, "x")], "Mũi tên phải nối hai mục có trong hệ thống này."),
        ([("a", LESS, "a")], "Một mục không thể tự trỏ vào chính nó."),
        ([("a", FLOW, "a")], "Một mục không thể tự trỏ vào chính nó."),
        (
            [("a", MORE, "b"), ("a", LESS, "b")],
            "Giữa hai mục chỉ có một mũi tên cho mỗi chiều.",
        ),
        ([("a", FLOW, "b")] * 2, "Giữa hai mục chỉ có một mũi tên cho mỗi chiều."),
    ],
)
def test_bad_links(links: list[tuple[str, Relation, str]], message: str) -> None:
    with pytest.raises(RuleViolationError) as error:
        make("ab", *links)
    assert str(error.value) == message


def test_limits() -> None:
    names = [chr(0x4E00 + i) for i in range(31)]
    assert make("".join(names[:30]))
    with pytest.raises(RuleViolationError, match=r"^Một hệ thống có tối đa 30 mục\.$"):
        make("".join(names))
    pairs = [(a, how, b) for a in "abcdefg" for b in "abcdefg" if a != b for how in (MORE, FLOW)]
    # Từng loại chưa tới 60, nhưng cộng lại thì quá.
    assert make("abcdefg", *pairs[:60])
    with pytest.raises(RuleViolationError, match=r"^Một hệ thống có tối đa 60 mũi tên\.$"):
        make("abcdefg", *pairs[:61])


def test_names_are_unique_and_short() -> None:
    with pytest.raises(RuleViolationError) as error:
        SystemMap((MapNode("a", "p", "Lương"), MapNode("b", "p", "lương")))
    assert str(error.value) == "Hệ thống này đã có mục “Lương”."
    assert clean_name(" " + "a" * 60) == "a" * 60
    with pytest.raises(RuleViolationError, match=r"^Tên mục dài tối đa 60 ký tự\.$"):
        clean_name("a" * 61)


def test_walking_a_loop_says_what_goes_up_and_what_goes_down() -> None:
    """Vòng củng cố quay lại vẫn tăng, vòng cân bằng quay lại thì giảm."""
    debt = make("ab", ("a", LESS, "b"), ("b", LESS, "a"))
    assert turns(debt, read_map(debt).loops[0]) == (("a", True), ("b", False), ("a", True))
    spending = make("abc", ("a", MORE, "b"), ("b", MORE, "c"), ("c", LESS, "a"))
    assert turns(spending, read_map(spending).loops[0]) == (
        ("a", True),
        ("b", True),
        ("c", True),
        ("a", False),
    )


def test_find_an_item() -> None:
    system = make("ab")
    assert system.node("b") == system.nodes[1]
    assert system.node("zz") is None
