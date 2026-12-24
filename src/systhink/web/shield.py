"""Lớp ngoài cùng của app: câu trả lời nào cũng mang header bảo vệ, kể cả lúc app hỏng."""

from collections.abc import Callable, Mapping

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

HEADERS = {
    # Lớp chặn cuối: dù một đoạn script lọt được vào trang thì trình duyệt cũng không chạy nó.
    "content-security-policy": "default-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "same-origin",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    "permissions-policy": "camera=(), geolocation=(), microphone=(), payment=(), usb=()",
}
# Trình duyệt chỉ mở tên miền này bằng HTTPS trong một năm tới.
ONLY_HTTPS = {"strict-transport-security": "max-age=31536000"}


class Shield:
    """keepable: những địa chỉ mà trình duyệt được giữ bản sao. Trang có ghi chú thì không.

    bare: địa chỉ của trang tài liệu API, chỉ có khi chạy trên máy của bạn. Nó tải script từ nơi
    khác nên không chạy được với các header này.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        headers: Mapping[str, str],
        keepable: str,
        bare: str | None,
        apologize: Callable[[Request], Response],
    ) -> None:
        self.app, self.headers = app, headers
        self.keepable, self.bare, self.apologize = keepable, bare, apologize

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or (self.bare and scope["path"].startswith(self.bare)):
            await self.app(scope, receive, send)
            return
        answered = False

        async def guarded(message: Message) -> None:
            nonlocal answered
            if message["type"] == "http.response.start":
                answered = True
                headers = MutableHeaders(scope=message)
                headers.update(self.headers)
                if not scope["path"].startswith(self.keepable):
                    headers["cache-control"] = "no-store"
            await send(message)

        try:
            await self.app(scope, receive, guarded)
        except Exception:
            if not answered:
                await self.apologize(Request(scope))(scope, receive, guarded)
            # Người dùng đã có câu trả lời. Lỗi vẫn đi tiếp, để máy chủ ghi nó vào log.
            raise
