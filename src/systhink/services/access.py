"""Đăng ký và đăng nhập bằng mã gửi qua email, và quyền của chủ app.

Đăng ký và đăng nhập là một: nhập đúng mã là đã chứng minh hộp thư đó của mình, và vào được ngay.
Chủ app có thể đổi sang duyệt từng người, hoặc không nhận người mới.

Mỗi phiên là một dòng trong database, nên đăng xuất hay khóa một người có tác dụng ngay ở request
kế tiếp. Database chỉ giữ chữ ký của mã và của phiên. Đọc trộm nó cũng không đăng nhập được.
"""

import hashlib
import hmac
from collections import Counter
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from systhink.domain.errors import RuleViolationError
from systhink.domain.language import WORLD
from systhink.domain.member import (
    Guest,
    LoginCode,
    LoginSession,
    Member,
    OwnerMail,
    SignUp,
    SignUpRule,
    Standing,
    Usage,
    clean_email,
)
from systhink.domain.text import clean_text
from systhink.ports import Census, Clock, IdGenerator, Mailer, MailError, Store, Transaction
from systhink.words import language, say, speaking

SESSION = timedelta(days=30)
MAX_SESSIONS = 20
CODE_LIFE = timedelta(minutes=10)
MAX_ATTEMPTS = 5
MIN_SECRET = 32

HOUR, DAY, WEEK = timedelta(hours=1), timedelta(days=1), timedelta(days=7)
# Số thư mỗi giờ. Đếm theo cặp email và mạng trước, để người khác khó làm bạn hết lượt.
MAX_PER_PAIR = 5
MAX_PER_EMAIL = 15
MAX_PER_SOURCE = 20
# Gmail thường gửi được khoảng 500 thư mỗi ngày. Người lạ chỉ được dùng một phần nhỏ,
# nên họ không thể làm người đã có tài khoản mất đường đăng nhập.
MAX_STRANGERS_A_DAY = 60
MAX_STRANGERS_PER_SOURCE = 10
MAX_WAITING = 200
# Nhắn chủ app cũng tốn hạn mức Gmail đó.
MAX_MAILS_PER_PERSON = 3
MAX_MAILS_A_DAY = 30
MAX_MESSAGE = 2_000
# Người thật gõ nhầm mã vài lần là cùng. Tới mức này trong 24 giờ là có người đang dò.
MANY_WRONG_CODES = 25
# Tên người gửi của thư do app tự viết cho chủ app.
WATCH = "watch"

# Trình duyệt đang mở app báo lại mỗi 30 giây (static/presence.js). Lỡ một nhịp vẫn tính là còn.
ONLINE = timedelta(seconds=75)
# Không ghi database ở mọi request.
MARK_EVERY = timedelta(seconds=20)
# Ai cũng giả làm khách được. Đếm sai một chút thì được, làm đầy database thì không.
MAX_GUESTS = 500
MAX_GUESTS_PER_SOURCE = 10

# Phạm vi dữ liệu của chủ app. Cũng là phạm vi khi chạy trên máy cá nhân, không đăng nhập.
OWNER = "owner"
# Phạm vi riêng của danh sách người dùng, không trùng với phạm vi của ai.
ACCOUNTS = "accounts"
# Khách ở riêng một phạm vi, nên khách đông tới đâu cũng không giữ chỗ của người đang đăng nhập.
GUESTS = "guests"
RULE = "sign-up"


class NotAllowedError(Exception):
    pass


class WaitingError(Exception):
    """Mã đúng, nhưng chủ app chưa duyệt người này."""


@dataclass(frozen=True, slots=True)
class Person:
    user_id: str
    email: str
    session_id: str = ""

    @property
    def is_owner(self) -> bool:
        return self.user_id == OWNER


@dataclass(frozen=True, slots=True)
class Row:
    member: Member
    devices: int
    usage: Usage


@dataclass(frozen=True, slots=True)
class Overview:
    """Trang quản trị. Ở đây không có và không được có nội dung của ai."""

    rows: Sequence[Row]
    mine: Usage
    seen_this_week: int
    codes_today: int
    strangers_today: int
    wrong_codes_today: int
    mode: SignUp

    def having(self, standing: Standing) -> Sequence[Row]:
        return [row for row in self.rows if row.member.standing is standing]

    @property
    def total(self) -> Usage:
        everyone = [self.mine, *(row.usage for row in self.rows)]
        return Usage(sum(u.items for u in everyone), sum(u.characters for u in everyone))


@dataclass(frozen=True, slots=True)
class Online:
    email: str
    devices: int
    is_owner: bool


