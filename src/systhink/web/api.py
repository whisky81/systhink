from collections.abc import Sequence
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field

from systhink.domain.intervention import CheckIn, Intervention, Level, Outcome
from systhink.domain.note import LESSONS, Note, Pin
from systhink.domain.pattern import Event
from systhink.domain.problem import Problem
from systhink.domain.quick_fix import MAX_AMOUNT, QuickFixUse
from systhink.domain.snapshot import Snapshot
from systhink.domain.system_map import MAX_NAME, MapLink, MapNode, Relation
from systhink.domain.text import MAX_TITLE_LENGTH, NOT_BLANK_PATTERN
from systhink.domain.wiki import Mention
from systhink.services.journal import ChangePlan, Journal, NoteDraft, ProblemView
from systhink.services.maps import Maps, MapView
from systhink.services.notebook import Notebook

MAX_TEXT = 2_000
MAX_NOTE = 50_000
MAX_DELAY_DAYS = 365


def _whole(value: object) -> object:
    """JSON không phân biệt 1 và 1.0, nên 1.0 cũng là số nguyên hợp lệ."""
    return int(value) if isinstance(value, float) and value.is_integer() else value


Whole = BeforeValidator(_whole)
Title = Annotated[str, Field(min_length=1, max_length=MAX_TITLE_LENGTH, pattern=NOT_BLANK_PATTERN)]
Text = Annotated[str, Field(max_length=MAX_TEXT)]
# Trống nghĩa là chưa đặt tên.
NoteTitle = Annotated[str, Field(max_length=MAX_TITLE_LENGTH)]
NoteBody = Annotated[str, Field(min_length=1, max_length=MAX_NOTE, pattern=NOT_BLANK_PATTERN)]
Lesson = Annotated[int, Field(ge=min(LESSONS), le=max(LESSONS)), Whole]
DelayDays = Annotated[int, Field(ge=1, le=MAX_DELAY_DAYS), Whole]
Amount = Annotated[int, Field(ge=0, le=MAX_AMOUNT), Whole]


def _only(kind: type) -> BeforeValidator:
    """FastAPI đưa JSON đã giải mã vào nên date và enum phải nới strict. Hàm này siết lại."""

    def check(value: object) -> object:
        if type(value) is not kind:
            raise ValueError(f"Cần kiểu {kind.__name__}.")
        return value

    return BeforeValidator(check)


Day = Annotated[date, Field(strict=False), _only(str)]
Moment = Annotated[AwareDatetime, Field(strict=False), _only(str)]
LevelNumber = Annotated[Level, Field(strict=False), _only(int), Whole]
OutcomeName = Annotated[Outcome, Field(strict=False), _only(str)]
RelationName = Annotated[Relation, Field(strict=False), _only(str)]
NodeName = Annotated[str, Field(min_length=1, max_length=MAX_NAME, pattern=NOT_BLANK_PATTERN)]


class Body(BaseModel):
    # strict: "1" không tự thành 1. forbid: gõ sai tên trường thì báo lỗi thay vì lặng lẽ bỏ qua.
    model_config = ConfigDict(strict=True, extra="forbid")


class ProblemIn(Body):
    title: Title
    happened_now: bool = False


class PurposeIn(Body):
    purpose: Text


class EventIn(Body):
    what: Text = ""
    just_before: Text = ""
    occurred_at: Moment | None = None


class EventText(Body):
    what: Text
    just_before: Text


class ChangeIn(Body):
    action: Title
    level: LevelNumber
    review_after_days: DelayDays
    one_time: bool = False
    when: Text = ""
    easier: Text = ""
    slack: Text = ""


class CheckInIn(Body):
    done: bool


class ReviewIn(Body):
    outcome: OutcomeName
    learned: Text = ""


class QuickFixIn(Body):
    used_on: Day
    amount: Amount | None = None


class NoteIn(Body):
    body: NoteBody
    lesson: Lesson | None = None
    problem_id: str | None = None
    intervention_id: str | None = None
    title: NoteTitle = ""
    # Mục của hệ thống mà ghi chú này nói về.
    node_id: str | None = None


class NoteText(Body):
    body: NoteBody
    lesson: Lesson | None = None
    # Bỏ qua thì giữ tên cũ. Đổi tên thì mọi liên kết [[tên cũ]] đổi theo.
    title: NoteTitle | None = None


class NodeIn(Body):
    name: NodeName
    stock: bool = False


class PinIn(Body):
    note_id: str


class LinkIn(Body):
    source_id: str
    target_id: str
    relation: RelationName
    delayed: bool = False


def _leads_to(parameter: str, *operations: str) -> dict[int | str, dict[str, Any]]:
    """Nói cho công cụ fuzz biết id vừa tạo dùng được ở đâu, để nó nối thành chuỗi thao tác."""
    links = {
        name: {"operationId": name, "parameters": {parameter: "$response.body#/id"}}
        for name in operations
    }
    return {201: {"links": links}}


