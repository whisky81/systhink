from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import TypeAdapter, ValidationError

from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import Level, Outcome
from systhink.domain.note import LESSONS
from systhink.domain.snapshot import Snapshot
from systhink.domain.text import InvalidTitleError
from systhink.services.journal import ChangePlan, Journal, NoteDraft
from systhink.web.api import (
    MAX_DELAY_DAYS,
    MAX_NOTE,
    MAX_TEXT,
    Amount,
    DelayDays,
    Lesson,
    NoteBody,
    Text,
    Title,
)
from systhink.web.export import to_markdown
from systhink.web.markdown import render

MAX_IMPORT_BYTES = 20_000_000
LEVELS = {
    Level.AMOUNT: ("Lượng", "Làm nhiều hơn hoặc ít hơn một chút"),
    Level.HABIT: ("Thói quen", "Việc làm mỗi ngày mà không cần quyết định"),
    Level.RULE: ("Quy tắc", "Quyết định một lần để khỏi quyết định lại"),
    Level.PURPOSE: ("Mục đích", "Điều cả hệ thống đang cố đạt được"),
}
OUTCOMES = {
    Outcome.WORKED: "Có tác dụng",
    Outcome.FAILED: "Không tác dụng",
    Outcome.ABANDONED: "Bỏ giữa chừng",
}
_SNAPSHOT = TypeAdapter(Snapshot)


