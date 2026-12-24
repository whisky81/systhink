"""Một ví dụ đã làm sẵn, để người mới thấy cả quãng đường trước khi bắt đầu chuyện của mình."""

from systhink.domain.problem import Problem
from systhink.services.journal import Journal, NoteDraft
from systhink.services.maps import Maps
from systhink.words import say as _

SAMPLE = "tiet-kiem"


def open_example(journal: Journal, maps: Maps) -> Problem:
    problem = journal.create_problem(_("Ví dụ: tiết kiệm mãi không lên"))
    for before in (
        _("Cả tuần đi ăn ngoài vì về muộn, không kịp nấu"),
        _("Trả nợ thẻ xong thì tài khoản gần cạn"),
    ):
        journal.record_event(problem.id, _("Cuối tháng lại hết tiền"), before)
    maps.use_sample(problem.id, SAMPLE)
    debt = maps.view(problem.id).system.nodes[-1]
    journal.write_note(
        NoteDraft(
            _(
                "Hết tiền thì quẹt thẻ, có nợ thì tháng sau lại càng ít tiền. "
                "Đó là một vòng tự nuôi chính nó."
            ),
            lesson=4,
            node_id=debt.id,
        )
    )
    return problem