@dataclass(frozen=True, slots=True)
class Access:
    # Kho dữ liệu nằm trong phạm vi ACCOUNTS, và phạm vi GUESTS.
    store: Store
    guests: Store
    census: Census
    clock: Clock
    ids: IdGenerator
    mailer: Mailer
    new_code: Callable[[], str]
    new_token: Callable[[], str]
    owner_email: str
    secret: str

    def __post_init__(self) -> None:
        if len(self.secret) < MIN_SECRET:
            raise ValueError(f"SYSTHINK_SECRET phải dài ít nhất {MIN_SECRET} ký tự.")
        if clean_email(self.owner_email) != self.owner_email:
            raise ValueError("SYSTHINK_OWNER_EMAIL phải viết thường và không có khoảng trắng.")

    # Đăng ký và đăng nhập

    def request_code(self, raw_email: str, source: str = "") -> str:
        """Trả về mã số của lần xin.

        Không gửi thư thì vẫn trả về như thường, để không lộ ai có tài khoản và ai bị khóa.
        """
        email = clean_email(raw_email)
        request_id, code, now = self.ids.new_id(), self.new_code(), self.clock.now()
        source = self._sign("source", source)
        with self.store.transaction() as tx:
            recent = []
            for old in tx.all(LoginCode):
                if now - old.sent_at >= DAY:
                    tx.remove(old)
                else:
                    recent.append(old)
            member = _member(tx, email)
            stranger = email != self.owner_email and not _active(member)
            if (stranger and not _may_ask(tx, member)) or _too_many(
                recent, email, source, now, stranger=stranger
            ):
                return request_id
            signature = self._sign("code", request_id, code)
            tx.add(LoginCode(request_id, email, source, stranger, signature, now))
        self.mailer.send(
            email,
            # Không để mã trong tiêu đề: tiêu đề hiện trên màn hình khóa của điện thoại.
            say("Mã đăng nhập systhink"),
            "\n".join(
                (
                    say("Mã đăng nhập của bạn là: {code}", code=code),
                    "",
                    say("Mã dùng được một lần, trong 10 phút, trên đúng trình duyệt đã xin mã."),
                    say(
                        "Nếu bạn không xin mã này thì bỏ qua thư. Đừng gửi mã cho ai, kể cả "
                        "người nói là quản trị viên."
                    ),
                    "",
                )
            ),
        )
        return request_id

    def sign_in(self, request_id: str, code: str, device: str = "") -> str | None:
        """Trả về phiên mới, hoặc None nếu mã sai, đã dùng, quá hạn hoặc thử quá nhiều lần."""
        now, member, newcomer = self.clock.now(), None, False
        with self.store.transaction() as tx:
            asked = tx.get(LoginCode, request_id)
            if (
                asked is None
                or asked.used
                or asked.attempts >= MAX_ATTEMPTS
                or now - asked.sent_at >= CODE_LIFE
            ):
                return None
            if not _same(asked.signature, self._sign("code", request_id, code.strip())):
                tx.replace(replace(asked, attempts=asked.attempts + 1))
            else:
                # Đánh dấu đã dùng thay vì xóa, để nó vẫn được tính vào số mã đã gửi.
                tx.replace(replace(asked, used=True))
                if asked.email == self.owner_email:
                    return self._open(tx, OWNER, asked.email, device)
                member = _member(tx, asked.email)
                if member is None:
                    member, newcomer = self._register(tx, asked.email), True
                elif member.standing is Standing.WAITING and _mode(tx) is SignUp.OPEN:
                    member = replace(member, standing=Standing.ACTIVE)
                    tx.replace(member)
                if _active(member):
                    return self._open(tx, member.id, member.email, device)
        if member is None:
            self._watch_wrong_codes(now)
            return None
        if member.standing is Standing.BLOCKED:
            return None
        if newcomer:
            # Thư báo hỏng thì người mới vẫn nằm trong danh sách chờ.
            with suppress(MailError):
                self._tell_owner(
                    "Có người xin vào systhink",
                    f"{member.email} vừa xác nhận email và đang chờ bạn duyệt.\n"
                    "Mở trang Quản trị để duyệt hoặc từ chối.\n",
                )
        raise WaitingError

    def _watch_wrong_codes(self, now: datetime) -> None:
        """Nhật ký chỉ có ích khi có người đọc, nên app tự báo. Mỗi ngày tối đa một thư."""
        with self.store.transaction() as tx:
            wrong = sum(code.attempts for code in tx.all(LoginCode) if now - code.sent_at < DAY)
            told = any(mail.person_id == WATCH for mail in _mails_today(tx, now))
            if wrong < MANY_WRONG_CODES or told:
                return
            tx.add(OwnerMail(self.ids.new_id(), WATCH, now))
        with suppress(MailError):
            self._tell_owner(
                "systhink: nhiều lần gõ sai mã đăng nhập",
                f"Trong 24 giờ qua có {wrong} lần gõ sai mã đăng nhập. Có thể ai đó đang dò mã.\n\n"
                f"Họ khó mà đoán trúng: mã có 8 chữ số, sai {MAX_ATTEMPTS} lần là hỏng, và chỉ "
                "dùng được trong 10 phút. Bạn chưa cần làm gì.\n\n"
                "Nếu ngày nào cũng có thư này, hãy mở trang Quản trị và đổi mục người lạ đăng ký "
                "sang chờ duyệt.\n",
            )

    def _register(self, tx: Transaction, email: str) -> Member:
        mode = _mode(tx)
        # Chủ app đóng đăng ký trong lúc người này đang mở hộp thư thì coi như chờ duyệt.
        standing = Standing.ACTIVE if mode is SignUp.OPEN else Standing.WAITING
        member = Member(self.ids.new_id(), email, self.clock.now(), standing)
        tx.add(member)
        return member

    # Phiên

    def _open(self, tx: Transaction, person_id: str, email: str, device: str) -> str:
        now, mine = self.clock.now(), []
        for old in tx.all(LoginSession):
            if now - old.started_at >= SESSION:
                tx.remove(old)
            elif old.person_id == person_id:
                mine.append(old)
        for extra in mine[: len(mine) + 1 - MAX_SESSIONS]:
            tx.remove(extra)
        session_id, token = self.ids.new_id(), self.new_token()
        signature = self._sign("session", session_id, token)
        tx.add(LoginSession(session_id, person_id, email, signature, device, now))
        return f"{session_id}.{token}"

    def person_of(self, session: str) -> Person | None:
        session_id, _, token = session.partition(".")
        if not token:
            # Khách không có phiên. Không hỏi database thì bài học vẫn mở được cả khi database nghỉ.
            return None
        with self.store.reading() as tx:
            found = tx.get(LoginSession, session_id)
            if (
                found is None
                or not _same(found.signature, self._sign("session", session_id, token))
                or self.clock.now() - found.started_at >= SESSION
            ):
                return None
            member = None if found.person_id == OWNER else tx.get(Member, found.person_id)
        # Đổi SYSTHINK_OWNER_EMAIL là phiên của chủ cũ hết hiệu lực.
        still_owner = found.person_id == OWNER and found.email == self.owner_email
        if not (still_owner or _active(member)):
            return None
        self._mark_seen(found)
        return Person(found.person_id, found.email, session_id)

    def _mark_seen(self, session: LoginSession) -> None:
        now = self.clock.now()
        if session.seen_at is not None and now - session.seen_at < MARK_EVERY:
            return
        hour = now.replace(minute=0, second=0, microsecond=0)
        with self.store.transaction() as tx:
            # Đọc lại cả hai: phiên có thể vừa bị đăng xuất, và người này vừa bị khóa.
            if latest := tx.get(LoginSession, session.id):
                tx.replace(replace(latest, seen_at=now))
            member = tx.get(Member, session.person_id)
            if member is not None and member.seen_at != hour:
                tx.replace(replace(member, seen_at=hour))

    def sessions(self, person: Person) -> Sequence[LoginSession]:
        """Mới nhất trước."""
        with self.store.reading() as tx:
            mine = [s for s in tx.all(LoginSession) if s.person_id == person.user_id]
        return [s for s in reversed(mine) if self.clock.now() - s.started_at < SESSION]

    def end_session(self, person: Person, session_id: str) -> None:
        with self.store.transaction() as tx:
            found = tx.get(LoginSession, session_id)
            # Mã phiên của người khác thì im lặng bỏ qua, giống như không có.
            if found is not None and found.person_id == person.user_id:
                tx.remove(found)

    def end_all_sessions(self, person: Person) -> None:
        with self.store.transaction() as tx:
            _end_all(tx, person.user_id)

    def leave(self, person: Person, typed_email: str, wipe: Callable[[], None]) -> None:
        """Xóa hẳn một tài khoản. wipe xóa dữ liệu của người đang đăng nhập."""
        if person.is_owner:
            raise RuleViolationError("Chủ app không tự xóa tài khoản được.")
        if clean_email(typed_email) != person.email:
            raise RuleViolationError("Email gõ vào chưa khớp với tài khoản này.")
        # Đóng mọi thiết bị trước, để không máy nào ghi thêm sau khi đã xóa. Bỏ tên khỏi danh sách
        # sau cùng: lỡ hỏng giữa chừng thì họ vẫn đăng nhập lại và xóa tiếp được.
        self.end_all_sessions(person)
        wipe()
        with self.store.transaction() as tx:
            if member := tx.get(Member, person.user_id):
                tx.remove(member)

    def write_owner(self, person: Person, raw_text: str) -> None:
        """Người dùng không thấy địa chỉ của chủ app. Chủ app bấm trả lời là tới người dùng."""
        text, now = clean_text(raw_text), self.clock.now()
        if not text or len(text) > MAX_MESSAGE:
            raise RuleViolationError("Lời nhắn cần có chữ và dài tối đa {n} ký tự.", n=MAX_MESSAGE)
        with self.store.transaction() as tx:
            today = _mails_today(tx, now)
            mine = sum(old.person_id == person.user_id for old in today)
            if mine >= MAX_MAILS_PER_PERSON or len(today) >= MAX_MAILS_A_DAY:
                raise RuleViolationError("Hôm nay đã hết lượt nhắn. Hãy thử lại vào ngày mai.")
            tx.add(OwnerMail(self.ids.new_id(), person.user_id, now))
        self._tell_owner(
            "Người dùng systhink nhắn bạn",
            f"{person.email} viết:\n\n{text}\n\n"
            "Bấm trả lời là thư tới thẳng người này, và họ sẽ thấy địa chỉ của bạn.\n",
            reply_to=person.email,
        )

    def _tell_owner(self, subject: str, text: str, reply_to: str = "") -> None:
        """Luôn bằng tiếng Việt. Dịch theo người gửi thì chủ app nhận thư mình không đọc được."""
        self.mailer.send(self.owner_email, subject, text, reply_to)

    # Khách

    def guest_here(self, network: str, agent: str) -> None:
        """Ghi nhận một khách đang mở app, không cần cookie và không giữ địa chỉ mạng của họ."""
        now = self.clock.now()
        day = now.date().isoformat()
        source = self._sign("guest-source", day, network)
        guest = Guest(self._sign("guest", day, network, agent)[:32], source, now)
        with self.guests.reading() as tx:
            known = tx.get(Guest, guest.id)
        if known is not None and now - known.seen_at < MARK_EVERY:
            return
        with self.guests.transaction() as tx:
            here = []
            for old in tx.all(Guest):
                if now - old.seen_at >= ONLINE:
                    tx.remove(old)
                else:
                    here.append(old)
            if any(old.id == guest.id for old in here):
                tx.replace(guest)
            elif (
                len(here) < MAX_GUESTS
                and sum(old.source == source for old in here) < MAX_GUESTS_PER_SOURCE
            ):
                tx.add(guest)

    # Chỉ chủ app

    def guests_online(self, actor: Person) -> int:
        _need_owner(actor)
        now = self.clock.now()
        with self.guests.reading() as tx:
            return sum(now - guest.seen_at < ONLINE for guest in tx.all(Guest))

    def online(self, actor: Person) -> Sequence[Online]:
        """Ai đang mở app. Không đụng tới dữ liệu của họ."""
        _need_owner(actor)
        now = self.clock.now()
        with self.store.reading() as tx:
            here = [s for s in tx.all(LoginSession) if s.seen_at and now - s.seen_at < ONLINE]
        devices = Counter((s.email, s.person_id == OWNER) for s in here)
        return [Online(email, count, mine) for (email, mine), count in devices.items()]

    def overview(self, actor: Person) -> Overview:
        _need_owner(actor)
        now, usage = self.clock.now(), self.census.usage()
        with self.store.reading() as tx:
            members, mode = tx.all(Member), _mode(tx)
            sessions = [s for s in tx.all(LoginSession) if now - s.started_at < SESSION]
            codes = [code for code in tx.all(LoginCode) if now - code.sent_at < DAY]
        devices = Counter(session.person_id for session in sessions)
        return Overview(
            rows=[Row(m, devices[m.id], usage.get(m.id, Usage())) for m in members],
            mine=usage.get(OWNER, Usage()),
            seen_this_week=sum(m.seen_at is not None and now - m.seen_at < WEEK for m in members),
            codes_today=len(codes),
            strangers_today=sum(code.stranger for code in codes),
            wrong_codes_today=sum(code.attempts for code in codes),
            mode=mode,
        )

    def set_sign_up(self, actor: Person, mode: SignUp) -> None:
        _need_owner(actor)
        with self.store.transaction() as tx:
            save = tx.add if tx.get(SignUpRule, RULE) is None else tx.replace
            save(SignUpRule(RULE, mode))

    def add_member(self, actor: Person, raw_email: str) -> None:
        _need_owner(actor)
        email = clean_email(raw_email)
        if email == self.owner_email:
            raise RuleViolationError("Email này là chủ app, luôn vào được.")
        with self.store.transaction() as tx:
            known = _member(tx, email)
            if known is None:
                tx.add(Member(self.ids.new_id(), email, self.clock.now(), Standing.ACTIVE))
            elif _active(known):
                raise RuleViolationError("Email này đã có trong danh sách.")
            else:
                tx.replace(replace(known, standing=Standing.ACTIVE))

    def approve(self, actor: Person, member_id: str) -> None:
        """Duyệt người đang chờ, hoặc mở khóa. Họ được báo qua email."""
        _need_owner(actor)
        with self.store.transaction() as tx:
            member = tx.get(Member, member_id)
            if member is None or _active(member):
                return
            tx.replace(replace(member, standing=Standing.ACTIVE))
        with suppress(MailError):
            # Không biết người này đọc tiếng gì, nên viết bằng tiếng của chủ app rồi tới tiếng Anh.
            letters = []
            for code in dict.fromkeys((language(), WORLD)):
                with speaking(code):
                    letters.append(
                        say(
                            "Chủ app đã duyệt email này. Mở lại trang đăng nhập và xin một mã mới "
                            "là vào được."
                        )
                    )
            subject = say("Bạn vào được systhink rồi")
            self.mailer.send(member.email, subject, "\n\n".join([*letters, ""]))

    def block(self, actor: Person, member_id: str) -> None:
        """Từ chối hoặc khóa. Dữ liệu của họ vẫn còn, và chủ app không xem được qua app."""
        _need_owner(actor)
        with self.store.transaction() as tx:
            member = tx.get(Member, member_id)
            if member is not None:
                tx.replace(replace(member, standing=Standing.BLOCKED))
                _end_all(tx, member.id)

    def _sign(self, *parts: str) -> str:
        # Mỗi phần kèm độ dài, nên hai bộ khác nhau không thể ghép thành cùng một chuỗi.
        message = "".join(f"{len(part)}:{part}" for part in parts).encode("utf-8", "surrogatepass")
        return hmac.new(self.secret.encode(), message, hashlib.sha256).hexdigest()


