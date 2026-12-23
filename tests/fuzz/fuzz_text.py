"""Đưa byte bất kỳ vào hàm xử lý chữ. Chạy bằng Atheris, không phải pytest."""

import sys
from hashlib import sha256

import atheris

with atheris.instrument_imports():
    from systhink.domain.text import MAX_TITLE_LENGTH, InvalidTitleError, clean_title, fold

REPORT_EVERY = 50_000
seen = sha256()
count = 0


def check(data: bytes) -> None:
    global count  # noqa: PLW0603
    count += 1
    seen.update(len(data).to_bytes(4) + data)
    if count % REPORT_EVERY == 0:
        # Hai lần chạy cùng commit phải in ra cùng dấu vân tay.
        print(f"dấu vân tay sau {count} ca: {seen.hexdigest()[:16]}", flush=True)
    text = data.decode("utf-8", errors="replace")
    if fold(fold(text)) != fold(text):
        raise AssertionError("fold không ổn định")
    try:
        title = clean_title(text)
    except InvalidTitleError:
        return
    if not 0 < len(title) <= MAX_TITLE_LENGTH or title != title.strip():
        raise AssertionError("clean_title trả về tên không hợp lệ")


if __name__ == "__main__":
    atheris.Setup(sys.argv, check)
    atheris.Fuzz()
