import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from pydantic import TypeAdapter, ValidationError

from systhink.content.lessons import HOOKS, PARTS
from systhink.domain.bottleneck import find_bottleneck, parse_steps
from systhink.domain.causal import LoopKind
from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import Level, Outcome
from systhink.domain.note import LESSONS
from systhink.domain.simulation import MAX_MONEY, TOM, Scenario, compare
from systhink.domain.snapshot import Snapshot
from systhink.domain.system_map import MAX_NAME, SAMPLES, Relation
from systhink.domain.text import MAX_TITLE_LENGTH
from systhink.domain.wiki import by_key, code_of, name_of, tags_in
from systhink.services.journal import ChangePlan, Journal
from systhink.services.lookup import NotFoundError
from systhink.services.maps import Maps
from systhink.web.api import (
    MAX_DELAY_DAYS,
    MAX_NOTE,
    MAX_TEXT,
    Amount,
    DelayDays,
    Text,
    Title,
)
from systhink.web.chart import crossing, draw, money
from systhink.web.export import to_markdown
from systhink.web.login import is_guest
from systhink.web.markdown import Find, render
from systhink.web.respond import act
from systhink.web.vault import Upload, pack, unpack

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
RELATIONS = {
    Relation.MORE: "làm tăng",
    Relation.LESS: "làm giảm",
    Relation.FLOW: "chảy vào",
}
LOOPS = {
    LoopKind.REINFORCING: ("Củng cố", "Tự nuôi chính nó, nên để yên thì ngày càng nhanh."),
    LoopKind.BALANCING: ("Cân bằng", "Kéo mọi thứ về mức cũ, nên chỉ cố thêm thì không thắng."),
}
MAX_STEPS_TEXT = 4_000
_SNAPSHOT = TypeAdapter(Snapshot)


def words(message: str, /, **values: object) -> Markup:
    """Câu viết sẵn trong app nên được phép có thẻ HTML. Giá trị điền vào thì luôn thoát ký tự."""
    text = Markup(message)  # noqa: S704
    return text.format(**values) if values else text


def make_templates(journal: Journal) -> Jinja2Templates:
    templates = Jinja2Templates(directory=Path(__file__).parent / "templates")

    def local_time(moment: datetime) -> str:
        return f"{moment.astimezone(journal.zone):%H:%M, %d/%m/%Y}"

    def note_finder() -> Find:
        known = by_key(journal.notes())
        return lambda name: known[name].id if name in known else None

    templates.env.filters |= {
        "ngay": lambda day: f"{day:%d/%m/%Y}",
        "luc": local_time,
        "gio": lambda moment: f"{moment.astimezone(journal.zone):%H:%M:%S}",
        "markdown": render,
        "tien": money,
        "so": lambda number: f"{number:,}".replace(",", "."),
    }
    templates.env.globals |= {
        "_": words,
        "note_finder": note_finder,
        "is_guest": is_guest,
        "name_of": name_of,
        "code_of": code_of,
        "tags_in": tags_in,
        "MAX_TITLE_LENGTH": MAX_TITLE_LENGTH,
        "LEVELS": LEVELS,
        "LESSONS": LESSONS,
        "PARTS": PARTS,
        "HOOKS": HOOKS,
        "OUTCOMES": OUTCOMES,
        "MAX_TEXT": MAX_TEXT,
        "MAX_NOTE": MAX_NOTE,
        "MAX_DELAY_DAYS": MAX_DELAY_DAYS,
        "RELATIONS": RELATIONS,
        "LOOPS": LOOPS,
        "SAMPLES": SAMPLES,
        "MAX_NAME": MAX_NAME,
        "MAX_MONEY": MAX_MONEY,
    }
    return templates


