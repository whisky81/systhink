"""Những thứ phần lõi cần từ bên ngoài. Test thay bằng bản giả có kết quả cố định."""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from systhink.domain.problem import Problem


class Clock(Protocol):
    def now(self) -> datetime: ...


class IdGenerator(Protocol):
    def new_id(self) -> str: ...


class ProblemRepository(Protocol):
    def add(self, problem: Problem) -> None: ...

    def get(self, problem_id: str) -> Problem | None: ...

    def list_all(self) -> Sequence[Problem]: ...
