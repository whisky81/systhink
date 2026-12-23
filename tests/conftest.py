import os

import pytest
from hypothesis import settings

from tests.support import REQUESTS, REQUESTS_EMPTY

# "gate": cùng code thì sinh cùng bộ ca thử, dừng theo số ca chứ không theo thời gian.
settings.register_profile(
    "gate", derandomize=True, database=None, deadline=None, max_examples=300, print_blob=True
)
# "explore": luồng ban đêm, mỗi lần một bộ ca mới. Không bao giờ dùng để chặn merge.
settings.register_profile("explore", deadline=None, max_examples=5000, print_blob=True)
settings.load_profile(os.environ.get("SYSTHINK_HYPOTHESIS", "gate"))


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    if REQUESTS.hexdigest() != REQUESTS_EMPTY:
        terminalreporter.write_line(f"dấu vân tay request: {REQUESTS.hexdigest()[:16]}")
