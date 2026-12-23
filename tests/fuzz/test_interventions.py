"""Hàng trăm chuỗi thao tác bất kỳ: không chuỗi nào lách được R3, R4 hoặc R7."""

from datetime import date, timedelta

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule

from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import Intervention, Level, Outcome, review, start

PROBLEMS = ["p1", "p2", "p3", "p4", "p5"]
# Luật lên cấp chỉ bật sau hai lần thất bại ở cùng một cấp, nên thất bại phải hay gặp hơn.
OUTCOMES = [Outcome.FAILED, Outcome.FAILED, Outcome.FAILED, Outcome.WORKED, Outcome.ABANDONED]


class Changes(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.today = date(2026, 1, 1)
        self.all: list[Intervention] = []

    @rule(problem=st.sampled_from(PROBLEMS), level=st.sampled_from(Level), delay=st.integers(1, 30))
    def begin(self, problem: str, level: Level, delay: int) -> None:
        review_on = self.today + timedelta(days=delay)
        new = Intervention(str(len(self.all)), problem, level, self.today, review_on)
        mine = [i for i in self.all if i.problem_id == problem]
        running = [i for i in self.all if i.outcome is None]
        # Viết lại luật theo cách khác hẳn code thật, để hai bên soi nhau.
        blocked = (
            len(running) > 2
            or any(i in running for i in mine)
            or any(
                sum(i.level == tried and i.outcome is Outcome.FAILED for i in mine) > 1
                for tried in Level
                if tried > level or (tried == level and level != Level.PURPOSE)
            )
        )
        try:
            self.all.append(start(new, self.all))
        except RuleViolationError:
            assert blocked, "luật chặn nhầm một thay đổi hợp lệ"
        else:
            assert not blocked, "luật để lọt một thay đổi không hợp lệ"

    @precondition(lambda self: self.all)
    @rule(
        data=st.data(),
        outcome=st.sampled_from(OUTCOMES),
        patient=st.sampled_from([True, True, False]),
    )
    def judge(self, data: st.DataObject, outcome: Outcome, patient: bool) -> None:
        # Thường thì chấm đúng cái đang chạy và đúng hẹn. Nếu không, hiếm chuỗi nào đi xa.
        running = [n for n, i in enumerate(self.all) if i.running]
        everything = list(range(len(self.all)))
        index = data.draw(st.sampled_from(running if patient and running else everything))
        if patient:
            self.today = max(self.today, self.all[index].review_on)
        before = self.all[index]
        try:
            self.all[index] = review(before, outcome, self.today)
        except RuleViolationError:
            too_early = self.today < before.review_on and outcome is not Outcome.ABANDONED
            assert before.outcome is not None or too_early
        else:
            assert before.outcome is None, "chấm được hai lần"
            dropped = outcome is Outcome.ABANDONED
            assert dropped or self.today >= before.review_on, "chấm được trước khi hết độ trễ"

    @rule(days=st.integers(1, 20))
    def wait(self, days: int) -> None:
        self.today += timedelta(days=days)

    @invariant()
    def never_too_many_running(self) -> None:
        running = [i.problem_id for i in self.all if i.outcome is None]
        assert len(running) <= 3
        assert len(running) == len(set(running))


TestChanges = Changes.TestCase
TestChanges.settings = settings(max_examples=300, stateful_step_count=40)
