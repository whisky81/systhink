"""Sinh request từ chính bản mô tả OpenAPI của app."""

from pathlib import Path
from tempfile import mkdtemp
from typing import cast

import schemathesis
from hypothesis import settings
from schemathesis.core import NOT_SET

from systhink.adapters.database import metadata
from systhink.web.app import create_app
from tests.support import ENGINES, REQUESTS, START, FakeClock, SequentialIds, build_journal

journal = build_journal(Path(mkdtemp(prefix="systhink-fuzz-")) / "app.db")
engine = ENGINES.pop()
clock, ids = cast(FakeClock, journal.clock), cast(SequentialIds, journal.ids)
app = create_app(journal, ["testserver", "localhost"])
schema = schemathesis.openapi.from_asgi("/openapi.json", app)


def start_clean() -> None:
    """Mỗi kịch bản bắt đầu từ app trống, nếu không kịch bản sau phụ thuộc vào kịch bản trước."""
    with engine.begin() as connection:
        for table in reversed(metadata.sorted_tables):
            connection.execute(table.delete())
    clock.current = START
    ids.issued.clear()


def record(case: schemathesis.Case) -> None:
    body = None if case.body is NOT_SET else case.body
    REQUESTS.update(repr((case.method, case.formatted_path, case.query, body)).encode())


@schema.parametrize()
def test_every_operation_matches_its_description(case: schemathesis.Case) -> None:
    start_clean()
    record(case)
    case.call_and_validate()


class Sequences(schema.as_state_machine()):  # type: ignore[misc]
    def setup(self) -> None:
        start_clean()

    def before_call(self, case: schemathesis.Case) -> None:
        record(case)


TestSequences = Sequences.TestCase
TestSequences.settings = settings(max_examples=200, stateful_step_count=10)
