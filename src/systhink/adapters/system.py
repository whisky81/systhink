from datetime import UTC, datetime
from secrets import randbelow, token_urlsafe
from uuid import uuid4


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class UuidGenerator:
    def new_id(self) -> str:
        return str(uuid4())


def random_code() -> str:
    """8 chữ số. Với 5 lần thử mỗi mã và 15 mã mỗi giờ, đoán mò gần như không có cơ hội."""
    return f"{randbelow(10**8):08}"


def random_token() -> str:
    """256 bit ngẫu nhiên. Không ai đoán được, nên không cần đếm số lần thử."""
    return token_urlsafe(32)
