"""Liên kết [[Tên ghi chú]] và thẻ #tên trong ghi chú, theo cú pháp của Obsidian."""

import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from hashlib import sha256

from systhink.domain.errors import RuleViolationError
from systhink.domain.note import Note
from systhink.domain.text import NOT_BLANK_PATTERN, clean_title, opening, places_of

# Những ký tự này có nghĩa riêng trong [[Tên#Đề mục|chữ hiện ra]].
RESERVED = "[]|#^"
# [[Tên]], [[Tên#Đề mục]], [[Tên|chữ hiện ra]]. Không vượt qua dấu ngoặc hay xuống dòng, nên chạy
# trong thời gian tỉ lệ với độ dài ghi chú, kể cả với ghi chú cố ý viết để làm treo máy.
LINK = re.compile(r"\[\[([^\[\]|#\n]+)(#[^\[\]|\n]*)?(\|[^\[\]\n]*)?\]\]")
TAG = re.compile(r"(?<![\w/#&])#([\w\u0300-\u036f/-]+)")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
TICKS = re.compile(r"`+")
# Dấu của Markdown ở đầu dòng (đề mục, danh sách, trích dẫn) và quanh chữ (đậm, nghiêng, mã).
LINE_MARKS = re.compile(r"^(?:#{1,6}[ \t]|[>+*-][ \t]|[ \t])+", re.MULTILINE)
WORD_MARKS = re.compile(r"[*`~]+|(?<!\w)_+|_+(?!\w)")
SHORT = 60
# Trong danh sách thì tên được dài hai dòng.
HEADLINE = 140
BRIEF = 220
# Chữ đứng trước chỗ khớp, để đọc đoạn trích mà vẫn hiểu.
LEAD = 50
CONTEXT = 160
# Nhiều hơn thì điện thoại cũ vẽ giật.
MAX_STARS = 150
MAX_RAYS = 600


@dataclass(frozen=True, slots=True)
class Mention:
    """Một ghi chú khác có nhắc tới ghi chú này, kèm dòng nhắc."""

    note: Note
    line: str


@dataclass(frozen=True, slots=True)
class Tag:
    name: str
    count: int


@dataclass(frozen=True, slots=True)
class Graph:
    notes: tuple[Note, ...]
    # Từ ghi chú viết liên kết tới ghi chú được nhắc.
    links: tuple[tuple[str, str], ...]
    # Số ghi chú không vẽ vì đã quá nhiều.
    hidden: int = 0


def clean_note_title(raw: str) -> str:
    """Tên được phép để trống, vì ghi nhanh một dòng thì chưa cần tên."""
    if not re.search(NOT_BLANK_PATTERN, raw):
        return ""
    title = clean_title(raw)
    if set(title) & set(RESERVED):
        raise RuleViolationError(
            "Tên ghi chú không dùng được các ký tự {signs}", signs=" ".join(RESERVED)
        )
    return title


def key(name: str) -> str:
    """Hai tên cùng khóa là cùng một ghi chú. Vẫn phân biệt dấu: "Nợ" khác "Nở"."""
    return " ".join(unicodedata.normalize("NFC", name).casefold().split())


def code_of(name: str) -> str:
    """Tên thẻ hay ghi chú trên địa chỉ trang. Địa chỉ nằm lại trong log máy chủ, nên không ghi
    thẳng chữ của người dùng vào đó."""
    return sha256(key(name).encode("utf-8", "surrogatepass")).hexdigest()[:16]


def name_from(code: str, notes: Sequence[Note]) -> str | None:
    """Tìm lại tên thẻ hoặc tên trong [[ ]] từ mã, trong ghi chú của chính người đó."""
    for note in notes:
        links = (m[1].strip() for m in LINK.finditer(without_code(note.body)))
        for name in (*tags_in(note.body), *links):
            if code_of(name) == code:
                return name
    return None


def name_of(note: Note, most: int = SHORT) -> str:
    """Chưa đặt tên thì gọi bằng dòng đầu."""
    return note.title or opening(_plain(note.body.partition("\n")[0]), most) or "…"


def brief(note: Note, query: str = "") -> str:
    """Vài dòng đầu, để nhận ra ghi chú trong một danh sách dài. Đang tìm chữ nằm sâu bên trong thì
    đưa ra đúng đoạn có chữ đó."""
    text = _plain(note.body)
    if not note.title:
        # Dòng đầu đã đứng làm tên thì không nhắc lại, chỉ đọc tiếp từ chỗ tên dừng.
        name = name_of(note, HEADLINE)
        rest = text.removeprefix(name.removesuffix("…")).lstrip()
        text = f"…{rest}" if name.endswith("…") and rest else rest
    places = places_of(query, text)
    if places and places[0][1] > BRIEF:
        start = text.rfind(" ", 0, max(1, places[0][0] - LEAD)) + 1
        text = f"…{text[start:]}" if start else text
    return opening(text, BRIEF)


def _plain(text: str) -> str:
    """Bỏ các dấu của Markdown và gộp thành một dòng."""
    named = LINK.sub(lambda link: (link[3] or "")[1:] or link[1], text)
    return " ".join(WORD_MARKS.sub("", LINE_MARKS.sub("", named)).split())


