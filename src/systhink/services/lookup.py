from systhink.ports import Entity, Transaction


class NotFoundError(LookupError):
    pass


def need[T: Entity](tx: Transaction, kind: type[T], entity_id: str) -> T:
    found = tx.get(kind, entity_id)
    if found is None:
        raise NotFoundError("Không tìm thấy. Có thể nó đã bị xóa.")
    return found
