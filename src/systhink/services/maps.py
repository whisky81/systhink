"""Vẽ và đọc bản đồ hệ thống. Mỗi thao tác là một transaction, giống services/journal.py."""

from dataclasses import dataclass, replace

from systhink.domain.errors import RuleViolationError
from systhink.domain.layout import Scene, lay_out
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


@dataclass(frozen=True, slots=True)
class MapView:
    system: SystemMap
    reading: Reading
    scene: Scene


@dataclass(frozen=True, slots=True)
class Maps:
    store: Store
    ids: IdGenerator

    def view(self, problem_id: str) -> MapView:
        with self.store.transaction() as tx:
            need(tx, Problem, problem_id)
            system = _load(tx, problem_id)
        reading = read_map(system)
        return MapView(system, reading, lay_out(system, reading.loops))

    def add_node(
        self,
        problem_id: str,
        name: str,
        stock: bool = False,
        towards: tuple[Relation, str] | None = None,
    ) -> MapNode:
        """towards nối luôn mục mới vào một mục đã có, trong cùng transaction."""
        node = MapNode(self.ids.new_id(), problem_id, clean_name(name), stock)
        with self.store.transaction() as tx:
            need(tx, Problem, problem_id)
            tx.add(node)
            if towards:
                relation, target_id = towards
                self._connect(tx, problem_id, (node.id, target_id), relation, False)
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
            tx.remove(node)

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
            raise RuleViolationError("Mũi tên phải nối hai mục có trên bản đồ.")
        link = MapLink(self.ids.new_id(), problem_id, *ends, relation, delayed)
        tx.add(link)
        return link

    def remove_link(self, link_id: str) -> None:
        with self.store.transaction() as tx:
            tx.remove(need(tx, MapLink, link_id))

    def use_sample(self, problem_id: str, key: str) -> None:
        if (sample := SAMPLES.get(key)) is None:
            raise NotFoundError("Không có bản đồ mẫu này.")
        with self.store.transaction() as tx:
            need(tx, Problem, problem_id)
            if _load(tx, problem_id) != SystemMap():
                raise RuleViolationError("Chỉ mở được bản đồ mẫu khi bản đồ đang trống.")
            nodes = {
                name: MapNode(self.ids.new_id(), problem_id, name, stock)
                for name, stock in sample.nodes.items()
            }
            for node in nodes.values():
                tx.add(node)
            for source, relation, target, delayed in sample.links:
                ends = (nodes[source].id, nodes[target].id)
                self._connect(tx, problem_id, ends, relation, delayed)


def _load(tx: Transaction, problem_id: str) -> SystemMap:
    """Dựng lại bản đồ cũng là kiểm tra luật. Lỗi ở đây hủy cả transaction."""
    return SystemMap(
        tuple(node for node in tx.all(MapNode) if node.problem_id == problem_id),
        tuple(link for link in tx.all(MapLink) if link.problem_id == problem_id),
    )
