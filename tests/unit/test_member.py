import pytest
from hypothesis import given
from hypothesis import strategies as st

from systhink.domain.errors import RuleViolationError
from systhink.domain.member import MAX_EMAIL, clean_email


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "a",
        "a@b",
        "a b@c.d",
        "a@b.c\nBcc: x@y.z",
        "а@example.com",
        "x" * 250 + "@a.com",
        "a@b..c",
    ],
)
def test_bad_emails(bad: str) -> None:
    with pytest.raises(RuleViolationError):
        clean_email(bad)


def test_good_emails() -> None:
    assert clean_email("  An.Nguyen+x@Mail.Example.COM ") == "an.nguyen+x@mail.example.com"
    longest = "x" * (MAX_EMAIL - len("@a.com")) + "@a.com"
    assert clean_email(longest) == longest
    with pytest.raises(RuleViolationError):
        clean_email("x" + longest)


@given(st.emails() | st.text())
def test_result_is_safe_to_put_in_a_mail_header(raw: str) -> None:
    try:
        email = clean_email(raw)
    except RuleViolationError:
        return
    assert email.isascii()
    assert email.isprintable()
    assert not set(" ,;<>:") & set(email)
    assert clean_email(email) == email
