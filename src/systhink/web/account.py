"""Những gì một người tự làm với tài khoản của mình, kể cả nhắn chủ app và rời đi."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from systhink.domain.errors import RuleViolationError
from systhink.ports import MailError
from systhink.services.access import MAX_MESSAGE, Access, Person
from systhink.web.login import shower, signed_out
from systhink.words import tell


def make_account(
    access: Access, templates: Jinja2Templates, wipe: Callable[[], None], *, secure: bool
) -> APIRouter:
    pages = APIRouter(include_in_schema=False)
    show = shower(templates)

    def page(request: Request, status: int = 200, error: str | None = None) -> Response:
        person: Person = request.state.person
        sessions = access.sessions(person)
        return show(request, "account.html", status, person=person, sessions=sessions, error=error)

    @pages.get("/account")
    def account(request: Request) -> Response:
        return page(request)

    @pages.post("/account/sessions/end")
    def end_all(request: Request) -> Response:
        access.end_all_sessions(request.state.person)
        return signed_out(secure=secure)

    @pages.post("/account/sessions/{session_id}/end")
    def end_one(request: Request, session_id: str) -> Response:
        access.end_session(request.state.person, session_id)
        return RedirectResponse("/account", status_code=303)

    @pages.post("/account/delete")
    def leave(request: Request, email: Annotated[str, Form()] = "") -> Response:
        try:
            access.leave(request.state.person, email, wipe)
        except RuleViolationError as reason:
            return page(request, 409, tell(reason))
        return signed_out(secure=secure)

    @pages.get("/contact")
    def contact_page(request: Request) -> Response:
        return show(request, "contact.html", MAX_MESSAGE=MAX_MESSAGE)

    @pages.post("/contact")
    def write_owner(request: Request, text: Annotated[str, Form()] = "") -> Response:
        try:
            access.write_owner(request.state.person, text)
        except (RuleViolationError, MailError) as reason:
            status = 409 if isinstance(reason, RuleViolationError) else 502
            values = {"error": tell(reason), "text": text, "MAX_MESSAGE": MAX_MESSAGE}
            return show(request, "contact.html", status, **values)
        return show(request, "contact.html", sent=True)

    return pages
