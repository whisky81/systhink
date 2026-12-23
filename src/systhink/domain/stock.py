"""Trữ lượng chỉ đổi qua dòng vào và dòng ra (bài 03). Mô phỏng đầy đủ nằm ở giai đoạn 4."""

from collections.abc import Sequence


def levels(start: int, flows: Sequence[tuple[int, int]]) -> tuple[int, ...]:
    """Mức sau mỗi kỳ, với flows là các cặp (vào, ra). Số nguyên để không có sai số làm tròn."""
    result: list[int] = []
    level = start
    for inflow, outflow in flows:
        level += inflow - outflow
        result.append(level)
    return tuple(result)
