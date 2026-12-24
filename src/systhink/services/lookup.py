from systhink.domain.errors import SpokenError
from systhink.ports import Entity, Transaction


class NotFoundError(SpokenError, LookupError):
    """Không có, hoặc có nhưng là của người khác. Hai trường hợp trả lời y như nhau."""


def need[T: Entity](tx: Transaction, kind: type[T], entity_id: str) -> T:
    found = tx.get(kind, entity_id)
    if found is None:
        raise NotFoundError("Không tìm thấy. Có thể nó đã bị xóa.")
    return found
