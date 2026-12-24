"""Trang hệ thống: danh sách, bản đồ của từng vấn đề, và ghi chú gắn vào từng mục."""

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from systhink.domain.causal import Loop
from systhink.domain.layout import focus_of
from systhink.domain.system_map import Relation, turns
from systhink.services.example import open_example
from systhink.services.journal import Journal, NoteDraft
from systhink.services.lookup import NotFoundError
from systhink.services.maps import Maps, MapView
from systhink.web.api import NodeName, NoteBody
from systhink.web.respond import act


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

    def map_page(
        request: Request, problem_id: str, loop: str = "", node: str = "", **extra: Any
    ) -> Response:
        view = maps.view(problem_id)
        loops = view.reading.loops
        picked = loops[int(loop)] if loop in map(str, range(len(loops))) else None
        chosen = view.system.node(node)
        values: dict[str, Any] = {
            "problem": journal.problem(problem_id).problem,
            **reading(view),
            "picked": picked,
            "pairs": picked.pairs if picked else set(),
            "picture": picture(problem_id, view, picked),
            "chosen": chosen,
            # Hai câu hỏi thêm mục luôn hỏi về một mục cụ thể. Chưa chọn thì hỏi về mục ở giữa.
            "subject": chosen or focus_of(view.system),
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
        made: list[str] = []
        answer = act(
            lambda: made.append(journal.create_problem(title).id),
            "/systems",
            lambda **extra: listing(request, form={"title": title}, **extra),
        )
        if made:
            return RedirectResponse(f"/problems/{made[0]}/map", status_code=303)
        return answer

    @pages.post("/example")
    def example() -> Response:
        return RedirectResponse(f"/problems/{open_example(journal, maps).id}", status_code=303)

    @pages.get("/problems/{problem_id}/map")
    def show_map(request: Request, problem_id: str, loop: str = "", node: str = "") -> Response:
        return map_page(request, problem_id, loop, node)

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
        typed = {"name": name, "outward": outward}
        return act(
            lambda: maps.tie(
                problem_id, name, relation, other_id, outward=outward, delayed=delayed
            ),
            f"/problems/{problem_id}/map?node={other_id}#them",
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
        "links": {link.id: link for link in view.system.links},
        "turns": lambda loop: turns(view.system, loop),
    }


def picture(problem_id: str, view: MapView, picked: Loop | None) -> dict[str, Any]:
    """Mô tả cảnh cho bản 3D. JavaScript chỉ vẽ lại, nên gate kiểm được nội dung ở đây."""
    links = {link.id: link for link in view.system.links}
    nodes = {node.id: node for node in view.system.nodes}
    pairs = picked.pairs if picked else set()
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
                **{name: getattr(arrow, name) for name in ("x1", "y1", "cx", "cy", "x2", "y2")},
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
