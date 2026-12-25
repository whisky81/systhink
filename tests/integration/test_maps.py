import json
import re
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from systhink.domain.errors import RuleViolationError
from systhink.domain.system_map import Relation, SystemMap
from systhink.services.journal import Journal, NoteDraft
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
    debt = maps.tie(pid, "Nợ", Relation.LESS, savings.id)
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
        lambda: maps.tie(pid, "c", Relation.MORE, far.id),
        lambda: maps.tie(pid, "a", Relation.MORE, a.id),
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
        lambda: maps.tie(pid, "c", Relation.MORE, "zz"),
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


def test_naming_an_item_again_closes_the_loop(journal: Journal, maps: Maps) -> None:
    """Người mới trả lời hai câu hỏi. Gõ lại một tên đã có thì mũi tên nối vào chính mục đó."""
    pid = journal.create_problem("x").id
    sleep = maps.add_node(pid, "Giờ ngủ", stock=True)
    phone = maps.tie(pid, "Lướt điện thoại", Relation.LESS, sleep.id)
    awake = maps.tie(pid, "Tỉnh táo", Relation.MORE, sleep.id, outward=True, delayed=True)
    assert maps.tie(pid, "LƯỚT  điện thoại", Relation.LESS, awake.id, outward=True) == phone
    system = maps.view(pid).system
    assert [node.name for node in system.nodes] == ["Giờ ngủ", "Lướt điện thoại", "Tỉnh táo"]
    assert [(a.source_id, a.target_id, a.delayed) for a in system.links] == [
        (phone.id, sleep.id, False),
        (sleep.id, awake.id, True),
        (awake.id, phone.id, False),
    ]
    assert len(maps.view(pid).reading.loops) == 1


def test_map_page(client: TestClient) -> None:
    pid = client.post("/api/problems", json={"title": "x"}).json()["id"]
    url = f"/problems/{pid}/map"
    first = client.get(url).text
    assert "Nhìn vào đâu là biết chuyện này đang đỡ?" in first
    assert "Bước 2 trong 4: tìm nguyên nhân" in first
    page = client.post(f"{url}/nodes", data={"name": "Tiết kiệm", "stock": "true"}).text
    assert "anime-map" in page
    assert "Cái gì làm “Tiết kiệm” thay đổi?" in page
    assert "Nối hai mục đã có" not in page
    savings = client.get(f"/api{url}").json()["system"]["nodes"][0]["id"]
    # Tên trùng: hiện lý do, giữ nguyên trang bản đồ.
    again = client.post(f"{url}/nodes", data={"name": "tiết kiệm"})
    assert (again.status_code, "Hệ thống này đã có mục “Tiết kiệm”" in again.text) == (409, True)
    form = {"name": "Nợ", "relation": "less", "other_id": savings}
    # Nối xong một chiều thì hỏi luôn chiều còn lại: đường ngắn nhất để thấy một vòng.
    page = client.post(f"{url}/ties", data=form).text
    assert "Thế ngược lại thì sao?" in page
    assert "“Tiết kiệm” tăng thì “Nợ” có đổi theo không?" in page
    assert "Cái gì làm “Tiết kiệm” thay đổi?" not in page
    # Trái luật thì ô đang gõ còn nguyên, ở đúng câu hỏi đó.
    wrong = client.post(f"{url}/ties", data=form | {"outward": "true", "name": "Tiết kiệm"})
    assert (wrong.status_code, wrong.text.count('value="Tiết kiệm" placeholder')) == (409, 1)
    page = client.post(
        f"{url}/ties", data=form | {"outward": "true", "name": "nợ", "delayed": "true"}
    ).text
    assert "Bạn vừa tìm ra một vòng lặp!" in page
    chain = re.search(r'<p class="reinforcing">(<span class="chain">.*?</span>)</p>', page)
    assert chain
    assert re.sub(r"<[^>]*>", "", chain[1]) == "Tiết kiệm ▲ → Nợ ▼ → Tiết kiệm ▲"
    assert "“Tiết kiệm” đã tăng thì vòng này đẩy nó tăng thêm" in page
    debt = client.get(f"/api{url}").json()["system"]["nodes"][1]["id"]
    ends = {"source_id": savings, "target_id": debt}
    page = client.post(f"{url}/links", data=ends | {"relation": "flow"}).text
    assert "Tiết kiệm chảy vào Nợ" in page
    assert client.get(f"{url}?loop=0").text.count('class="arrow reinforcing less on"') == 2
    assert client.get(f"{url}?loop=9&node=zz").status_code == 200
    # Xóa mất cả mũi tên, nên phải hỏi lại một lần.
    item = client.get(f"{url}?node={debt}").text
    assert f'popovertarget="xoa-{debt}"' in item
    assert "mất cả các mũi tên nối với nó" in item
    renamed = client.post(f"{url}/nodes/{debt}", data={"name": "<b>Nợ thẻ"})
    assert "&lt;b&gt;Nợ thẻ" in renamed.text
    link = client.get(f"/api{url}").json()["system"]["links"][0]["id"]
    assert "Mọi mũi tên (2)" in client.post(f"{url}/links/{link}/delete").text
    client.post(f"{url}/nodes/{debt}/delete")
    assert client.get(f"/api{url}").json()["system"]["links"] == []


