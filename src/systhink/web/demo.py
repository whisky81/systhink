"""Vòng lặp chơi thử ở trang đầu: mệt, uống cà phê, khó ngủ, rồi lại mệt.

Cùng khuôn với hình của một hệ thống thật (xem picture), nên cùng một chỗ vẽ ra cả hai.
"""

from typing import Any

from systhink.domain.causal import LoopKind
from systhink.domain.system_map import Relation
from systhink.words import say

# Mỗi mục, chỗ của nó, rồi mũi tên đi ra: từ đâu, cong về đâu, tới đâu, và dấu nằm ở đâu.
ROUND = (
    ("Mệt", (0, -70), ((87, -70), (190, -70), (190, 26), (164, -46))),
    ("Cà phê", (190, 70), ((103, 84), (0, 132), (-95, 84), (2, 108))),
    ("Khó ngủ", (-190, 70), ((-190, 34), (-190, -70), (-95, -70), (-166, -44))),
)


def demo() -> dict[str, Any]:
    names = [say(name) for name, _, _ in ROUND]
    return {
        "left": -295,
        "top": -124,
        "width": 590,
        "height": 268,
        "nodes": [
            {
                "id": str(i),
                "x": x,
                "y": y,
                "name": names[i],
                "stock": i == 0,
                "notes": 0,
                "url": "",
                "peek": "",
                "on": True,
            }
            for i, (_, (x, y), _) in enumerate(ROUND)
        ],
        "arrows": [
            {
                "id": str(i),
                **dict(
                    zip(("x1", "y1", "cx", "cy", "x2", "y2", "mx", "my"), sum(way, ()), strict=True)
                ),
                "title": f"{names[i]} {say('làm tăng')} {names[(i + 1) % len(names)]}",
                "relation": Relation.MORE,
                "delayed": False,
                "loop": LoopKind.REINFORCING,
                "on": True,
            }
            for i, (_, _, way) in enumerate(ROUND)
        ],
    }
