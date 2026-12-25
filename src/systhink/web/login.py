from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from ipaddress import IPv6Address, ip_address, ip_network
from typing import Annotated, Any

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from systhink.domain.errors import RuleViolationError
from systhink.domain.note import LESSONS
from systhink.ports import MailError
from systhink.services.access import (
    CODE_LIFE,
    LONGEST_SESSION,
    Access,
    Person,
    WaitingError,
)
from systhink.web.respond import go
from systhink.words import say, tell

COOKIE = "systhink_session"
# Giữ mã số của lần xin mã. Mã trong thư chỉ dùng được trên trình duyệt đã xin nó.
ASKED = "systhink_login"
BROWSERS = (("Edg", "Edge"), ("OPR/", "Opera"), ("Firefox", "Firefox"), ("Chrome", "Chrome"))
SYSTEMS = (
    ("Android", "Android"),
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Windows", "Windows"),
    ("Mac OS", "Mac"),
    ("Linux", "Linux"),
)

# Chỉ những địa chỉ trong hai danh sách này mở được khi chưa đăng nhập, ghi đủ từng địa chỉ. Mọi
# trang thêm sau này tự động bị khóa.
OPEN_PATHS = {"/login", "/login/code", "/login/waiting", "/language", "/healthz"}
OPEN_FOLDER = "/static/"
# Khách đọc được, còn người đã đăng nhập thì thấy thêm phần của mình.
GUEST_PATHS = {"/", "/here", "/simulate", "/lessons", *(f"/lessons/{n}" for n in LESSONS)}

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


def is_guest() -> bool:
    """Trang dành cho khách phải hỏi câu này trước khi đọc dữ liệu. Quên hỏi thì current_user báo
    lỗi, chứ không bao giờ trả về dữ liệu của người khác."""
    return _user.get(None) is None


def is_open(path: str) -> bool:
    return path in OPEN_PATHS or path.startswith(OPEN_FOLDER)


def lesson_of(raw: str) -> str:
    """Bài đang đọc dở trước khi đăng nhập. Chỉ nhận đúng một số bài, nên không ai mượn được nó để
    chuyển người dùng sang trang khác."""
    return raw if raw in map(str, LESSONS) else ""


def cookie_name(name: str, *, secure: bool) -> str:
    """Với tiền tố __Host-, trình duyệt không cho tên miền con nào ghi đè cookie này."""
    return f"__Host-{name}" if secure else name


def device_of(request: Request) -> str:
    """Chỉ ghép từ những chữ có sẵn ở trên, không lưu nguyên văn thứ trình duyệt gửi."""
    agent = request.headers.get("user-agent", "")
    browser = next((name for mark, name in BROWSERS if mark in agent), None)
    if browser is None and "Safari" in agent:
        browser = "Safari"
    system = next((name for mark, name in SYSTEMS if mark in agent), None)
    return ", ".join(filter(None, (browser, system)))


def network_of(request: Request, ip_header: str | None) -> str:
    """Địa chỉ mạng của người gọi. Một nhà mạng cấp cho mỗi nhà cả dải /64 của IPv6."""
    direct = request.client.host if request.client else ""
    raw = request.headers.get(ip_header, "") if ip_header else direct
    try:
        address = ip_address(raw.strip())
    except ValueError:
        return ""
    if isinstance(address, IPv6Address):
        return str(ip_network((address, 64), strict=False))
    return str(address)


def turn_away(request: Request, *, away: bool = False) -> Response:
    """away: trình duyệt vẫn giữ một phiên, nhưng phiên đó đã hết."""
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": say("Chưa đăng nhập.")}, 401)
    if away and request.method == "GET":
        return go("/login?away=1")
    # Đang lưu mà hết phiên thì phải nói là chưa lưu được. Chữ vừa viết còn trong thẻ đang mở.
    return go("/login" if request.method == "GET" else "/login?lost=1")


def shower(templates: Jinja2Templates) -> Callable[..., HTMLResponse]:
    def show(request: Request, name: str, status: int = 200, **values: Any) -> HTMLResponse:
        return templates.TemplateResponse(
            request, name, {"error": None, **values}, status_code=status
        )

    return show


