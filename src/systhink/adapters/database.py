from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import CheckConstraint, Engine, String, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from systhink.domain.problem import Problem


class Base(DeclarativeBase):
    pass


class ProblemRow(Base):
    __tablename__ = "problem"
    __table_args__ = (CheckConstraint("length(title) > 0", name="ck_problem_title_not_empty"),)

    # Số tăng dần giữ đúng thứ tự tạo, kể cả khi hai vấn đề trùng thời điểm.
    seq: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(36), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[str] = mapped_column(String(32))


def make_engine(path: Path) -> Engine:
    engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(engine, "connect")
    def configure(connection: Any, _record: Any) -> None:
        # SQLite tắt khóa ngoại theo mặc định và phải bật lại cho từng kết nối.
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=5000")

    return engine


class SqlProblemRepository:
    def __init__(self, engine: Engine) -> None:
        self._sessions: sessionmaker[Session] = sessionmaker(engine)

    def add(self, problem: Problem) -> None:
        with self._sessions.begin() as session:
            session.add(
                ProblemRow(
                    id=problem.id,
                    title=problem.title,
                    created_at=problem.created_at.astimezone(UTC).isoformat(),
                )
            )

    def get(self, problem_id: str) -> Problem | None:
        with self._sessions() as session:
            row = session.scalar(select(ProblemRow).where(ProblemRow.id == problem_id))
            return None if row is None else _to_problem(row)

    def list_all(self) -> Sequence[Problem]:
        with self._sessions() as session:
            rows = session.scalars(select(ProblemRow).order_by(ProblemRow.seq.desc()))
            return [_to_problem(row) for row in rows]


def _to_problem(row: ProblemRow) -> Problem:
    return Problem(id=row.id, title=row.title, created_at=datetime.fromisoformat(row.created_at))
