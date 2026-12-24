from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from markupsafe import escape
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from systhink.domain.errors import RuleViolationError
from systhink.domain.problem import Problem
from systhink.services.access import OWNER, Access, NotAllowedError
from systhink.services.journal import Journal
from systhink.services.lookup import NotFoundError
from systhink.services.maps import Maps
from systhink.web.api import make_api
from systhink.web.login import COOKIE, acting_as, is_open, make_login, turn_away
from systhink.web.pages import make_pages, make_templates

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
SECURITY_HEADERS = {
    # Lớp chặn cuối: dù một đoạn script lọt được vào trang thì trình duyệt cũng không chạy nó.
    "content-security-policy": "default-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "same-origin",
}


async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Chặn trang web khác gửi form ghi dữ liệu vào app đang chạy trên máy người dùng."""
    site = request.headers.get("sec-fetch-site", "none")
    if request.method not in SAFE_METHODS and site not in {"same-origin", "none"}:
        return Response("Yêu cầu từ trang khác bị từ chối.", status_code=403)
    response = await call_next(request)
    if not request.url.path.startswith("/docs"):
        response.headers.update(SECURITY_HEADERS)
    return response


def _wants_json(request: Request) -> bool:
    return request.url.path.startswith("/api/")


def _error_page(message: str, status: int) -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><html lang="vi"><meta charset="utf-8"><title>systhink</title>'
        '<link rel="stylesheet" href="/static/app.css">'
        f'<main class="card"><p role="alert">{escape(message)}</p>'
        '<p><a href="/">Về trang chính</a></p></main></html>',
        status_code=status,
    )


def create_app(
    journal: Journal, allowed_hosts: list[str], access: Access | None = None, *, https: bool = False
) -> FastAPI:
    """Không có access thì app không đòi đăng nhập, chỉ hợp khi chạy trên máy của bạn."""
    app = FastAPI(title="systhink", version="0.1.0")
    templates = make_templates(journal)
    if access is None:

        @app.middleware("http")
        async def everyone_is_the_owner(
            request: Request, call_next: Callable[[Request], Awaitable[Response]]
        ) -> Response:
            with acting_as(OWNER):
                return await call_next(request)

    else:
        keeper = access

        @app.middleware("http")
        async def require_login(
            request: Request, call_next: Callable[[Request], Awaitable[Response]]
        ) -> Response:
            if is_open(request.url.path):
                return await call_next(request)
            session = request.cookies.get(COOKIE, "")
            person = await run_in_threadpool(keeper.person_of, session)
            if person is None:
                return turn_away(request)
            request.state.person = person
            with acting_as(person.user_id):
                return await call_next(request)

        app.include_router(make_login(access, templates, secure=https))
    # Thêm sau nên nằm ngoài: trang đăng nhập cũng được bảo vệ khỏi form của trang khác.
    app.middleware("http")(guard)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

    @app.exception_handler(NotFoundError)
    async def not_found(request: Request, error: NotFoundError) -> Response:
        if _wants_json(request):
            return JSONResponse({"detail": str(error)}, 404)
        return _error_page(str(error), 404)

    @app.exception_handler(NotAllowedError)
    async def not_allowed(_request: Request, _error: NotAllowedError) -> Response:
        return _error_page("Chỉ chủ app mới mở được trang này.", 403)

    @app.exception_handler(RuleViolationError)
    async def rule_violation(request: Request, error: RuleViolationError) -> Response:
        if _wants_json(request):
            return JSONResponse({"detail": str(error)}, 409)
        return _error_page(str(error), 409)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError) -> Response:
        for problem in error.errors():
            # Dữ liệu đúng kiểu nhưng trái luật, ví dụ ngày đánh giá trước ngày bắt đầu.
            if isinstance(reason := problem.get("ctx", {}).get("error"), RuleViolationError):
                return await rule_violation(request, reason)
        if _wants_json(request):
            return await request_validation_exception_handler(request, error)
        return _error_page("Có ô chưa điền hoặc điền chưa đúng. Hãy quay lại và kiểm tra.", 422)

    @app.get("/healthz")
    def health() -> dict[str, str]:
        # Đọc thử database: tiến trình còn sống mà không đọc được dữ liệu thì vẫn là hỏng.
        with acting_as(OWNER), journal.store.transaction() as tx:
            tx.get(Problem, "")
        return {"status": "ok"}

    maps = Maps(journal.store, journal.ids)
    app.include_router(make_api(journal, maps))
    app.include_router(make_pages(journal, maps, templates))
    return app