def signed_out(*, secure: bool) -> Response:
    response = go("/login")
    response.delete_cookie(
        cookie_name(COOKIE, secure=secure), httponly=True, secure=secure, samesite="lax"
    )
    # Dọn cả bản sao trang mà trình duyệt đang giữ, để bấm nút quay lại không thấy gì.
    response.headers["clear-site-data"] = '"cache"'
    return response


def make_login(
    access: Access,
    templates: Jinja2Templates,
    begin: Callable[[str], str],
    *,
    secure: bool,
    ip_header: str | None,
) -> APIRouter:
    """begin: ghi lại chuyện mà khách đã gõ ở trang đầu, rồi trả về trang của nó."""
    login = APIRouter(include_in_schema=False)
    session_cookie, asked_cookie = (cookie_name(name, secure=secure) for name in (COOKIE, ASKED))

    show = shower(templates)

    def remember(response: Response, name: str, value: str, seconds: float) -> None:
        response.set_cookie(
            name, value, max_age=int(seconds), httponly=True, secure=secure, samesite="lax"
        )

    def forget(response: Response, name: str) -> None:
        response.delete_cookie(name, httponly=True, secure=secure, samesite="lax")

    @login.get("/login")
    def login_page(request: Request, lesson: str = "", lost: str = "", away: str = "") -> Response:
        told = {"lost": bool(lost), "away": bool(away)}
        return show(request, "login.html", lesson=lesson_of(lesson), **told)

    @login.post("/login")
    def ask_for_code(
        request: Request,
        email: Annotated[str, Form()] = "",
        lesson: Annotated[str, Form()] = "",
    ) -> Response:
        typed = {"email": email, "lesson": lesson_of(lesson)}
        try:
            request_id = access.request_code(email, network_of(request, ip_header))
        except RuleViolationError as reason:
            return show(request, "login.html", 409, error=tell(reason), **typed)
        except MailError as reason:
            return show(request, "login.html", 502, error=tell(reason), **typed)
        back = f"?lesson={typed['lesson']}" if typed["lesson"] else ""
        response = go(f"/login/code{back}")
        remember(response, asked_cookie, request_id, CODE_LIFE.total_seconds())
        return response

    @login.get("/login/code")
    def code_page(request: Request, lesson: str = "") -> Response:
        return show(request, "code.html", lesson=lesson_of(lesson))

    @login.post("/login/code")
    def sign_in(
        request: Request,
        code: Annotated[str, Form()] = "",
        lesson: Annotated[str, Form()] = "",
        story: Annotated[str, Form()] = "",
        back: Annotated[str, Form()] = "",
    ) -> Response:
        """story: chuyện đã gõ trước khi có tài khoản. back: trang đang mở lúc hết phiên. Cả hai do
        trình duyệt giữ và chỉ gửi ở bước này."""
        lesson = lesson_of(lesson)
        asked = request.cookies.get(asked_cookie, "")
        try:
            session = access.sign_in(asked, code, device_of(request))
        except WaitingError:
            response = go("/login/waiting")
            forget(response, asked_cookie)
            return response
        if session is None:
            values = {"error": say("Mã không đúng hoặc đã hết hạn."), "lesson": lesson}
            return show(request, "code.html", 401, **values)
        goto = f"/lessons/{lesson}#ghi-chu" if lesson else back or "/"
        if story.strip() and (person := access.person_of(session)):
            with acting_as(person.user_id):
                goto = begin(story)
        response = go(goto)
        remember(response, session_cookie, session, LONGEST_SESSION.total_seconds())
        forget(response, asked_cookie)
        return response

    @login.get("/login/waiting")
    def waiting_page(request: Request) -> Response:
        return show(request, "waiting.html")

    @login.post("/logout")
    def sign_out(request: Request) -> Response:
        person: Person = request.state.person
        access.end_session(person, person.session_id)
        return signed_out(secure=secure)

    @login.get("/here")
    def still_here(request: Request) -> Response:
        """Trình duyệt báo là app còn mở. Người đã đăng nhập thì chỗ kiểm tra phiên đã ghi giờ."""
        if is_guest():
            agent = request.headers.get("user-agent", "")
            access.guest_here(network_of(request, ip_header), agent)
        return Response(status_code=204)

    return login
