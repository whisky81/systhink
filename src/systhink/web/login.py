from typing import Annotated

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from systhink.services.access import SESSION, Access, TooManyAttemptsError

COOKIE = "systhink_session"
# Chỉ những địa chỉ này mở được khi chưa đăng nhập. Mọi trang thêm sau này tự động bị khóa.
OPEN_PATHS = {"/login", "/healthz"}
OPEN_FOLDER = "/static/"


def is_open(path: str) -> bool:
    return path in OPEN_PATHS or path.startswith(OPEN_FOLDER)


def turn_away(request: Request) -> Response:
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "Chưa đăng nhập."}, 401)
    return RedirectResponse("/login", status_code=303)


def make_login(access: Access, templates: Jinja2Templates, *, secure: bool) -> APIRouter:
    login = APIRouter(include_in_schema=False)

    def form(request: Request, status: int = 200, error: str | None = None) -> HTMLResponse:
        return templates.TemplateResponse(
            request, "login.html", {"error": error}, status_code=status
        )

    @login.get("/login")
    def login_page(request: Request) -> Response:
        return form(request)

    @login.post("/login")
    def sign_in(request: Request, password: Annotated[str, Form()] = "") -> Response:
        who = request.client.host if request.client else ""
        try:
            session = access.sign_in(password, who)
        except TooManyAttemptsError:
            return form(request, 429, "Sai quá nhiều lần. Hãy đợi 15 phút rồi thử lại.")
        if session is None:
            return form(request, 401, "Mật khẩu không đúng.")
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(
            COOKIE,
            session,
            max_age=int(SESSION.total_seconds()),
            httponly=True,
            secure=secure,
            samesite="lax",
        )
        return response

    @login.post("/logout")
    def sign_out() -> Response:
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(COOKIE, httponly=True, secure=secure, samesite="lax")
        return response

    return login