def make_pages(journal: Journal) -> APIRouter:  # noqa: PLR0915
    pages = APIRouter(include_in_schema=False)
    templates = Jinja2Templates(directory=Path(__file__).parent / "templates")

    def local_time(moment: datetime) -> str:
        return f"{moment.astimezone(journal.zone):%H:%M, %d/%m/%Y}"

    templates.env.filters |= {
        "ngay": lambda day: f"{day:%d/%m/%Y}",
        "luc": local_time,
        "markdown": render,
    }
    templates.env.globals |= {
        "LEVELS": LEVELS,
        "LESSONS": LESSONS,
        "OUTCOMES": OUTCOMES,
        "MAX_TEXT": MAX_TEXT,
        "MAX_NOTE": MAX_NOTE,
        "MAX_DELAY_DAYS": MAX_DELAY_DAYS,
    }

    def show(request: Request, name: str, status: int = 200, **values: Any) -> Response:
        context = {"today": journal.today(), "error": None, "form": {}, **values}
        return templates.TemplateResponse(request, name, context, status_code=status)

    def home_page(request: Request, **extra: Any) -> Response:
        return show(request, "home.html", problems=journal.problems(), **extra)

    def problem_page(request: Request, problem_id: str, **extra: Any) -> Response:
        return show(request, "problem.html", view=journal.problem(problem_id), **extra)

    def notes_page(
        request: Request, q: str = "", lesson: int | None = None, **extra: Any
    ) -> Response:
        found = journal.notes(q, lesson)
        titles = {view.problem.id: view.problem.title for view in journal.problems()}
        values: dict[str, Any] = {"notes": found, "q": q, "lesson": lesson, "titles": titles}
        return show(request, "notes.html", **values, **extra)

    def data_page(request: Request, **extra: Any) -> Response:
        return show(request, "data.html", empty=journal.export() == Snapshot(), **extra)

    def act(action: Callable[[], object], goto: str, again: Callable[..., Response]) -> Response:
        """Xong thì chuyển trang. Trái luật thì hiện lại đúng trang đó kèm lý do."""
        try:
            action()
        except (RuleViolationError, InvalidTitleError) as reason:
            return again(error=str(reason), status=409)
        return RedirectResponse(goto, status_code=303)

    # Trang chính

    @pages.get("/")
    def home(request: Request) -> Response:
        return home_page(request)

    @pages.post("/problems")
    def create_problem(request: Request, title: Annotated[str, Form()] = "") -> Response:
        return act(
            lambda: journal.create_problem(title, happened_now=True),
            "/",
            lambda **extra: home_page(request, form={"title": title}, **extra),
        )

    # Một vấn đề

    @pages.get("/problems/{problem_id}")
    def problem(request: Request, problem_id: str) -> Response:
        return problem_page(request, problem_id)

    @pages.post("/problems/{problem_id}/again")
    def happened_again(request: Request, problem_id: str) -> Response:
        return act(
            lambda: journal.record_event(problem_id, ""),
            f"/problems/{problem_id}#su-kien",
            lambda **extra: problem_page(request, problem_id, **extra),
        )

    @pages.post("/problems/{problem_id}/events")
    def record_event(
        request: Request,
        problem_id: str,
        what: Annotated[Text, Form()] = "",
        just_before: Annotated[Text, Form()] = "",
        occurred_at: Annotated[datetime | None, Form()] = None,
    ) -> Response:
        moment = occurred_at.replace(tzinfo=journal.zone) if occurred_at else None
        return act(
            lambda: journal.record_event(problem_id, what, just_before, moment),
            f"/problems/{problem_id}#su-kien",
            lambda **extra: problem_page(request, problem_id, **extra),
        )

    @pages.post("/problems/{problem_id}/events/{event_id}")
    def explain_event(
        request: Request,
        problem_id: str,
        event_id: str,
        what: Annotated[Text, Form()] = "",
        just_before: Annotated[Text, Form()] = "",
    ) -> Response:
        return act(
            lambda: journal.explain_event(event_id, what, just_before),
            f"/problems/{problem_id}#su-kien",
            lambda **extra: problem_page(request, problem_id, **extra),
        )

    @pages.post("/problems/{problem_id}/events/{event_id}/delete")
    def delete_event(problem_id: str, event_id: str) -> Response:
        journal.delete_event(event_id)
        return RedirectResponse(f"/problems/{problem_id}#su-kien", status_code=303)

    @pages.post("/problems/{problem_id}/purpose")
    def set_purpose(problem_id: str, purpose: Annotated[Text, Form()] = "") -> Response:
        journal.set_purpose(problem_id, purpose)
        return RedirectResponse(f"/problems/{problem_id}", status_code=303)

    @pages.post("/problems/{problem_id}/close")
    def close_problem(request: Request, problem_id: str) -> Response:
        return act(
            lambda: journal.close_problem(problem_id),
            f"/problems/{problem_id}",
            lambda **extra: problem_page(request, problem_id, **extra),
        )

    @pages.post("/problems/{problem_id}/changes")
    def start_change(  # noqa: PLR0913, PLR0917
        request: Request,
        problem_id: str,
        action: Annotated[Title, Form()],
        level: Annotated[Level, Form()],
        review_after_days: Annotated[DelayDays, Form()],
        one_time: Annotated[bool, Form()] = False,
        when: Annotated[Text, Form()] = "",
        easier: Annotated[Text, Form()] = "",
        slack: Annotated[Text, Form()] = "",
    ) -> Response:
        plan = ChangePlan(action, level, review_after_days, one_time, when, easier, slack)
        typed = {"action": action, "when": when, "easier": easier, "slack": slack}
        return act(
            lambda: journal.start_change(problem_id, plan),
            f"/problems/{problem_id}#thay-doi",
            lambda **extra: problem_page(request, problem_id, form=typed, **extra),
        )

    @pages.post("/problems/{problem_id}/changes/{change_id}/check-in")
    def check_in(  # noqa: PLR0913, PLR0917
        request: Request,
        problem_id: str,
        change_id: str,
        day: Annotated[date, Form()],
        done: Annotated[bool, Form()],
        back: Annotated[str, Form()] = "",
    ) -> Response:
        return act(
            lambda: journal.check_in(change_id, day, done),
            "/" if back == "home" else f"/problems/{problem_id}#thay-doi",
            lambda **extra: problem_page(request, problem_id, **extra),
        )

    @pages.post("/problems/{problem_id}/changes/{change_id}/review")
    def review_change(
        request: Request,
        problem_id: str,
        change_id: str,
        outcome: Annotated[Outcome, Form()],
        learned: Annotated[Text, Form()] = "",
    ) -> Response:
        return act(
            lambda: journal.review_change(change_id, outcome, learned),
            f"/problems/{problem_id}#thay-doi",
            lambda **extra: problem_page(request, problem_id, **extra),
        )

    @pages.post("/problems/{problem_id}/quick-fixes")
    def use_quick_fix(
        request: Request,
        problem_id: str,
        used_on: Annotated[date, Form()],
        amount: Annotated[Amount | None, Form()] = None,
    ) -> Response:
        return act(
            lambda: journal.use_quick_fix(problem_id, used_on, amount),
            f"/problems/{problem_id}#sua-nhanh",
            lambda **extra: problem_page(request, problem_id, **extra),
        )

    @pages.post("/problems/{problem_id}/quick-fixes/{use_id}/delete")
    def delete_quick_fix(problem_id: str, use_id: str) -> Response:
        journal.delete_quick_fix(use_id)
        return RedirectResponse(f"/problems/{problem_id}#sua-nhanh", status_code=303)

    # Ghi chú

    @pages.get("/notes")
    def notes(request: Request, q: str = "", lesson: str = "") -> Response:
        # Ô chọn "mọi bài" gửi lên chuỗi rỗng.
        return notes_page(request, q[:200], int(lesson) if lesson in map(str, LESSONS) else None)

    @pages.post("/notes")
    def write_note(
        request: Request,
        body: Annotated[NoteBody, Form()],
        lesson: Annotated[Lesson | None, Form()] = None,
        problem_id: Annotated[str | None, Form()] = None,
    ) -> Response:
        return act(
            lambda: journal.write_note(NoteDraft(body, lesson, problem_id)),
            f"/problems/{problem_id}#ghi-chu" if problem_id else "/notes",
            lambda **extra: notes_page(request, **extra),
        )

    @pages.get("/notes/{note_id}")
    def edit_note(request: Request, note_id: str) -> Response:
        return show(request, "note.html", note=journal.note(note_id))

    @pages.post("/notes/{note_id}")
    def rewrite_note(
        request: Request,
        note_id: str,
        body: Annotated[NoteBody, Form()],
        lesson: Annotated[Lesson | None, Form()] = None,
    ) -> Response:
        return act(
            lambda: journal.rewrite_note(note_id, body, lesson),
            "/notes",
            lambda **extra: show(request, "note.html", note=journal.note(note_id), **extra),
        )

    @pages.post("/notes/{note_id}/delete")
    def delete_note(note_id: str) -> Response:
        journal.delete_note(note_id)
        return RedirectResponse("/notes", status_code=303)

    # Dữ liệu

    @pages.get("/data")
    def data(request: Request) -> Response:
        return data_page(request)

    @pages.get("/data/systhink.json")
    def download_json() -> Response:
        content = _SNAPSHOT.dump_json(journal.export(), indent=2)
        return _download(content, "application/json", f"systhink-{journal.today()}.json")

    @pages.get("/data/systhink.md")
    def download_markdown() -> Response:
        content = to_markdown(journal.export(), journal.zone).encode()
        return _download(content, "text/markdown", f"systhink-{journal.today()}.md")

    @pages.post("/data/import")
    def restore(request: Request, file: Annotated[UploadFile, File()]) -> Response:
        def load() -> None:
            content = file.file.read(MAX_IMPORT_BYTES + 1)
            if len(content) > MAX_IMPORT_BYTES:
                raise RuleViolationError("File quá lớn.")
            journal.restore(read_snapshot(content))

        return act(load, "/", lambda **extra: data_page(request, **extra))

    return pages


def read_snapshot(content: bytes) -> Snapshot:
    try:
        return _SNAPSHOT.validate_json(content)
    except ValidationError as invalid:
        first = invalid.errors()[0]
        reason = first.get("ctx", {}).get("error")
        if isinstance(reason, RuleViolationError):
            raise RuleViolationError(f"File không dùng được. {reason}") from invalid
        where = ".".join(str(part) for part in first["loc"]) or "đầu file"
        raise RuleViolationError(f"File không đúng định dạng, lỗi ở {where}.") from invalid


def _download(content: bytes, media_type: str, filename: str) -> Response:
    headers = {"content-disposition": f'attachment; filename="{filename}"'}
    return Response(content, media_type=media_type, headers=headers)