def without_code(body: str) -> str:
    """Thay mã nguồn bằng khoảng trắng, giữ nguyên vị trí của mọi ký tự còn lại."""
    lines, fence = [], ""
    for line in body.split("\n"):
        mark = FENCE.match(line)
        if fence:
            lines.append(" " * len(line))
            if mark and mark[1].startswith(fence) and not line[mark.end() :].strip():
                fence = ""
        elif mark:
            fence = mark[1]
            lines.append(" " * len(line))
        else:
            lines.append(_without_inline_code(line))
    return "\n".join(lines)


def _without_inline_code(line: str) -> str:
    """Đoạn mã mở và đóng bằng cùng một số dấu `. Mỗi dấu chỉ được xem vài lần."""
    runs = [run.span() for run in TICKS.finditer(line)]
    last = {end - start: place for place, (start, end) in enumerate(runs)}
    place = 0
    while place < len(runs):
        start, end = runs[place]
        if last[end - start] > place:
            place += 1
            while runs[place][1] - runs[place][0] != end - start:
                place += 1
            stop = runs[place][1]
            line = line[:start] + " " * (stop - start) + line[stop:]
        place += 1
    return line


def links_in(body: str) -> tuple[str, ...]:
    """Khóa của các ghi chú được nhắc, theo thứ tự xuất hiện, mỗi cái một lần."""
    return tuple(dict.fromkeys(key(m[1]) for m in LINK.finditer(without_code(body))))


def is_tag(name: str) -> bool:
    """ "#12" là số thứ tự, không phải thẻ."""
    return any(c.isalpha() for c in name)


def tags_in(body: str) -> tuple[str, ...]:
    # Đề mục trong [[Tên#Đề mục]] không phải là thẻ.
    text = LINK.sub(" ", without_code(body))
    found = (key(m[1]).strip("/-") for m in TAG.finditer(text) if is_tag(m[1]))
    return tuple(dict.fromkeys(found))


def has_tag(note: Note, tag: str) -> bool:
    """Thẻ cha gồm cả thẻ con: #tiền có cả #tiền/nợ."""
    wanted = key(tag)
    return any(own == wanted or own.startswith(f"{wanted}/") for own in tags_in(note.body))


def count_tags(notes: Sequence[Note]) -> tuple[Tag, ...]:
    """Dùng nhiều nhất trước."""
    counts = Counter(tag for note in notes for tag in tags_in(note.body))
    return tuple(Tag(*item) for item in sorted(counts.items(), key=lambda i: (-i[1], i[0])))


def retarget(
    body: str, names: Mapping[str, str], shown: Callable[[str], str] = lambda _: ""
) -> str:
    """Đổi liên kết theo bảng từ khóa cũ sang tên mới. Chữ trong mã nguồn giữ nguyên.

    Đổi tất cả trong một lượt: đổi lần lượt thì A thành B rồi B lại thành C.
    shown: chữ hiện ra cho liên kết chưa có chữ riêng, tính từ tên đang viết.
    """
    pieces, end = [], 0
    for link in LINK.finditer(without_code(body)):
        if (new := names.get(key(link[1]))) is not None:
            label = link[3] or (f"|{text}" if (text := shown(link[1].strip())) else "")
            pieces += [body[end : link.start()], f"[[{new}{link[2] or ''}{label}]]"]
            end = link.end()
    return "".join([*pieces, body[end:]])


def by_key(notes: Sequence[Note]) -> Mapping[str, Note]:
    return {key(note.title): note for note in notes if note.title}


def mentions_of(note: Note, notes: Sequence[Note]) -> tuple[Mention, ...]:
    if not note.title:
        return ()
    found, wanted = [], key(note.title)
    for other in notes:
        if other.id != note.id and wanted in links_in(other.body):
            line = next(x for x in other.body.split("\n") if wanted in links_in(x))
            found.append(Mention(other, line if len(line) <= CONTEXT else _around(line, wanted)))
    return tuple(found)


def _around(line: str, wanted: str) -> str:
    place = next(m.start() for m in LINK.finditer(line) if key(m[1]) == wanted)
    start = max(0, place - CONTEXT // 2)
    piece = line[start : start + CONTEXT]
    return f"{'…' if start else ''}{piece}{'…' if start + CONTEXT < len(line) else ''}"


def graph_of(notes: Sequence[Note], center: Note | None = None) -> Graph:
    """Ghi chú đưa vào xếp từ cũ tới mới. Có center thì chỉ gồm nó và những ghi chú nối với nó."""
    known = by_key(notes)
    links = [
        (note.id, known[target].id)
        for note in notes
        for target in links_in(note.body)
        if target in known and known[target].id != note.id
    ]
    if center is not None:
        links = [link for link in links if center.id in link]
        near = {center.id, *(end for link in links for end in link)}
        notes = [note for note in notes if note.id in near]
    degree = Counter(end for link in links for end in link)
    middle = center.id if center else ""

    def weight(note: Note) -> tuple[bool, int]:
        return note.id == middle, degree[note.id]

    # Không vẽ hết được thì bỏ những ghi chú ít nối, cũ trước. Phần còn lại vẫn xếp từ cũ tới mới,
    # để viết thêm một ghi chú thì các sao khác gần như đứng yên.
    kept = sorted(sorted(notes, key=weight)[-MAX_STARS:], key=weight, reverse=True)
    ids = {note.id for note in kept}
    drawn = [link for link in links if ids.issuperset(link)][:MAX_RAYS]
    return Graph(tuple(kept), tuple(drawn), len(notes) - len(kept))


def daily_title(day: date) -> str:
    """Cùng dạng với ghi chú hằng ngày của Obsidian."""
    return day.isoformat()
