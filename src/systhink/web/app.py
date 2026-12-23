from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import AwareDatetime, BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from systhink.domain.problem import Problem
from systhink.domain.text import MAX_TITLE_LENGTH, NOT_BLANK_PATTERN, InvalidTitleError
from systhink.services.problems import ProblemService

HERE = Path(__file__).parent
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class ProblemIn(BaseModel):
    title: str = Field(min_length=1, max_length=MAX_TITLE_LENGTH, pattern=NOT_BLANK_PATTERN)


class ProblemOut(BaseModel):
    id: str
    title: str
    created_at: AwareDatetime

    @classmethod
    def of(cls, problem: Problem) -> "ProblemOut":
        return cls(id=problem.id, title=problem.title, created_at=problem.created_at)


async def reject_cross_site_writes(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Chặn trang web khác gửi form ghi dữ liệu vào app đang chạy trên máy người dùng."""
    site = request.headers.get("sec-fetch-site", "none")
    if request.method not in SAFE_METHODS and site not in {"same-origin", "none"}:
        return Response("Yêu cầu từ trang khác bị từ chối.", status_code=403)
    return await call_next(request)


def create_app(problems: ProblemService, allowed_hosts: list[str]) -> FastAPI:
    app = FastAPI(title="systhink", version="0.0.1")
    app.middleware("http")(reject_cross_site_writes)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post(
        "/api/problems",
        status_code=201,
        responses={
            400: {"description": "Nội dung gửi lên không phải JSON hợp lệ"},
            201: {
                "links": {
                    "GetProblem": {
                        "operationId": "get_problem",
                        "parameters": {"problem_id": "$response.body#/id"},
                    }
                }
            },
        },
    )
    def create_problem(body: ProblemIn) -> ProblemOut:
        return ProblemOut.of(problems.create(body.title))

    @app.get("/api/problems")
    def list_problems() -> list[ProblemOut]:
        return [ProblemOut.of(p) for p in problems.list_all()]

    @app.get(
        "/api/problems/{problem_id}",
        operation_id="get_problem",
        responses={404: {"description": "Không có vấn đề này"}},
    )
    def get_problem(problem_id: str) -> ProblemOut:
        problem = problems.get(problem_id)
        if problem is None:
            raise HTTPException(404, "Không có vấn đề này.")
        return ProblemOut.of(problem)

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def home(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request, "home.html", {"problems": problems.list_all(), "error": None}
        )

    @app.post("/problems", response_class=HTMLResponse, include_in_schema=False)
    def add_problem(request: Request, title: Annotated[str, Form()] = "") -> HTMLResponse:
        error = None
        try:
            problems.create(title)
        except InvalidTitleError as invalid:
            error = str(invalid)
        return templates.TemplateResponse(
            request, "_problems.html", {"problems": problems.list_all(), "error": error}
        )

    return app
