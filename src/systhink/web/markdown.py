import re
from collections.abc import Callable
from itertools import pairwise
from typing import Any
from unicodedata import normalize

import nh3
from markdown_it import MarkdownIt
from markdown_it.rules_inline import StateInline
from markdown_it.token import Token
from markupsafe import Markup, escape

from systhink.domain.text import fold, places_of
from systhink.domain.wiki import LINK, TAG, code_of, is_tag, key

type Find = Callable[[str], str | None]

HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
_TAGS = {
    *("p", "br", "hr", "em", "strong", "s", "code", "pre", "blockquote", "a"),
    *("ul", "ol", "li", *HEADINGS),
    *("table", "thead", "tbody", "tr", "th", "td"),
}
# Mọi id do ghi chú tạo ra đều có tiền tố này, nên không trùng với id nào của trang.
ANCHOR = "muc-"


def anchor(heading: str) -> str:
    return ANCHOR + re.sub(r"[^a-z0-9]+", "-", fold(heading)).strip("-")


def _wiki_link(state: StateInline, silent: bool) -> bool:
    match = LINK.match(state.src, state.pos, state.posMax)
    # Liên kết không lồng trong liên kết.
    if match is None or state.linkLevel > 0:
        return False
    if not silent:
        name, heading, label = match[1].strip(), match[2] or "", match[3] or ""
        find: Find = state.env["find"]
        note_id = find(key(name))
        if note_id is None:
            attributes = {"href": f"/notes/new?link={code_of(name)}", "class": "missing"}
        else:
            place = f"#{anchor(heading)}" if heading.strip("# ") else ""
            attributes = {"href": f"/notes/{note_id}{place}", "class": "wiki"}
        _push(state, attributes, label[1:].strip() or f"{name}{heading.replace('#', ' › ')}")
    state.pos = match.end()
    return True


def _tag(state: StateInline, silent: bool) -> bool:
    match = TAG.match(state.src, state.pos, state.posMax)
    if match is None or state.linkLevel > 0 or not is_tag(match[1]):
        return False
    if not silent:
        address = f"/notes?tag={code_of(match[1].strip('/-'))}"
        _push(state, {"href": address, "class": "hashtag"}, match[0])
    state.pos = match.end()
    return True


def _push(state: StateInline, attributes: dict[str, Any], text: str) -> None:
    state.push("link_open", "a", 1).attrs = attributes
    state.push("text", "", 0).content = text
    state.push("link_close", "a", -1)


def _headings(tokens: list[Token]) -> None:
    for opening, content in pairwise(tokens):
        if opening.type == "heading_open":
            opening.attrs["id"] = anchor(content.content)


# html=False biến thẻ HTML trong ghi chú thành chữ thường. nh3 lọc thêm một lần, phòng khi
# bộ dựng Markdown có lỗi. Không cho ảnh, vì ảnh từ xa để lộ lúc nào bạn mở ghi chú.
_MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable("table").enable("strikethrough")
_MARKDOWN.inline.ruler.before("link", "wiki_link", _wiki_link)
_MARKDOWN.inline.ruler.before("link", "hashtag", _tag)


def render(source: str, find: Find = lambda _: None) -> Markup:
    """find nhận khóa của một tên ghi chú và trả về mã của nó, hoặc None nếu chưa có."""
    environment = {"find": find}
    tokens = _MARKDOWN.parse(source, environment)
    _headings(tokens)
    html = nh3.clean(
        _MARKDOWN.renderer.render(tokens, _MARKDOWN.options, environment),
        tags=_TAGS,
        attributes={"a": {"href"}, "ol": {"start"}, **{tag: {"id"} for tag in HEADINGS}},
        allowed_classes={"a": {"wiki", "missing", "hashtag"}},
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer",
    )
    return Markup(html)  # noqa: S704 (đã lọc ngay phía trên)


def marked(text: str, query: str) -> Markup:
    """Tô những chữ đang tìm. Phần còn lại vẫn là chữ thường, không phải HTML."""
    # Dấu viết rời, như chữ chép từ máy Mac, thì rơi ra ngoài phần được tô.
    text = normalize("NFC", text)
    pieces, end = [Markup()], 0
    for start, stop in places_of(query, text):
        if start >= end:
            pieces += [escape(text[end:start]), Markup("<mark>{}</mark>").format(text[start:stop])]
            end = stop
    return Markup().join([*pieces, escape(text[end:])])
