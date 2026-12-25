import re
from contextlib import suppress
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates

from systhink.domain.errors import RuleViolationError
from systhink.domain.note import LESSONS
from systhink.domain.text import MAX_TITLE_LENGTH, InvalidTitleError
from systhink.domain.wiki import Graph, by_key, key, name_of
from systhink.services.journal import EditedElsewhereError, NoteDraft
from systhink.services.lookup import NotFoundError
from systhink.services.maps import Maps
from systhink.services.notebook import FOUND, Notebook
from systhink.web.api import MAX_NOTE, Lesson, NoteBody
from systhink.web.markdown import render
from systhink.web.respond import act, go, page_of
from systhink.words import say, tell

MAX_QUERY = 200
RESULTS = "/notes/search"
PAGE = re.compile(r"[1-9][0-9]{0,3}")
COUNT = re.compile(r"[0-9]{1,5}")


def make_notebook(  # noqa: PLR0915
    notebook: Notebook, maps: Maps, templates: Jinja2Templates
) -> APIRouter:
    pages = APIRouter(include_in_schema=False)
    journal = notebook.journal

    def show(request: Request, name: str, status: int = 200, **values: Any) -> Response:
        context = {"error": None, **values}
        return templates.TemplateResponse(request, name, context, status_code=status)

    def editor(request: Request, note_id: str | None, status: int = 200, **values: Any) -> Response:
        """note_id là None khi viết ghi chú mới. Lỗi thì giữ lại đúng những gì đang viết."""
        old = journal.note(note_id) if note_id else None
        return show(request, "note_edit.html", status, note_id=note_id, old=old, **values)

    def listing(request: Request, page: str, added: int | None = None, **picked: Any) -> Response:
        """picked: chữ đang tìm, bài học, vấn đề, hoặc mã của thẻ. Không có gì thì xem tất cả."""
        found = notebook.listing(int(page) if PAGE.fullmatch(page) else 1, **picked)
        titles = journal.titles()
        values: dict[str, Any] = {
            "listing": found,
            "numbers": numbers(found.page, found.pages),
            "titles": titles,
            "about": titles.get(picked.get("problem_id") or ""),
            "added": added,
        }
        return show(request, "notes.html", picked=picked, **values)

    @pages.get("/notes")
    def notes(  # noqa: PLR0913, PLR0917
        request: Request,
        lesson: str = "",
        problem: str = "",
        tag: str = "",
        page: str = "",
        added: str = "",
    ) -> Response:
        """added: vừa nhập từ file vào bao nhiêu ghi chú."""
        if COUNT.fullmatch(added):
            return listing(request, page, added=int(added))
        if tag:
            return listing(request, page, code=tag)
        if problem:
            return listing(request, page, problem_id=problem)
        if lesson in map(str, LESSONS):
            return listing(request, page, lesson=int(lesson))
        return listing(request, page)

    def found_by(request: Request, page: str, q: str) -> Response:
        """Kết quả tìm kiếm có một địa chỉ chung, không mang theo chữ đang tìm. Tìm tiếp ngay trên
        trang đó thì không thêm một bước vào nút quay lại."""
        query = q.strip()[:MAX_QUERY]
        found = listing(request, page, query=query) if query else listing(request, page)
        found.headers["hx-push-url"] = "false" if page_of(request) == RESULTS else RESULTS
        return found

    @pages.post("/notes/search")
    def search(
        request: Request, q: Annotated[str, Form()] = "", page: Annotated[str, Form()] = ""
    ) -> Response:
        """POST chứ không GET: chữ đang tìm là chuyện riêng, đừng để nó nằm trong log máy chủ."""
        return found_by(request, page, q)

    @pages.get("/notes/search")
    def last_search(request: Request) -> Response:
        """Tải lại trang, hoặc quay lại từ một ghi chú. Chữ đang tìm chỉ có trong trình duyệt, nên
        steady.js điền nó vào rồi tìm lại."""
        return listing(request, "")

    # Ba địa chỉ này chỉ nhận form. Không nói riêng thì "today" bị hiểu là mã của một ghi chú.
    @pages.get("/notes/today")
    @pages.get("/notes/find")
    @pages.get("/notes/preview")
    def only_forms() -> Response:
        return go("/notes")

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
            return editor(request, None, 409, error=tell(reason), **values)
        goto = f"/notes/{note.id}"
        if problem_id:
            goto = f"/problems/{problem_id}#ghi-chu"
        elif stay and lesson:
            goto = f"/lessons/{lesson}#ghi-chu"
        return go(goto)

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
        return show(request, "graph.html", graph=found, sky=sky(found))

    @pages.post("/notes/today")
    def today(request: Request) -> Response:
        note = notebook.today()
        if isinstance(note, NoteDraft):
            return editor(request, None, title=note.title, body=note.body, lesson=None)
        return go(f"/notes/{note.id}/edit")

    @pages.post("/notes/find")
    def find(request: Request, q: Annotated[str, Form()] = "") -> Response:
        """Mảnh trang cho ô tìm nhanh."""
        q = q[:MAX_QUERY]
        found = notebook.find(q)
        exact = any(key(note.title) == key(q) for note in found)
        problems = journal.find(q)[:FOUND]
        new = bool(q.strip()) and not exact
        return show(request, "_found.html", q=q.strip(), new=new, notes=found, problems=problems)

    @pages.post("/notes/preview")
    def preview(body: Annotated[str, Form()] = "") -> Response:
        known = by_key(journal.notes())
        return HTMLResponse(
            render(body[:MAX_NOTE], lambda name: known[name].id if name in known else None)
        )

    def note_page(request: Request, note_id: str, **extra: Any) -> Response:
        page = notebook.page(note_id)
        places = maps.places_of(note_id)
        taken = {place.node.id for place in places}
        items = [(p, [n for n in nodes if n.id not in taken]) for p, nodes in maps.items()]
        values: dict[str, Any] = {
            "page": page,
            "graph": page.graph,
            "titles": journal.titles(),
            # Ghi chú đang xem đứng đầu, nên nó là ngôi sao ở giữa.
            "sky": {**sky(page.graph), "center": 0},
            "places": places,
            "items": [(problem, free) for problem, free in items if free],
        }
        return show(request, "note.html", **values, **extra)

    @pages.get("/notes/{note_id}")
    def note(request: Request, note_id: str) -> Response:
        return note_page(request, note_id)

    @pages.post("/notes/{note_id}/pins")
    def pin(request: Request, note_id: str, node_id: Annotated[str, Form()]) -> Response:
        return act(
            lambda: maps.pin(node_id, note_id),
            f"/notes/{note_id}#gan",
            lambda **extra: note_page(request, note_id, **extra),
        )

    @pages.post("/notes/{note_id}/pins/{pin_id}/delete")
    def unpin(note_id: str, pin_id: str) -> Response:
        maps.unpin(pin_id)
        return go(f"/notes/{note_id}#gan")

    @pages.get("/notes/{note_id}/peek")
    def peek(request: Request, note_id: str) -> Response:
        """Mảnh trang hiện khi chạm một ngôi sao."""
        page, places = notebook.page(note_id), maps.places_of(note_id)
        return show(request, "_peek.html", page=page, places=places, titles=journal.titles())

    @pages.get("/notes/{note_id}/edit")
    def edit_note(request: Request, note_id: str) -> Response:
        note = journal.note(note_id)
        values: dict[str, Any] = {"title": note.title, "body": note.body, "lesson": note.lesson}
        return editor(request, note_id, seen=note.updated_at.isoformat(), **values)

    @pages.post("/notes/{note_id}")
    def rewrite_note(  # noqa: PLR0913, PLR0917
        request: Request,
        note_id: str,
        body: Annotated[NoteBody, Form()],
        title: Annotated[str, Form()] = "",
        lesson: Annotated[Lesson | None, Form()] = None,
        seen: Annotated[datetime | None, Form()] = None,
    ) -> Response:
        values: dict[str, Any] = {"title": title, "body": body, "lesson": lesson}
        try:
            journal.rewrite_note(note_id, body, lesson, title, seen)
        except (NotFoundError, EditedElsewhereError) as other:
            # Chữ vừa viết quý hơn địa chỉ cũ, nên đưa lại đúng chữ đó như một ghi chú mới.
            told = say("Ghi chú này đã bị xóa ở nơi khác. Bấm Lưu để giữ thành ghi chú mới.")
            if isinstance(other, EditedElsewhereError):
                told = say("Ghi chú này vừa được sửa ở nơi khác. Bấm Lưu để giữ bản này riêng ra.")
                values["title"] = journal.free_name(title)
            apart = editor(request, None, 409, error=told, instead=f"/notes/{note_id}", **values)
            # Chữ gõ thêm từ đây vẫn được giữ ở đúng chỗ của bản đang sửa dở.
            apart.headers["hx-push-url"] = f"/notes/{note_id}/edit"
            return apart
        except (RuleViolationError, InvalidTitleError) as reason:
            kept = seen.isoformat() if seen else ""
            return editor(request, note_id, 409, error=tell(reason), seen=kept, **values)
        return go(f"/notes/{note_id}")

    @pages.post("/notes/{note_id}/delete")
    def delete_note(
        request: Request,
        note_id: str,
        q: Annotated[str, Form()] = "",
        page: Annotated[str, Form()] = "",
    ) -> Response:
        """Xóa ở đâu thì ở lại đó, trừ trang của chính ghi chú vừa xóa."""
        # Đã xóa ở thẻ khác rồi thì điều người ta muốn cũng đã xong.
        with suppress(NotFoundError):
            journal.delete_note(note_id)
        if q and request.headers.get("hx-request"):
            # Kết quả tìm kiếm không có địa chỉ riêng để quay lại, nên dựng lại nó ngay tại đây.
            return found_by(request, page, q)
        here = page_of(request)
        return go(here if here and note_id not in here else "/notes")

    return pages


def numbers(page: int, pages: int) -> list[int]:
    """Những số trang để bấm: đầu, cuối, và quanh trang đang xem. Số 0 là chỗ bỏ bớt."""
    near = [n for n in range(1, pages + 1) if n in {1, pages} or abs(n - page) <= 1]
    gaps = {n for n in near if n > 1 and n - 1 not in near}
    return [one for n in near for one in ((0, n) if n in gaps else (n,))]


def sky(graph: Graph) -> dict[str, Any]:
    """Những ngôi sao và tia sáng của bầu trời ghi chú. JavaScript chỉ xếp chỗ rồi vẽ."""
    place = {note.id: i for i, note in enumerate(graph.notes)}
    return {
        "stars": [
            {
                "id": note.id,
                "name": name_of(note),
                "url": f"/notes/{note.id}",
                "peek": f"/notes/{note.id}/peek",
            }
            for note in graph.notes
        ],
        "rays": [[place[source], place[target]] for source, target in graph.links],
    }
