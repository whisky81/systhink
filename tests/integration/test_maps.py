import json
import re
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from systhink.domain.errors import RuleViolationError
from systhink.domain.system_map import Relation, SystemMap
from systhink.services.journal import Journal
from systhink.services.lookup import NotFoundError
from systhink.services.maps import Maps
from tests.support import build_journal, build_test_app


@pytest.fixture
def journal(tmp_path: Path) -> Journal:
    return build_journal(tmp_path / "app.db")


@pytest.fixture
def maps(journal: Journal) -> Maps:
    return Maps(journal.store, journal.ids)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(build_test_app(tmp_path / "app.db"))


def test_draw_then_remove(journal: Journal, maps: Maps) -> None:
    pid = journal.create_problem("x").id
    savings = maps.add_node(pid, " Tiết  kiệm ", stock=True)
    debt = maps.add_node(pid, "Nợ", towards=(Relation.LESS, savings.id))
    maps.add_link(pid, savings.id, debt.id, Relation.LESS, delayed=True)
    view = maps.view(pid)
    assert [node.name for node in view.system.nodes] == ["Tiết kiệm", "Nợ"]
    assert [link.delayed for link in view.system.links] == [False, True]
    assert len(view.reading.loops) == 1
    assert len(view.scene.arrows) == 2

    assert maps.edit_node(debt.id, "Nợ thẻ", stock=True).name == "Nợ thẻ"
    maps.remove_link(view.system.links[1].id)
    assert maps.view(pid).reading.loops == ()
    maps.remove_node(debt.id)
    assert maps.view(pid).system == SystemMap((savings,))


def test_a_broken_rule_changes_nothing(journal: Journal, maps: Maps) -> None:
    pid, other = journal.create_problem("x").id, journal.create_problem("y").id
    a, b = maps.add_node(pid, "a"), maps.add_node(pid, "b")
    far = maps.add_node(other, "a")
    maps.add_link(pid, a.id, b.id, Relation.MORE)
    before = journal.export()
    for action in (
        lambda: maps.add_node(pid, "A"),
        lambda: maps.edit_node(b.id, "a", stock=False),
        lambda: maps.add_node(pid, "c", towards=(Relation.MORE, far.id)),
        lambda: maps.add_link(pid, a.id, b.id, Relation.LESS),
        lambda: maps.add_link(pid, a.id, far.id, Relation.MORE),
        lambda: maps.add_link(pid, a.id, a.id, Relation.FLOW),
        lambda: maps.use_sample(pid, "tom"),
    ):
        with pytest.raises(RuleViolationError):
            action()
        assert journal.export() == before
    for missing in (
        lambda: maps.view("zz"),
        lambda: maps.add_node("zz", "c"),
        lambda: maps.add_node(pid, "c", towards=(Relation.MORE, "zz")),
        lambda: maps.edit_node("zz", "c", stock=False),
        lambda: maps.remove_node("zz"),
        lambda: maps.remove_link("zz"),
        lambda: maps.use_sample(pid, "zz"),
    ):
        with pytest.raises(NotFoundError):
            missing()
        assert journal.export() == before


def test_maps_survive_export_and_import(journal: Journal, maps: Maps, tmp_path: Path) -> None:
    for key in ("tiet-kiem", "tom", "anna"):
        maps.use_sample(journal.create_problem(key).id, key)
    data = journal.export()
    fresh = build_journal(tmp_path / "other.db")
    fresh.restore(data)
    assert fresh.export() == data


def test_map_api(client: TestClient) -> None:
    pid = client.post("/api/problems", json={"title": "x"}).json()["id"]
    url = f"/api/problems/{pid}/map"
    a, b = (client.post(f"{url}/nodes", json={"name": n}).json()["id"] for n in "ab")
    link = {"source_id": a, "target_id": b, "relation": "more"}
    made = client.post(f"{url}/links", json=link).json()
    assert client.get(url).json()["system"]["links"] == [made]
    assert client.post(f"{url}/links", json=link).status_code == 409
    assert client.post(f"{url}/links", json=link | {"relation": "x"}).status_code == 422
    assert client.delete(f"/api/map/links/{made['id']}").status_code == 204
    named = client.put(f"/api/map/nodes/{a}", json={"name": "c", "stock": True}).json()
    assert (named["name"], named["stock"]) == ("c", True)
    assert client.delete(f"/api/map/nodes/{a}").status_code == 204
    assert [n["id"] for n in client.get(url).json()["system"]["nodes"]] == [b]


