from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Annotated, Any

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from systhink.domain.errors import RuleViolationError
from systhink.ports import MailError
from systhink.services.access import CODE_LIFE, SESSION, Access, Person

COOKIE = "systhink_session"
# Giữ mã số của lần xin mã. Mã trong thư chỉ dùng được trên trình duyệt đã xin nó.
ASKED = "systhink_login"
# Chỉ những địa chỉ này mở được khi chưa đăng nhập. Mọi trang thêm sau này tự động bị khóa.
OPEN_PATHS = {"/login", "/login/code", "/healthz"}
OPEN_FOLDER = "/static/"

# Không có giá trị mặc định: quên đặt thì báo lỗi, thay vì đọc nhầm dữ liệu của ai đó.
_user: ContextVar[str] = ContextVar("systhink_user")


def current_user() -> str:
    return _user.get()


@contextmanager
def acting_as(user_id: str) -> Iterator[None]:
    token = _user.set(user_id)
    try:
        yield
    finally:
        _user.reset(token)


def is_open(path: str) -> bool:
    return path in OPEN_PATHS or path.startswith(OPEN_FOLDER)


def turn_away(request: Request) -> Response:
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "Chưa đăng nhập."}, 401)
    return RedirectResponse("/login", status_code=303)


def make_login(access: Access, templates: Jinja2Templates, *, secure: bool) -> APIRouter:
    login = APIRouter(include_in_schema=False)

    def show(request: Request, name: str, status: int = 200, **values: Any) -> HTMLResponse:
        return templates.TemplateResponse(
            request, name, {"error": None, **values}, status_code=status
        )

    def remember(response: Response, name: str, value: str, seconds: float) -> None:
        response.set_cookie(
            name, value, max_age=int(seconds), httponly=True, secure=secure, samesite="lax"
        )

    def forget(response: Response, name: str) -> None:
        response.delete_cookie(name, httponly=True, secure=secure, samesite="lax")

    @login.get("/login")
    def login_page(request: Request) -> Response:
        return show(request, "login.html")

    @login.post("/login")
    def ask_for_code(request: Request, email: Annotated[str, Form()] = "") -> Response:
        try:
            request_id = access.request_code(email)
        except RuleViolationError as reason:
            return show(request, "login.html", 409, error=str(reason), email=email)
        except MailError as reason:
            return show(request, "login.html", 502, error=str(reason), email=email)
        response = RedirectResponse("/login/code", status_code=303)
        remember(response, ASKED, request_id, CODE_LIFE.total_seconds())
        return response

    @login.get("/login/code")
    def code_page(request: Request) -> Response:
        return show(request, "code.html")

    @login.post("/login/code")
    def sign_in(request: Request, code: Annotated[str, Form()] = "") -> Response:
        session = access.sign_in(request.cookies.get(ASKED, ""), code)
        if session is None:
            return show(request, "code.html", 401, error="Mã không đúng hoặc đã hết hạn.")
        response = RedirectResponse("/", status_code=303)
        remember(response, COOKIE, session, SESSION.total_seconds())
        forget(response, ASKED)
        return response

    @login.post("/logout")
    def sign_out() -> Response:
        response = RedirectResponse("/login", status_code=303)
        forget(response, COOKIE)
        return response

    # Chỉ chủ app. Access tự kiểm tra quyền, trang chỉ hiển thị.

    def members_page(request: Request, status: int = 200, **values: Any) -> Response:
        person: Person = request.state.person
        return show(request, "members.html", status, members=access.members(person), **values)

    @login.get("/members")
    def list_members(request: Request) -> Response:
        return members_page(request)

    @login.post("/members")
    def add_member(request: Request, email: Annotated[str, Form()] = "") -> Response:
        try:
            access.add_member(request.state.person, email)
        except RuleViolationError as reason:
            return members_page(request, 409, error=str(reason), email=email)
        return RedirectResponse("/members", status_code=303)

    @login.post("/members/{member_id}/remove")
    def remove_member(request: Request, member_id: str) -> Response:
        access.remove_member(request.state.person, member_id)
        return RedirectResponse("/members", status_code=303)

    return login
