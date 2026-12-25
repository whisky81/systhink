"""Trang hệ thống: danh sách, bản đồ của từng vấn đề, và ghi chú gắn vào từng mục."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import Response
from fastapi.templating import Jinja2Templates

from systhink.domain.causal import Loop
from systhink.domain.layout import focus_of
from systhink.domain.system_map import MapLink, MapNode, Relation, SystemMap, turns
from systhink.services.example import open_example
from systhink.services.journal import Journal, NoteDraft
from systhink.services.lookup import NotFoundError
from systhink.services.maps import Maps, MapView
from systhink.web.api import NodeName, NoteBody
from systhink.web.names import RELATIONS
from systhink.web.respond import act, go
from systhink.words import say

ENDS = ("id", "x1", "y1", "cx", "cy", "x2", "y2", "mx", "my")


def make_systems(journal: Journal, maps: Maps, templates: Jinja2Templates) -> APIRouter:
    pages = APIRouter(include_in_schema=False)

    def show(request: Request, name: str, status: int = 200, **values: Any) -> Response:
        context = {"error": None, "form": {}, **values}
        return templates.TemplateResponse(request, name, context, status_code=status)

    def listing(request: Request, **extra: Any) -> Response:
        cards = maps.systems()
        return show(
            request,
            "systems.html",
            drawn=[card for card in cards if card.view.system.nodes],
            empty=[card for card in cards if not card.view.system.nodes],
            **extra,
        )

    def map_page(  # noqa: PLR0913, PLR0917
        request: Request,
        problem_id: str,
        loop: str = "",
        node: str = "",
        ask: str = "",
        new: str = "",
        **extra: Any,
    ) -> Response:
        """loop: đang xem vòng lặp nào, và new là nó vừa khép lại. node: đang hỏi quanh mục nào.
        ask: mục vừa nối với node, để hỏi xem nó có tác động ngược lại không."""
        view = maps.view(problem_id)
        picked = loop_named(view, loop)
        chosen, subject = view.system.node(node), focus_of(view.system)
        other = view.system.node(ask)
        values: dict[str, Any] = {
            "problem": journal.problem(problem_id),
            **reading(view),
            "picked": picked,
            "at_loop": loop if picked else "",
            "new": bool(new),
            "picture": picture(problem_id, view, picked),
            "chosen": chosen,
            # Hai câu hỏi thêm mục luôn hỏi về một mục cụ thể. Chưa chọn thì hỏi về mục ở giữa.
            "subject": chosen or subject,
            "back": way_back(view.system, chosen, other) if chosen and other else None,
            "notes": journal.notes() if chosen else (),
        }
        return show(request, "map.html", **values, **extra)

    def map_act(
        request: Request, problem_id: str, action: Callable[[], object], node_id: str = ""
    ) -> Response:
        """Xong thì vẫn ở lại đúng mục đang xem."""
        back = f"?node={node_id}#muc" if node_id else ""
        return act(
            action,
            f"/problems/{problem_id}/map{back}",
            lambda **extra: map_page(request, problem_id, node=node_id, **extra),
        )

    @pages.get("/systems")
    def systems(request: Request) -> Response:
        return listing(request)

    @pages.post("/systems")
    def new_system(request: Request, title: Annotated[str, Form()] = "") -> Response:
        """Vẽ trước, chưa cần có lần nào xảy ra."""
        return act(
            lambda: journal.create_problem(title),
            lambda made: f"/problems/{made.id}/map",
            lambda **extra: listing(request, form={"title": title}, **extra),
        )

    def after_tie(problem_id: str, node_id: str, other_id: str) -> str:
        """Vừa khép một vòng thì chỉ cho xem ngay. Chưa thì hỏi chiều ngược lại, vì đó là cách ngắn
        nhất để tìm ra một vòng."""
        view, page = maps.view(problem_id), f"/problems/{problem_id}/map"
        last = view.system.links[-1]
        for index, loop in enumerate(view.reading.loops):
            if (last.source_id, last.target_id) in loop.pairs:
                return f"{page}?loop={index}&node={other_id}&new=1#them"
        return f"{page}?node={other_id}&ask={node_id}#them"

    @pages.post("/example")
    def example() -> Response:
        return go(f"/problems/{open_example(journal, maps).id}")

    @pages.get("/problems/{problem_id}/map")
    def show_map(  # noqa: PLR0913, PLR0917
        request: Request,
        problem_id: str,
        loop: str = "",
        node: str = "",
        ask: str = "",
        new: str = "",
    ) -> Response:
        return map_page(request, problem_id, loop, node, ask, new)

    # Mục

    @pages.post("/problems/{problem_id}/map/nodes")
    def add_node(
        request: Request,
        problem_id: str,
        name: Annotated[NodeName, Form()],
        stock: Annotated[bool, Form()] = False,
    ) -> Response:
        return map_act(request, problem_id, lambda: maps.add_node(problem_id, name, stock))

    @pages.post("/problems/{problem_id}/map/ties")
    def tie(  # noqa: PLR0913, PLR0917
        request: Request,
        problem_id: str,
        name: Annotated[NodeName, Form()],
        other_id: Annotated[str, Form()],
        relation: Annotated[Relation, Form()],
        outward: Annotated[bool, Form()] = False,
        delayed: Annotated[bool, Form()] = False,
    ) -> Response:
        typed = {"name": name, "outward": outward, "delayed": delayed}
        return act(
            lambda: maps.tie(
                problem_id, name, relation, other_id, outward=outward, delayed=delayed
            ),
            lambda made: after_tie(problem_id, made.id, other_id),
            lambda **extra: map_page(request, problem_id, node=other_id, form=typed, **extra),
        )

    @pages.get("/problems/{problem_id}/map/nodes/{node_id}/peek")
    def peek(request: Request, problem_id: str, node_id: str) -> Response:
        """Mảnh trang hiện khi chạm một hòn đảo."""
        view = maps.view(problem_id)
        if (chosen := view.system.node(node_id)) is None:
            raise NotFoundError("Không có mục này.")
        problem = journal.problem(problem_id).problem
        values = {**reading(view), "problem": problem, "chosen": chosen, "notes": journal.notes()}
        return show(request, "_item_peek.html", **values)

    @pages.post("/problems/{problem_id}/map/nodes/{node_id}")
    def edit_node(
        request: Request,
        problem_id: str,
        node_id: str,
        name: Annotated[NodeName, Form()],
        stock: Annotated[bool, Form()] = False,
    ) -> Response:
        return map_act(request, problem_id, lambda: maps.edit_node(node_id, name, stock), node_id)

    @pages.post("/problems/{problem_id}/map/nodes/{node_id}/delete")
    def remove_node(request: Request, problem_id: str, node_id: str) -> Response:
        return map_act(request, problem_id, lambda: maps.remove_node(node_id))

    # Ghi chú gắn vào mục

    @pages.post("/problems/{problem_id}/map/nodes/{node_id}/notes")
    def write_note(
        request: Request,
        problem_id: str,
        node_id: str,
        body: Annotated[NoteBody, Form()],
        title: Annotated[str, Form()] = "",
    ) -> Response:
        draft = NoteDraft(body, title=title, node_id=node_id)
        return map_act(request, problem_id, lambda: journal.write_note(draft), node_id)

    @pages.post("/problems/{problem_id}/map/nodes/{node_id}/pins")
    def pin_note(
        request: Request, problem_id: str, node_id: str, note_id: Annotated[str, Form()]
    ) -> Response:
        return map_act(request, problem_id, lambda: maps.pin(node_id, note_id), node_id)

    @pages.post("/problems/{problem_id}/map/nodes/{node_id}/pins/{pin_id}/delete")
    def unpin_note(request: Request, problem_id: str, node_id: str, pin_id: str) -> Response:
        return map_act(request, problem_id, lambda: maps.unpin(pin_id), node_id)

    # Mũi tên

    @pages.post("/problems/{problem_id}/map/links")
    def add_link(  # noqa: PLR0913, PLR0917
        request: Request,
        problem_id: str,
        source_id: Annotated[str, Form()],
        target_id: Annotated[str, Form()],
        relation: Annotated[Relation, Form()],
        delayed: Annotated[bool, Form()] = False,
    ) -> Response:
        return map_act(
            request,
            problem_id,
            lambda: maps.add_link(problem_id, source_id, target_id, relation, delayed),
        )

    @pages.post("/problems/{problem_id}/map/links/{link_id}/delete")
    def remove_link(request: Request, problem_id: str, link_id: str) -> Response:
        return map_act(request, problem_id, lambda: maps.remove_link(link_id))

    @pages.post("/problems/{problem_id}/map/sample")
    def use_sample(request: Request, problem_id: str, key: Annotated[str, Form()]) -> Response:
        return map_act(request, problem_id, lambda: maps.use_sample(problem_id, key))

    return pages


def reading(view: MapView) -> dict[str, Any]:
    """Những bảng tra mà trang bản đồ cần để viết ra lời."""
    return {
        "view": view,
        "names": {node.id: node.name for node in view.system.nodes},
        "turns": lambda loop: turns(view.system, loop),
    }


def loop_named(view: MapView, number: str) -> Loop | None:
    """Vòng lặp theo số thứ tự trên địa chỉ trang."""
    loops = view.reading.loops
    return loops[int(number)] if number in map(str, range(len(loops))) else None


@dataclass(frozen=True, slots=True)
class Hint:
    """Một mục đáng thử, và lý do. Lý do nào không đúng thì không được nói."""

    name: str
    in_loop: bool
    moves: int


def where_to_start(view: MapView, picked: Loop | None = None, *, skip: int = 0) -> Hint | None:
    """Mục đáng thử trước: nằm trong vòng lặp, kéo theo nhiều thứ nhất, và không phải chính thứ mà
    người dùng muốn thấy thay đổi. picked: vòng đang muốn sửa. skip: đã thử hỏng mấy lần thì bỏ qua
    bấy nhiêu mục đầu."""
    goal = focus_of(view.system)
    loops = [picked] if picked else view.reading.loops
    inside = {node for loop in loops for node in loop.nodes}
    able = [i for i in view.reading.influence if i.outgoing and goal and i.node != goal.id]
    # Sắp xếp giữ nguyên thứ tự cũ, nên trong mỗi nhóm thì mục kéo theo nhiều thứ vẫn đứng trước.
    ranked = sorted(able, key=lambda i: i.node not in inside)
    if not ranked:
        return None
    best = ranked[skip % len(ranked)]
    names = {node.id: node.name for node in view.system.nodes}
    return Hint(names[best.node], best.node in inside, best.outgoing)


def way_back(system: SystemMap, subject: MapNode, other: MapNode) -> tuple[MapNode, MapNode] | None:
    """Hai mục mới nối một chiều thì chiều còn lại đi từ đâu tới đâu. Đủ hai chiều thì thôi."""
    ways = {(link.source, link.target) for link in system.causal().links}
    there, back = (subject.id, other.id) in ways, (other.id, subject.id) in ways
    if there == back:
        return None
    return (other, subject) if there else (subject, other)


def picture(problem_id: str, view: MapView, picked: Loop | None) -> dict[str, Any]:
    """Mô tả cảnh cho bản 3D. JavaScript chỉ vẽ lại, nên gate kiểm được nội dung ở đây."""
    links = {link.id: link for link in view.system.links}
    nodes = {node.id: node for node in view.system.nodes}
    pairs = picked.pairs if picked else set()

    def told(link: MapLink) -> str:
        """Lời của một mũi tên, cho trình đọc màn hình và khi rê chuột."""
        way = say(RELATIONS[link.relation])
        said = f"{nodes[link.source_id].name} {way} {nodes[link.target_id].name}"
        return f"{said}, {say('có trễ')}" if link.delayed else said

    scene, page = view.scene, f"/problems/{problem_id}/map"
    return {
        **{side: getattr(scene, side) for side in ("left", "top", "width", "height")},
        "nodes": [
            {
                "id": spot.id,
                "x": spot.x,
                "y": spot.y,
                "name": nodes[spot.id].name,
                "stock": nodes[spot.id].stock,
                "notes": len(view.notes_on(spot.id)),
                "url": f"{page}?node={spot.id}#muc",
                "peek": f"{page}/nodes/{spot.id}/peek",
                "on": picked is None or spot.id in picked.nodes,
            }
            for spot in scene.nodes
        ],
        "arrows": [
            {
                **{name: getattr(arrow, name) for name in ENDS},
                "title": told(links[arrow.id]),
                "relation": links[arrow.id].relation,
                "delayed": links[arrow.id].delayed,
                "loop": arrow.loop or "plain",
                "on": picked is None
                or (
                    links[arrow.id].relation is not Relation.FLOW
                    and (links[arrow.id].source_id, links[arrow.id].target_id) in pairs
                ),
            }
            for arrow in scene.arrows
        ],
    }
