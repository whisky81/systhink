from itertools import permutations

import networkx as nx
import pytest
from hypothesis import given
from hypothesis import strategies as st

from systhink.domain import causal
from systhink.domain.causal import (
    CausalMap,
    Effect,
    Influence,
    Link,
    Loop,
    LoopKind,
    find_loops,
    rank_influence,
)
from systhink.domain.errors import RuleViolationError

SAME, OPPOSITE = Effect.SAME, Effect.OPPOSITE


def make(*links: tuple[str, str, Effect]) -> CausalMap:
    nodes = frozenset(name for source, target, _ in links for name in (source, target))
    return CausalMap(nodes, tuple(Link(*link) for link in links))


@st.composite
def maps(draw: st.DrawFn, size: int = 6) -> CausalMap:
    names = "abcdefghij"[:size]
    pairs = [(a, b) for a in names for b in names if a != b]
    chosen = draw(st.dictionaries(st.sampled_from(pairs), st.sampled_from(Effect)))
    return CausalMap(frozenset(names), tuple(Link(a, b, e) for (a, b), e in chosen.items()))


def test_interest_feeds_savings() -> None:
    loops = find_loops(make(("tiết kiệm", "lãi", SAME), ("lãi", "tiết kiệm", SAME)))
    assert loops.complete
    assert loops.loops == (Loop(("lãi", "tiết kiệm"), LoopKind.REINFORCING),)


def test_thermostat_balances() -> None:
    found = find_loops(make(("nhiệt độ", "máy sưởi", OPPOSITE), ("máy sưởi", "nhiệt độ", SAME)))
    assert [loop.kind for loop in found.loops] == [LoopKind.BALANCING]


def test_two_opposites_reinforce() -> None:
    found = find_loops(make(("a", "b", OPPOSITE), ("b", "a", OPPOSITE)))
    assert [loop.kind for loop in found.loops] == [LoopKind.REINFORCING]


def test_map_of_lesson_16_has_exactly_one_loop() -> None:
    """Nợ thẻ làm giảm tiết kiệm, tiết kiệm ít thì nợ thẻ tăng: vòng tự nuôi chính nó."""
    lesson = make(
        ("lương", "tiết kiệm", SAME),
        ("việc làm thêm", "tiết kiệm", SAME),
        ("tiền thuê nhà", "tiết kiệm", OPPOSITE),
        ("ăn ngoài", "tiết kiệm", OPPOSITE),
        ("nợ thẻ", "tiết kiệm", OPPOSITE),
        ("tiết kiệm", "nợ thẻ", OPPOSITE),
    )
    found = find_loops(lesson)
    assert found.loops == (Loop(("nợ thẻ", "tiết kiệm"), LoopKind.REINFORCING),)
    # Mỗi mục đều có đúng một mũi tên ra, nên số vòng lặp mới là thứ phân biệt chúng.
    assert rank_influence(lesson, found.loops)[:3] == (
        Influence("nợ thẻ", 1, 1),
        Influence("tiết kiệm", 1, 1),
        Influence("lương", 1, 0),
    )


def test_ranking_puts_most_outgoing_first() -> None:
    ranked = rank_influence(make(("z", "a", SAME), ("z", "b", SAME), ("a", "b", SAME)), ())
    assert ranked == (Influence("z", 2, 0), Influence("a", 1, 0), Influence("b", 0, 0))


@given(maps())
def test_same_loops_as_brute_force(causal_map: CausalMap) -> None:
    edges = {(link.source, link.target): link.effect for link in causal_map.links}
    expected = set()
    for length in range(2, len(causal_map.nodes) + 1):
        for path in permutations(sorted(causal_map.nodes), length):
            pairs = list(zip(path, (*path[1:], path[0]), strict=True))
            if path[0] == min(path) and all(pair in edges for pair in pairs):
                sign = 1
                for pair in pairs:
                    sign *= -1 if edges[pair] is OPPOSITE else 1
                expected.add((path, sign))
    found = find_loops(causal_map)
    actual = [(x.nodes, 1 if x.kind is LoopKind.REINFORCING else -1) for x in found.loops]
    if found.complete:
        assert len(actual) == len(expected)
        assert set(actual) == expected
    else:
        assert len(actual) == causal.MAX_LOOPS < len(expected)
        assert set(actual) < expected


