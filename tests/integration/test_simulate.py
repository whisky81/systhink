import re
from dataclasses import asdict
from pathlib import Path
from urllib.parse import parse_qsl

import pytest
from fastapi.testclient import TestClient

from systhink.domain.simulation import TOM
from tests.support import build_test_app


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(build_test_app(tmp_path / "app.db"))


def filled(changes: str) -> dict[str, str]:
    """Trình duyệt luôn gửi mọi ô, kể cả ô không đổi."""
    form = {name: str(value) for name, value in asdict(TOM).items()}
    return form | dict(parse_qsl(changes, keep_blank_values=True))


def test_opens_with_the_story_of_tom(client: TestClient) -> None:
    page = client.get("/simulate").text
    assert "Sau 12 tháng, thay đổi này để lại thêm 7.200" in page
    assert "<td>12</td><td>7.200</td><td>0</td>" in page
    assert 'href="/simulate"' in client.get("/lessons").text
    assert 'href="/simulate"' in client.get("/lessons/14").text


@pytest.mark.parametrize(
    ("query", "text"),
    [
        ("transfer=0", "thay đổi này không tạo ra khác biệt"),
        ("later_income=&drift=0&interest=0", "không tạo ra khác biệt"),
        ("months=1", "Sau 1 tháng"),
        ("transfer=1000&drift=0&start=100000&interest=1", "mới thấy khác biệt"),
    ],
)
def test_other_scenarios(client: TestClient, query: str, text: str) -> None:
    response = client.post("/simulate", data=filled(query))
    assert response.status_code == 200
    assert text in response.text


@pytest.mark.parametrize(
    ("query", "reason"),
    [
        ("months=0", "Số tháng phải từ 1 tới 120."),
        ("later_income=abc", "Thu nhập mới phải là một số nguyên không âm."),
        ("later_income=٣", "Thu nhập mới phải là một số nguyên không âm."),
        ("later_income=9999999999999", "Số tiền không được âm hoặc quá lớn."),
    ],
)
def test_bad_numbers_show_the_reason(client: TestClient, query: str, reason: str) -> None:
    response = client.post("/simulate", data=filled(query))
    assert response.status_code == 409
    assert reason in response.text
    assert 'class="plot"' not in response.text


def test_a_bad_number_keeps_everything_typed(client: TestClient) -> None:
    page = client.post("/simulate", data=filled("months=0&spending=4321&later_income=abc")).text
    for name, value in (("months", "0"), ("spending", "4321"), ("later_income", "abc")):
        assert re.search(f'name="{name}"[^>]* value="{value}"', page), name


def test_not_even_a_number(client: TestClient) -> None:
    assert client.post("/simulate", data={"months": "abc"}).status_code == 422
