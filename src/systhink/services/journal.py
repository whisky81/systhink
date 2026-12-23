"""Mọi thao tác của người dùng. Mỗi thao tác là một transaction: đọc, áp luật, rồi mới ghi."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, tzinfo

from systhink.domain import intervention as changes
from systhink.domain import problem as problems
from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import CheckIn, Intervention, Level, LevelAdvice, Outcome
from systhink.domain.note import Note
from systhink.domain.pattern import Event, PatternCheck, check_pattern
from systhink.domain.problem import Problem
from systhink.domain.quick_fix import QuickFixAlarm, QuickFixUse, check_quick_fix
from systhink.domain.snapshot import Snapshot, times_of, verify
from systhink.domain.text import clean_text, matches
from systhink.ports import Clock, Entity, IdGenerator, Store, Transaction

EARLIEST = date(1970, 1, 1)
LATEST_YEAR = 9000


class NotFoundError(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class ChangeView:
    intervention: Intervention
    check_ins: tuple[CheckIn, ...]
    can_review: bool
    done_today: bool | None

    @property
    def days_done(self) -> int:
        return sum(check.done for check in self.check_ins)


@dataclass(frozen=True, slots=True)
class ProblemView:
    problem: Problem
    events: tuple[Event, ...]
    pattern: PatternCheck
    changes: tuple[ChangeView, ...]
    advice: LevelAdvice
    quick_fix_uses: tuple[QuickFixUse, ...]
    alarm: QuickFixAlarm
    notes: tuple[Note, ...]

    @property
    def running(self) -> ChangeView | None:
        return next((c for c in self.changes if c.intervention.running), None)


@dataclass(frozen=True, slots=True)
class ChangePlan:
    """Những gì người dùng điền khi bắt đầu một thay đổi."""

    action: str
    level: Level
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


@dataclass(frozen=True, slots=True)
class Journal:
    store: Store
    clock: Clock
    ids: IdGenerator
    # "Hôm nay" là ngày của người dùng. Tính theo UTC thì 6 giờ sáng ở Việt Nam vẫn là hôm qua.
    zone: tzinfo

    def today(self) -> date:
        return self.clock.now().astimezone(self.zone).date()

    # Vấn đề và sự kiện

    def create_problem(self, title: str, happened_now: bool = False) -> Problem:
        now = self.clock.now()
        problem = problems.new_problem(self.ids.new_id(), title, now)
        with self.store.transaction() as tx:
            tx.add(problem)
            if happened_now:
                tx.add(Event(self.ids.new_id(), problem.id, now))
        return problem

    def set_purpose(self, problem_id: str, purpose: str) -> Problem:
        with self.store.transaction() as tx:
            updated = replace(_need(tx, Problem, problem_id), purpose=clean_text(purpose))
            tx.replace(updated)
        return updated

    def close_problem(self, problem_id: str) -> Problem:
        with self.store.transaction() as tx:
            closed = problems.close(
                _need(tx, Problem, problem_id),
                _of(tx, Event, problem_id),
                _of(tx, Intervention, problem_id),
                self.clock.now(),
            )
            tx.replace(closed)
        return closed

    def record_event(
        self, problem_id: str, what: str, just_before: str = "", occurred_at: datetime | None = None
    ) -> Event:
        now = self.clock.now()
        moment = now if occurred_at is None else occurred_at
        if moment > now:
            raise RuleViolationError("Sự kiện chưa xảy ra thì chưa ghi được.")
        if moment.replace(tzinfo=None) < datetime.combine(EARLIEST, datetime.min.time()):
            raise RuleViolationError("Thời điểm này quá xa trong quá khứ.")
        happened = Event(
            self.ids.new_id(), problem_id, moment, clean_text(what), clean_text(just_before)
        )
        with self.store.transaction() as tx:
            problem = _need(tx, Problem, problem_id)
            tx.add(happened)
            if problem.closed_at is not None:
                # Nó đã quay lại, tức là cấu trúc bên dưới vẫn còn.
                tx.replace(replace(problem, closed_at=None))
        return happened

    def explain_event(self, event_id: str, what: str, just_before: str) -> Event:
        with self.store.transaction() as tx:
            event = _need(tx, Event, event_id)
            updated = replace(event, what=clean_text(what), just_before=clean_text(just_before))
            tx.replace(updated)
        return updated

    def delete_event(self, event_id: str) -> None:
        with self.store.transaction() as tx:
            tx.remove(_need(tx, Event, event_id))

    # Thay đổi

    def start_change(self, problem_id: str, plan: ChangePlan) -> Intervention:
        today = self.today()
        new = Intervention(
            id=self.ids.new_id(),
            problem_id=problem_id,
            level=plan.level,
            started_on=today,
            review_on=today + timedelta(days=plan.review_after_days),
            action=clean_text(plan.action),
            one_time=plan.one_time,
            when=clean_text(plan.when),
            easier=clean_text(plan.easier),
            slack=clean_text(plan.slack),
        )
        with self.store.transaction() as tx:
            if _need(tx, Problem, problem_id).closed_at is not None:
                raise RuleViolationError("Vấn đề này đã đóng.")
            tx.add(changes.start(new, tx.all(Intervention)))
        return new

    def check_in(self, intervention_id: str, day: date, done: bool) -> CheckIn:
        with self.store.transaction() as tx:
            target = _need(tx, Intervention, intervention_id)
            checked = changes.check_in(self.ids.new_id(), target, day, done, self.today())
            for old in tx.all(CheckIn):
                if (old.intervention_id, old.day) == (intervention_id, day):
                    checked = replace(old, done=done)
                    tx.replace(checked)
                    return checked
            tx.add(checked)
        return checked

    def review_change(self, intervention_id: str, outcome: Outcome, learned: str) -> Intervention:
        with self.store.transaction() as tx:
            running = _need(tx, Intervention, intervention_id)
            judged = changes.review(running, outcome, self.today(), clean_text(learned))
            tx.replace(judged)
        return judged

    # Sửa nhanh

    def use_quick_fix(self, problem_id: str, used_on: date, amount: int | None) -> QuickFixUse:
        if not EARLIEST <= used_on <= self.today():
            raise RuleViolationError("Ngày dùng phải là hôm nay hoặc trước đó.")
        use = QuickFixUse(self.ids.new_id(), problem_id, used_on, amount)
        with self.store.transaction() as tx:
            _need(tx, Problem, problem_id)
            tx.add(use)
        return use

    def delete_quick_fix(self, use_id: str) -> None:
        with self.store.transaction() as tx:
            tx.remove(_need(tx, QuickFixUse, use_id))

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
        )
        with self.store.transaction() as tx:
            _check_links(tx, note)
            tx.add(note)
        return note

    def rewrite_note(self, note_id: str, body: str, lesson: int | None) -> Note:
        with self.store.transaction() as tx:
            note = _need(tx, Note, note_id)
            updated = replace(
                note, body=clean_text(body), lesson=lesson, updated_at=self.clock.now()
            )
            tx.replace(updated)
        return updated

    def delete_note(self, note_id: str) -> None:
        with self.store.transaction() as tx:
            tx.remove(_need(tx, Note, note_id))

    def note(self, note_id: str) -> Note:
        with self.store.transaction() as tx:
            return _need(tx, Note, note_id)

    def notes(self, query: str = "", lesson: int | None = None) -> Sequence[Note]:
        with self.store.transaction() as tx:
            found = [
                note
                for note in tx.all(Note)
                if matches(query, note.body) and lesson in {None, note.lesson}
            ]
        return found[::-1]

    # Đọc

    def problems(self) -> Sequence[ProblemView]:
        """Mới nhất trước."""
        with self.store.transaction() as tx:
            return self._views(tx)

    def problem(self, problem_id: str) -> ProblemView:
        with self.store.transaction() as tx:
            _need(tx, Problem, problem_id)
            return next(v for v in self._views(tx) if v.problem.id == problem_id)

    def _views(self, tx: Transaction) -> Sequence[ProblemView]:
        today = self.today()
        data = _read(tx)
        views = []
        for problem in reversed(data.problems):
            mine = [i for i in data.interventions if i.problem_id == problem.id]
            events = [e for e in data.events if e.problem_id == problem.id]
            uses = [u for u in data.quick_fix_uses if u.problem_id == problem.id]
            views.append(
                ProblemView(
                    problem=problem,
                    events=tuple(sorted(events, key=lambda e: e.occurred_at, reverse=True)),
                    pattern=check_pattern(events),
                    changes=tuple(_change(i, data.check_ins, today) for i in reversed(mine)),
                    advice=changes.advise_level(mine),
                    quick_fix_uses=tuple(sorted(uses, key=lambda u: u.used_on, reverse=True)),
                    alarm=check_quick_fix(uses),
                    notes=tuple(n for n in reversed(data.notes) if n.problem_id == problem.id),
                )
            )
        return views

    # Xuất và nhập

    def export(self) -> Snapshot:
        with self.store.transaction() as tx:
            return _read(tx)

    def restore(self, snapshot: Snapshot) -> None:
        """Chỉ nhập vào app đang trống, để không bao giờ ghi đè dữ liệu đang có."""
        verify(snapshot)
        if not all(EARLIEST.year <= t.year <= LATEST_YEAR for t in times_of(snapshot)):
            raise RuleViolationError("File không dùng được. Có thời điểm vô lý.")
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
            )
            for group in groups:
                for entity in group:
                    tx.add(entity)


def _need[T: Entity](tx: Transaction, kind: type[T], entity_id: str) -> T:
    found = tx.get(kind, entity_id)
    if found is None:
        raise NotFoundError("Không tìm thấy. Có thể nó đã bị xóa.")
    return found


def _of[T: (Event, Intervention)](tx: Transaction, kind: type[T], problem_id: str) -> Sequence[T]:
    return [item for item in tx.all(kind) if item.problem_id == problem_id]


def _check_links(tx: Transaction, note: Note) -> None:
    if note.problem_id is not None:
        _need(tx, Problem, note.problem_id)
    if note.intervention_id is not None:
        target = _need(tx, Intervention, note.intervention_id)
        if note.problem_id != target.problem_id:
            raise RuleViolationError("Ghi chú và thay đổi phải thuộc cùng một vấn đề.")


def _change(intervention: Intervention, checks: Sequence[CheckIn], today: date) -> ChangeView:
    mine = sorted((c for c in checks if c.intervention_id == intervention.id), key=lambda c: c.day)
    return ChangeView(
        intervention=intervention,
        check_ins=tuple(mine),
        can_review=intervention.running and today >= intervention.review_on,
        done_today=next((c.done for c in mine if c.day == today), None),
    )


def _read(tx: Transaction) -> Snapshot:
    return Snapshot(
        problems=tuple(tx.all(Problem)),
        events=tuple(tx.all(Event)),
        interventions=tuple(tx.all(Intervention)),
        check_ins=tuple(tx.all(CheckIn)),
        quick_fix_uses=tuple(tx.all(QuickFixUse)),
        notes=tuple(tx.all(Note)),
    )
