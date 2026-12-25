"""Tên gọi của các lựa chọn cố định. Nơi hiện ra thì dịch."""

from systhink.domain.causal import LoopKind
from systhink.domain.intervention import Outcome
from systhink.domain.system_map import Relation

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
    LoopKind.REINFORCING: (
        "Củng cố",
        "“{name}” đã tăng thì vòng này đẩy nó tăng thêm, đã giảm thì kéo nó giảm nữa.",
    ),
    LoopKind.BALANCING: (
        "Cân bằng",
        "“{name}” hễ tăng là bị kéo xuống, hễ giảm là được kéo lên, nên cứ quanh mức cũ.",
    ),
}
