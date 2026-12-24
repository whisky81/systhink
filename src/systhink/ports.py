"""Những thứ phần lõi cần từ bên ngoài. Test thay bằng bản giả có kết quả cố định."""

from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol

from systhink.domain.errors import SpokenError
from systhink.domain.intervention import CheckIn, Intervention
from systhink.domain.member import (
    Guest,
    LoginCode,
    LoginSession,
    Member,
    OwnerMail,
    SignUpRule,
    Usage,
)
from systhink.domain.note import Note, Pin
from systhink.domain.pattern import Event
from systhink.domain.problem import Problem
from systhink.domain.quick_fix import QuickFixUse
from systhink.domain.snapshot import Snapshot
from systhink.domain.system_map import MapLink, MapNode

type Entity = (
    Problem
    | Event
    | Intervention
    | CheckIn
    | QuickFixUse
    | Note
    | MapNode
    | MapLink
    | Pin
    | Member
    | LoginCode
    | LoginSession
    | SignUpRule
    | OwnerMail
    | Guest
)


class Clock(Protocol):
    def now(self) -> datetime: ...


class IdGenerator(Protocol):
    def new_id(self) -> str: ...


class MailError(SpokenError):
    pass


class Mailer(Protocol):
    def send(self, email: str, subject: str, text: str, reply_to: str = "") -> None:
        """Chỉ trả về khi thư đã được nhận để gửi. Hỏng thì ném MailError."""
        ...


class Reading(Protocol):
    def get[T: Entity](self, kind: type[T], entity_id: str) -> T | None: ...

    def all[T: Entity](self, kind: type[T]) -> Sequence[T]:
        """Theo thứ tự được thêm vào."""
        ...


class Transaction(Reading, Protocol):
    def add(self, entity: Entity) -> None: ...

    def replace(self, entity: Entity) -> None: ...

    def remove(self, entity: Entity) -> None: ...

    def wipe(self) -> None:
        """Xóa mọi thứ người này đã viết. Không lấy lại được."""
        ...


class Store(Reading, Protocol):
    """Chỉ thấy dữ liệu của một người.

    Database có thể ở rất xa, nên thứ đáng đếm là số lượt hỏi. Trừ transaction, mỗi lời gọi ở đây
    là đúng một lượt, và không phải đợi ai đang ghi.
    """

    def transaction(self) -> AbstractContextManager[Transaction]:
        """Các luật đọc rồi mới ghi, nên không ai khác được ghi xen vào giữa."""
        ...

    def follow[A: Entity, B: Entity](
        self, kind: type[A], entity_id: str, field: str, other: type[B]
    ) -> tuple[A | None, B | None]:
        """Một thứ, kèm thứ mà cột field của nó trỏ tới."""
        ...

    def touch(self, kind: type[Entity], entity_id: str, seen_at: datetime) -> None:
        """Ghi lại lúc vừa thấy. Không đọc lại dòng đó: nếu nó vừa bị xóa thì không có gì xảy ra."""
        ...

    def everything(self) -> Snapshot:
        """Mọi thứ người này đã viết."""
        ...

    def page(self) -> AbstractContextManager[None]:
        """Trong lúc dựng một trang thì chỉ hỏi everything một lần, miễn là chưa ghi thêm gì."""
        ...


class Census(Protocol):
    def usage(self) -> Mapping[str, Usage]:
        """Đếm dữ liệu của từng người, theo user_id. Không bao giờ trả về nội dung."""
        ...
