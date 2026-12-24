"""Đọc các ghi chú như một mạng: ai nhắc tới ai, thẻ nào, và đồ thị."""

from collections.abc import Sequence
from dataclasses import dataclass

from systhink.domain.note import Note
from systhink.domain.text import matches
from systhink.domain.wiki import (
    Graph,
    Mention,
    Tag,
    count_tags,
    daily_title,
    graph_of,
    has_tag,
    key,
    mentions_of,
    name_from,
)
from systhink.services.journal import Journal, NoteDraft
from systhink.services.lookup import NotFoundError
from systhink.words import say

# Hiện nhiều hơn thì trang nặng trên điện thoại. Phần còn lại tìm bằng ô tìm.
SHOWN = 50
FOUND = 8


@dataclass(frozen=True, slots=True)
class NotePage:
    note: Note
    mentions: tuple[Mention, ...]
    graph: Graph
    # Mọi ghi chú, để dựng liên kết trong nội dung.
    everything: Sequence[Note]


@dataclass(frozen=True, slots=True)
class Listing:
    notes: Sequence[Note]
    total: int
    tags: tuple[Tag, ...]
    # Tên thẻ đang xem.
    tag: str = ""


@dataclass(frozen=True, slots=True)
class Notebook:
    journal: Journal

    def page(self, note_id: str) -> NotePage:
        everything = self.journal.notes()
        note = next((note for note in everything if note.id == note_id), None)
        if note is None:
            raise NotFoundError("Không tìm thấy. Có thể nó đã bị xóa.")
        oldest_first = everything[::-1]
        return NotePage(
            note, mentions_of(note, everything), graph_of(oldest_first, note), everything
        )

    def listing(self, query: str = "", lesson: int | None = None, code: str = "") -> Listing:
        """code là mã của một thẻ, xem code_of."""
        everything = self.journal.notes()
        tag = name_from(code, everything) if code else ""
        found = [
            note
            for note in everything
            if matches(query, note.title, note.body)
            and lesson in {None, note.lesson}
            and (tag == "" or (tag is not None and has_tag(note, tag)))
        ]
        return Listing(found[:SHOWN], len(found), count_tags(everything), tag or "")

    def name_from(self, code: str) -> str:
        return name_from(code, self.journal.notes()) or ""

    def graph(self) -> Graph:
        return graph_of(self.journal.notes()[::-1])

    def named(self, query: str) -> Sequence[Note]:
        """Ghi chú có tên khớp. Tên bắt đầu bằng đúng chữ đang gõ đứng trước."""
        found = [n for n in self.journal.notes() if n.title and matches(query, n.title)]
        return sorted(found, key=lambda n: not key(n.title).startswith(key(query)))[:FOUND]

    def open_today(self) -> Note:
        """Ghi chú của hôm nay. Chưa có thì tạo với ba câu hỏi gợi ý."""
        title = daily_title(self.journal.today())
        known = next((n for n in self.journal.notes() if key(n.title) == title), None)
        return known or self.journal.write_note(NoteDraft(_daily(), title=title))


def _daily() -> str:
    asked = (say("Chuyện gì xảy ra:"), say("Ngay trước đó:"), say("Mình nhận ra:"))
    return "\n\n".join(f"**{question}**" for question in asked)
