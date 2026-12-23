"""Sinh request từ chính bản mô tả OpenAPI của app."""

from pathlib import Path
from tempfile import mkdtemp

import schemathesis
from hypothesis import settings
from schemathesis.core import NOT_SET

from tests.support import REQUESTS, build_test_app

app = build_test_app(Path(mkdtemp(prefix="systhink-fuzz-")) / "app.db")
schema = schemathesis.openapi.from_asgi("/openapi.json", app)


def record(case: schemathesis.Case) -> None:
    body = None if case.body is NOT_SET else case.body
    REQUESTS.update(repr((case.method, case.formatted_path, case.query, body)).encode())


@schema.parametrize()
def test_every_operation_matches_its_description(case: schemathesis.Case) -> None:
    record(case)
    case.call_and_validate()


class Sequences(schema.as_state_machine()):  # type: ignore[misc]
    def before_call(self, case: schemathesis.Case) -> None:
        record(case)


TestSequences = Sequences.TestCase
TestSequences.settings = settings(max_examples=50, stateful_step_count=8)
