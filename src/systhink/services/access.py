"""Đăng nhập cho một người dùng duy nhất.

Phiên đăng nhập là một chuỗi có chữ ký, server không lưu gì. Đổi lại, không hủy được riêng một
phiên: muốn đăng xuất mọi nơi thì đổi mật khẩu, vì khóa ký sinh ra từ chuỗi băm của mật khẩu.
"""

import hashlib
import hmac
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from threading import Lock

from systhink.domain.errors import RuleViolationError
from systhink.ports import Clock

SESSION = timedelta(days=30)
WINDOW = timedelta(minutes=15)
MAX_FAILURES = 10
MIN_PASSWORD = 12
MAX_PASSWORD = 200
# n, r, p theo khuyến nghị của OWASP cho scrypt. Mỗi lần thử tốn 32 MB và khoảng một phần tư giây.
COST = (2**15, 8, 3)


class TooManyAttemptsError(Exception):
    pass


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8", "surrogatepass"), salt=salt, n=n, r=r, p=p, maxmem=2**27
    )


def hash_password(password: str, salt: bytes, cost: tuple[int, int, int] = COST) -> str:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise RuleViolationError(f"Mật khẩu phải dài từ {MIN_PASSWORD} tới {MAX_PASSWORD} ký tự.")
    # Ngăn cách bằng dấu hai chấm. Dấu $ quen dùng bị Docker Compose hiểu là biến.
    return ":".join(["scrypt", *map(str, cost), salt.hex(), _scrypt(password, salt, *cost).hex()])


@dataclass
class Access:
    password_hash: str
    clock: Clock
    _failures: dict[str, list[datetime]] = field(default_factory=dict)
    _counting: Lock = field(default_factory=Lock)
    # Băm từng mật khẩu một, để nhiều người thử cùng lúc không làm cạn bộ nhớ.
    _hashing: Lock = field(default_factory=Lock)

    def __post_init__(self) -> None:
        try:
            name, n, r, p, salt, expected = self.password_hash.split(":")
            self._cost = (int(n), int(r), int(p))
            self._salt, self._expected = bytes.fromhex(salt), bytes.fromhex(expected)
            _scrypt("", self._salt, *self._cost)
        except ValueError as error:
            raise ValueError("SYSTHINK_PASSWORD_HASH không đúng dạng.") from error
        if name != "scrypt" or not self._expected:
            raise ValueError("SYSTHINK_PASSWORD_HASH không đúng dạng.")
        self._key = hashlib.sha256(b"systhink session" + self.password_hash.encode()).digest()

    def sign_in(self, password: str, who: str) -> str | None:
        """Trả về phiên mới, hoặc None nếu sai mật khẩu."""
        attempt = self._count_attempt(who)
        if len(password) > MAX_PASSWORD:
            return None
        with self._hashing:
            actual = _scrypt(password, self._salt, *self._cost)
        if not hmac.compare_digest(actual, self._expected):
            return None
        with self._counting:
            self._failures.pop(who, None)
        expires = str(int((attempt + SESSION).timestamp()))
        return f"{expires}.{self._sign(expires)}"

    def is_signed_in(self, cookies: Mapping[str, str], name: str) -> bool:
        expires, _, signature = cookies.get(name, "").partition(".")
        genuine = hmac.compare_digest(
            signature.encode("utf-8", "surrogatepass"), self._sign(expires).encode()
        )
        # Chỉ đọc thời hạn sau khi biết chính app đã viết ra nó.
        return genuine and self.clock.now() < datetime.fromtimestamp(int(expires), UTC)

    def _sign(self, text: str) -> str:
        message = text.encode("utf-8", "surrogatepass")
        return hmac.new(self._key, message, hashlib.sha256).hexdigest()

    def _count_attempt(self, who: str) -> datetime:
        """Tính là sai trước khi băm. Nếu đếm sau, một loạt lần thử cùng lúc sẽ lọt qua hết."""
        now = self.clock.now()
        with self._counting:
            recent = {
                name: kept
                for name, times in self._failures.items()
                if (kept := [t for t in times if now - t < WINDOW])
            }
            mine = recent.setdefault(who, [])
            self._failures = recent
            if len(mine) >= MAX_FAILURES:
                raise TooManyAttemptsError
            mine.append(now)
        return now
