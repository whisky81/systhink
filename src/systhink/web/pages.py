import re
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import Response
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape
from pydantic import TypeAdapter, ValidationError

from systhink.content.lessons import HOOKS, PARTS
from systhink.domain.bottleneck import find_bottleneck, parse_steps
from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import Level, Outcome
from systhink.domain.language import WORLD
from systhink.domain.note import LESSONS
from systhink.domain.simulation import MAX_MONEY, TOM, Scenario, compare
from systhink.domain.snapshot import Snapshot
from systhink.domain.system_map import MAX_NAME, SAMPLES
from systhink.domain.text import MAX_TITLE_LENGTH, InvalidTitleError, opening
from systhink.domain.wiki import HEADLINE, brief, by_key, code_of, name_of, tags_in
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
from systhink.web.assets import STATIC
from systhink.web.chart import crossing, draw
from systhink.web.demo import demo
from systhink.web.export import to_markdown
from systhink.web.login import is_guest
from systhink.web.markdown import Find, marked, render
from systhink.web.names import LOOPS, OUTCOMES, RELATIONS
from systhink.web.respond import act, go
from systhink.web.systems import loop_named, where_to_start
from systhink.web.vault import Upload, pack, unpack
from systhink.words import (
    LANGUAGES,
    book,
    day,
    language,
    local,
    moment,
    number,
    say,
    sentence,
    speaking,
    tell,
)

MAX_IMPORT_BYTES = 20_000_000
MAX_STEPS_TEXT = 4_000
_SNAPSHOT = TypeAdapter(Snapshot)


def words(message: str, /, **values: object) -> Markup:
    """Câu viết sẵn trong app nên được phép có thẻ HTML. Giá trị điền vào thì luôn thoát ký tự."""
    if message not in book(WORLD):
        # Không phải câu của app thì có thể là chữ người dùng gõ.
        return escape(message)
    text = Markup(sentence(message, values))  # noqa: S704 (câu của app, vừa kiểm ở trên)
    return text.format(**{name: local(value) for name, value in values.items()}) if values else text


def asked_in(code: str) -> str:
    """Câu hỏi viết bằng chính ngôn ngữ đang được mời, để người đọc nó hiểu được."""
    with speaking(code):
        return say("Đọc trang này bằng tiếng Việt?")


