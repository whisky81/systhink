from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from markupsafe import escape
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from systhink.domain.errors import RuleViolationError
from systhink.domain.problem import Problem
from systhink.services.access import OWNER, Access, NotAllowedError
from systhink.services.journal import Journal
from systhink.services.lookup import NotFoundError
from systhink.services.maps import Maps
from systhink.services.notebook import Notebook
from systhink.web.account import make_account
from systhink.web.admin import make_admin
from systhink.web.api import make_api
from systhink.web.assets import FOLDER as STATIC_FOLDER
from systhink.web.assets import STATIC, Assets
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
from systhink.web.pages import make_pages, make_templates
from systhink.web.place import HERE, Place
from systhink.web.systems import make_systems
from systhink.words import LANGUAGES, language, say, tell

type Next = Callable[[Request], Awaitable[Response]]

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
SECURITY_HEADERS = {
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


def from_another_site(request: Request) -> bool:
    site = request.headers.get("sec-fetch-site")
    if site is not None:
        return site not in {"same-origin", "none"}
    # Trình duyệt cũ không gửi sec-fetch-site nhưng vẫn gửi origin khi POST. Công cụ dòng lệnh
    # không gửi cả hai, và cũng không tự kèm cookie của ai.
    origin = request.headers.get("origin")
    return origin is not None and urlsplit(origin).netloc != request.headers.get("host")


def _wants_json(request: Request) -> bool:
    return request.url.path.startswith("/api/")


def _error_page(message: str, status: int) -> HTMLResponse:
    return HTMLResponse(
        f'<!doctype html><html lang="{LANGUAGES[language()].tag}"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>systhink</title><link rel="stylesheet" href="{STATIC}/app.css">'
        f'<main><section class="card"><p role="alert">{escape(message)}</p>'
        f'<p><a class="button" href="/">{escape(say("Về trang chính"))}</a></p></section></main>',
        status_code=status,
    )


def _explain_errors(app: FastAPI) -> None:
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
            return await request_validation_exception_handler(request, error)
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
    place: Place = HERE,
) -> FastAPI:
    """Không có access thì app không đòi đăng nhập, chỉ hợp khi chạy trên máy của bạn.

    ip_header: header mà máy chủ đứng trước ghi IP thật vào. Chỉ đặt khi khách không tự ghi được.
    country_header: header ghi mã nước của khách, để chọn ngôn ngữ. Không có thì nhìn trình duyệt.
    """
    # Trang /docs tải script từ nơi khác, nên không có mặt ở bản mở ra Internet.
    schema = "/openapi.json" if access is None else None
    app = FastAPI(title="systhink", version="0.1.0", openapi_url=schema)
    templates = make_templates(journal)
    if access is None:

        @app.middleware("http")
        async def everyone_is_the_owner(request: Request, call_next: Next) -> Response:
            with acting_as(OWNER):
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
                if request.url.path in GUEST_PATHS:
                    return await call_next(request)
                return turn_away(request)
            request.state.person = person
            with acting_as(person.user_id):
                return await call_next(request)

        app.include_router(make_login(access, templates, secure=https, ip_header=ip_header))
        app.include_router(make_admin(access, templates, place))
        app.include_router(make_account(access, templates, journal.wipe, secure=https))

    # Thêm sau nên nằm ngoài: trang đăng nhập cũng được bảo vệ khỏi form của trang khác.
    @app.middleware("http")
    async def guard(request: Request, call_next: Next) -> Response:
        if request.method not in SAFE_METHODS and from_another_site(request):
            return Response(say("Yêu cầu từ trang khác bị từ chối."), status_code=403)
        response = await call_next(request)
        if not (access is None and request.url.path.startswith("/docs")):
            response.headers.update(SECURITY_HEADERS)
        if https:
            response.headers.update(ONLY_HTTPS)
        if not request.url.path.startswith(OPEN_FOLDER):
            # Không để trình duyệt hay máy trung gian giữ bản sao trang có ghi chú.
            response.headers["cache-control"] = "no-store"
        return response

    app.add_middleware(BodyLimit)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
    chosen = cookie_name(LANGUAGE_COOKIE, secure=https)
    app.add_middleware(Speaking, cookie=chosen, country_header=country_header)
    app.include_router(make_language(chosen, secure=https))
    app.mount("/static/{version}", Assets(directory=STATIC_FOLDER), name="static")

    _explain_errors(app)

    @app.get("/healthz")
    def health() -> dict[str, str]:
        # Đọc thử database: tiến trình còn sống mà không đọc được dữ liệu thì vẫn là hỏng.
        with acting_as(OWNER), journal.store.transaction() as tx:
            tx.get(Problem, "")
        return {"status": "ok"}

    maps = Maps(journal.store, journal.ids)
    app.include_router(make_api(journal, maps))
    app.include_router(make_pages(journal, maps, templates))
    app.include_router(make_systems(journal, maps, templates))
    app.include_router(make_notebook(Notebook(journal), maps, templates))
    return app
