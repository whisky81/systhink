class SpokenError(Exception):
    """Lỗi viết cho người dùng đọc: một câu, và giá trị để điền vào các chỗ trống {tên} của nó.

    Hai phần được giữ riêng, để tầng web dịch câu trước rồi mới điền.
    """

    def __init__(self, message: str, /, **values: object) -> None:
        super().__init__(message.format(**values) if values else message)
        self.message, self.values = message, values


class RuleViolationError(SpokenError, ValueError):
    """Thao tác trái với một quy tắc."""
