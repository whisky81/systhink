from typing import Annotated, Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from systhink.domain.errors import RuleViolationError
from systhink.domain.note import LESSONS
from systhink.domain.text import MAX_TITLE_LENGTH, InvalidTitleError, matches
from systhink.domain.wiki import MAX_LINKED, Graph, by_key, key, lay_out_notes, name_of
from systhink.services.journal import NoteDraft
from systhink.services.notebook import FOUND, SHOWN, Notebook
from systhink.web.api import MAX_NOTE, Lesson, NoteBody
from systhink.web.markdown import render

MAX_QUERY = 200


def make_notebook(notebook: Notebook, templates: Jinja2Templates) -> APIRouter:  # noqa: PLR0915
    pages = APIRouter(include_in_schema=False)
    journal = notebook.journal

    def show(request: Request, name: str, status: int = 200, **values: Any) -> Response:
        context = {"error": None, "MAX_LINKED": MAX_LINKED, **values}
        return templates.TemplateResponse(request, name, context, status_code=status)

    def problem_titles() -> dict[str, str]:
        return {view.problem.id: view.problem.title for view in journal.problems()}

    def editor(request: Request, note_id: str | None, status: int = 200, **values: Any) -> Response:
        """note_id là None khi viết ghi chú mới. Lỗi thì giữ lại đúng những gì đang viết."""
        return show(request, "note_edit.html", status, note_id=note_id, **values)

    def listing(request: Request, q: str, lesson: str, tag: str) -> Response:
        # Ô chọn "mọi bài" gửi lên chuỗi rỗng.
        number = int(lesson) if lesson in map(str, LESSONS) else None
        found = notebook.listing(q[:MAX_QUERY], number, tag)
        values: dict[str, Any] = {"q": q[:MAX_QUERY], "lesson": number, "filtered": bool(tag)}
        return show(
            request, "notes.html", listing=found, SHOWN=SHOWN, titles=problem_titles(), **values
        )

    @pages.get("/notes")
    def notes(request: Request, lesson: str = "", tag: str = "") -> Response:
        return listing(request, "", lesson, tag)

    @pages.post("/notes/search")
    def search(
        request: Request, q: Annotated[str, Form()] = "", lesson: Annotated[str, Form()] = ""
    ) -> Response:
        """POST chứ không GET: chữ đang tìm là chuyện riêng, đừng để nó nằm trong log máy chủ."""
        return listing(request, q, lesson, "")

    @pages.get("/notes/search")
    def leave_search() -> Response:
        return RedirectResponse("/notes", status_code=303)

    @pages.post("/notes")
    def write_note(  # noqa: PLR0913, PLR0917
        request: Request,
        body: Annotated[NoteBody, Form()],
        title: Annotated[str, Form()] = "",
        lesson: Annotated[Lesson | None, Form()] = None,
        problem_id: Annotated[str | None, Form()] = None,
        stay: Annotated[bool, Form()] = False,
    ) -> Response:
        """stay: viết ngay dưới bài học thì lưu xong vẫn ở lại bài đó."""
        try:
            note = journal.write_note(NoteDraft(body, lesson, problem_id, title=title))
        except (RuleViolationError, InvalidTitleError) as reason:
            values = {"title": title, "body": body, "lesson": lesson}
            return editor(request, None, 409, error=str(reason), **values)
        goto = f"/notes/{note.id}"
        if problem_id:
            goto = f"/problems/{problem_id}#ghi-chu"
        elif stay and lesson:
            goto = f"/lessons/{lesson}#ghi-chu"
        return RedirectResponse(goto, status_code=303)

    @pages.get("/notes/new")
    def new_note(request: Request, link: str = "") -> Response:
        # Chỉ mở form. Mở một địa chỉ thì không bao giờ được tạo ra dữ liệu.
        title = notebook.name_from(link)[:MAX_TITLE_LENGTH] if link else ""
        return editor(request, None, title=title, body="", lesson=None)

    @pages.post("/notes/new")
    def new_named_note(request: Request, title: Annotated[str, Form()] = "") -> Response:
        return editor(request, None, title=title[:MAX_TITLE_LENGTH], body="", lesson=None)

    @pages.get("/notes/graph")
    def graph(request: Request) -> Response:
        found = notebook.graph()
        return show(request, "graph.html", graph=found, **_drawing(found))

    @pages.post("/notes/today")
    def today() -> Response:
        return RedirectResponse(f"/notes/{notebook.open_today().id}/edit", status_code=303)

    @pages.post("/notes/find")
    def find(
        request: Request, q: Annotated[str, Form()] = "", names: Annotated[bool, Form()] = False
    ) -> Response:
        """Mảnh trang cho ô tìm nhanh, và cho danh sách gợi ý khi đang gõ [[ trong ghi chú."""
        q = q[:MAX_QUERY]
        found = notebook.named(q)
        exact = any(key(note.title) == key(q) for note in found)
        problems = (
            [] if names else [i for i in problem_titles().items() if matches(q, i[1])][:FOUND]
        )
        values: dict[str, Any] = {"notes": found, "problems": problems, "names": names}
        return show(request, "_found.html", q=q, new=bool(q.strip()) and not exact, **values)

    @pages.post("/notes/preview")
    def preview(body: Annotated[str, Form()] = "") -> Response:
        known = by_key(journal.notes())
        return HTMLResponse(
            render(body[:MAX_NOTE], lambda name: known[name].id if name in known else None)
        )

    @pages.get("/notes/{note_id}")
    def note(request: Request, note_id: str) -> Response:
        page = notebook.page(note_id)
        titles = problem_titles()
        return show(request, "note.html", page=page, titles=titles, **_drawing(page.graph))

    @pages.get("/notes/{note_id}/peek")
    def peek(request: Request, note_id: str) -> Response:
        """Mảnh trang hiện khi chạm một ghi chú trên đồ thị."""
        return show(request, "_peek.html", page=notebook.page(note_id), titles=problem_titles())

    @pages.get("/notes/{note_id}/edit")
    def edit_note(request: Request, note_id: str) -> Response:
        note = journal.note(note_id)
        return editor(request, note_id, title=note.title, body=note.body, lesson=note.lesson)

    @pages.post("/notes/{note_id}")
    def rewrite_note(
        request: Request,
        note_id: str,
        body: Annotated[NoteBody, Form()],
        title: Annotated[str, Form()] = "",
        lesson: Annotated[Lesson | None, Form()] = None,
    ) -> Response:
        try:
            journal.rewrite_note(note_id, body, lesson, title)
        except (RuleViolationError, InvalidTitleError) as reason:
            values = {"title": title, "body": body, "lesson": lesson}
            return editor(request, note_id, 409, error=str(reason), **values)
        return RedirectResponse(f"/notes/{note_id}", status_code=303)

    @pages.post("/notes/{note_id}/delete")
    def delete_note(note_id: str) -> Response:
        journal.delete_note(note_id)
        return RedirectResponse("/notes", status_code=303)

    return pages


def _drawing(graph: Graph) -> dict[str, Any]:
    """Cảnh phẳng cho SVG và cùng cảnh đó cho bản 3D. JavaScript chỉ vẽ lại."""
    scene = lay_out_notes(graph)
    names = {note.id: name_of(note) for note in graph.notes}
    picture = {
        **{side: getattr(scene, side) for side in ("left", "top", "width", "height")},
        "nodes": [
            {
                "id": spot.id,
                "x": spot.x,
                "y": spot.y,
                "name": names[spot.id],
                "stock": place == 0,
                "url": f"/notes/{spot.id}",
                "on": True,
            }
            for place, spot in enumerate(scene.nodes)
        ],
        "arrows": [
            {
                **{name: getattr(arrow, name) for name in ("x1", "y1", "cx", "cy", "x2", "y2")},
                "relation": "link",
                "delayed": False,
                "loop": "plain",
                "on": True,
            }
            for arrow in scene.arrows
        ],
    }
    return {"scene": scene, "names": names, "picture": picture}
