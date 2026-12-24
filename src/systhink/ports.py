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


class Transaction(Protocol):
    def add(self, entity: Entity) -> None: ...

    def replace(self, entity: Entity) -> None: ...

    def remove(self, entity: Entity) -> None: ...

    def get[T: Entity](self, kind: type[T], entity_id: str) -> T | None: ...

    def all[T: Entity](self, kind: type[T]) -> Sequence[T]:
        """Theo thứ tự được thêm vào."""
        ...

    def wipe(self) -> None:
        """Xóa mọi thứ người này đã viết. Không lấy lại được."""
        ...


class Store(Protocol):
    def transaction(self) -> AbstractContextManager[Transaction]:
        """Chỉ thấy dữ liệu của một người.

        Các luật đọc rồi mới ghi, nên không ai khác được ghi xen vào giữa.
        """
        ...

    def reading(self) -> AbstractContextManager[Transaction]:
        """Chỉ đọc, không phải đợi ai đang ghi."""
        ...


class Census(Protocol):
    def usage(self) -> Mapping[str, Usage]:
        """Đếm dữ liệu của từng người, theo user_id. Không bao giờ trả về nội dung."""
        ...
