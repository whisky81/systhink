import re
from collections.abc import Callable
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import RedirectResponse, Response

from systhink.domain.errors import RuleViolationError
from systhink.domain.text import InvalidTitleError
from systhink.words import tell

# Một địa chỉ trong app: các đoạn chữ, số và gạch ngang, rồi ?tên=giá-trị&… và #chỗ nếu có. Vì vậy
# "//nơi-khác", "/\\nơi-khác" và "https:…" đều không khớp.
OWN_PAGE = re.compile(
    r"/(?:[A-Za-z0-9-]+(?:/[A-Za-z0-9-]+)*)?(?:\?[a-z]+=[A-Za-z0-9-]*(?:&[a-z]+=[A-Za-z0-9-]*)*)?(?:#[a-z0-9-]+)?"
)


def go(place: str) -> Response:
    """Nơi duy nhất trong app được chuyển trang. Địa chỉ lạ thì về trang chính.

    Nhờ vậy không ai mượn được tên miền này để đưa người khác sang trang của họ.
    """
    rest = place[1:] if OWN_PAGE.fullmatch(place) else ""
    # Dấu "/" đứng đầu luôn do app viết ra.
    return RedirectResponse("/" + rest, status_code=303)


def page_of(request: Request) -> str:
    """Trang đang mở lúc gửi form, theo lời HTMX. Không rõ là trang nào của app thì rỗng."""
    try:
        here = urlsplit(request.headers.get("hx-current-url", ""))
    except ValueError:
        return ""
    page = f"{here.path}?{here.query}" if here.query else here.path
    return page if OWN_PAGE.fullmatch(page) else ""


def act[T](
    action: Callable[[], T], goto: str | Callable[[T], str], again: Callable[..., Response]
) -> Response:
    """Xong thì chuyển trang, có thể là trang của thứ vừa làm ra. Trái luật thì hiện lại đúng trang
    đó kèm lý do."""
    try:
        made = action()
    except (RuleViolationError, InvalidTitleError) as reason:
        return again(error=tell(reason), status=409)
    return go(goto if isinstance(goto, str) else goto(made))
