"""Xử lý chữ. Hàm thuần: cùng đầu vào thì luôn cùng đầu ra."""

import unicodedata

MAX_TITLE_LENGTH = 200

# Có ít nhất một ký tự không phải khoảng trắng hay ký tự điều khiển, khớp với clean_title.
# Bản mô tả API dùng mẫu này để nói trước cho client biết tên nào sẽ bị từ chối.
NOT_BLANK_PATTERN = r"[^\x00-\x20\x7f-\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]"


class InvalidTitleError(ValueError):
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
    if not title:
        raise InvalidTitleError("Tên không được để trống.")
    if len(title) > MAX_TITLE_LENGTH:
        raise InvalidTitleError(f"Tên dài tối đa {MAX_TITLE_LENGTH} ký tự.")
    return title


def fold(text: str) -> str:
    """Bỏ dấu để tìm kiếm: "Độ trễ" thành "do tre".

    Unicode không coi "đ" là "d" có dấu nên phải đổi riêng. SQLite FTS5 cũng vướng chỗ này.
    """
    decomposed = unicodedata.normalize("NFD", text.casefold())
    base = "".join(c for c in decomposed if not unicodedata.combining(c))
    return base.replace("đ", "d")
