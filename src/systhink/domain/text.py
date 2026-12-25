"""Xử lý chữ. Hàm thuần: cùng đầu vào thì luôn cùng đầu ra."""

import re
import unicodedata

from systhink.domain.errors import SpokenError

MAX_TITLE_LENGTH = 200
# Đủ kín một màn hình điện thoại.
MAX_OPENING = 800

# Có ít nhất một ký tự nhìn thấy được: không phải khoảng trắng, ký tự điều khiển hay ký tự vô hình,
# như dấu cách không bề rộng. Bản mô tả API dùng mẫu này để nói trước tên nào sẽ bị từ chối.
NOT_BLANK_PATTERN = (
    r"[^\x00-\x20\x7f-\xa0\xad\u034f\u061c\u115f\u1160\u1680\u17b4\u17b5\u180e"
    r"\u2000-\u200f\u2028-\u202f\u205f-\u206f\u3000\u3164\ufeff\uffa0]"
)


class InvalidTitleError(SpokenError, ValueError):
    """Tên rỗng hoặc quá dài sau khi làm sạch."""


def clean_title(raw: str) -> str:
    """Bỏ ký tự điều khiển, gộp khoảng trắng, chuẩn hóa Unicode, rồi kiểm tra độ dài."""
    # Ký tự điều khiển (như NUL) vô hình với người đọc và làm SQLite tính sai độ dài.
    visible = "".join(" " if unicodedata.category(c) == "Cc" else c for c in raw)
    title = " ".join(visible.split())
    composed = unicodedata.normalize("NFC", title)
    # Vài chữ hiếm dài ra khi chuẩn hóa. Giữ nguyên chúng để tên hợp lệ không bỗng thành quá dài.
    if len(composed) <= len(title):
        title = composed
    if not re.search(NOT_BLANK_PATTERN, title):
        raise InvalidTitleError("Tên không được để trống.")
    if len(title) > MAX_TITLE_LENGTH:
        raise InvalidTitleError("Tên dài tối đa {n} ký tự.", n=MAX_TITLE_LENGTH)
    return title


def clean_text(raw: str) -> str:
    """Làm sạch đoạn văn nhiều dòng: giữ xuống dòng và tab, bỏ ký tự điều khiển khác."""
    lines = raw.replace("\r\n", "\n").replace("\r", "\n")
    visible = "".join(c for c in lines if c in "\n\t" or unicodedata.category(c) != "Cc")
    return visible.strip()


def opening(text: str, most: int = MAX_OPENING) -> str:
    """Phần đầu của một đoạn văn dài, cắt ở khoảng trắng gần nhất."""
    if len(text) <= most:
        return text
    start = text[:most]
    cut = max(start.rfind(" "), start.rfind("\n"))
    return f"{start[:cut] if cut > 0 else start}…"


def places_of(query: str, text: str) -> list[tuple[int, int]]:
    """Những chỗ trong text khớp với một từ của query, không phân biệt dấu và hoa thường."""
    wanted = fold(query).split()
    found = set()
    for word in re.finditer(r"\S+", text):
        flat = fold(word[0])
        parts = [part for part in wanted if part in flat]
        if not parts:
            continue
        # Bỏ dấu có thể đổi độ dài của một chữ, nên phải nhớ mỗi chữ đã bỏ dấu tới từ đâu.
        letters = enumerate(word[0], word.start())
        origin = [place for place, letter in letters for _ in fold(letter)]
        for part in parts:
            for hit in re.finditer(re.escape(part), flat):
                found.add((origin[hit.start()], origin[hit.end() - 1] + 1))
    return sorted(found)


def matches(query: str, *texts: str) -> bool:
    """Mọi từ trong query đều có mặt, không phân biệt dấu và hoa thường."""
    haystack = fold("\n".join(texts))
    return all(word in haystack for word in fold(query).split())


def fold(text: str) -> str:
    """Bỏ dấu để tìm kiếm: "Độ trễ" thành "do tre".

    Unicode không coi "đ" là "d" có dấu nên phải đổi riêng. SQLite FTS5 cũng vướng chỗ này.
    """
    decomposed = unicodedata.normalize("NFD", text.casefold())
    base = "".join(c for c in decomposed if not unicodedata.combining(c))
    return base.replace("đ", "d")
