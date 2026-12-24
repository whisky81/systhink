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
from systhink.services.lookup import NotFoundError, need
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
        with self.store.transaction() as tx:
            need(tx, Problem, problem_id)
            system = _load(tx, problem_id)
            ids = {node.id for node in system.nodes}
            pins = [pin for pin in tx.all(Pin) if pin.node_id in ids]
            notes = {note.id: note for note in tx.all(Note)} if pins else {}
        return _read(system, tuple(Pinned(pin, notes[pin.note_id]) for pin in pins))

    def systems(self) -> Sequence[SystemCard]:
        """Mọi hệ thống, mới nhất trước. Vấn đề chưa vẽ gì cũng có, để biết còn chỗ nào trống."""
        with self.store.transaction() as tx:
            problems = tx.all(Problem)
            nodes, links = tx.all(MapNode), tx.all(MapLink)
        return [
            SystemCard(
                problem,
                _read(
                    SystemMap(
                        tuple(node for node in nodes if node.problem_id == problem.id),
                        tuple(link for link in links if link.problem_id == problem.id),
                    )
                ),
            )
            for problem in reversed(problems)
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
        with self.store.transaction() as tx:
            pins = [pin for pin in tx.all(Pin) if pin.note_id == note_id]
            nodes = {node.id: node for node in tx.all(MapNode)} if pins else {}
            problems = {problem.id: problem for problem in tx.all(Problem)} if pins else {}
        return [Place(pin, node := nodes[pin.node_id], problems[node.problem_id]) for pin in pins]

    def items(self) -> Sequence[tuple[Problem, Sequence[MapNode]]]:
        """Mọi mục của mọi hệ thống, để chọn chỗ gắn một ghi chú."""
        with self.store.transaction() as tx:
            problems, nodes = tx.all(Problem), tx.all(MapNode)
        found = [(p, [n for n in nodes if n.problem_id == p.id]) for p in reversed(problems)]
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