def make_templates(journal: Journal) -> Jinja2Templates:
    templates = Jinja2Templates(directory=Path(__file__).parent / "templates")

    def local_time(when: datetime) -> str:
        return moment(when.astimezone(journal.zone()))

    def note_finder() -> Find:
        known = by_key(journal.notes())
        return lambda name: known[name].id if name in known else None

    def known_names() -> list[str]:
        """Mới nhất trước."""
        return [note.title for note in journal.notes() if note.title]

    templates.env.filters |= {
        "ngay": day,
        "luc": local_time,
        "gio": lambda when: f"{when.astimezone(journal.zone()):%H:%M:%S}",
        # Đúng dạng mà ô chọn ngày giờ của trình duyệt cần.
        "o_gio": lambda when: f"{when.astimezone(journal.zone()):%Y-%m-%dT%H:%M}",
        "marked": marked,
        "markdown": render,
        "opening": opening,
        "so": number,
    }
    templates.env.globals |= {
        "_": words,
        "language": language,
        "asked_in": asked_in,
        "LANGUAGES": LANGUAGES,
        "STATIC": STATIC,
        "note_finder": note_finder,
        "known_names": known_names,
        "is_guest": is_guest,
        "name_of": name_of,
        "HEADLINE": HEADLINE,
        "brief": brief,
        "code_of": code_of,
        "tags_in": tags_in,
        "MAX_TITLE_LENGTH": MAX_TITLE_LENGTH,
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


def starter(journal: Journal) -> Callable[[str], str]:
    """Người mới gõ chuyện của mình ở trang đầu rồi mới đăng nhập. Vào tới nơi thì chuyện đó đã được
    ghi, và trang của nó đang hỏi câu đầu tiên."""

    def begin(story: str) -> str:
        try:
            return f"/problems/{journal.create_problem(story, happened_now=True).id}"
        except (RuleViolationError, InvalidTitleError):
            # Trang chính có ô để gõ lại, và ô đó nói rõ vì sao.
            return "/"

    return begin


def make_pages(journal: Journal, maps: Maps, templates: Jinja2Templates) -> APIRouter:  # noqa: PLR0915
    pages = APIRouter(include_in_schema=False)

    def show(request: Request, name: str, status: int = 200, **values: Any) -> Response:
        context = {"today": journal.today(), "error": None, "form": {}, "late": None, **values}
        return templates.TemplateResponse(request, name, context, status_code=status)

    def home_page(request: Request, **extra: Any) -> Response:
        return show(request, "home.html", problems=journal.problems(), **extra)

    def problem_page(
        request: Request, problem_id: str, loop: str = "", noted: str = "", **extra: Any
    ) -> Response:
        """loop: vòng lặp muốn sửa. noted: lần vừa ghi, để hỏi ngay trước đó có gì."""
        system, view = maps.view(problem_id), journal.problem(problem_id)
        failed = sum(change.intervention.outcome is Outcome.FAILED for change in view.changes)
        values: dict[str, Any] = {
            "map": system,
            "view": view,
            "start_at": where_to_start(system, loop_named(system, loop), skip=failed),
            "noted": next((event for event in view.events if event.id == noted), None),
        }
        return show(request, "problem.html", **values, **extra)

    def here(clock: datetime | None) -> datetime | None:
        """Giờ gõ trên form là giờ nơi người dùng đang ở."""
        return clock.replace(tzinfo=journal.zone()) if clock else None

    def moved(
        problem_id: str, event_id: str, on: date | None, at: datetime | None
    ) -> datetime | None:
        """Lúc xảy ra mà người dùng vừa đổi, None là vẫn thế. on: chỉ đổi ngày, giữ giờ đã ghi."""
        events = {event.id: event for event in journal.problem(problem_id).events}
        if (event := events.get(event_id)) is None:
            return None
        old = event.occurred_at.astimezone(journal.zone()).replace(tzinfo=None)
        new = datetime.combine(on, old.time()) if on else at
        # Ô chọn giờ chỉ ghi tới phút. Không ai đổi thì giữ nguyên cả giây.
        same = new is None or f"{new:%F %R}" == f"{old:%F %R}"
        return None if same else here(new)

    def data_page(request: Request, **extra: Any) -> Response:
        return show(request, "data.html", empty=journal.export() == Snapshot(), **extra)

    # Trang chính

    @pages.get("/")
    def home(request: Request) -> Response:
        return show(request, "welcome.html", demo=demo()) if is_guest() else home_page(request)

    @pages.post("/problems")
    def create_problem(request: Request, title: Annotated[str, Form()] = "") -> Response:
        return act(
            lambda: journal.create_problem(title, happened_now=True),
            lambda made: f"/problems/{made.id}",
            lambda **extra: home_page(request, form={"title": title}, **extra),
        )

    # Một vấn đề

    @pages.get("/problems/{problem_id}")
    def problem(
        request: Request, problem_id: str, change: str = "", loop: str = "", noted: str = ""
    ) -> Response:
        """change: muốn thử thay đổi luôn dù chưa vẽ, nên mở sẵn form đó."""
        return problem_page(request, problem_id, loop, noted, trying=bool(change))

    @pages.post("/problems/{problem_id}/again")
    def happened_again(request: Request, problem_id: str) -> Response:
        return act(
            lambda: journal.record_event(problem_id, ""),
            lambda made: f"/problems/{problem_id}?noted={made.id}#tiep",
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
        typed = {"occurred_at": occurred_at, "just_before": just_before}
        return act(
            lambda: journal.record_event(problem_id, what, just_before, here(occurred_at)),
            f"/problems/{problem_id}#su-kien",
            lambda **extra: problem_page(request, problem_id, late=typed, **extra),
        )

    @pages.post("/problems/{problem_id}/events/{event_id}")
    def explain_event(  # noqa: PLR0913, PLR0917
        request: Request,
        problem_id: str,
        event_id: str,
        what: Annotated[Text, Form()] = "",
        just_before: Annotated[Text, Form()] = "",
        occurred_at: Annotated[datetime | None, Form()] = None,
        on: Annotated[date | None, Form()] = None,
    ) -> Response:
        return act(
            lambda: journal.explain_event(
                event_id, what, just_before, moved(problem_id, event_id, on, occurred_at)
            ),
            f"/problems/{problem_id}#su-kien",
            lambda **extra: problem_page(request, problem_id, **extra),
        )

    @pages.post("/problems/{problem_id}/events/{event_id}/delete")
    def delete_event(problem_id: str, event_id: str) -> Response:
        journal.delete_event(event_id)
        return go(f"/problems/{problem_id}#su-kien")

    @pages.post("/problems/{problem_id}/title")
    def rename_problem(
        request: Request, problem_id: str, title: Annotated[str, Form()] = ""
    ) -> Response:
        return act(
            lambda: journal.rename_problem(problem_id, title),
            f"/problems/{problem_id}",
            lambda **extra: problem_page(request, problem_id, **extra),
        )

    @pages.post("/problems/{problem_id}/purpose")
    def set_purpose(problem_id: str, purpose: Annotated[Text, Form()] = "") -> Response:
        journal.set_purpose(problem_id, purpose)
        return go(f"/problems/{problem_id}")

    @pages.post("/problems/{problem_id}/close")
    def close_problem(request: Request, problem_id: str) -> Response:
        return act(
            lambda: journal.close_problem(problem_id),
            f"/problems/{problem_id}",
            lambda **extra: problem_page(request, problem_id, **extra),
        )

    @pages.post("/problems/{problem_id}/open")
    def reopen_problem(problem_id: str) -> Response:
        journal.reopen_problem(problem_id)
        return go(f"/problems/{problem_id}#tiep")

    @pages.post("/problems/{problem_id}/delete")
    def delete_problem(problem_id: str) -> Response:
        journal.delete_problem(problem_id)
        return go("/")

    @pages.post("/problems/{problem_id}/changes")
    def start_change(  # noqa: PLR0913, PLR0917
        request: Request,
        problem_id: str,
        action: Annotated[Title, Form()],
        review_after_days: Annotated[DelayDays, Form()],
        level: Annotated[Level | None, Form()] = None,
        one_time: Annotated[bool, Form()] = False,
        when: Annotated[Text, Form()] = "",
        easier: Annotated[Text, Form()] = "",
        slack: Annotated[Text, Form()] = "",
    ) -> Response:
        plan = ChangePlan(action, level, review_after_days, one_time, when, easier, slack)
        typed = {
            "action": action,
            "days": review_after_days,
            "one_time": one_time,
            "when": when,
            "easier": easier,
            "slack": slack,
        }
        return act(
            lambda: journal.start_change(problem_id, plan),
            f"/problems/{problem_id}#tiep",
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
            "/" if back == "home" else f"/problems/{problem_id}#tiep",
            lambda **extra: problem_page(request, problem_id, **extra),
        )

    @pages.post("/problems/{problem_id}/changes/{change_id}/restart")
    def restart_change(request: Request, problem_id: str, change_id: str) -> Response:
        return act(
            lambda: journal.restart_change(change_id),
            f"/problems/{problem_id}#tiep",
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
            f"/problems/{problem_id}#tiep",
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
        return go(f"/problems/{problem_id}#sua-nhanh")

    # Mô phỏng

    def simulation(request: Request, scenario: Scenario) -> Response:
        result, form = compare(scenario), asdict(scenario)
        return show(request, "simulate.html", f=form, chart=draw(result), crossing=crossing(result))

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
        typed = {
            "months": months,
            "start": start,
            "income": income,
            "spending": spending,
            "later_from": later_from,
            "drift": drift,
            "interest": interest,
            "transfer": transfer,
            "transfer_from": transfer_from,
        }
        try:
            # Ô để trống gửi lên chuỗi rỗng, nghĩa là thu nhập không đổi.
            later = _whole_number(later_income) if later_income.strip() else None
            scenario = Scenario(**typed, later_income=later)
        except RuleViolationError as reason:
            form = typed | {"later_income": later_income}
            return show(request, "simulate.html", 409, f=form, chart=None, error=tell(reason))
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
                values["error"] = tell(reason)
        if not is_guest():
            values["notes"] = journal.notes(lesson=number)
            values["titles"] = journal.titles()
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
        content = to_markdown(journal.export(), journal.zone()).encode()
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
            lambda added: f"/notes?added={added}",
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
            raise RuleViolationError("File không dùng được. {reason}", reason=reason) from invalid
        # Không phải JSON thì chỉ có số dòng và số cột, nằm trong câu báo lỗi tiếng Anh.
        where = ".".join(map(str, first["loc"])) or ":".join(re.findall(r"\d+", str(reason)))
        raise RuleViolationError(
            "File không đúng định dạng, lỗi ở {where}.", where=where
        ) from invalid


def download(content: bytes, media_type: str, filename: str) -> Response:
    headers = {"content-disposition": f'attachment; filename="{filename}"'}
    return Response(content, media_type=media_type, headers=headers)
