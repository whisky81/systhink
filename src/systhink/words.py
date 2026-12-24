"""Chữ hiện cho người dùng. Câu gốc viết bằng tiếng Việt, ngay tại chỗ dùng nó."""


def say(message: str, /, **values: object) -> str:
    """Điền giá trị vào các chỗ trống dạng {tên}."""
    return message.format(**values) if values else message
