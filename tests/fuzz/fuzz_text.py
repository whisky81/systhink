"""Đưa byte bất kỳ vào hàm xử lý chữ. Chạy bằng Atheris, không phải pytest."""

import sys
from pathlib import Path

import atheris

sys.path.insert(0, str(Path(__file__).parent))
from fingerprint import seen

with atheris.instrument_imports(include=["systhink"]):
    from systhink.domain.text import (
        MAX_TITLE_LENGTH,
        InvalidTitleError,
        clean_text,
        clean_title,
        fold,
    )


def check(data: bytes) -> None:
    seen("text", data)
    text = data.decode("utf-8", errors="replace")
    if fold(fold(text)) != fold(text):
        raise AssertionError("fold không ổn định")
    if clean_text(clean_text(text)) != clean_text(text):
        raise AssertionError("clean_text không ổn định")
    try:
        title = clean_title(text)
    except InvalidTitleError:
        return
    if not 0 < len(title) <= MAX_TITLE_LENGTH or title != title.strip():
        raise AssertionError("clean_title trả về tên không hợp lệ")


if __name__ == "__main__":
    atheris.Setup(sys.argv, check)
    atheris.Fuzz()