@given(maps(size=9))
def test_same_count_as_networkx(causal_map: CausalMap) -> None:
    graph = nx.DiGraph([(link.source, link.target) for link in causal_map.links])
    found = find_loops(causal_map)
    if found.complete:
        assert len(found.loops) == sum(1 for _ in nx.simple_cycles(graph))


@given(maps(), st.randoms(use_true_random=False))
def test_input_order_does_not_matter(causal_map: CausalMap, random: object) -> None:
    links = list(causal_map.links)
    random.shuffle(links)  # type: ignore[attr-defined]
    assert find_loops(CausalMap(causal_map.nodes, tuple(links))) == find_loops(causal_map)


@given(maps())
def test_loops_are_listed_short_first(causal_map: CausalMap) -> None:
    found = find_loops(causal_map).loops
    assert [x.nodes for x in found] == sorted((x.nodes for x in found), key=lambda n: (len(n), n))


def dense(size: int, links: int) -> CausalMap:
    names = [f"n{i:02}" for i in range(size)]
    pairs = [(a, names[(i + step) % size]) for step in (1, 2, 3) for i, a in enumerate(names)]
    return CausalMap(frozenset(names), tuple(Link(a, b, SAME) for a, b in pairs[:links]))


def test_too_many_loops_is_reported() -> None:
    found = find_loops(dense(20, 60))
    assert not found.complete
    assert len(found.loops) == causal.MAX_LOOPS


def test_exactly_the_limit_is_still_complete(monkeypatch: pytest.MonkeyPatch) -> None:
    three = make(
        ("a", "b", SAME), ("b", "a", SAME), ("b", "c", SAME), ("c", "b", SAME), ("c", "a", SAME)
    )
    assert len(find_loops(three).loops) == 3
    monkeypatch.setattr(causal, "MAX_LOOPS", 3)
    assert find_loops(three).complete
    monkeypatch.setattr(causal, "MAX_LOOPS", 2)
    assert find_loops(three) == causal.LoopSearch(find_loops(three).loops[:2], complete=False)


def test_stops_after_a_fixed_number_of_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    pair = make(("a", "b", SAME), ("b", "a", SAME))
    monkeypatch.setattr(causal, "MAX_STEPS", 3)
    assert find_loops(pair).complete
    monkeypatch.setattr(causal, "MAX_STEPS", 2)
    # Hết bước giữa chừng thì vẫn giữ những vòng đã tìm được.
    found = Loop(("a", "b"), LoopKind.REINFORCING)
    assert find_loops(pair) == causal.LoopSearch((found,), complete=False)


def test_map_limits() -> None:
    names = [f"n{i:02}" for i in range(31)]
    assert CausalMap(frozenset(names[:30]), ())
    with pytest.raises(RuleViolationError, match=r"^Một hệ thống có tối đa 30 mục\.$"):
        CausalMap(frozenset(names), ())
    links = [Link(a, b, SAME) for a in names[:9] for b in names[:9] if a != b]
    assert CausalMap(frozenset(names[:9]), tuple(links[:60]))
    with pytest.raises(RuleViolationError, match=r"^Một hệ thống có tối đa 60 mũi tên\.$"):
        CausalMap(frozenset(names[:9]), tuple(links[:61]))


@pytest.mark.parametrize(
    ("links", "message"),
    [
        ([("a", "x")], "Mũi tên phải nối hai mục có trong hệ thống này."),
        ([("x", "a")], "Mũi tên phải nối hai mục có trong hệ thống này."),
        ([("a", "a")], "Một mục không thể tự trỏ vào chính nó."),
        ([("a", "b"), ("a", "b")], "Giữa hai mục chỉ có một mũi tên cho mỗi chiều."),
    ],
)
def test_bad_links(links: list[tuple[str, str]], message: str) -> None:
    with pytest.raises(RuleViolationError) as error:
        CausalMap(frozenset("ab"), tuple(Link(a, b, SAME) for a, b in links))
    assert str(error.value) == message
