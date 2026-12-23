"""Những thứ phần lõi cần từ bên ngoài. Test thay bằng bản giả có kết quả cố định."""

from collections.abc import Sequence
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol

from systhink.domain.intervention import CheckIn, Intervention
from systhink.domain.note import Note
from systhink.domain.pattern import Event
from systhink.domain.problem import Problem
from systhink.domain.quick_fix import QuickFixUse
from systhink.domain.system_map import MapLink, MapNode

type Entity = Problem | Event | Intervention | CheckIn | QuickFixUse | Note | MapNode | MapLink


class Clock(Protocol):
    def now(self) -> datetime: ...


class IdGenerator(Protocol):
    def new_id(self) -> str: ...


class Transaction(Protocol):
    def add(self, entity: Entity) -> None: ...

    def replace(self, entity: Entity) -> None: ...

    def remove(self, entity: Entity) -> None: ...

    def get[T: Entity](self, kind: type[T], entity_id: str) -> T | None: ...

    def all[T: Entity](self, kind: type[T]) -> Sequence[T]:
        """Theo thứ tự được thêm vào."""
        ...


class Store(Protocol):
    def transaction(self) -> AbstractContextManager[Transaction]:
        """Các luật đọc rồi mới ghi, nên không ai khác được ghi xen vào giữa."""
        ...