# Ghi chú gắn vào mục


def test_notes_stay_when_the_system_goes(journal: Journal, maps: Maps) -> None:
    """Hai thứ riêng nhau: gắn chỉ là một cây cầu, bỏ đầu này thì đầu kia còn nguyên."""
    pid = journal.create_problem("Hết tiền").id
    savings, debt = maps.add_node(pid, "Tiết kiệm"), maps.add_node(pid, "Nợ")
    loose = journal.write_note(NoteDraft("viết từ trước"))
    written = journal.write_note(NoteDraft("viết ngay tại mục", node_id=debt.id))
    assert written.problem_id == pid
    pin = maps.pin(debt.id, loose.id)
    # Gắn lại vẫn là cái cũ, không thành hai.
    assert maps.pin(debt.id, loose.id) == pin
    assert [item.note for item in maps.view(pid).notes_on(debt.id)] == [loose, written]
    assert maps.view(pid).notes_on(savings.id) == ()
    assert [(p.node, p.problem.id) for p in maps.places_of(loose.id)] == [(debt, pid)]
    maps.unpin(pin.id)
    assert maps.places_of(loose.id) == []

    maps.pin(savings.id, loose.id)
    maps.remove_node(debt.id)
    assert {note.id for note in journal.notes()} == {loose.id, written.id}
    journal.delete_note(loose.id)
    assert journal.export().pins == ()

    maps.pin(savings.id, written.id)
    journal.delete_problem(pid)
    left = journal.export()
    assert [note.id for note in left.notes] == [written.id]
    assert (left.notes[0].problem_id, left.pins, left.map_nodes, left.problems) == (
        None,
        (),
        (),
        (),
    )
    with pytest.raises(NotFoundError):
        maps.pin(savings.id, written.id)


def test_notes_on_an_island(client: TestClient) -> None:
    client.post("/problems", data={"title": "Hết tiền"})
    client.post("/problems/id-1/map/nodes", data={"name": "Nợ thẻ"})
    client.post("/notes", data={"title": "Quẹt thẻ", "body": "xem [[Nợ]]"})
    at = "/problems/id-1/map/nodes/id-3"
    page = client.post(f"{at}/notes", data={"body": "trả <b>một phần"}).text
    assert ("trả &lt;b&gt;một phần" in page, 'id="muc"' in page) == (True, True)
    client.post(f"{at}/pins", data={"note_id": "id-4"})
    look = client.get(f"{at}/peek").text
    assert "<html" not in look
    assert re.findall(r'data-peek="([^"]*)"', look) == ["/notes/id-4/peek", "/notes/id-5/peek"]
    # Đã gắn rồi thì không mời gắn lần nữa.
    assert "Gắn một ghi chú đã có" not in look
    assert client.get("/problems/id-1/map/nodes/zz/peek").status_code == 404
    pictures = client.get("/problems/id-1/map").text
    assert '"notes": 2' in pictures

    # Nhìn từ phía ghi chú cũng thấy đúng cây cầu đó.
    note = client.get("/notes/id-4").text
    assert 'href="/problems/id-1/map?node=id-3#muc">Nợ thẻ</a>' in note
    assert "Gắn ở “Nợ thẻ”" in client.get("/notes/id-4/peek").text
    pin = re.search(r"/notes/id-4/pins/([^/]+)/delete", note)
    assert pin
    assert "Gắn vào mục" in client.post(f"/notes/id-4/pins/{pin[1]}/delete").text
    assert "Gỡ" in client.post("/notes/id-4/pins", data={"node_id": "id-3"}).text
    assert client.post("/notes/id-4/pins", data={"node_id": "zz"}).status_code == 404
    again = re.search(rf"{at}/pins/([^/]+)/delete", client.get(f"{at}/peek").text)
    assert again
    client.post(f"{at}/pins/{again[1]}/delete")
    assert [p["note_id"] for p in client.get("/api/export").json()["pins"]] == ["id-5"]


