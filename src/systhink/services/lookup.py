from collections.abc import Iterable

from systhink.domain.errors import SpokenError
from systhink.ports import Entity, Reading


class NotFoundError(SpokenError, LookupError):
    """Không có, hoặc có nhưng là của người khác. Hai trường hợp trả lời y như nhau."""


def need[T: Entity](tx: Reading, kind: type[T], entity_id: str) -> T:
    return _there(tx.get(kind, entity_id))


def pick[T: Entity](items: Iterable[T], entity_id: str) -> T:
    """Như need, nhưng tìm trong những thứ đã đọc sẵn."""
    return _there(next((item for item in items if item.id == entity_id), None))


def _there[T](found: T | None) -> T:
    if found is None:
        raise NotFoundError("Không tìm thấy. Có thể nó đã bị xóa.")
    return found
