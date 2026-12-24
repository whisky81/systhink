"""Trang của riêng chủ app. Access tự kiểm tra quyền, trang chỉ hiển thị."""

from typing import Annotated, Any

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from systhink.domain.errors import RuleViolationError
from systhink.domain.member import SignUp, Standing
from systhink.services.access import MAX_STRANGERS_A_DAY, Access
from systhink.web.login import shower
from systhink.web.place import Place
from systhink.words import tell


def make_admin(access: Access, templates: Jinja2Templates, place: Place) -> APIRouter:
    pages = APIRouter(include_in_schema=False)
    show = shower(templates)

    def dashboard(request: Request, status: int = 200, **values: Any) -> Response:
        view = access.overview(request.state.person)
        values |= {"view": view, "SignUp": SignUp, "Standing": Standing, "place": place}
        values["MAX_STRANGERS"] = MAX_STRANGERS_A_DAY
        return show(request, "admin.html", status, **live(request), **values)

    def live(request: Request) -> dict[str, Any]:
        actor = request.state.person
        return {
            "online": access.online(actor),
            "guests": access.guests_online(actor),
            "now": access.clock.now(),
        }

    @pages.get("/admin")
    def overview(request: Request) -> Response:
        return dashboard(request)

    @pages.get("/admin/live")
    def live_panel(request: Request) -> Response:
        return show(request, "_live.html", **live(request))

    @pages.post("/admin/people")
    def add_member(request: Request, email: Annotated[str, Form()] = "") -> Response:
        try:
            access.add_member(request.state.person, email)
        except RuleViolationError as reason:
            return dashboard(request, 409, error=tell(reason), email=email)
        return RedirectResponse("/admin", status_code=303)

    @pages.post("/admin/rule")
    def set_rule(request: Request, mode: Annotated[SignUp, Form()]) -> Response:
        access.set_sign_up(request.state.person, mode)
        return RedirectResponse("/admin", status_code=303)

    @pages.post("/admin/people/{member_id}/approve")
    def approve(request: Request, member_id: str) -> Response:
        access.approve(request.state.person, member_id)
        return RedirectResponse("/admin", status_code=303)

    @pages.post("/admin/people/{member_id}/block")
    def block(request: Request, member_id: str) -> Response:
        access.block(request.state.person, member_id)
        return RedirectResponse("/admin", status_code=303)

    return pages
