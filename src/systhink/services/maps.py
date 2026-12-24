"""Vẽ và đọc bản đồ hệ thống. Mỗi thao tác là một transaction, giống services/journal.py."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from systhink.domain.errors import RuleViolationError
from systhink.domain.layout import Scene, lay_out
from systhink.domain.note import Note, Pin
from systhink.domain.problem import Problem
from systhink.domain.system_map import (
    SAMPLES,
    MapLink,
    MapNode,
    Reading,
    Relation,
    SystemMap,
    clean_name,
    read_map,
)
from systhink.ports import IdGenerator, Store, Transaction
from systhink.services.lookup import NotFoundError, need, pick
from systhink.words import say


@dataclass(frozen=True, slots=True)
class Pinned:
    """Một ghi chú đang gắn vào một mục."""

    pin: Pin
    note: Note


@dataclass(frozen=True, slots=True)
class MapView:
    system: SystemMap
    reading: Reading
    scene: Scene
    pinned: tuple[Pinned, ...] = ()

    def notes_on(self, node_id: str) -> tuple[Pinned, ...]:
        """Mới gắn nhất trước."""
        return tuple(item for item in reversed(self.pinned) if item.pin.node_id == node_id)


@dataclass(frozen=True, slots=True)
class SystemCard:
    problem: Problem
    view: MapView


@dataclass(frozen=True, slots=True)
class Place:
    """Chỗ mà một ghi chú đang gắn vào."""

    pin: Pin
    node: MapNode
    problem: Problem


@dataclass(frozen=True, slots=True)
class Maps:
    store: Store
    ids: IdGenerator

    def view(self, problem_id: str) -> MapView:
        data = self.store.everything()
        system = data.map_of(pick(data.problems, problem_id).id)
        ids = {node.id for node in system.nodes}
        notes = {note.id: note for note in data.notes}
        pins = (pin for pin in data.pins if pin.node_id in ids)
        return _read(system, tuple(Pinned(pin, notes[pin.note_id]) for pin in pins))

    def systems(self) -> Sequence[SystemCard]:
        """Mọi hệ thống, mới nhất trước. Vấn đề chưa vẽ gì cũng có, để biết còn chỗ nào trống."""
        data = self.store.everything()
        return [
            SystemCard(problem, _read(data.map_of(problem.id)))
            for problem in reversed(data.problems)
        ]

    def add_node(self, problem_id: str, name: str, stock: bool = False) -> MapNode:
        node = MapNode(self.ids.new_id(), problem_id, clean_name(name), stock)
        with self.store.transaction() as tx:
            need(tx, Problem, problem_id)
            tx.add(node)
            _load(tx, problem_id)
        return node

    def tie(  # noqa: PLR0913
        self,
        problem_id: str,
        name: str,
        relation: Relation,
        other_id: str,
        *,
        outward: bool = False,
        delayed: bool = False,
    ) -> MapNode:
        """Thêm một thứ làm other thay đổi, hoặc với outward là một thứ mà other làm thay đổi.

        Gõ đúng tên một mục đã có thì nối tới chính mục đó. Vòng lặp khép lại theo cách này.
        """
        wanted = clean_name(name)
        with self.store.transaction() as tx:
            need(tx, Problem, problem_id)
            known = {node.name.casefold(): node for node in _load(tx, problem_id).nodes}
            node = known.get(wanted.casefold())
            if node is None:
                node = MapNode(self.ids.new_id(), problem_id, wanted)
                tx.add(node)
            ends = (other_id, node.id) if outward else (node.id, other_id)
            self._connect(tx, problem_id, ends, relation, delayed)
            _load(tx, problem_id)
        return node

    def edit_node(self, node_id: str, name: str, stock: bool) -> MapNode:
        with self.store.transaction() as tx:
            node = replace(need(tx, MapNode, node_id), name=clean_name(name), stock=stock)
            tx.replace(node)
            _load(tx, node.problem_id)
        return node

    def remove_node(self, node_id: str) -> None:
        """Mũi tên không thể trỏ vào chỗ trống, nên bị xóa theo."""
        with self.store.transaction() as tx:
            node = need(tx, MapNode, node_id)
            for link in tx.all(MapLink):
                if node_id in {link.source_id, link.target_id}:
                    tx.remove(link)
            for pin in tx.all(Pin):
                if pin.node_id == node_id:
                    tx.remove(pin)
            tx.remove(node)

    # Gắn ghi chú

    def pin(self, node_id: str, note_id: str) -> Pin:
        """Gắn hai lần thì vẫn chỉ là một."""
        with self.store.transaction() as tx:
            need(tx, MapNode, node_id)
            need(tx, Note, note_id)
            for old in tx.all(Pin):
                if (old.note_id, old.node_id) == (note_id, node_id):
                    return old
            new = Pin(self.ids.new_id(), note_id, node_id)
            tx.add(new)
        return new

    def unpin(self, pin_id: str) -> None:
        with self.store.transaction() as tx:
            tx.remove(need(tx, Pin, pin_id))

    def places_of(self, note_id: str) -> Sequence[Place]:
        data = self.store.everything()
        nodes = {node.id: node for node in data.map_nodes}
        problems = {problem.id: problem for problem in data.problems}
        pins = (pin for pin in data.pins if pin.note_id == note_id)
        return [Place(pin, node := nodes[pin.node_id], problems[node.problem_id]) for pin in pins]

    def items(self) -> Sequence[tuple[Problem, Sequence[MapNode]]]:
        """Mọi mục của mọi hệ thống, để chọn chỗ gắn một ghi chú."""
        data = self.store.everything()
        found = [(problem, data.map_of(problem.id).nodes) for problem in reversed(data.problems)]
        return [(problem, mine) for problem, mine in found if mine]

    def add_link(
        self,
        problem_id: str,
        source_id: str,
        target_id: str,
        relation: Relation,
        delayed: bool = False,
    ) -> MapLink:
        with self.store.transaction() as tx:
            need(tx, Problem, problem_id)
            link = self._connect(tx, problem_id, (source_id, target_id), relation, delayed)
            _load(tx, problem_id)
        return link

    def _connect(
        self,
        tx: Transaction,
        problem_id: str,
        ends: tuple[str, str],
        relation: Relation,
        delayed: bool,
    ) -> MapLink:
        if any(need(tx, MapNode, end).problem_id != problem_id for end in ends):
            raise RuleViolationError("Mũi tên phải nối hai mục có trong hệ thống này.")
        link = MapLink(self.ids.new_id(), problem_id, *ends, relation, delayed)
        tx.add(link)
        return link

    def remove_link(self, link_id: str) -> None:
        with self.store.transaction() as tx:
            tx.remove(need(tx, MapLink, link_id))

    def use_sample(self, problem_id: str, key: str) -> None:
        if (sample := SAMPLES.get(key)) is None:
            raise NotFoundError("Không có hệ thống mẫu này.")
        with self.store.transaction() as tx:
            need(tx, Problem, problem_id)
            if _load(tx, problem_id) != SystemMap():
                raise RuleViolationError("Chỉ mở được mẫu khi hệ thống đang trống.")
            nodes = {
                name: MapNode(self.ids.new_id(), problem_id, say(name), stock)
                for name, stock in sample.nodes.items()
            }
            for node in nodes.values():
                tx.add(node)
            for source, relation, target, delayed in sample.links:
                ends = (nodes[source].id, nodes[target].id)
                self._connect(tx, problem_id, ends, relation, delayed)


def _read(system: SystemMap, pinned: tuple[Pinned, ...] = ()) -> MapView:
    reading = read_map(system)
    return MapView(system, reading, lay_out(system, reading.loops), pinned)


def _load(tx: Transaction, problem_id: str) -> SystemMap:
    """Dựng lại bản đồ cũng là kiểm tra luật. Lỗi ở đây hủy cả transaction."""
    return SystemMap(
        tuple(node for node in tx.all(MapNode) if node.problem_id == problem_id),
        tuple(link for link in tx.all(MapLink) if link.problem_id == problem_id),
    )
