"""Đăng nhập bằng mã gửi qua email, và quyền của chủ app.

Phiên đăng nhập là một chuỗi có chữ ký, server không lưu. Chữ ký tính cả email và lúc được thêm,
nên gỡ một người là mọi phiên của họ hết hiệu lực ngay ở request kế tiếp.
"""

import hashlib
import hmac
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from systhink.domain.errors import RuleViolationError
from systhink.domain.member import LoginCode, Member, clean_email
from systhink.ports import Clock, IdGenerator, Mailer, Store, Transaction

SESSION = timedelta(days=30)
CODE_LIFE = timedelta(minutes=10)
MAX_ATTEMPTS = 5
WINDOW = timedelta(hours=1)
MAX_CODES = 5
MIN_SECRET = 32
# Phạm vi dữ liệu của chủ app. Cũng là phạm vi khi chạy trên máy cá nhân, không đăng nhập.
OWNER = "owner"
# Phạm vi riêng của danh sách người dùng, không trùng với phạm vi của ai.
ACCOUNTS = "accounts"


class NotAllowedError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Person:
    user_id: str
    email: str
    since: str = ""

    @property
    def is_owner(self) -> bool:
        return self.user_id == OWNER


@dataclass(frozen=True, slots=True)
class Access:
    # Kho dữ liệu nằm trong phạm vi ACCOUNTS.
    store: Store
    clock: Clock
    ids: IdGenerator
    mailer: Mailer
    new_code: Callable[[], str]
    owner_email: str
    secret: str

    def __post_init__(self) -> None:
        if len(self.secret) < MIN_SECRET:
            raise ValueError(f"SYSTHINK_SECRET phải dài ít nhất {MIN_SECRET} ký tự.")
        if clean_email(self.owner_email) != self.owner_email:
            raise ValueError("SYSTHINK_OWNER_EMAIL phải viết thường và không có khoảng trắng.")

    # Đăng nhập

    def request_code(self, raw_email: str) -> str:
        """Trả về mã số của lần xin. Email lạ cũng nhận được một cái, để không lộ ai có quyền."""
        email = clean_email(raw_email)
        request_id, code, now = self.ids.new_id(), self.new_code(), self.clock.now()
        with self.store.transaction() as tx:
            recent = []
            for old in tx.all(LoginCode):
                if now - old.sent_at >= WINDOW:
                    tx.remove(old)
                elif old.email == email:
                    recent.append(old)
            if self._find(tx, email) is None or len(recent) >= MAX_CODES:
                return request_id
            tx.add(LoginCode(request_id, email, self._sign("code", request_id, code), now))
        self.mailer.send_code(email, code)
        return request_id

    def sign_in(self, request_id: str, code: str) -> str | None:
        """Trả về phiên mới, hoặc None nếu mã sai, đã dùng, quá hạn hoặc thử quá nhiều lần."""
        now = self.clock.now()
        with self.store.transaction() as tx:
            asked = tx.get(LoginCode, request_id)
            if (
                asked is None
                or now - asked.sent_at >= CODE_LIFE
                or asked.attempts >= MAX_ATTEMPTS
                or not _same(asked.signature, self._sign("code", request_id, code.strip()))
            ):
                if asked is not None:
                    tx.replace(replace(asked, attempts=asked.attempts + 1))
                return None
            # Đánh dấu đã dùng thay vì xóa, để nó vẫn được tính vào số mã đã gửi trong giờ.
            tx.replace(replace(asked, attempts=MAX_ATTEMPTS))
            person = self._find(tx, asked.email)
        return None if person is None else self.session_for(person)

    def session_for(self, person: Person) -> str:
        expires = str(int((self.clock.now() + SESSION).timestamp()))
        return f"{person.user_id}.{expires}.{self._sign_session(person, expires)}"

    def person_of(self, session: str) -> Person | None:
        user_id, _, rest = session.partition(".")
        expires, _, signature = rest.partition(".")
        if user_id == OWNER:
            person: Person | None = Person(OWNER, self.owner_email)
        else:
            with self.store.transaction() as tx:
                person = _as_person(tx.get(Member, user_id))
        if person is None or not _same(signature, self._sign_session(person, expires)):
            return None
        # Chỉ đọc thời hạn sau khi biết chính app đã viết ra nó.
        fresh = self.clock.now() < datetime.fromtimestamp(int(expires), UTC)
        return person if fresh else None

    # Chỉ chủ app

    def members(self, actor: Person) -> Sequence[Member]:
        _need_owner(actor)
        with self.store.transaction() as tx:
            return [member for member in tx.all(Member) if member.removed_at is None]

    def add_member(self, actor: Person, raw_email: str) -> None:
        _need_owner(actor)
        email = clean_email(raw_email)
        if email == self.owner_email:
            raise RuleViolationError("Email này là chủ app, luôn vào được.")
        now = self.clock.now()
        with self.store.transaction() as tx:
            known = next((m for m in tx.all(Member) if m.email == email), None)
            if known is None:
                tx.add(Member(self.ids.new_id(), email, now))
            elif known.removed_at is None:
                raise RuleViolationError("Email này đã có trong danh sách.")
            else:
                tx.replace(replace(known, added_at=now, removed_at=None))

    def remove_member(self, actor: Person, member_id: str) -> None:
        """Chặn đăng nhập. Dữ liệu của họ vẫn còn, và chủ app không xem được qua app."""
        _need_owner(actor)
        with self.store.transaction() as tx:
            member = tx.get(Member, member_id)
            if member is not None and member.removed_at is None:
                tx.replace(replace(member, removed_at=self.clock.now()))

    def _find(self, tx: Transaction, email: str) -> Person | None:
        if email == self.owner_email:
            return Person(OWNER, email)
        return next((p for m in tx.all(Member) if m.email == email and (p := _as_person(m))), None)

    def _sign_session(self, person: Person, expires: str) -> str:
        return self._sign("session", person.user_id, person.email, person.since, expires)

    def _sign(self, *parts: str) -> str:
        # Không phần nào do app viết ra chứa dấu xuống dòng, nên hai bộ khác nhau ra hai chuỗi khác.
        message = "\n".join(parts).encode("utf-8", "surrogatepass")
        return hmac.new(self.secret.encode(), message, hashlib.sha256).hexdigest()


def _as_person(member: Member | None) -> Person | None:
    if member is None or member.removed_at is not None:
        return None
    return Person(member.id, member.email, member.added_at.isoformat())


def _same(given: str, expected: str) -> bool:
    return hmac.compare_digest(given.encode("utf-8", "surrogatepass"), expected.encode())


def _need_owner(actor: Person) -> None:
    if not actor.is_owner:
        raise NotAllowedError
