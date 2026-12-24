"""Mỗi request nói một ngôn ngữ, quyết định trước mọi phần khác của app, kể cả trang báo lỗi."""

import re
from typing import Annotated

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from systhink.domain.language import CODES, choose
from systhink.words import speaking

COOKIE = "systhink_language"
A_YEAR = 365 * 24 * 3600
# Chỉ quay về một trang của chính app. "//nơi-khác" và địa chỉ có dấu chấm đều không khớp.
OWN_PAGE = re.compile(r"(/[A-Za-z0-9-]+)*/?")


class Speaking:
    """country_header: header mà máy chủ đứng trước ghi mã nước vào. Mã nước không được lưu lại."""

    def __init__(self, app: ASGIApp, cookie: str, country_header: str | None) -> None:
        self.app, self.cookie, self.country_header = app, cookie, country_header

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        headers = request.headers
        country = headers.get(self.country_header, "") if self.country_header else ""
        accepted = headers.get("accept-language", "")
        choice = choose(request.cookies.get(self.cookie, ""), country, accepted)
        request.state.offer = choice.offer
        with speaking(choice.language):
            await self.app(scope, receive, send)


def make_language(cookie: str, *, secure: bool) -> APIRouter:
    router = APIRouter(include_in_schema=False)

    @router.post("/language")
    def change(
        language: Annotated[str, Form()] = "", back: Annotated[str, Form()] = ""
    ) -> Response:
        response = RedirectResponse(back if OWN_PAGE.fullmatch(back) else "/", status_code=303)
        if language in CODES:
            response.set_cookie(
                cookie, language, max_age=A_YEAR, httponly=True, secure=secure, samesite="lax"
            )
        return response

    return router