def test_pins_api(client: TestClient) -> None:
    pid = client.post("/api/problems", json={"title": "x"}).json()["id"]
    node = client.post(f"/api/problems/{pid}/map/nodes", json={"name": "a"}).json()["id"]
    note = client.post("/api/notes", json={"body": "x"}).json()["id"]
    pin = client.post(f"/api/map/nodes/{node}/pins", json={"note_id": note}).json()
    assert (pin["note_id"], pin["node_id"]) == (note, node)
    assert client.get(f"/api/problems/{pid}/map").json()["pinned"][0]["note"]["id"] == note
    assert client.delete(f"/api/map/pins/{pin['id']}").status_code == 204
    assert client.delete(f"/api/map/pins/{pin['id']}").status_code == 404
    born = client.post("/api/notes", json={"body": "y", "node_id": node}).json()
    assert born["problem_id"] == pid
    assert client.delete(f"/api/problems/{pid}").status_code == 204
    assert client.get("/api/export").json()["pins"] == []


# Mọi hệ thống


def test_systems_page(client: TestClient) -> None:
    page = client.get("/systems").text
    assert ("Vẽ một hệ thống mới" in page, "Xem một ví dụ làm sẵn" in page) == (True, True)
    client.post("/problems", data={"title": "Chưa vẽ gì"})
    page = client.post("/systems", data={"title": "Ngủ muộn"})
    assert "Nhìn vào đâu là biết chuyện này đang đỡ?" in page.text
    # Vẽ trước thì chưa có lần nào xảy ra.
    assert "Chưa ghi lần nào" in client.get("/").text
    client.post(f"{page.url.path}/sample", data={"key": "tom"})
    page = client.get("/systems").text
    assert ("4 mục, 1 vòng lặp" in page, page.count('class="thumb"')) == (True, 1)
    assert "Vấn đề chưa vẽ hệ thống" in page
    empty = client.post("/systems", data={"title": " "})
    assert (empty.status_code, 'role="alert"' in empty.text) == (409, True)


def test_the_example_walks_the_whole_way(client: TestClient) -> None:
    page = client.post("/example").text
    # Đủ cả bốn chặng, tới tận lúc thấy có tác dụng.
    assert "Có tác dụng rồi." in page
    assert page.count('<li class="done">') == 4
    assert "6 mục, 1 vòng lặp" in page
    assert "quẹt thẻ" in page
    saved = client.get("/api/export").json()
    parts = ("problems", "events", "interventions", "check_ins", "notes", "pins")
    assert [len(saved[part]) for part in parts] == [1, 2, 1, 1, 1, 1]
    # Chuyện đã qua thì nằm trong quá khứ, và lần gần nhất xảy ra trước ngày bắt đầu thử.
    [change] = saved["interventions"]
    last = max(event["occurred_at"] for event in saved["events"])
    assert last[:10] < change["started_on"] < change["review_on"] < "2026-01-01"


def test_sample_map_page(client: TestClient) -> None:
    pid = client.post("/api/problems", json={"title": "x"}).json()["id"]
    client.post(f"/problems/{pid}/map/sample", data={"key": "tom"})
    look = client.get(f"/problems/{pid}/map?loop=0").text
    assert "Vòng lặp: Cân bằng" in look
    assert "hễ tăng là bị kéo xuống" in look
    # Từ vòng này đi thẳng tới một thay đổi cho đúng vòng này, kèm chỗ nên thử.
    assert f'href="/problems/{pid}?change=now&loop=0#tiep"' in look.replace("&amp;", "&")
    fix_it = client.get(f"/problems/{pid}?change=now&loop=0").text
    assert "trước, vì nó nằm trong vòng lặp." in fix_it
    # Có bản bằng chữ của mọi mũi tên, cho người nghe trang thay vì nhìn.
    assert '<ul class="unseen" aria-label="Mọi mũi tên (5)">' in look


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
    page = client.post("/lessons/8", data={"steps": kitchen}).text
    assert "Nút thắt: Bếp nướng. Cả quy trình chỉ làm được 15 mỗi giờ." in page
    assert "Không đọc được" in client.post("/lessons/8", data={"steps": "Bếp"}).text
    assert "lớn hơn 0" in client.post("/lessons/8", data={"steps": "Bếp 0"}).text
