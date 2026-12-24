import threading
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from playwright.sync_api import Page

from tests.support import Site, build_site


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args: dict[str, Any]) -> dict[str, Any]:
    # Máy CI không có card đồ họa, nên vẽ WebGL bằng CPU.
    args = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
    return browser_type_launch_args | {"args": args}


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict[str, Any]) -> dict[str, Any]:
    """Mặc định giảm chuyển động, tức là dùng bản phẳng. Bản 3D có test riêng."""
    return browser_context_args | {"reduced_motion": "reduce", "locale": "vi-VN"}


# Trang tự báo những chuyện này: thao tác trái luật, và lần tải bị bỏ vì người dùng đã bấm tiếp.
EXPECTED = ("409", "htmx:afterRequest", "htmx:sendAbort")


@pytest.fixture(autouse=True)
def no_browser_errors(page: Page) -> Iterator[list[str]]:
    """Script lỗi hoặc bị CSP chặn thường không làm hỏng trang ngay, nên phải tự soi console."""
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    yield errors
    assert [e for e in errors if not any(known in e for known in EXPECTED)] == []


@pytest.fixture
def site(tmp_path: Path) -> Site:
    site = build_site(tmp_path / "app.db", country_header="x-country")
    site.clock.step = timedelta(0)
    return site


@pytest.fixture
def address(site: Site) -> Iterator[str]:
    server = uvicorn.Server(uvicorn.Config(site.app, port=0, log_level="error"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        assert thread.is_alive()
    port = server.servers[0].sockets[0].getsockname()[1]
    # Trình duyệt coi localhost là an toàn, nên cookie chỉ-HTTPS vẫn dùng được ở đây.
    yield f"http://localhost:{port}"
    server.should_exit = True
    thread.join()
