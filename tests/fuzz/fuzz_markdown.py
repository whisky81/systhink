"""Ghi chú bất kỳ không bao giờ sinh ra HTML chạy được script. Chạy bằng Atheris."""

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import atheris

sys.path.insert(0, str(Path(__file__).parent))
from fingerprint import seen

with atheris.instrument_imports(include=["markdown_it", "systhink"]):
    from systhink.web.markdown import render

# Trình duyệt chỉ coi phần trước dấu ":" là giao thức khi nó có đúng dạng này.
SCHEME = re.compile(r"([a-z][a-z0-9+.-]*):", re.IGNORECASE)
SAFE_SCHEMES = {"http", "https", "mailto"}
ATTRIBUTES = {("a", "href"), ("a", "rel"), ("a", "title"), ("a", "class"), ("ol", "start")}
ATTRIBUTES |= {(f"h{level}", "id") for level in range(1, 7)}
CLASSES = {"wiki", "missing", "hashtag"}


class Judge(HTMLParser):
    """Đọc lại kết quả bằng một bộ đọc HTML khác, thay vì tin vào bộ lọc đã tạo ra nó."""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "iframe", "img", "svg", "object", "form", "input"}:
            raise AssertionError(f"thẻ nguy hiểm: {tag}")
        for name, value in attrs:
            if (tag, name) not in ATTRIBUTES:
                raise AssertionError(f"thuộc tính lạ: {tag} {name}")
            if name == "class" and value not in CLASSES:
                raise AssertionError(f"class lạ: {value!r}")
            # Trùng id với phần tử của trang thì có thể đánh lừa script của trang.
            if name == "id" and not (value or "").startswith("muc-"):
                raise AssertionError(f"id lạ: {value!r}")
            scheme = SCHEME.match(re.sub(r"[\x00-\x20]", "", value or ""))
            if name == "href" and scheme and scheme[1].lower() not in SAFE_SCHEMES:
                raise AssertionError(f"liên kết nguy hiểm: {value!r}")


def check(data: bytes) -> None:
    seen("markdown", data)
    judge = Judge()
    # Một nửa số tên là ghi chú có thật, để cả hai loại liên kết đều được thử.
    text = data.decode("utf-8", errors="replace")
    judge.feed(str(render(text, lambda name: "id-1" if len(name) % 2 else None)))
    judge.close()


if __name__ == "__main__":
    atheris.Setup(sys.argv, check)
    atheris.Fuzz()
