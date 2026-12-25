from hypothesis import given
from hypothesis import strategies as st

from systhink.domain.causal import LoopKind
from systhink.domain.layout import HEIGHT, WIDTH, Scene, focus_of, lay_out
from systhink.domain.system_map import MapLink, MapNode, Relation, SystemMap, read_map
from tests.unit.test_system_map import FLOW, LESS, MORE, make, sample


def scene_of(system: SystemMap) -> Scene:
    return lay_out(system, read_map(system).loops)


@st.composite
def maps(draw: st.DrawFn) -> SystemMap:
    ids = [f"n{i:02}" for i in range(draw(st.integers(0, 30)))]
    nodes = tuple(MapNode(id_, "p", id_, draw(st.booleans())) for id_ in ids)
    pairs = [(a, b) for a in ids for b in ids if a != b]
    chosen = draw(st.lists(st.sampled_from(pairs), unique=True, max_size=30)) if pairs else []
    hows = draw(st.lists(st.sampled_from(Relation), min_size=len(chosen), max_size=len(chosen)))
    return SystemMap(
        nodes,
        tuple(
            MapLink(f"l{i}", "p", a, b, how)
            for i, ((a, b), how) in enumerate(zip(chosen, hows, strict=True))
        ),
    )


@given(maps())
def test_everything_is_drawn_and_nothing_overlaps(system: SystemMap) -> None:
    scene = scene_of(system)
    assert sorted(p.id for p in scene.nodes) == [n.id for n in system.nodes]
    assert [a.id for a in scene.arrows] == [link.id for link in system.links]
    for index, one in enumerate(scene.nodes):
        for two in scene.nodes[:index]:
            assert abs(one.x - two.x) > WIDTH or abs(one.y - two.y) > HEIGHT
        assert scene.left <= one.x - WIDTH / 2
        assert one.x + WIDTH / 2 <= scene.left + scene.width
        assert scene.top <= one.y - HEIGHT / 2
        assert one.y + HEIGHT / 2 <= scene.top + scene.height


@given(maps())
def test_arrows_touch_the_boxes_they_join(system: SystemMap) -> None:
    scene = scene_of(system)
    at = {p.id: p for p in scene.nodes}
    for arrow, link in zip(scene.arrows, system.links, strict=True):
        source, target = at[link.source_id], at[link.target_id]
        for x, y, box, margin in (
            (arrow.x1, arrow.y1, source, 2),
            (arrow.x2, arrow.y2, target, 8),
        ):
            across = abs(x - box.x) - WIDTH / 2 - margin
            down = abs(y - box.y) - HEIGHT / 2 - margin
            assert abs(max(across, down)) <= 1


def test_lesson_16_reads_left_to_right() -> None:
    scene = scene_of(sample("tiet-kiem"))
    at = {p.id: p for p in scene.nodes}
    assert (at["Tiền tiết kiệm"].x, at["Tiền tiết kiệm"].y) == (0, 0)
    assert max(at["Lương"].x, at["Việc làm thêm"].x) < 0 < min(at["Ăn ngoài"].x, at["Nợ thẻ"].x)
    colored = {a.id for a in scene.arrows if a.loop is LoopKind.REINFORCING}
    assert colored == {"l5", "l6"}


def test_two_items_sit_side_by_side() -> None:
    """Một trên một dưới thì hai mũi tên ngược chiều dồn vào nhau và che mất tên mục."""
    for arrows, x in (
        ([("b", MORE, "a")], -340),
        ([("b", LESS, "a")], 340),
        ([("a", MORE, "b")], 340),
        ([("a", MORE, "b"), ("b", MORE, "a")], -340),
        ([], 340),
    ):
        scene = scene_of(make("ab", *arrows))
        assert [(p.id, p.x, p.y) for p in scene.nodes] == [("a", 0, 0), ("b", x, 0)], arrows
        assert all(abs(arrow.my) > 40 for arrow in scene.arrows)


def test_picture_of_a_small_map_is_fixed() -> None:
    """Đổi bố cục thì hình của người dùng nhảy chỗ, nên phải là một thay đổi có chủ ý."""
    scene = scene_of(make("abc", ("b", MORE, "a"), ("a", LESS, "c"), ("a", FLOW, "c")))
    assert [(p.id, p.x, p.y) for p in scene.nodes] == [("a", 0, 0), ("b", -340, 0), ("c", 340, 0)]
    first, second, third = scene.arrows
    assert (first.x1, first.y1, first.cx, first.cy) == (-253, 28, -170, 54)
    assert (first.x2, first.y2, first.mx, first.my) == (-93, 30, -172, 42)
    assert (second.my, third.my) == (42, 88)
    assert (scene.left, scene.top, scene.width, scene.height) == (-445, -54, 890, 196)


def test_empty_map() -> None:
    assert scene_of(SystemMap()) == Scene((), (), -105, -54, 210, 108)


def test_focus() -> None:
    assert focus_of(SystemMap()) is None
    busiest = focus_of(make("abc", ("a", MORE, "c"), ("b", MORE, "c")))
    assert busiest is not None
    assert busiest.id == "c"
    stocks = SystemMap(tuple(MapNode(i, "p", i, stock=i in "bc") for i in "abc"))
    first_stock = focus_of(stocks)
    assert first_stock is not None
    assert first_stock.id == "b"


def test_an_arrow_bends_around_a_box_in_its_way() -> None:
    system = make("abc", ("b", MORE, "a"), ("a", LESS, "c"), ("b", MORE, "c"))
    around = scene_of(system).arrows[2]
    assert abs(around.my) > HEIGHT / 2 + 6


def test_reinforcing_wins_when_an_arrow_is_in_both_kinds_of_loop() -> None:
    system = make("abc", ("a", MORE, "b"), ("b", MORE, "a"), ("b", LESS, "c"), ("c", MORE, "a"))
    kinds = [arrow.loop for arrow in scene_of(system).arrows]
    assert kinds == [
        LoopKind.REINFORCING,
        LoopKind.REINFORCING,
        LoopKind.BALANCING,
        LoopKind.BALANCING,
    ]


def test_nodes_touching_the_focus_take_the_inner_ring() -> None:
    names = "abcdefghijklm"
    scene = scene_of(make(names, *[(name, MORE, "a") for name in "klm"], ("a", MORE, "j")))
    far = {p.id for p in scene.nodes[11:]}
    assert len(far) == 2
    assert not far & set("jklm")
