"""Ngày và giờ theo nơi người dùng đang ở, dù máy chủ đặt ở nước khác."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from systhink.web.hours import COOKIE, TOLD
from tests.support import build_site, build_test_app

ZONE = "x-vercel-ip-timezone"
# Đồng hồ của test bắt đầu lúc 05:00 ngày 01/01/2026 giờ quốc tế: ở Mỹ vẫn còn là năm cũ.
HANOI, CALIFORNIA = ("12:00, 01/01/2026", "2026-01-01"), ("21:00, 31/12/2025", "2025-12-31")


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(build_test_app(tmp_path / "app.db", zone_header=ZONE))


def seen_by(client: TestClient) -> tuple[str, str]:
    """Giờ của lần vừa ghi, và ngày mà app gọi là hôm nay."""
    client.post("/problems", data={"title": "x"})
    client.post("/problems/id-1/changes", data={"action": "y", "review_after_days": "5"})
    page = client.get("/").text
    [when] = re.findall(r"gần nhất (\d\d:\d\d, [\d/]+)", page)
    [today] = re.findall(r'name="day" value="([\d-]+)"', page)
    return when, today


@pytest.mark.parametrize(
    ("told", "kept", "network", "seen"),
    [
        ("America/Los_Angeles", "", "", CALIFORNIA),
        # Trình duyệt chỉ nói khi bấm. Mở thẳng một trang thì theo lần nó nói gần nhất.
        ("", "America/Los_Angeles", "", CALIFORNIA),
        ("", "", "America/Los_Angeles", CALIFORNIA),
        # Đi xa mà máy vẫn để giờ ở nhà thì theo máy, vì người dùng đọc giờ trên máy đó.
        ("Asia/Ho_Chi_Minh", "America/Los_Angeles", "America/Los_Angeles", HANOI),
        ("", "Asia/Ho_Chi_Minh", "America/Los_Angeles", HANOI),
        ("Mars/Olympus", "", "America/Los_Angeles", CALIFORNIA),
        ("", "Mars/Olympus", "America/Los_Angeles", CALIFORNIA),
        ("", "", "", HANOI),
        ("../../etc/passwd", "/etc/localtime", "\\\\evil", HANOI),
    ],
)
def test_the_day_follows_the_person(
    client: TestClient, told: str, kept: str, network: str, seen: tuple[str, str]
) -> None:
    client.headers |= {TOLD: told, ZONE: network}
    client.cookies.set(COOKIE, kept)
    assert seen_by(client) == seen


def test_the_browser_is_asked_only_once(tmp_path: Path) -> None:
    site = build_site(tmp_path / "app.db")
    client = TestClient(site.app, base_url="https://testserver")
    first = client.get("/login", headers={TOLD: "America/Los_Angeles"})
    [cookie] = first.headers.get_list("set-cookie")
    assert cookie.startswith(f'__Host-{COOKIE}="America/Los_Angeles"; ')
    flags = {flag.lower() for flag in cookie.split("; ")[1:]}
    assert {"httponly", "secure", "samesite=lax", "path=/"} <= flags
    # Biết rồi thì thôi. Tên bịa ra thì không bao giờ được ghi lại.
    for told in ("America/Los_Angeles", "Mars/Olympus", "x; Domain=evil.example", ""):
        assert "set-cookie" not in client.get("/login", headers={TOLD: told}).headers
    moved = client.get("/login", headers={TOLD: "Asia/Tokyo"})
    assert "Asia/Tokyo" in moved.headers["set-cookie"]


def test_a_time_typed_by_hand_is_local_too(client: TestClient) -> None:
    client.cookies.set(COOKIE, "America/Los_Angeles")
    client.post("/problems", data={"title": "x"})
    old = {"occurred_at": "2025-12-01T08:30", "just_before": "y"}
    assert "08:30, 01/12/2025" in client.post("/problems/id-1/events", data=old).text
    client.cookies.set(COOKIE, "Asia/Ho_Chi_Minh")
    assert "23:30, 01/12/2025" in client.get("/problems/id-1").text


@pytest.mark.parametrize("zone", ["Asia/Ho_Chi_Minh", "America/Los_Angeles"])
@pytest.mark.parametrize("when", ["0001-01-01T00:00", "9999-12-31T23:59"])
def test_the_first_and_last_day_of_all_time(client: TestClient, zone: str, when: str) -> None:
    client.cookies.set(COOKIE, zone)
    client.post("/problems", data={"title": "x"})
    answer = client.post("/problems/id-1/events", data={"occurred_at": when, "just_before": "y"})
    assert answer.status_code in {200, 409}
    for other in ("Asia/Tokyo", "America/Los_Angeles", "Asia/Ho_Chi_Minh"):
        client.cookies.set(COOKIE, other)
        assert client.get("/problems/id-1").status_code == 200


def test_the_header_counts_only_where_it_can_be_trusted(tmp_path: Path) -> None:
    client = TestClient(build_test_app(tmp_path / "app.db"))
    client.headers[ZONE] = "America/Los_Angeles"
    assert seen_by(client) == HANOI
