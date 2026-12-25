"""Ngày và giờ theo nơi người dùng đang ở."""

from collections.abc import Callable
from contextvars import ContextVar
from datetime import tzinfo
from functools import cache
from zoneinfo import ZoneInfo, available_timezones

from fastapi import Request, Response
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

COOKIE = "systhink_zone"
# steady.js ghi múi giờ của máy vào header này. Bịa ra thì cũng chỉ làm lệch giờ của chính người đó.
TOLD = "x-zone"
A_YEAR = 365 * 24 * 3600

_zone: ContextVar[tzinfo | None] = ContextVar("systhink_zone", default=None)


@cache
def _known() -> dict[str, str]:
    return {name: name for name in available_timezones()}


def find_zone(*names: str) -> ZoneInfo | None:
    """Tên đầu tiên có thật. Tên lấy từ danh sách, không bao giờ mở theo chữ người ta gửi lên."""
    known = (_known().get(name) for name in names)
    return next((ZoneInfo(name) for name in known if name), None)


def zone_or(default: tzinfo) -> Callable[[], tzinfo]:
    """Múi giờ của request đang chạy. Không rõ thì dùng default."""
    return lambda: _zone.get() or default


class Hours:
    """Theo máy của người dùng, rồi tới lần trước máy đó nói, rồi mới đoán theo địa chỉ mạng.

    zone_header: header mà máy chủ đứng trước ghi múi giờ đoán được vào.
    """

    def __init__(self, app: ASGIApp, cookie: str, *, secure: bool, zone_header: str | None) -> None:
        self.app, self.cookie, self.secure, self.zone_header = app, cookie, secure, zone_header

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        told = find_zone(request.headers.get(TOLD, ""))
        kept = request.cookies.get(self.cookie, "")
        guess = request.headers.get(self.zone_header, "") if self.zone_header else ""

        async def remember(message: Message) -> None:
            if told and told.key != kept and message["type"] == "http.response.start":
                jar = Response()
                jar.set_cookie(
                    self.cookie,
                    told.key,
                    max_age=A_YEAR,
                    httponly=True,
                    secure=self.secure,
                    samesite="lax",
                )
                MutableHeaders(scope=message).append("set-cookie", jar.headers["set-cookie"])
            await send(message)

        token = _zone.set(told or find_zone(kept, guess))
        try:
            await self.app(scope, receive, remember)
        finally:
            _zone.reset(token)