def make_pages(journal: Journal, maps: Maps, templates: Jinja2Templates) -> APIRouter:  # noqa: PLR0915
    pages = APIRouter(include_in_schema=False)

    def show(request: Request, name: str, status: int = 200, **values: Any) -> Response:
        context = {"today": journal.today(), "error": None, "form": {}, **values}
        return templates.TemplateResponse(request, name, context, status_code=status)

    def home_page(request: Request, **extra: Any) -> Response:
        return show(request, "home.html", problems=journal.problems(), **extra)

    def problem_page(request: Request, problem_id: str, **extra: Any) -> Response:
        values: dict[str, Any] = {"map": maps.view(problem_id)}
        values["view"] = journal.problem(problem_id)
        return show(request, "problem.html", **values, **extra)

    def data_page(request: Request, **extra: Any) -> Response:
        return show(request, "data.html", empty=journal.export() == Snapshot(), **extra)

    # Trang chính

    @pages.get("/")
    def home(request: Request) -> Response:
        return lesson_list(request) if is_guest() else home_page(request)

    @pages.post("/problems")
    def create_problem(request: Request, title: Annotated[str, Form()] = "") -> Response:
        return act(
            lambda: journal.create_problem(title, happened_now=True),
            "/",
            lambda **extra: home_page(request, form={"title": title}, **extra),
        )

    # Một vấn đề

    @pages.get("/problems/{problem_id}")
    def problem(request: Request, problem_id: str, change: str = "") -> Response:
        """change: muốn thử thay đổi luôn dù chưa vẽ, nên mở sẵn form đó."""
        return problem_page(request, problem_id, trying=bool(change))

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

    @pages.post("/problems/{problem_id}/delete")
    def delete_problem(problem_id: str) -> Response:
        journal.delete_problem(problem_id)
        return RedirectResponse("/", status_code=303)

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
            lambda **extra: problem_page(request, problem_id, form=typed, trying=True, **extra),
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

    # Mô phỏng

    def simulation(request: Request, scenario: Scenario) -> Response:
        result = compare(scenario)
        return show(
            request, "simulate.html", f=scenario, chart=draw(result), crossing=crossing(result)
        )

    @pages.get("/simulate")
    def tom(request: Request) -> Response:
        return simulation(request, TOM)

    # POST dù không ghi gì: thu nhập và chi tiêu không nên nằm trên địa chỉ trang.
    @pages.post("/simulate")
    def run_simulation(  # noqa: PLR0913, PLR0917
        request: Request,
        months: Annotated[int, Form()] = TOM.months,
        start: Annotated[int, Form()] = TOM.start,
        income: Annotated[int, Form()] = TOM.income,
        spending: Annotated[int, Form()] = TOM.spending,
        later_income: Annotated[str, Form()] = "",
        later_from: Annotated[int, Form()] = TOM.later_from,
        drift: Annotated[int, Form()] = TOM.drift,
        interest: Annotated[int, Form()] = TOM.interest,
        transfer: Annotated[int, Form()] = TOM.transfer,
        transfer_from: Annotated[int, Form()] = TOM.transfer_from,
    ) -> Response:
        try:
            scenario = Scenario(
                months=months,
                start=start,
                income=income,
                spending=spending,
                # Ô để trống gửi lên chuỗi rỗng, nghĩa là thu nhập không đổi.
                later_income=_whole_number(later_income) if later_income.strip() else None,
                later_from=later_from,
                drift=drift,
                interest=interest,
                transfer=transfer,
                transfer_from=transfer_from,
            )
        except RuleViolationError as reason:
            return show(request, "simulate.html", 409, f=TOM, chart=None, error=str(reason))
        return simulation(request, scenario)

    # Bài học

    @pages.get("/lessons")
    def lessons(request: Request) -> Response:
        return lesson_list(request)

    def lesson_list(request: Request) -> Response:
        written = Counter(() if is_guest() else (note.lesson for note in journal.notes()))
        return show(request, "lessons.html", written=written)

    @pages.get("/lessons/{number}")
    def lesson(request: Request, number: int) -> Response:
        return lesson_page(request, number)

    @pages.post("/lessons/{number}")
    def try_lesson(request: Request, number: int, steps: Annotated[str, Form()] = "") -> Response:
        return lesson_page(request, number, steps)

    def lesson_page(request: Request, number: int, steps: str = "") -> Response:
        if number not in LESSONS:
            raise NotFoundError("Không có bài học này.")
        values: dict[str, Any] = {"steps": steps[:MAX_STEPS_TEXT], "bottleneck": None}
        if values["steps"].strip():
            try:
                values["bottleneck"] = find_bottleneck(parse_steps(values["steps"]))
            except RuleViolationError as reason:
                values["error"] = str(reason)
        if not is_guest():
            values["notes"] = journal.notes(lesson=number)
            values["titles"] = {v.problem.id: v.problem.title for v in journal.problems()}
        return show(request, "lesson.html", number=number, **values)

    # Dữ liệu

    @pages.get("/data")
    def data(request: Request) -> Response:
        return data_page(request)

    @pages.get("/data/systhink.json")
    def download_json() -> Response:
        content = _SNAPSHOT.dump_json(journal.export(), indent=2)
        return download(content, "application/json", f"systhink-{journal.today()}.json")

    @pages.get("/data/systhink.md")
    def download_markdown() -> Response:
        content = to_markdown(journal.export(), journal.zone).encode()
        return download(content, "text/markdown", f"systhink-{journal.today()}.md")

    @pages.post("/data/import")
    def restore(request: Request, file: Annotated[UploadFile, File()]) -> Response:
        def load() -> None:
            content = file.file.read(MAX_IMPORT_BYTES + 1)
            if len(content) > MAX_IMPORT_BYTES:
                raise RuleViolationError("File quá lớn.")
            journal.restore(read_snapshot(content))

        return act(load, "/", lambda **extra: data_page(request, **extra))

    @pages.get("/data/ghi-chu.zip")
    def download_notes() -> Response:
        content = pack(journal.export().notes)
        return download(content, "application/zip", f"ghi-chu-{journal.today()}.zip")

    @pages.post("/data/notes")
    def import_notes(request: Request, files: Annotated[list[UploadFile], File()]) -> Response:
        return act(
            lambda: journal.import_notes(
                unpack(Upload(f.filename or "", f.file.read(MAX_IMPORT_BYTES + 1)) for f in files)
            ),
            "/notes",
            lambda **extra: data_page(request, **extra),
        )

    return pages


def _whole_number(text: str) -> int:
    if not re.fullmatch(r"[0-9]{1,13}", text):
        raise RuleViolationError("Thu nhập mới phải là một số nguyên không âm.")
    return int(text)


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


def download(content: bytes, media_type: str, filename: str) -> Response:
    headers = {"content-disposition": f'attachment; filename="{filename}"'}
    return Response(content, media_type=media_type, headers=headers)