def _member(tx: Transaction, email: str) -> Member | None:
    return next((member for member in tx.all(Member) if member.email == email), None)


def _active(member: Member | None) -> bool:
    return member is not None and member.standing is Standing.ACTIVE


def _mode(tx: Transaction) -> SignUp:
    rule = tx.get(SignUpRule, RULE)
    return SignUp.OPEN if rule is None else rule.mode


def _mails_today(tx: Transaction, now: datetime) -> Sequence[OwnerMail]:
    """Thư gửi chủ app trong 24 giờ qua. Dòng cũ hơn thì dọn luôn."""
    today = []
    for old in tx.all(OwnerMail):
        if now - old.sent_at >= DAY:
            tx.remove(old)
        else:
            today.append(old)
    return today


def _may_ask(tx: Transaction, member: Member | None) -> bool:
    if member is not None:
        return member.standing is Standing.WAITING
    if _mode(tx) is SignUp.CLOSED:
        return False
    return sum(m.standing is Standing.WAITING for m in tx.all(Member)) < MAX_WAITING


def _too_many(
    recent: Sequence[LoginCode], email: str, source: str, now: datetime, *, stranger: bool
) -> bool:
    hour = [old for old in recent if now - old.sent_at < HOUR]
    to_email = [old for old in hour if old.email == email]
    strangers = [old for old in recent if old.stranger] if stranger else []
    return (
        len(to_email) >= MAX_PER_EMAIL
        or sum(old.source == source for old in to_email) >= MAX_PER_PAIR
        or sum(old.source == source for old in hour) >= MAX_PER_SOURCE
        or len(strangers) >= MAX_STRANGERS_A_DAY
        or sum(old.source == source for old in strangers) >= MAX_STRANGERS_PER_SOURCE
    )


def _end_all(tx: Transaction, person_id: str) -> None:
    for session in tx.all(LoginSession):
        if session.person_id == person_id:
            tx.remove(session)


def _same(given: str, expected: str) -> bool:
    return hmac.compare_digest(given.encode(), expected.encode())


def _need_owner(actor: Person) -> None:
    if not actor.is_owner:
        raise NotAllowedError
