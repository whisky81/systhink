"""Tên gọi của các lựa chọn cố định. Nơi hiện ra thì dịch."""

from systhink.domain.causal import LoopKind
from systhink.domain.intervention import Level, Outcome
from systhink.domain.system_map import Relation

LEVELS = {
    Level.AMOUNT: ("Lượng", "Làm nhiều hơn hoặc ít hơn một chút"),
    Level.HABIT: ("Thói quen", "Việc làm mỗi ngày mà không cần quyết định"),
    Level.RULE: ("Quy tắc", "Quyết định một lần để khỏi quyết định lại"),
    Level.PURPOSE: ("Mục đích", "Điều cả hệ thống đang cố đạt được"),
}
OUTCOMES = {
    Outcome.WORKED: "Có tác dụng",
    Outcome.FAILED: "Không tác dụng",
    Outcome.ABANDONED: "Bỏ giữa chừng",
}
RELATIONS = {
    Relation.MORE: "làm tăng",
    Relation.LESS: "làm giảm",
    Relation.FLOW: "chảy vào",
}
LOOPS = {
    LoopKind.REINFORCING: ("Củng cố", "Tự nuôi chính nó, nên để yên thì ngày càng nhanh."),
    LoopKind.BALANCING: ("Cân bằng", "Kéo mọi thứ về mức cũ, nên chỉ cố thêm thì không thắng."),
}
