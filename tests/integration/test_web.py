from collections.abc import Iterator
from hashlib import sha256
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from systhink.web import main
from tests.support import ROOT, build_test_app


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(build_test_app(tmp_path / "app.db")) as client:
        yield client


def test_create_then_read(client: TestClient) -> None:
    created = client.post("/api/problems", json={"title": " Hết  tiền "})
    assert created.status_code == 201
    assert created.json() == {
        "id": "id-1",
        "title": "Hết tiền",
        "created_at": "2026-01-01T00:00:01Z",
    }
    assert client.get("/api/problems/id-1").json() == created.json()


def test_list_is_newest_first(client: TestClient) -> None:
    for title in ("một", "hai", "ba"):
        client.post("/api/problems", json={"title": title})
    assert [p["title"] for p in client.get("/api/problems").json()] == ["ba", "hai", "một"]


def test_missing_problem(client: TestClient) -> None:
    assert client.get("/api/problems/khong-co").status_code == 404


@pytest.mark.parametrize("title", ["   ", "\x00", "\x85"])  # hai ca sau do fuzz tìm ra
def test_blank_title_is_rejected_and_not_stored(client: TestClient, title: str) -> None:
    response = client.post("/api/problems", json={"title": title})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "title"]
    assert client.get("/api/problems").json() == []


def test_home_page_and_form(client: TestClient) -> None:
    assert "Chưa có vấn đề nào" in client.get("/").text
    page = client.post("/problems", data={"title": "<script>alert(1)</script>"}).text
    assert "<script>" not in page
    assert "&lt;script&gt;" in page
    assert 'role="alert"' in client.post("/problems", data={"title": " "}).text


@pytest.mark.parametrize("site", ["cross-site", "same-site"])
def test_cross_site_write_is_blocked(client: TestClient, site: str) -> None:
    headers = {"sec-fetch-site": site}
    assert client.post("/problems", data={"title": "x"}, headers=headers).status_code == 403
    assert client.get("/", headers=headers).status_code == 200
    assert client.get("/api/problems").json() == []


def test_unknown_host_is_blocked(client: TestClient) -> None:
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400


def test_real_wiring_keeps_data_between_restarts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "app.db"
    build_test_app(db)
    monkeypatch.setenv("SYSTHINK_DB", str(db))
    monkeypatch.setenv("SYSTHINK_HOSTS", "testserver")
    with TestClient(main.build()) as first:
        created = first.post("/api/problems", json={"title": "còn đây"}).json()
    with TestClient(main.build()) as second:
        assert second.get("/healthz").json() == {"status": "ok"}
        assert second.get("/api/problems").json() == [created]


def test_vendored_htmx_is_unchanged() -> None:
    script = ROOT / "src/systhink/web/static/htmx-2.0.11.min.js"
    assert (
        sha256(script.read_bytes()).hexdigest()
        == "d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717"
    )
