"""Một ví dụ đã làm sẵn, để người mới thấy cả quãng đường trước khi bắt đầu chuyện của mình."""

from datetime import timedelta

from systhink.domain.intervention import CheckIn, Intervention, Level, Outcome
from systhink.domain.problem import Problem
from systhink.services.journal import Journal, NoteDraft
from systhink.services.maps import Maps
from systhink.words import say as _

SAMPLE = "tiet-kiem"


def open_example(journal: Journal, maps: Maps) -> Problem:
    problem = journal.create_problem(_("Ví dụ: tiết kiệm mãi không lên"))
    now, today = journal.clock.now(), journal.today()
    for days, before in (
        (71, _("Cả tuần đi ăn ngoài vì về muộn, không kịp nấu")),
        (41, _("Trả nợ thẻ xong thì tài khoản gần cạn")),
    ):
        when = now - timedelta(days=days)
        journal.record_event(problem.id, _("Cuối tháng lại hết tiền"), before, when)
    # Một thay đổi đã chấm xong, để thấy cả bốn chặng. Ngày bắt đầu nằm trong quá khứ nên ghi thẳng.
    change = Intervention(
        id=journal.ids.new_id(),
        problem_id=problem.id,
        level=Level.RULE,
        started_on=today - timedelta(days=37),
        review_on=today - timedelta(days=7),
        outcome=Outcome.WORKED,
        action=_("Ngày nhận lương chuyển ngay 10% sang tài khoản khác"),
        one_time=True,
        learned=_("Không nhìn thấy thì không tiêu. Cuối tháng này vẫn còn tiền."),
    )
    with journal.store.transaction() as tx:
        tx.add(change)
        tx.add(CheckIn(journal.ids.new_id(), change.id, change.started_on, done=True))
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