def test_map_page(client: TestClient) -> None:
    pid = client.post("/api/problems", json={"title": "x"}).json()["id"]
    url = f"/problems/{pid}/map"
    assert "Bắt đầu bằng thứ bạn muốn thay đổi" in client.get(url).text
    page = client.post(f"{url}/nodes", data={"name": "Tiết kiệm", "stock": "true"}).text
    assert "<svg" in page
    assert "Thêm mũi tên" not in page
    savings = client.get(f"/api{url}").json()["system"]["nodes"][0]["id"]
    # Tên trùng: hiện lý do, giữ nguyên trang bản đồ.
    again = client.post(f"{url}/nodes", data={"name": "tiết kiệm"})
    assert again.status_code == 409
    assert "Bản đồ đã có mục" in again.text
    form = {"name": "Nợ", "relation": "less", "target_id": savings}
    assert "Chưa có đường nào quay về" in client.post(f"{url}/nodes", data=form).text
    alone = {"name": "Lương", "relation": "more", "target_id": ""}
    client.post(f"{url}/nodes", data=alone)
    debt = client.get(f"/api{url}").json()["system"]["nodes"][1]["id"]
    ends = {"source_id": savings, "target_id": debt}
    page = client.post(f"{url}/links", data=ends | {"relation": "less", "delayed": "true"}).text
    assert "Tiết kiệm → Nợ → Tiết kiệm" in page
    page = client.post(f"{url}/links", data=ends | {"relation": "flow"}).text
    assert "chảy vào" in page
    assert client.get(f"{url}?loop=0").text.count('class="arrow reinforcing less on"') == 2
    assert client.get(f"{url}?loop=9&node=zz").status_code == 200
    assert "Xóa cùng mũi tên" in client.get(f"{url}?node={debt}").text
    renamed = client.post(f"{url}/nodes/{debt}", data={"name": "<b>Nợ thẻ"})
    assert "&lt;b&gt;Nợ thẻ" in renamed.text
    link = client.get(f"/api{url}").json()["system"]["links"][0]["id"]
    assert "Mọi mũi tên (2)" in client.post(f"{url}/links/{link}/delete").text
    client.post(f"{url}/nodes/{debt}/delete")
    assert client.get(f"/api{url}").json()["system"]["links"] == []


def test_sample_map_page(client: TestClient) -> None:
    pid = client.post("/api/problems", json={"title": "x"}).json()["id"]
    page = client.post(f"/problems/{pid}/map/sample", data={"key": "tom"}).text
    assert "Kéo mọi thứ về mức cũ" in page


def test_scene_for_3d_matches_the_flat_map(client: TestClient) -> None:
    pid = client.post("/api/problems", json={"title": "x"}).json()["id"]
    client.post(f"/problems/{pid}/map/sample", data={"key": "anna"})
    view = client.get(f"/api/problems/{pid}/map").json()

    def scene(query: str = "") -> dict[str, Any]:
        page = client.get(f"/problems/{pid}/map{query}").text
        found = re.search(r'<script type="application/json">(.*?)</script>', page, re.DOTALL)
        assert found
        return cast(dict[str, Any], json.loads(found[1]))

    whole = scene()
    assert [n["id"] for n in whole["nodes"]] == [n["id"] for n in view["scene"]["nodes"]]
    assert [a["mx"] for a in view["scene"]["arrows"]] != []
    assert [(a["x1"], a["y2"]) for a in whole["arrows"]] == [
        (a["x1"], a["y2"]) for a in view["scene"]["arrows"]
    ]
    assert all(item["on"] for item in (*whole["nodes"], *whole["arrows"]))
    assert [a["relation"] for a in whole["arrows"]].count("flow") == 1

    # Dòng chảy cùng cặp với một mũi tên trong vòng, nhưng không được sáng theo.
    focused = scene("?loop=0")
    assert sum(node["on"] for node in focused["nodes"]) == 3
    lit = [a for a in focused["arrows"] if a["on"]]
    assert [a["loop"] for a in lit] == ["reinforcing"] * 3
    assert all(a["relation"] == "more" for a in lit)


def test_name_cannot_break_out_of_the_scene_data(client: TestClient) -> None:
    pid = client.post("/api/problems", json={"title": "x"}).json()["id"]
    page = client.post(f"/problems/{pid}/map/nodes", data={"name": "</script><b>x"}).text
    assert "</script><b>" not in page


def test_crowded_map_says_it_is_not_complete(client: TestClient) -> None:
    pid = client.post("/api/problems", json={"title": "x"}).json()["id"]
    url = f"/api/problems/{pid}/map"
    ids = [client.post(f"{url}/nodes", json={"name": n}).json()["id"] for n in "abcdefgh"]
    for a in ids:
        for b in ids:
            if a != b:
                body = {"source_id": a, "target_id": b, "relation": "more"}
                client.post(f"{url}/links", json=body)
    page = client.get(f"/problems/{pid}/map").text
    assert "hơn 200 vòng. Ở đây là 20 vòng ngắn nhất." in page
    assert page.count('<li><a class="reinforcing"') == 20


def test_lessons(client: TestClient) -> None:
    client.post("/notes", data={"body": "thấy rồi", "lesson": "6"})
    assert "1 ghi chú" in client.get("/lessons").text
    for number in range(1, 18):
        page = client.get(f"/lessons/{number}")
        assert page.status_code == 200
        assert ("thấy rồi" in page.text) == (number == 6)
    assert client.get("/lessons/0").status_code == 404
    assert client.get("/lessons/18").status_code == 404
    assert client.get("/lessons/x").status_code == 422


def test_bottleneck_tool(client: TestClient) -> None:
    kitchen = "Sơ chế 40\nNấu 40\nBếp nướng 15\nBày 40\nBưng 40"
    page = client.get("/lessons/8", params={"steps": kitchen}).text
    assert "Nút thắt: Bếp nướng. Cả quy trình chỉ làm được 15 mỗi giờ." in page
    assert "Không đọc được" in client.get("/lessons/8", params={"steps": "Bếp"}).text
    assert "lớn hơn 0" in client.get("/lessons/8", params={"steps": "Bếp 0"}).text
