from collections.abc import Iterator
from typing import Any

import pytest
from playwright.sync_api import Page


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args: dict[str, Any]) -> dict[str, Any]:
    # Máy CI không có card đồ họa, nên vẽ WebGL bằng CPU.
    args = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
    return browser_type_launch_args | {"args": args}


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict[str, Any]) -> dict[str, Any]:
    """Mặc định giảm chuyển động, tức là dùng bản phẳng. Bản 3D có test riêng."""
    return browser_context_args | {"reduced_motion": "reduce"}


@pytest.fixture(autouse=True)
def no_browser_errors(page: Page) -> Iterator[None]:
    """Script lỗi hoặc bị CSP chặn thường không làm hỏng trang ngay, nên phải tự soi console."""
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    yield
    assert [e for e in errors if "409" not in e] == []
