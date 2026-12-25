from collections.abc import Awaitable, Callable
from http import HTTPStatus
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from markupsafe import escape
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.routing import Match

from systhink.domain.errors import RuleViolationError
from systhink.domain.problem import Problem
from systhink.domain.wiki import code_of
from systhink.services.access import OWNER, Access, NotAllowedError, Person
from systhink.services.journal import Journal
from systhink.services.lookup import NotFoundError
from systhink.services.maps import Maps
from systhink.services.notebook import Notebook
from systhink.web.account import make_account
from systhink.web.admin import make_admin
from systhink.web.api import make_api
from systhink.web.assets import FOLDER as STATIC_FOLDER
from systhink.web.assets import STATIC, Assets
from systhink.web.hours import COOKIE as ZONE_COOKIE
from systhink.web.hours import Hours
from systhink.web.language import COOKIE as LANGUAGE_COOKIE
from systhink.web.language import Speaking, make_language
from systhink.web.limits import BodyLimit
from systhink.web.login import (
    COOKIE,
    GUEST_PATHS,
    OPEN_FOLDER,
    acting_as,
    cookie_name,
    is_open,
    make_login,
    turn_away,
)
from systhink.web.notebook import make_notebook
from systhink.web.pages import make_pages, make_templates, starter
from systhink.web.place import HERE, Place
from systhink.web.respond import go
from systhink.web.shield import HEADERS, ONLY_HTTPS, Shield
from systhink.web.systems import make_systems
from systhink.words import LANGUAGES, language, say, tell

type Next = Callable[[Request], Awaitable[Response]]

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# Mã của người đang đăng nhập lúc trang được mở. steady.js gửi nó kèm mỗi lần lưu.
WHO = "x-who"


def from_another_site(request: Request) -> bool:
    site = request.headers.get("sec-fetch-site")
    if site is not None:
        return site not in {"same-origin", "none"}
    # Trình duyệt cũ không gửi sec-fetch-site nhưng vẫn gửi origin khi POST. Công cụ dòng lệnh
    # không gửi cả hai, và cũng không tự kèm cookie của ai.
    origin = request.headers.get("origin")
    if origin is None:
        return False
    try:
        return urlsplit(origin).netloc != request.headers.get("host")
    except ValueError:
        return True


def _from_another_person(request: Request, person: Person) -> bool:
    """Một thẻ còn mở từ tài khoản trước, trong khi trình duyệt đã đăng nhập tài khoản khác."""
    page_of = request.headers.get(WHO)
    return (
        request.method not in SAFE_METHODS
        and page_of is not None
        and page_of != code_of(person.user_id)
    )


def _wants_json(request: Request) -> bool:
    return request.url.path.startswith("/api/")


def _found(request: Request, path: str) -> Match:
    """FULL: mở được như một trang. PARTIAL: có địa chỉ này, nhưng nó chỉ nhận form. NONE: không có.

    Hỏi chính bảng địa chỉ mà app dùng để chọn code sẽ chạy, nên hai nơi luôn nói giống nhau.
    """
    scope = dict(request.scope) | {"method": "GET", "path": path}
    matches: list[Match] = [route.matches(scope)[0] for route in request.app.router.routes]
    return max(matches, key=lambda match: match.value)


def _page_above(request: Request) -> str:
    """Trang gần nhất nằm trên một địa chỉ chỉ nhận form."""
    path = request.url.path
    while path and _found(request, path) is not Match.FULL:
        path = path.rpartition("/")[0]
    return path or "/"


def _error_page(message: str, status: int) -> HTMLResponse:
    return HTMLResponse(
        f'<!doctype html><html lang="{LANGUAGES[language()].tag}"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>systhink</title><link rel="icon" href="{STATIC}/icon.svg">'
        f'<link rel="stylesheet" href="{STATIC}/app.css"><script src="{STATIC}/theme.js"></script>'
        '<header class="top"><a class="brand" href="/">systhink</a></header>'
        f'<main><section class="card"><h1>{escape(message)}</h1>'
        f'<p><a class="button" href="/">{escape(say("Về trang chính"))}</a></p></section></main>',
        status_code=status,
    )


