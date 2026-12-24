"""R2: tìm và phân loại vòng lặp trên bản đồ (bài 04, 05, 16).

Ở đây chỉ có mũi tên TÁC ĐỘNG, tức "A làm B tăng hoặc giảm". Mũi tên dòng tiền chảy là thứ khác:
trộn hai loại sẽ sinh ra vòng lặp không có thật.
"""

from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from systhink.domain.errors import RuleViolationError

MAX_NODES = 30
MAX_LINKS = 60
MAX_LOOPS = 200
# Giới hạn theo số bước chứ không theo giây, để máy nào cũng dừng ở cùng một chỗ.
MAX_STEPS = 200_000


class Effect(StrEnum):
    SAME = "same"  # A tăng thì B tăng
    OPPOSITE = "opposite"  # A tăng thì B giảm


class LoopKind(StrEnum):
    REINFORCING = "reinforcing"
    BALANCING = "balancing"


@dataclass(frozen=True, slots=True)
class Link:
    source: str
    target: str
    effect: Effect


@dataclass(frozen=True, slots=True)
class CausalMap:
    nodes: frozenset[str]
    links: tuple[Link, ...]

    def __post_init__(self) -> None:
        if len(self.nodes) > MAX_NODES:
            raise RuleViolationError("Một hệ thống có tối đa {n} mục.", n=MAX_NODES)
        if len(self.links) > MAX_LINKS:
            raise RuleViolationError("Một hệ thống có tối đa {n} mũi tên.", n=MAX_LINKS)
        pairs = Counter((link.source, link.target) for link in self.links)
        for (source, target), count in pairs.items():
            if source not in self.nodes or target not in self.nodes:
                raise RuleViolationError("Mũi tên phải nối hai mục có trong hệ thống này.")
            if source == target:
                raise RuleViolationError("Một mục không thể tự trỏ vào chính nó.")
            if count > 1:
                raise RuleViolationError("Giữa hai mục chỉ có một mũi tên cho mỗi chiều.")


@dataclass(frozen=True, slots=True)
class Loop:
    """Bắt đầu từ mục có mã nhỏ nhất, để mỗi vòng chỉ có đúng một cách viết."""

    nodes: tuple[str, ...]
    kind: LoopKind

    @property
    def pairs(self) -> set[tuple[str, str]]:
        return set(zip(self.nodes, (*self.nodes[1:], self.nodes[0]), strict=True))


@dataclass(frozen=True, slots=True)
class LoopSearch:
    loops: tuple[Loop, ...]
    # False nghĩa là còn vòng chưa liệt kê. Giao diện phải nói rõ điều này.
    complete: bool


@dataclass(frozen=True, slots=True)
class Influence:
    node: str
    outgoing: int
    loops: int


class _OutOfStepsError(Exception):
    pass


class _Search:
    def __init__(self, causal_map: CausalMap) -> None:
        self.nodes = sorted(causal_map.nodes)
        self.next: dict[str, list[str]] = {node: [] for node in self.nodes}
        for link in causal_map.links:
            self.next[link.source].append(link.target)
        for targets in self.next.values():
            targets.sort()
        self.steps = 0

    def distances_to(self, start: str) -> dict[str, int]:
        """Số mũi tên ít nhất để quay về start, chỉ đi qua các mục lớn hơn start."""
        distance = {start: 0}
        frontier = [start]
        while frontier:
            reached = [
                node
                for node in self.nodes
                if node > start
                and node not in distance
                and any(target in frontier for target in self.next[node])
            ]
            for node in reached:
                distance[node] = distance[frontier[0]] + 1
            frontier = reached
        return distance

    def loops_of(self, length: int) -> Iterator[tuple[str, ...]]:
        for start in self.nodes:
            yield from self._extend([start], length, self.distances_to(start))

    def _extend(
        self, path: list[str], length: int, distance: Mapping[str, int]
    ) -> Iterator[tuple[str, ...]]:
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise _OutOfStepsError
        left = length - len(path)
        if left == 0:
            # Bước lọc theo khoảng cách bên dưới bảo đảm mục cuối trỏ thẳng về mục đầu.
            yield tuple(path)
            return
        for target in self.next[path[-1]]:
            if target not in path and distance.get(target, length) <= left:
                yield from self._extend([*path, target], length, distance)


def find_loops(causal_map: CausalMap) -> LoopSearch:
    """Liệt kê vòng lặp, ngắn trước dài sau. Dừng khi quá nhiều và báo là chưa đủ."""
    effects = {(link.source, link.target): link.effect for link in causal_map.links}
    search = _Search(causal_map)
    loops: list[Loop] = []
    try:
        for length in range(2, len(causal_map.nodes) + 1):
            for nodes in search.loops_of(length):
                if len(loops) == MAX_LOOPS:
                    return LoopSearch(tuple(loops), complete=False)
                loops.append(Loop(nodes, _kind(nodes, effects)))
    except _OutOfStepsError:
        return LoopSearch(tuple(loops), complete=False)
    return LoopSearch(tuple(loops), complete=True)


def _kind(nodes: Sequence[str], effects: Mapping[tuple[str, str], Effect]) -> LoopKind:
    pairs = zip(nodes, (*nodes[1:], nodes[0]), strict=True)
    opposite = sum(effects[pair] is Effect.OPPOSITE for pair in pairs)
    return LoopKind.BALANCING if opposite % 2 else LoopKind.REINFORCING


def rank_influence(causal_map: CausalMap, loops: Sequence[Loop]) -> tuple[Influence, ...]:
    """Bước 5 của bài 16: mục nào có nhiều mũi tên đi ra nhất. Đây là gợi ý, không phải kết luận."""
    outgoing = Counter(link.source for link in causal_map.links)
    inside = Counter(node for loop in loops for node in loop.nodes)
    ranked = [Influence(node, outgoing[node], inside[node]) for node in causal_map.nodes]
    return tuple(sorted(ranked, key=lambda i: (-i.outgoing, -i.loops, i.node)))
