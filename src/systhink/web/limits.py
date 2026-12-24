from fastapi import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from systhink.words import say

# Đủ cho file nhập lớn nhất. Vercel tự chặn sớm hơn, ở 4,5 MB.
MAX_BODY = 21_000_000


class BodyLimit:
    """Từ chối request quá lớn trước khi phần nào của app đọc nó, kể cả khi chưa đăng nhập."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        declared = headers.get(b"content-length", b"0")
        if b"transfer-encoding" in headers:
            # Có cả hai thì máy chủ HTTP theo transfer-encoding, nên không được tin con số kia.
            receive, too_big = await _read_all(receive)
        else:
            # Máy chủ HTTP đã bảo đảm phần thân không dài hơn con số này.
            too_big = not declared.isdigit() or int(declared) > MAX_BODY
        if too_big:
            await Response(say("Nội dung gửi lên quá lớn."), 413)(scope, receive, send)
        else:
            await self.app(scope, receive, send)


async def _read_all(receive: Receive) -> tuple[Receive, bool]:
    """Khách không báo trước độ dài thì đọc hết ở đây rồi phát lại cho app."""
    waiting: list[Message] = []
    size, more = 0, True
    while more and size <= MAX_BODY:
        message = await receive()
        waiting.append(message)
        size += len(message.get("body", b""))
        more = message.get("more_body", False)

    async def replay() -> Message:
        return waiting.pop(0) if waiting else await receive()

    return replay, size > MAX_BODY
