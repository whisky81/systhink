from collections.abc import Sequence
from dataclasses import dataclass

from systhink.domain.problem import Problem, new_problem
from systhink.ports import Clock, IdGenerator, ProblemRepository


@dataclass(frozen=True, slots=True)
class ProblemService:
    repository: ProblemRepository
    clock: Clock
    ids: IdGenerator

    def create(self, raw_title: str) -> Problem:
        problem = new_problem(self.ids.new_id(), raw_title, self.clock.now())
        self.repository.add(problem)
        return problem

    def get(self, problem_id: str) -> Problem | None:
        return self.repository.get(problem_id)

    def list_all(self) -> Sequence[Problem]:
        return self.repository.list_all()
