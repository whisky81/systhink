from collections.abc import Callable

from fastapi.responses import RedirectResponse, Response

from systhink.domain.errors import RuleViolationError
from systhink.domain.text import InvalidTitleError
from systhink.words import tell


def act(action: Callable[[], object], goto: str, again: Callable[..., Response]) -> Response:
    """Xong thì chuyển trang. Trái luật thì hiện lại đúng trang đó kèm lý do."""
    try:
        action()
    except (RuleViolationError, InvalidTitleError) as reason:
        return again(error=tell(reason), status=409)
    return RedirectResponse(goto, status_code=303)