def _apologize(request: Request) -> Response:
    """Lỗi của app, không phải của người dùng. Chi tiết chỉ nằm trong log của máy chủ."""
    message = say("App gặp lỗi. Dữ liệu đã lưu vẫn còn, bạn thử lại sau ít phút nhé.")
    if _wants_json(request):
        return JSONResponse({"detail": message}, 500)
    return _error_page(message, 500)


def _explain_errors(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def wrong_address(request: Request, error: HTTPException) -> Response:
        if _wants_json(request):
            return await http_exception_handler(request, error)
        if error.status_code == HTTPStatus.METHOD_NOT_ALLOWED and request.method == "GET":
            # Gửi form mà bị báo lỗi thì thanh địa chỉ còn địa chỉ của form. Tải lại là tới đây.
            return go(_page_above(request))
        if error.status_code == HTTPStatus.NOT_FOUND:
            path = request.url.path
            # Thừa dấu "/" ở cuối thì vẫn là trang đó.
            if path.endswith("/") and _found(request, path.rstrip("/")) is Match.FULL:
                return go(path.rstrip("/"))
            message = say("Không có trang này. Có thể địa chỉ gõ nhầm, hoặc nó đã bị xóa.")
        else:
            message = say("Yêu cầu này không dùng được. Hãy quay lại và thử lần nữa.")
        page = _error_page(message, error.status_code)
        page.headers.update(error.headers or {})
        return page

    @app.exception_handler(NotFoundError)
    async def not_found(request: Request, error: NotFoundError) -> Response:
        if _wants_json(request):
            return JSONResponse({"detail": tell(error)}, 404)
        return _error_page(tell(error), 404)

    @app.exception_handler(NotAllowedError)
    async def not_allowed(_request: Request, _error: NotAllowedError) -> Response:
        return _error_page(say("Chỉ chủ app mới mở được trang này."), 403)

    @app.exception_handler(RuleViolationError)
    async def rule_violation(request: Request, error: RuleViolationError) -> Response:
        if _wants_json(request):
            return JSONResponse({"detail": tell(error)}, 409)
        return _error_page(tell(error), 409)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError) -> Response:
        for problem in error.errors():
            # Dữ liệu đúng kiểu nhưng trái luật, ví dụ ngày đánh giá trước ngày bắt đầu.
            if isinstance(reason := problem.get("ctx", {}).get("error"), RuleViolationError):
                return await rule_violation(request, reason)
        if _wants_json(request):
            # Không chép lại thứ đã gửi: nó có thể chứa số hoặc chữ mà JSON không viết ra được.
            told = [{name: one[name] for name in ("type", "loc", "msg")} for one in error.errors()]
            return JSONResponse({"detail": told}, 422)
        message = say("Có ô chưa điền hoặc điền chưa đúng. Hãy quay lại và kiểm tra.")
        return _error_page(message, 422)


