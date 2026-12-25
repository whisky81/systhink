"""Bản đồ hệ thống của một vấn đề (bài 16)."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import pairwise

from systhink.domain.causal import (
    MAX_LINKS,
    MAX_NODES,
    CausalMap,
    Effect,
    Influence,
    Link,
    Loop,
    find_loops,
    rank_influence,
)
from systhink.domain.errors import RuleViolationError
from systhink.domain.text import clean_title

MAX_NAME = 60


class Relation(StrEnum):
    MORE = "more"  # nguồn tăng thì đích tăng
    LESS = "less"  # nguồn tăng thì đích giảm
    FLOW = "flow"  # tiền hoặc vật chất chảy từ nguồn sang đích, không phải tác động


EFFECTS = {Relation.MORE: Effect.SAME, Relation.LESS: Effect.OPPOSITE}


@dataclass(frozen=True, slots=True)
class MapNode:
    id: str
    problem_id: str
    name: str
    # Trữ lượng: thứ tích lũy theo thời gian, như tiền tiết kiệm (bài 03).
    stock: bool = False


@dataclass(frozen=True, slots=True)
class MapLink:
    id: str
    problem_id: str
    source_id: str
    target_id: str
    relation: Relation
    delayed: bool = False


@dataclass(frozen=True, slots=True)
class SystemMap:
    """Theo thứ tự được tạo. Tạo được đối tượng này nghĩa là bản đồ đã đúng luật."""

    nodes: tuple[MapNode, ...] = ()
    links: tuple[MapLink, ...] = ()

    def __post_init__(self) -> None:
        if len(self.nodes) > MAX_NODES:
            raise RuleViolationError("Một hệ thống có tối đa {n} mục.", n=MAX_NODES)
        if len(self.links) > MAX_LINKS:
            raise RuleViolationError("Một hệ thống có tối đa {n} mũi tên.", n=MAX_LINKS)
        names = Counter(node.name.casefold() for node in self.nodes)
        for node in self.nodes:
            if names[node.name.casefold()] > 1:
                raise RuleViolationError("Hệ thống này đã có mục “{name}”.", name=node.name)
        # Dòng chảy và tác động được phép cùng nối một cặp, nên kiểm tra riêng từng loại.
        self.causal()
        ids = frozenset(node.id for node in self.nodes)
        flows = (link for link in self.links if link.relation is Relation.FLOW)
        CausalMap(ids, tuple(Link(f.source_id, f.target_id, Effect.SAME) for f in flows))

    def node(self, node_id: str) -> MapNode | None:
        return next((node for node in self.nodes if node.id == node_id), None)

    def causal(self) -> CausalMap:
        """Chỉ gồm mũi tên tác động. Trộn dòng chảy vào sẽ sinh ra vòng lặp không có thật."""
        return CausalMap(
            frozenset(node.id for node in self.nodes),
            tuple(
                Link(link.source_id, link.target_id, EFFECTS[link.relation])
                for link in self.links
                if link.relation in EFFECTS
            ),
        )


@dataclass(frozen=True, slots=True)
class Reading:
    """Những gì đọc được từ bản đồ."""

    loops: tuple[Loop, ...]
    complete: bool
    influence: tuple[Influence, ...]


def read_map(system: SystemMap) -> Reading:
    """Tìm vòng lặp và xếp hạng. Kết quả theo thứ tự tạo mục, không theo mã ngẫu nhiên."""
    order = {node.id: f"{index:02}" for index, node in enumerate(system.nodes)}
    back = {key: id_ for id_, key in order.items()}
    causal = system.causal()
    renamed = CausalMap(
        frozenset(back),
        tuple(Link(order[x.source], order[x.target], x.effect) for x in causal.links),
    )
    found = find_loops(renamed)
    ranked = rank_influence(renamed, found.loops)
    return Reading(
        tuple(Loop(tuple(back[key] for key in loop.nodes), loop.kind) for loop in found.loops),
        found.complete,
        tuple(Influence(back[i.node], i.outgoing, i.loops) for i in ranked),
    )


def turns(system: SystemMap, loop: Loop) -> tuple[tuple[str, bool], ...]:
    """Đi hết một vòng, bắt đầu bằng mục đầu tiên tăng lên: từng mục, và nó tăng hay giảm.

    Mục đầu tiên có mặt lần nữa ở cuối. Lúc đó nó lại tăng thì vòng này củng cố, giảm thì cân bằng.
    """
    effects = {(link.source, link.target): link.effect for link in system.causal().links}
    up, found = True, [(loop.nodes[0], True)]
    for source, target in pairwise((*loop.nodes, loop.nodes[0])):
        up = up == (effects[source, target] is Effect.SAME)
        found.append((target, up))
    return tuple(found)


def clean_name(raw: str) -> str:
    name = clean_title(raw)
    if len(name) > MAX_NAME:
        raise RuleViolationError("Tên mục dài tối đa {n} ký tự.", n=MAX_NAME)
    return name


@dataclass(frozen=True, slots=True)
class Sample:
    title: str
    nodes: Mapping[str, bool]
    links: Sequence[tuple[str, Relation, str, bool]]


_MORE, _LESS, _FLOW = Relation.MORE, Relation.LESS, Relation.FLOW
SAMPLES = {
    "tiet-kiem": Sample(
        "Tiền tiết kiệm (bài 16)",
        {
            "Tiền tiết kiệm": True,
            "Lương": False,
            "Việc làm thêm": False,
            "Tiền thuê nhà": False,
            "Ăn ngoài": False,
            "Nợ thẻ": True,
        },
        (
            ("Lương", _MORE, "Tiền tiết kiệm", False),
            ("Việc làm thêm", _MORE, "Tiền tiết kiệm", False),
            ("Tiền thuê nhà", _LESS, "Tiền tiết kiệm", False),
            ("Ăn ngoài", _LESS, "Tiền tiết kiệm", False),
            ("Ăn ngoài", _MORE, "Nợ thẻ", False),
            ("Nợ thẻ", _LESS, "Tiền tiết kiệm", False),
            ("Tiền tiết kiệm", _LESS, "Nợ thẻ", True),
        ),
    ),
    "tom": Sample(
        "Tom: tăng lương mà vẫn hết tiền (bài 14)",
        {
            "Tiền còn lại cuối tháng": True,
            "Thu nhập": False,
            "Chi tiêu": False,
            "Cảm giác dư dả": False,
        },
        (
            ("Thu nhập", _FLOW, "Tiền còn lại cuối tháng", False),
            ("Thu nhập", _MORE, "Tiền còn lại cuối tháng", False),
            ("Tiền còn lại cuối tháng", _MORE, "Cảm giác dư dả", False),
            ("Cảm giác dư dả", _MORE, "Chi tiêu", True),
            ("Chi tiêu", _LESS, "Tiền còn lại cuối tháng", False),
        ),
    ),
    "anna": Sample(
        "Anna: bận cả ngày mà không xong việc (bài 15)",
        {
            "Dự án chờ duyệt": True,
            "Dự án mới": False,
            "Giờ làm việc": False,
            "Cảm giác đang rảnh": False,
            "Tốc độ khách duyệt": False,
        },
        (
            ("Dự án mới", _FLOW, "Dự án chờ duyệt", False),
            ("Dự án mới", _MORE, "Dự án chờ duyệt", True),
            ("Dự án chờ duyệt", _MORE, "Cảm giác đang rảnh", False),
            ("Cảm giác đang rảnh", _MORE, "Dự án mới", False),
            ("Giờ làm việc", _MORE, "Dự án mới", False),
            ("Tốc độ khách duyệt", _LESS, "Dự án chờ duyệt", False),
        ),
    ),
}
