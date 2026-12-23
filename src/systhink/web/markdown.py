import nh3
from markdown_it import MarkdownIt
from markupsafe import Markup

# html=False biến thẻ HTML trong ghi chú thành chữ thường. nh3 lọc thêm một lần, phòng khi
# bộ dựng Markdown có lỗi. Không cho ảnh, vì ảnh từ xa để lộ lúc nào bạn mở ghi chú.
_MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable("table").enable("strikethrough")
_TAGS = {
    *("p", "br", "hr", "em", "strong", "s", "code", "pre", "blockquote", "a"),
    *("ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6"),
    *("table", "thead", "tbody", "tr", "th", "td"),
}


def render(source: str) -> Markup:
    html = nh3.clean(
        _MARKDOWN.render(source),
        tags=_TAGS,
        attributes={"a": {"href"}, "ol": {"start"}},
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer",
    )
    return Markup(html)  # noqa: S704 (đã lọc ngay phía trên)
