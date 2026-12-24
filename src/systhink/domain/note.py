from dataclasses import dataclass
from datetime import datetime

from systhink.domain.errors import RuleViolationError

LESSONS = {
    1: "Nhìn xuống bên dưới sự kiện",
    2: "Hệ thống là gì",
    3: "Trữ lượng và dòng chảy",
    4: "Vòng lặp củng cố",
    5: "Vòng lặp cân bằng",
    6: "Độ trễ",
    7: "Giới hạn của tăng trưởng",
    8: "Nút thắt cổ chai",
    9: "Điểm đòn bẩy",
    10: "Hệ thống quan trọng hơn mục tiêu",
    11: "Hoàn cảnh tạo ra hành vi",
    12: "Những cách sửa phản tác dụng",
    13: "Khoảng dư",
    14: "Tình huống: lần tăng lương không thay đổi gì",
    15: "Tình huống: bận cả ngày mà không xong việc gì",
    16: "Cách vẽ một hệ thống trên một trang giấy",
    17: "Bốn chỗ để tác động",
}


@dataclass(frozen=True, slots=True)
class Note:
    id: str
    body: str
    created_at: datetime
    updated_at: datetime
    lesson: int | None = None
    problem_id: str | None = None
    intervention_id: str | None = None
    title: str = ""

    def __post_init__(self) -> None:
        if not self.body:
            raise RuleViolationError("Ghi chú không được để trống.")
        if self.lesson is not None and self.lesson not in LESSONS:
            raise RuleViolationError("Không có bài học này.")


@dataclass(frozen=True, slots=True)
class Pin:
    """Một ghi chú được gắn vào một mục của hệ thống.

    Ghi chú và hệ thống là hai thứ khác nhau, và đây là cây cầu duy nhất giữa chúng.
    """

    id: str
    note_id: str
    node_id: str