def create_app(  # noqa: PLR0913
    journal: Journal,
    allowed_hosts: list[str],
    access: Access | None = None,
    *,
    https: bool = False,
    ip_header: str | None = None,
    country_header: str | None = None,
    zone_header: str | None = None,
    place: Place = HERE,
) -> FastAPI:
    """Không có access thì app không đòi đăng nhập, chỉ hợp khi chạy trên máy của bạn.

    ip_header: header mà máy chủ đứng trước ghi IP thật vào. Chỉ đặt khi khách không tự ghi được.
    country_header: header ghi mã nước của khách, để chọn ngôn ngữ. Không có thì nhìn trình duyệt.
    zone_header: header ghi múi giờ của khách, dùng tới khi trình duyệt nói múi giờ của máy.
    """
    # Trang /docs tải script từ nơi khác, nên không có mặt ở bản mở ra Internet.
    schema = "/openapi.json" if access is None else None
    # redirect_slashes: mặc định app tự chuyển trang bằng tên miền lấy từ request. Ở đây chỉ go()
    # được chuyển trang, và nó không bao giờ ghi tên miền.
    app = FastAPI(title="systhink", version="0.1.0", openapi_url=schema, redirect_slashes=False)
    templates = make_templates(journal)
    if access is None:

        @app.middleware("http")
        async def everyone_is_the_owner(request: Request, call_next: Next) -> Response:
            with acting_as(OWNER), journal.store.page():
                return await call_next(request)

    else:
        keeper, cookie = access, cookie_name(COOKIE, secure=https)

        @app.middleware("http")
        async def require_login(request: Request, call_next: Next) -> Response:
            if is_open(request.url.path):
                return await call_next(request)
            session = request.cookies.get(cookie, "")
            person = await run_in_threadpool(keeper.person_of, session)
            if person is None:
                # Địa chỉ không có thật thì không có gì để khóa. Nói "không có trang này" rõ hơn là
                # đòi đăng nhập.
                missing = _found(request, request.scope["path"]) is Match.NONE
                # Người dùng cũ mở trang chính thì muốn vào lại, chứ không muốn nghe giới thiệu.
                away = bool(session)
                back_home = away and request.url.path == "/"
                if missing or (request.url.path in GUEST_PATHS and not back_home):
                    return await call_next(request)
                asked = turn_away(request, away=away)
                # Đã nói một lần là đủ. Lần sau trang chính mở ra như với mọi khách.
                asked.delete_cookie(cookie, httponly=True, secure=https, samesite="lax")
                return asked
            if _from_another_person(request, person):
                message = say(
                    "Trình duyệt này đã đăng nhập tài khoản khác, nên chưa lưu gì cả. "
                    "Chép chữ của bạn lại rồi tải lại trang."
                )
                refused = _error_page(message, 409)
                refused.headers[WHO] = "other"
                return refused
            request.state.person = person
            with acting_as(person.user_id), journal.store.page():
                return await call_next(request)

        begin = starter(journal)
        app.include_router(make_login(access, templates, begin, secure=https, ip_header=ip_header))
        app.include_router(make_admin(access, templates, place))
        app.include_router(make_account(access, templates, journal.wipe, secure=https))

    # Thêm sau nên nằm ngoài: trang đăng nhập cũng được bảo vệ khỏi form của trang khác.
    @app.middleware("http")
    async def guard(request: Request, call_next: Next) -> Response:
        if request.method not in SAFE_METHODS and from_another_site(request):
            return Response(say("Yêu cầu từ trang khác bị từ chối."), status_code=403)
        return await call_next(request)

    app.add_middleware(BodyLimit)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
    app.add_middleware(
        Shield,
        headers=HEADERS | (ONLY_HTTPS if https else {}),
        keepable=OPEN_FOLDER,
        bare="/docs" if access is None else None,
        apologize=_apologize,
    )
    chosen = cookie_name(LANGUAGE_COOKIE, secure=https)
    app.add_middleware(Speaking, cookie=chosen, country_header=country_header)
    app.add_middleware(
        Hours, cookie=cookie_name(ZONE_COOKIE, secure=https), secure=https, zone_header=zone_header
    )
    app.include_router(make_language(chosen, secure=https))
    app.mount("/static/{version}", Assets(directory=STATIC_FOLDER), name="static")

    _explain_errors(app)

    @app.get("/healthz")
    def health() -> dict[str, str]:
        # Đọc thử database: tiến trình còn sống mà không đọc được dữ liệu thì vẫn là hỏng.
        with acting_as(OWNER):
            journal.store.get(Problem, "healthz")
        return {"status": "ok"}

    maps = Maps(journal.store, journal.ids)
    app.include_router(make_api(journal, maps))
    app.include_router(make_pages(journal, maps, templates))
    app.include_router(make_systems(journal, maps, templates))
    app.include_router(make_notebook(Notebook(journal), maps, templates))
    return app