def make_api(journal: Journal, maps: Maps) -> APIRouter:
    api = APIRouter(
        prefix="/api",
        generate_unique_id_function=lambda route: route.name,
        responses={
            400: {"description": "Nội dung gửi lên không phải JSON hợp lệ"},
            404: {"description": "Không tìm thấy"},
            409: {"description": "Trái với một quy tắc. detail nói rõ quy tắc nào"},
        },
    )

    @api.get("/problems")
    def list_problems() -> Sequence[ProblemView]:
        return journal.problems()

    @api.post(
        "/problems",
        status_code=201,
        responses=_leads_to(
            "problem_id",
            "get_problem",
            "set_purpose",
            "close_problem",
            "record_event",
            "start_change",
            "use_quick_fix",
            "delete_problem",
            "get_map",
            "add_node",
        ),
    )
    def create_problem(body: ProblemIn) -> Problem:
        return journal.create_problem(body.title, body.happened_now)

    @api.get("/problems/{problem_id}")
    def get_problem(problem_id: str) -> ProblemView:
        return journal.problem(problem_id)

    @api.put("/problems/{problem_id}/purpose")
    def set_purpose(problem_id: str, body: PurposeIn) -> Problem:
        return journal.set_purpose(problem_id, body.purpose)

    @api.delete("/problems/{problem_id}", status_code=204)
    def delete_problem(problem_id: str) -> None:
        journal.delete_problem(problem_id)

    @api.post("/problems/{problem_id}/close")
    def close_problem(problem_id: str) -> Problem:
        return journal.close_problem(problem_id)

    @api.post(
        "/problems/{problem_id}/events",
        status_code=201,
        responses=_leads_to("event_id", "explain_event", "delete_event"),
    )
    def record_event(problem_id: str, body: EventIn) -> Event:
        return journal.record_event(problem_id, body.what, body.just_before, body.occurred_at)

    @api.put("/events/{event_id}")
    def explain_event(event_id: str, body: EventText) -> Event:
        return journal.explain_event(event_id, body.what, body.just_before)

    @api.delete("/events/{event_id}", status_code=204)
    def delete_event(event_id: str) -> None:
        journal.delete_event(event_id)

    @api.post(
        "/problems/{problem_id}/changes",
        status_code=201,
        responses=_leads_to("intervention_id", "check_in", "review_change"),
    )
    def start_change(problem_id: str, body: ChangeIn) -> Intervention:
        return journal.start_change(problem_id, ChangePlan(**body.model_dump()))

    @api.put("/changes/{intervention_id}/check-ins/{day}")
    def check_in(intervention_id: str, day: date, body: CheckInIn) -> CheckIn:
        return journal.check_in(intervention_id, day, body.done)

    @api.post("/changes/{intervention_id}/review")
    def review_change(intervention_id: str, body: ReviewIn) -> Intervention:
        return journal.review_change(intervention_id, body.outcome, body.learned)

    @api.post(
        "/problems/{problem_id}/quick-fixes",
        status_code=201,
        responses=_leads_to("use_id", "delete_quick_fix"),
    )
    def use_quick_fix(problem_id: str, body: QuickFixIn) -> QuickFixUse:
        return journal.use_quick_fix(problem_id, body.used_on, body.amount)

    @api.delete("/quick-fixes/{use_id}", status_code=204)
    def delete_quick_fix(use_id: str) -> None:
        journal.delete_quick_fix(use_id)

    @api.get("/notes")
    def list_notes(
        q: Annotated[str, Query(max_length=200)] = "",
        lesson: Annotated[int | None, Query(ge=min(LESSONS), le=max(LESSONS))] = None,
    ) -> Sequence[Note]:
        return journal.notes(q, lesson)

    @api.post(
        "/notes",
        status_code=201,
        responses=_leads_to("note_id", "get_note", "rewrite_note", "delete_note", "mentions"),
    )
    def write_note(body: NoteIn) -> Note:
        return journal.write_note(NoteDraft(**body.model_dump()))

    @api.get("/notes/{note_id}")
    def get_note(note_id: str) -> Note:
        return journal.note(note_id)

    @api.get("/notes/{note_id}/mentions")
    def mentions(note_id: str) -> Sequence[Mention]:
        return Notebook(journal).page(note_id).mentions

    @api.put("/notes/{note_id}")
    def rewrite_note(note_id: str, body: NoteText) -> Note:
        return journal.rewrite_note(note_id, body.body, body.lesson, body.title)

    @api.delete("/notes/{note_id}", status_code=204)
    def delete_note(note_id: str) -> None:
        journal.delete_note(note_id)

    @api.get("/problems/{problem_id}/map")
    def get_map(problem_id: str) -> MapView:
        return maps.view(problem_id)

    @api.post(
        "/problems/{problem_id}/map/nodes",
        status_code=201,
        responses=_leads_to("node_id", "edit_node", "remove_node", "pin_note"),
    )
    def add_node(problem_id: str, body: NodeIn) -> MapNode:
        return maps.add_node(problem_id, body.name, body.stock)

    @api.put("/map/nodes/{node_id}")
    def edit_node(node_id: str, body: NodeIn) -> MapNode:
        return maps.edit_node(node_id, body.name, body.stock)

    @api.delete("/map/nodes/{node_id}", status_code=204)
    def remove_node(node_id: str) -> None:
        maps.remove_node(node_id)

    @api.post(
        "/map/nodes/{node_id}/pins",
        status_code=201,
        responses=_leads_to("pin_id", "unpin_note"),
    )
    def pin_note(node_id: str, body: PinIn) -> Pin:
        return maps.pin(node_id, body.note_id)

    @api.delete("/map/pins/{pin_id}", status_code=204)
    def unpin_note(pin_id: str) -> None:
        maps.unpin(pin_id)

    @api.post(
        "/problems/{problem_id}/map/links",
        status_code=201,
        responses=_leads_to("link_id", "remove_link"),
    )
    def add_link(problem_id: str, body: LinkIn) -> MapLink:
        return maps.add_link(
            problem_id, body.source_id, body.target_id, body.relation, body.delayed
        )

    @api.delete("/map/links/{link_id}", status_code=204)
    def remove_link(link_id: str) -> None:
        maps.remove_link(link_id)

    @api.get("/export")
    def export() -> Snapshot:
        return journal.export()

    @api.post("/import", status_code=204)
    def restore(body: Snapshot) -> None:
        journal.restore(body)

    return api
