"""Ai được vào app."""

import re
from dataclasses import dataclass
from datetime import datetime

from systhink.domain.errors import RuleViolationError

MAX_EMAIL = 254
# Chỉ nhận chữ ASCII: chữ Kirin "а" trông y hệt chữ "a" và sẽ thành một người khác.
EMAIL = re.compile(r"[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")


@dataclass(frozen=True, slots=True)
class Member:
    """Gỡ một người thì giữ dòng này lại, để thêm lại là họ gặp lại đúng dữ liệu của mình."""

    id: str
    email: str
    added_at: datetime
    removed_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class LoginCode:
    """Một lần xin mã. Chỉ giữ chữ ký của mã, nên đọc trộm database cũng không đăng nhập được."""

    id: str
    email: str
    signature: str
    sent_at: datetime
    attempts: int = 0


def clean_email(raw: str) -> str:
    email = raw.strip().lower()
    if len(email) > MAX_EMAIL or not EMAIL.fullmatch(email):
        raise RuleViolationError("Địa chỉ email không hợp lệ.")
    return email
