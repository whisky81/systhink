import threading
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from playwright.sync_api import Browser, Page, expect

from tests.e2e.steps import give_email
from tests.support import Site, build_site

type Visit = Callable[..., Page]
type SignUp = Callable[[str], Page]


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args: dict[str, Any]) -> dict[str, Any]:
    # Máy CI không có card đồ họa, nên vẽ WebGL bằng CPU. Còn chữ thì vẽ như trên điện thoại.
    # Mặc định là làm tròn từng chữ cái theo pixel, khiến cùng một câu lại rộng hẹp tùy máy.
    drawing = [
        "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader",
        "--font-render-hinting=none",
    ]
    return browser_type_launch_args | {"args": drawing}


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict[str, Any]) -> dict[str, Any]:
    """Mặc định giảm chuyển động, tức là dùng bản phẳng. Bản 3D có test riêng."""
    here = {"locale": "vi-VN", "timezone_id": "Asia/Ho_Chi_Minh"}
    return browser_context_args | {"reduced_motion": "reduce", **here}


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


@pytest.fixture
def visit(browser: Browser, address: str) -> Iterator[Visit]:
    """Mỗi lần gọi là một khách mới, trên một trình duyệt riêng cỡ điện thoại."""
    contexts, errors = [], []

    def open_app(zone: str = "Asia/Ho_Chi_Minh") -> Page:
        context = browser.new_context(
            base_url=address,
            viewport={"width": 390, "height": 780},
            reduced_motion="reduce",
            locale="vi-VN",
            timezone_id=zone,
        )
        contexts.append(context)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto("/")
        return page

    yield open_app
    for context in contexts:
        context.close()
    assert [e for e in errors if not any(known in e for known in EXPECTED)] == []


@pytest.fixture
def sign_up(site: Site, visit: Visit) -> SignUp:
    """Đăng ký và đăng nhập là một."""

    def open_app(email: str) -> Page:
        page = visit()
        page.get_by_role("link", name="Đăng nhập").first.click()
        give_email(site, page, email)
        expect(page.locator("#title")).to_be_visible()
        return page

    return open_app
