"""Đặt bản đồ lên mặt phẳng. Cùng một bản đồ thì luôn cùng một hình.

Trữ lượng chính nằm giữa. Thứ làm nó tăng ở bên trái, thứ làm nó giảm ở bên phải (bài 16).
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from math import cos, inf, pi, sin, sqrt

from systhink.domain.causal import Loop, LoopKind
from systhink.domain.system_map import MapLink, MapNode, Relation, SystemMap

WIDTH, HEIGHT = 170, 68
# Khoảng cách giữa hai tâm. Lớn hơn kích thước ô để còn chỗ cho mũi tên.
GAP_X, GAP_Y = 200, 106
INNER = 10
# Mũi tên cong dần cho tới khi không đè lên mục nào khác.
BENDS = (0.16, 0.32, 0.5, 0.7)
STEPS = 15


@dataclass(frozen=True, slots=True)
class Placed:
    id: str
    x: int
    y: int


@dataclass(frozen=True, slots=True)
class Arrow:
    """Đường cong bậc hai từ (x1, y1) tới (x2, y2), bị kéo về phía (cx, cy)."""

    id: str
    x1: int
    y1: int
    cx: int
    cy: int
    x2: int
    y2: int
    # Chỗ đặt dấu cộng hoặc trừ.
    mx: int
    my: int
    # Loại vòng lặp mà mũi tên thuộc về. Thuộc cả hai loại thì ưu tiên vòng củng cố.
    loop: LoopKind | None


@dataclass(frozen=True, slots=True)
class Scene:
    nodes: tuple[Placed, ...]
    arrows: tuple[Arrow, ...]
    left: int
    top: int
    width: int
    height: int


def focus_of(system: SystemMap) -> MapNode | None:
    """Trữ lượng đầu tiên. Chưa có thì lấy mục có nhiều mũi tên nhất."""
    degree = Counter(end for link in system.links for end in (link.source_id, link.target_id))
    return max(system.nodes, key=lambda n: (n.stock, 0 if n.stock else degree[n.id]), default=None)


def _side(node: MapNode, focus: MapNode, links: Sequence[MapLink]) -> int:
    """0 là bên làm tăng, 2 là bên làm giảm, 1 là còn lại."""
    for link in links:
        if (link.source_id, link.target_id) == (node.id, focus.id):
            return 2 if link.relation is Relation.LESS else 0
    for link in links:
        if (link.source_id, link.target_id, link.relation) == (focus.id, node.id, Relation.FLOW):
            return 2
    return 1


def _ring(nodes: Sequence[MapNode], radius: float) -> list[Placed]:
    """Rải đều ngược chiều kim đồng hồ, từ đỉnh qua bên trái, xuống đáy rồi sang phải."""
    placed = []
    for index, node in enumerate(nodes):
        angle = pi / 2 + 2 * pi * (index + 0.5) / len(nodes)
        x, y = round(cos(angle) * radius * GAP_X), round(-sin(angle) * radius * GAP_Y)
        placed.append(Placed(node.id, x, y))
    return placed


def _radius(count: int, least: float) -> float:
    """Bán kính nhỏ nhất để hai mục cạnh nhau trên vòng không chồng lên nhau."""
    return max(least, sqrt(2) / (2 * sin(pi / count))) if count > 1 else least


def _place(system: SystemMap) -> list[Placed]:
    focus = focus_of(system)
    if focus is None:
        return []
    others = sorted(
        (node for node in system.nodes if node is not focus),
        key=lambda node: _side(node, focus, system.links),
    )
    near = {
        end
        for link in system.links
        if focus.id in {link.source_id, link.target_id}
        for end in (link.source_id, link.target_id)
    }
    if len(others) > INNER:
        # Mục nối thẳng với trọng tâm được ở vòng trong.
        chosen = {n.id for n in sorted(others, key=lambda n: n.id not in near)[:INNER]}
    else:
        chosen = {n.id for n in others}
    inside = [node for node in others if node.id in chosen]
    outside = [node for node in others if node.id not in chosen]
    if len(others) == 1:
        # Chỉ có hai mục thì đặt cạnh nhau, để hai mũi tên ngược chiều không đè lên tên mục.
        only = others[0]
        side = -1 if _side(only, focus, system.links) == 0 else 1
        return [Placed(focus.id, 0, 0), Placed(only.id, round(side * 1.7 * GAP_X), 0)]
    first = _radius(len(inside), 1.7)
    second = _radius(len(outside), first + 1.5)
    return [Placed(focus.id, 0, 0), *_ring(inside, first), *_ring(outside, second)]


type Point = tuple[float, float]


def _curve(start: Point, control: Point, end: Point, t: float) -> Point:
    a, b, c = (1 - t) ** 2, 2 * t * (1 - t), t * t
    return (
        a * start[0] + b * control[0] + c * end[0],
        a * start[1] + b * control[1] + c * end[1],
    )


def _edge(center: Placed, toward: Point, margin: int) -> Point:
    """Điểm trên viền ô, theo hướng từ tâm tới toward."""
    dx, dy = toward[0] - center.x, toward[1] - center.y
    scale = min(
        (WIDTH / 2 + margin) / abs(dx) if dx else inf,
        (HEIGHT / 2 + margin) / abs(dy) if dy else inf,
    )
    return (center.x + dx * scale, center.y + dy * scale)


def _draw(
    link: MapLink, source: Placed, target: Placed, others: Sequence[Placed], loop: LoopKind | None
) -> Arrow:
    dx, dy = target.x - source.x, target.y - source.y
    tries = []
    # Dòng chảy cong hơn, để không trùng với mũi tên tác động cùng cặp.
    extra = 0.24 if link.relation is Relation.FLOW else 0
    for bend in BENDS:
        # Luôn cong về bên phải theo hướng đi, nên hai chiều của một cặp tách rời nhau.
        control = (
            (source.x + target.x) / 2 - dy * (bend + extra),
            (source.y + target.y) / 2 + dx * (bend + extra),
        )
        start, end = _edge(source, control, 2), _edge(target, control, 8)
        points = [_curve(start, control, end, i / STEPS) for i in range(STEPS + 1)]
        hits = sum(
            abs(x - other.x) < WIDTH / 2 + 6 and abs(y - other.y) < HEIGHT / 2 + 6
            for x, y in points
            for other in others
        )
        tries.append((hits, start, control, end))
    _, start, control, end = min(tries, key=lambda attempt: attempt[0])
    middle = _curve(start, control, end, 0.5)
    return Arrow(
        id=link.id,
        x1=round(start[0]),
        y1=round(start[1]),
        cx=round(control[0]),
        cy=round(control[1]),
        x2=round(end[0]),
        y2=round(end[1]),
        mx=round(middle[0]),
        my=round(middle[1]),
        loop=loop,
    )


def _loop_kinds(loops: Sequence[Loop]) -> dict[tuple[str, str], LoopKind]:
    kinds: dict[tuple[str, str], LoopKind] = {}
    for loop in sorted(loops, key=lambda x: x.kind is LoopKind.REINFORCING):
        for pair in loop.pairs:
            kinds[pair] = loop.kind
    return kinds


def lay_out(system: SystemMap, loops: Sequence[Loop]) -> Scene:
    placed = _place(system)
    at = {item.id: item for item in placed}
    kinds = _loop_kinds(loops)
    arrows = []
    for link in system.links:
        ends = (link.source_id, link.target_id)
        others = [item for item in placed if item.id not in ends]
        kind = None if link.relation is Relation.FLOW else kinds.get(ends)
        arrows.append(_draw(link, at[ends[0]], at[ends[1]], others, kind))
    xs = [item.x for item in placed] + [a.mx for a in arrows]
    ys = [item.y for item in placed] + [a.my for a in arrows]
    left = min(xs, default=0) - WIDTH // 2 - 20
    top = min(ys, default=0) - HEIGHT // 2 - 20
    right = max(xs, default=0) + WIDTH // 2 + 20
    bottom = max(ys, default=0) + HEIGHT // 2 + 20
    return Scene(tuple(placed), tuple(arrows), left, top, right - left, bottom - top)
