"""Mọi thao tác của người dùng. Mỗi thao tác là một transaction: đọc, áp luật, rồi mới ghi."""

from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, tzinfo

from systhink.domain import intervention as changes
from systhink.domain import problem as problems
from systhink.domain.errors import RuleViolationError
from systhink.domain.guide import Step, came_back, next_step
from systhink.domain.intervention import CheckIn, Intervention, Level, LevelAdvice, Outcome
from systhink.domain.note import Note, Pin
from systhink.domain.pattern import Event, Spell, before_and_since
from systhink.domain.problem import Problem
from systhink.domain.quick_fix import QuickFixAlarm, QuickFixUse, check_quick_fix
from systhink.domain.snapshot import Snapshot, times_of, verify
from systhink.domain.system_map import MapLink, MapNode
from systhink.domain.text import MAX_TITLE_LENGTH, clean_text, clean_title, matches
from systhink.domain.wiki import clean_note_title, key, retarget
from systhink.ports import Clock, Entity, IdGenerator, Store, Transaction
from systhink.services.lookup import need, pick

EARLIEST = date(1970, 1, 1)
DAY = timedelta(days=1)
LATEST_YEAR = 9000
MAX_SAME_NAME = 1000


@dataclass(frozen=True, slots=True)
class ChangeView:
    intervention: Intervention
    # Từng ngày đã trả lời, và hôm đó có làm hay không.
    answers: Mapping[date, bool]
    can_review: bool
    today: date

    @property
    def days_done(self) -> int:
        return sum(self.answers.values())

    @property
    def days_planned(self) -> int:
        return (self.intervention.review_on - self.intervention.started_on).days

    @property
    def settled(self) -> bool:
        """Việc chỉ cần làm một lần, và đã làm. Hỏi thêm mỗi ngày thì vô nghĩa."""
        return self.intervention.one_time and self.days_done > 0

    @property
    def missed_yesterday(self) -> date | None:
        """Hôm qua có thử mà quên trả lời. Đây là ngày duy nhất được hỏi lại: xa hơn thì khó ai nhớ
        chắc."""
        day = self.today - DAY
        asked = day >= self.intervention.started_on and day not in self.answers
        return day if asked and not self.settled else None

    @property
    def days(self) -> Sequence[tuple[date, bool | None]]:
        """Cả chặng thử, từng ngày một. None là chưa trả lời."""
        first = self.intervention.started_on
        return [(day := first + i * DAY, self.answers.get(day)) for i in range(self.days_planned)]


@dataclass(frozen=True, slots=True)
class ProblemView:
    problem: Problem
    events: tuple[Event, ...]
    changes: tuple[ChangeView, ...]
    advice: LevelAdvice
    quick_fix_uses: tuple[QuickFixUse, ...]
    alarm: QuickFixAlarm
    notes: tuple[Note, ...]
    step: Step
    # Có tác dụng rồi, nhưng sau đó chuyện lại xảy ra.
    returned: bool = False
    # Số lần xảy ra trước khi thử và từ khi thử, của thay đổi đang chạy.
    before: Spell | None = None
    since: Spell | None = None

    @property
    def running(self) -> ChangeView | None:
        return next((c for c in self.changes if c.intervention.running), None)


@dataclass(frozen=True, slots=True)
class ChangePlan:
    """Những gì người dùng điền khi bắt đầu một thay đổi. Không chọn cấp thì lấy cấp nhẹ nhất còn
    mở."""

    action: str
    level: Level | None
    review_after_days: int
    one_time: bool = False
    when: str = ""
    easier: str = ""
    slack: str = ""


@dataclass(frozen=True, slots=True)
class NoteDraft:
    body: str
    lesson: int | None = None
    problem_id: str | None = None
    intervention_id: str | None = None
    title: str = ""
    # Mục của hệ thống mà ghi chú này nói về.
    node_id: str | None = None


class EditedElsewhereError(Exception):
    """Ghi chú đã được sửa ở nơi khác từ lúc trang này mở ra. Ghi đè thì mất bản kia."""


@dataclass(frozen=True, slots=True)
class Found:
    """Một vấn đề khớp với chữ đang tìm."""

    problem: Problem
    # Dòng khớp, nếu không phải chính cái tên.
    line: str = ""
    # Dòng đó là một mục trong hình.
    on_map: bool = False


