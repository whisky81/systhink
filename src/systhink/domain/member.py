"""Ai được vào app."""

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from systhink.domain.errors import RuleViolationError

MAX_EMAIL = 254
# Chỉ nhận chữ ASCII: chữ Kirin "а" trông y hệt chữ "a" và sẽ thành một người khác.
EMAIL = re.compile(r"[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")


class Standing(StrEnum):
    WAITING = "waiting"  # đã chứng minh email là của mình, chờ chủ app duyệt
    ACTIVE = "active"
    BLOCKED = "blocked"


class SignUp(StrEnum):
    """Email lạ thì xử lý thế nào. Chủ app chọn."""

    CLOSED = "closed"  # chỉ email chủ app thêm
    APPROVAL = "approval"  # ai cũng xin được, chủ app duyệt
    OPEN = "open"  # có mã là vào


@dataclass(frozen=True, slots=True)
class Member:
    """Khóa một người thì giữ dòng này lại, để mở lại là họ gặp lại đúng dữ liệu của mình."""

    id: str
    email: str
    added_at: datetime
    standing: Standing
    # Làm tròn theo giờ, đủ để biết ai còn dùng app.
    seen_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class LoginCode:
    """Một lần xin mã. Chỉ giữ chữ ký của mã, nên đọc trộm database cũng không đăng nhập được."""

    id: str
    email: str
    # Chữ ký của địa chỉ mạng đã xin, đủ để đếm mà không lưu IP của ai.
    source: str
    # Lúc xin thì email này chưa có quyền vào.
    stranger: bool
    signature: str
    sent_at: datetime
    # Số lần gõ sai.
    attempts: int = 0
    used: bool = False


@dataclass(frozen=True, slots=True)
class LoginSession:
    """Một thiết bị đang đăng nhập. Xóa dòng này là thiết bị đó bị đăng xuất."""

    id: str
    person_id: str
    email: str
    signature: str
    device: str
    started_at: datetime
    # Lần cuối thiết bị này mở app, để đếm ai đang ở đây. Lệch tối đa vài chục giây.
    seen_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class OwnerMail:
    """Một lần có người nhắn chủ app. Lời nhắn chỉ nằm trong thư, ở đây giữ đủ để đếm."""

    id: str
    person_id: str
    sent_at: datetime


@dataclass(frozen=True, slots=True)
class Guest:
    """Một trình duyệt chưa đăng nhập đang mở app. Chỉ có chữ ký đổi mỗi ngày, không có địa chỉ
    mạng, nên không dùng để nhận ra ai được."""

    id: str
    source: str
    seen_at: datetime


@dataclass(frozen=True, slots=True)
class SignUpRule:
    """Chỉ có tối đa một dòng."""

    id: str
    mode: SignUp


@dataclass(frozen=True, slots=True)
class Usage:
    """Mọi thứ chủ app biết được về dữ liệu của một người. Chỉ là số, không có chữ nào của họ."""

    items: int = 0
    characters: int = 0


def clean_email(raw: str) -> str:
    email = raw.strip().lower()
    if len(email) > MAX_EMAIL or not EMAIL.fullmatch(email):
        raise RuleViolationError("Địa chỉ email không hợp lệ.")
    return email