@dataclass(frozen=True, slots=True)
class Journal:
    store: Store
    clock: Clock
    ids: IdGenerator
    # "Hôm nay" là ngày của người dùng. Tính theo UTC thì 6 giờ sáng ở Việt Nam vẫn là hôm qua. Mỗi
    # người ở một nơi, nên phải hỏi lại mỗi lần.
    zone: Callable[[], tzinfo]

    def today(self) -> date:
        return self.clock.now().astimezone(self.zone()).date()

    def wipe(self) -> None:
        with self.store.transaction() as tx:
            tx.wipe()

    # Vấn đề và sự kiện

    def create_problem(self, title: str, happened_now: bool = False) -> Problem:
        now = self.clock.now()
        problem = problems.new_problem(self.ids.new_id(), title, now)
        with self.store.transaction() as tx:
            tx.add(problem)
            if happened_now:
                tx.add(Event(self.ids.new_id(), problem.id, now))
        return problem

    def rename_problem(self, problem_id: str, title: str) -> Problem:
        with self.store.transaction() as tx:
            renamed = replace(need(tx, Problem, problem_id), title=clean_title(title))
            tx.replace(renamed)
        return renamed

    def set_purpose(self, problem_id: str, purpose: str) -> Problem:
        with self.store.transaction() as tx:
            updated = replace(need(tx, Problem, problem_id), purpose=clean_text(purpose))
            tx.replace(updated)
        return updated

    def close_problem(self, problem_id: str) -> Problem:
        with self.store.transaction() as tx:
            tried = [i for i in tx.all(Intervention) if i.problem_id == problem_id]
            closed = problems.close(need(tx, Problem, problem_id), tried, self.clock.now())
            tx.replace(closed)
        return closed

    def reopen_problem(self, problem_id: str) -> None:
        with self.store.transaction() as tx:
            tx.replace(replace(need(tx, Problem, problem_id), closed_at=None))

    def delete_problem(self, problem_id: str) -> None:
        """Xóa vấn đề cùng hệ thống của nó. Ghi chú là thứ riêng nên được giữ lại."""
        with self.store.transaction() as tx:
            problem = need(tx, Problem, problem_id)
            nodes = {n.id for n in tx.all(MapNode) if n.problem_id == problem_id}
            changed = {i.id for i in tx.all(Intervention) if i.problem_id == problem_id}
            for pin in tx.all(Pin):
                if pin.node_id in nodes:
                    tx.remove(pin)
            for note in tx.all(Note):
                if note.problem_id == problem_id:
                    tx.replace(replace(note, problem_id=None, intervention_id=None))
            for check in tx.all(CheckIn):
                if check.intervention_id in changed:
                    tx.remove(check)
            # Thứ trỏ tới thứ khác thì xóa trước.
            owned: Sequence[MapLink | MapNode | QuickFixUse | Intervention | Event] = (
                *tx.all(MapLink),
                *tx.all(MapNode),
                *tx.all(QuickFixUse),
                *tx.all(Intervention),
                *tx.all(Event),
            )
            for item in owned:
                if item.problem_id == problem_id:
                    tx.remove(item)
            tx.remove(problem)

    def record_event(
        self, problem_id: str, what: str, just_before: str = "", occurred_at: datetime | None = None
    ) -> Event:
        now = self.clock.now()
        moment = _past(now if occurred_at is None else occurred_at, now)
        happened = Event(
            self.ids.new_id(), problem_id, moment, clean_text(what), clean_text(just_before)
        )
        with self.store.transaction() as tx:
            problem = need(tx, Problem, problem_id)
            tx.add(happened)
            if problem.closed_at is not None:
                # Nó đã quay lại, tức là cấu trúc bên dưới vẫn còn.
                tx.replace(replace(problem, closed_at=None))
        return happened

    def explain_event(
        self, event_id: str, what: str, just_before: str, occurred_at: datetime | None = None
    ) -> Event:
        """occurred_at là None thì giữ nguyên lúc đã ghi."""
        with self.store.transaction() as tx:
            event = need(tx, Event, event_id)
            moment = event.occurred_at
            if occurred_at is not None:
                moment = _past(occurred_at, self.clock.now())
            updated = replace(
                event,
                what=clean_text(what),
                just_before=clean_text(just_before),
                occurred_at=moment,
            )
            tx.replace(updated)
        return updated

    def delete_event(self, event_id: str) -> None:
        with self.store.transaction() as tx:
            tx.remove(need(tx, Event, event_id))

    # Thay đổi

    def start_change(self, problem_id: str, plan: ChangePlan) -> Intervention:
        today = self.today()
        with self.store.transaction() as tx:
            if need(tx, Problem, problem_id).closed_at is not None:
                raise RuleViolationError("Vấn đề này đã đóng.")
            tried = [i for i in tx.all(Intervention) if i.problem_id == problem_id]
            new = Intervention(
                id=self.ids.new_id(),
                problem_id=problem_id,
                level=plan.level or changes.advise_level(tried).minimum,
                started_on=today,
                review_on=today + timedelta(days=plan.review_after_days),
                action=clean_text(plan.action),
                one_time=plan.one_time,
                when=clean_text(plan.when),
                easier=clean_text(plan.easier),
                slack=clean_text(plan.slack),
            )
            tx.add(changes.start(new, tx.all(Intervention)))
        return new

    def check_in(self, intervention_id: str, day: date, done: bool) -> CheckIn:
        with self.store.transaction() as tx:
            target = need(tx, Intervention, intervention_id)
            checked = changes.check_in(self.ids.new_id(), target, day, done, self.today())
            for old in tx.all(CheckIn):
                if (old.intervention_id, old.day) == (intervention_id, day):
                    checked = replace(old, done=done)
                    tx.replace(checked)
                    return checked
            tx.add(checked)
        return checked

    def restart_change(self, intervention_id: str) -> Intervention:
        with self.store.transaction() as tx:
            again = changes.restart(need(tx, Intervention, intervention_id), self.today())
            tx.replace(again)
        return again

    def review_change(self, intervention_id: str, outcome: Outcome, learned: str) -> Intervention:
        with self.store.transaction() as tx:
            running = need(tx, Intervention, intervention_id)
            judged = changes.review(running, outcome, self.today(), clean_text(learned))
            tx.replace(judged)
        return judged

    # Sửa nhanh

    def use_quick_fix(self, problem_id: str, used_on: date, amount: int | None) -> QuickFixUse:
        if not EARLIEST <= used_on <= self.today():
            raise RuleViolationError("Ngày dùng phải là hôm nay hoặc trước đó.")
        use = QuickFixUse(self.ids.new_id(), problem_id, used_on, amount)
        with self.store.transaction() as tx:
            need(tx, Problem, problem_id)
            tx.add(use)
        return use

    def delete_quick_fix(self, use_id: str) -> None:
        with self.store.transaction() as tx:
            tx.remove(need(tx, QuickFixUse, use_id))

    # Ghi chú

    def write_note(self, draft: NoteDraft) -> Note:
        now = self.clock.now()
        note = Note(
            self.ids.new_id(),
            clean_text(draft.body),
            now,
            now,
            draft.lesson,
            draft.problem_id,
            draft.intervention_id,
            clean_note_title(draft.title),
        )
        with self.store.transaction() as tx:
            if draft.node_id is not None:
                node = need(tx, MapNode, draft.node_id)
                note = replace(note, problem_id=note.problem_id or node.problem_id)
            _check_links(tx, note)
            _check_title(tx, note)
            tx.add(note)
            if draft.node_id is not None:
                tx.add(Pin(self.ids.new_id(), note.id, draft.node_id))
        return note

    def rewrite_note(
        self,
        note_id: str,
        body: str,
        lesson: int | None,
        title: str | None = None,
        seen: datetime | None = None,
    ) -> Note:
        """Đổi tên thì mọi liên kết tới nó đổi theo. title là None thì giữ tên cũ.

        seen: lần sửa cuối mà người viết đã thấy. Sau đó có ai sửa nữa thì không ghi đè.
        """
        with self.store.transaction() as tx:
            note = need(tx, Note, note_id)
            if seen not in {None, note.updated_at}:
                raise EditedElsewhereError
            name = note.title if title is None else clean_note_title(title)
            updated = replace(
                note,
                title=name,
                body=clean_text(body),
                lesson=lesson,
                updated_at=self.clock.now(),
            )
            _check_title(tx, updated)
            if note.title and name and note.title != name:
                names = {key(note.title): name}
                updated = replace(updated, body=retarget(updated.body, names))
                for other in tx.all(Note):
                    moved = retarget(other.body, names)
                    if other.id != note_id and moved != other.body:
                        tx.replace(replace(other, body=moved))
            tx.replace(updated)
        return updated

    def free_name(self, title: str) -> str:
        """Tên chưa ghi chú nào dùng: chính nó, hoặc thêm số phía sau."""
        return _free_title(title.strip(), {key(note.title) for note in self.notes()})

    def import_notes(self, drafts: Sequence[NoteDraft]) -> int:
        """Không ghi đè: trùng tên thì thêm số phía sau. Trả về số ghi chú đã thêm."""
        now = self.clock.now()
        with self.store.transaction() as tx:
            taken = {key(note.title) for note in tx.all(Note) if note.title}
            for draft in drafts:
                title = _free_title(clean_note_title(draft.title), taken)
                taken.add(key(title))
                body = clean_text(draft.body)
                tx.add(Note(self.ids.new_id(), body, now, now, draft.lesson, title=title))
        return len(drafts)

    def delete_note(self, note_id: str) -> None:
        with self.store.transaction() as tx:
            note = need(tx, Note, note_id)
            for pin in tx.all(Pin):
                if pin.note_id == note_id:
                    tx.remove(pin)
            tx.remove(note)

    def note(self, note_id: str) -> Note:
        return pick(self.store.everything().notes, note_id)

    def notes(self, query: str = "", lesson: int | None = None) -> Sequence[Note]:
        """Mới nhất trước."""
        return [
            note
            for note in reversed(self.store.everything().notes)
            if matches(query, note.title, note.body) and lesson in {None, note.lesson}
        ]

    # Đọc

    def problems(self) -> Sequence[ProblemView]:
        """Mới nhất trước."""
        data = self.store.everything()
        return [self._view(data, problem) for problem in reversed(data.problems)]

    def problem(self, problem_id: str) -> ProblemView:
        data = self.store.everything()
        return self._view(data, pick(data.problems, problem_id))

    def find(self, query: str) -> Sequence[Found]:
        """Vấn đề có chữ đang tìm ở tên, ở những lần xảy ra, ở thay đổi đã thử, hoặc ở hình."""
        data = self.store.everything()
        found = []
        for problem in reversed(data.problems):
            events = (e for e in data.events if e.problem_id == problem.id)
            tried = (i for i in data.interventions if i.problem_id == problem.id)
            lines = [
                *(text for event in events for text in (event.just_before, event.what)),
                *(text for change in tried for text in (change.action, change.learned)),
                problem.purpose,
            ]
            names = [node.name for node in data.map_nodes if node.problem_id == problem.id]
            if matches(query, problem.title):
                found.append(Found(problem))
            elif line := next((one for one in lines if matches(query, one)), ""):
                found.append(Found(problem, line))
            elif name := next((one for one in names if matches(query, one)), ""):
                found.append(Found(problem, name, on_map=True))
        return found

    def titles(self) -> Mapping[str, str]:
        """Tên của từng vấn đề, theo mã."""
        return {problem.id: problem.title for problem in self.store.everything().problems}

    def _view(self, data: Snapshot, problem: Problem) -> ProblemView:
        today, zone = self.today(), self.zone()
        mine = [i for i in data.interventions if i.problem_id == problem.id]
        events = [e for e in data.events if e.problem_id == problem.id]
        uses = [u for u in data.quick_fix_uses if u.problem_id == problem.id]
        days = [e.occurred_at.astimezone(zone).date() for e in events]
        last_seen = max(days, default=None)
        running = next((i for i in mine if i.running), None)
        known_from = min((*days, problem.created_at.astimezone(zone).date()))
        spells = before_and_since(days, known_from, running.started_on, today) if running else ()
        before, since = spells or (None, None)
        worked = bool(mine) and mine[-1].outcome is Outcome.WORKED
        return ProblemView(
            problem=problem,
            events=tuple(sorted(events, key=lambda e: e.occurred_at, reverse=True)),
            changes=tuple(_change(i, data.check_ins, today) for i in reversed(mine)),
            advice=changes.advise_level(mine),
            quick_fix_uses=tuple(sorted(uses, key=lambda u: u.used_on, reverse=True)),
            alarm=check_quick_fix(uses),
            notes=tuple(latest(n for n in data.notes if n.problem_id == problem.id)),
            step=next_step(
                problem,
                events,
                mine,
                drawn=any(link.problem_id == problem.id for link in data.map_links),
                today=today,
                last_seen=last_seen,
            ),
            returned=worked and came_back(mine[-1], last_seen),
            before=before,
            since=since,
        )

    # Xuất và nhập

    def export(self) -> Snapshot:
        return self.store.everything()

    def restore(self, snapshot: Snapshot) -> None:
        """Chỉ nhập vào app đang trống, để không bao giờ ghi đè dữ liệu đang có."""
        verify(snapshot)
        if not all(EARLIEST.year <= t.year <= LATEST_YEAR for t in times_of(snapshot)):
            raise RuleViolationError(
                "File không dùng được. {reason}", reason=RuleViolationError("Có thời điểm vô lý.")
            )
        with self.store.transaction() as tx:
            if _read(tx) != Snapshot():
                raise RuleViolationError("Chỉ nhập được vào app đang trống.")
            groups: tuple[Sequence[Entity], ...] = (
                snapshot.problems,
                snapshot.events,
                snapshot.interventions,
                snapshot.check_ins,
                snapshot.quick_fix_uses,
                snapshot.notes,
                snapshot.map_nodes,
                snapshot.map_links,
                snapshot.pins,
            )
            for group in groups:
                for entity in group:
                    tx.add(entity)


def latest(notes: Iterable[Note]) -> Sequence[Note]:
    """Vừa sửa thì đứng đầu, vì danh sách ghi giờ sửa cạnh từng ghi chú."""
    return sorted(notes, key=lambda note: note.updated_at, reverse=True)


def _past(moment: datetime, now: datetime) -> datetime:
    if moment > now:
        raise RuleViolationError("Sự kiện chưa xảy ra thì chưa ghi được.")
    if moment.replace(tzinfo=None) < datetime.combine(EARLIEST, datetime.min.time()):
        raise RuleViolationError("Thời điểm này quá xa trong quá khứ.")
    return moment


def _check_links(tx: Transaction, note: Note) -> None:
    if note.problem_id is not None:
        need(tx, Problem, note.problem_id)
    if note.intervention_id is not None:
        target = need(tx, Intervention, note.intervention_id)
        if note.problem_id != target.problem_id:
            raise RuleViolationError("Ghi chú và thay đổi phải thuộc cùng một vấn đề.")


def _check_title(tx: Transaction, note: Note) -> None:
    same = (n.id for n in tx.all(Note) if n.title and key(n.title) == key(note.title))
    if any(id_ != note.id for id_ in same):
        raise RuleViolationError("Đã có ghi chú tên “{title}”.", title=note.title)


def _free_title(title: str, taken: Container[str]) -> str:
    if not title:
        return title
    names = (
        title,
        *(f"{title[: MAX_TITLE_LENGTH - 7].rstrip()} ({n})" for n in range(2, MAX_SAME_NAME)),
    )
    free = next((name for name in names if key(name) not in taken), None)
    if free is None:
        raise RuleViolationError("Có quá nhiều ghi chú tên “{title}”.", title=title)
    return free


def _change(intervention: Intervention, checks: Sequence[CheckIn], today: date) -> ChangeView:
    # Làm lại từ đầu thì những ngày trước đó không tính nữa.
    mine = {
        check.day: check.done
        for check in checks
        if check.intervention_id == intervention.id and check.day >= intervention.started_on
    }
    can_review = intervention.running and today >= intervention.review_on
    return ChangeView(intervention, mine, can_review, today)


def _read(tx: Transaction) -> Snapshot:
    return Snapshot(
        problems=tuple(tx.all(Problem)),
        events=tuple(tx.all(Event)),
        interventions=tuple(tx.all(Intervention)),
        check_ins=tuple(tx.all(CheckIn)),
        quick_fix_uses=tuple(tx.all(QuickFixUse)),
        notes=tuple(tx.all(Note)),
        map_nodes=tuple(tx.all(MapNode)),
        map_links=tuple(tx.all(MapLink)),
        pins=tuple(tx.all(Pin)),
    )
