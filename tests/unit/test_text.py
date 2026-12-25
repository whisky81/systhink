import re
import sys
import unicodedata

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from systhink.domain.text import (
    MAX_TITLE_LENGTH,
    NOT_BLANK_PATTERN,
    InvalidTitleError,
    clean_text,
    clean_title,
    fold,
    matches,
    places_of,
)


def test_clean_title_collapses_whitespace() -> None:
    assert clean_title("  Hết   tiền\n cuối tháng ") == "Hết tiền cuối tháng"


def test_clean_title_replaces_control_characters() -> None:
    assert clean_title("Hết\x00tiền\x07") == "Hết tiền"


def test_clean_title_treats_both_unicode_forms_as_equal() -> None:
    assert clean_title(unicodedata.normalize("NFD", "độ trễ")) == clean_title("độ trễ")


# Hai ca cuối là chữ không nhìn thấy: dấu cách không bề rộng, và ký tự trống của tiếng Hàn.
@pytest.mark.parametrize("raw", ["", "   ", "\n\t", "\x00", "\x7f \x85", "\u200b", "\u3164 \u2060"])
def test_clean_title_rejects_blank(raw: str) -> None:
    with pytest.raises(InvalidTitleError, match=r"^Tên không được để trống\.$"):
        clean_title(raw)


def test_clean_title_keeps_the_joiners_inside_a_word() -> None:
    """Emoji cả nhà ghép bằng một ký tự vô hình. Bỏ nó đi thì thành ba người đứng rời."""
    family = "\U0001f468\u200d\U0001f469\u200d\U0001f467"
    assert clean_title(family) == family


def test_clean_title_length_boundary() -> None:
    assert len(clean_title("a" * MAX_TITLE_LENGTH)) == 200
    with pytest.raises(InvalidTitleError, match=r"^Tên dài tối đa 200 ký tự\.$"):
        clean_title("a" * (MAX_TITLE_LENGTH + 1))


def test_clean_title_accepts_characters_that_grow_when_normalized() -> None:
    title = "\u0958" * MAX_TITLE_LENGTH
    assert len(unicodedata.normalize("NFC", title)) == 400
    assert clean_title(title) == title


def accepts(raw: str) -> bool:
    try:
        clean_title(raw)
    except InvalidTitleError:
        return False
    return True


def test_not_blank_pattern_agrees_with_clean_title_for_every_character() -> None:
    pattern = re.compile(NOT_BLANK_PATTERN)
    different = [
        hex(code)
        for code in range(sys.maxunicode + 1)
        if bool(pattern.search(chr(code))) != accepts(chr(code))
    ]
    assert different == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Độ trễ", "do tre"),
        ("ĐÒN BẨY", "don bay"),
        ("Dòng tiền", "dong tien"),
        ("abc 12", "abc 12"),
    ],
)
def test_fold(text: str, expected: str) -> None:
    assert fold(text) == expected


@given(st.text())
def test_clean_title_is_idempotent(raw: str) -> None:
    try:
        once = clean_title(raw)
    except InvalidTitleError:
        return
    assert clean_title(once) == once


@given(st.text())
@example("Đ")
def test_fold_is_idempotent_and_ignores_unicode_form(text: str) -> None:
    folded = fold(text)
    assert fold(folded) == folded
    assert fold(unicodedata.normalize("NFD", text)) == fold(unicodedata.normalize("NFC", text))


def test_clean_text_keeps_lines_and_drops_control_characters() -> None:
    assert clean_text("  a\r\nb\rc\x00\x07\td \n") == "a\nb\nc\td"


@given(st.text())
def test_clean_text_is_idempotent(raw: str) -> None:
    assert clean_text(clean_text(raw)) == clean_text(raw)


def test_search_ignores_accents_and_order() -> None:
    assert matches("tre do", "Độ trễ")
    assert matches("ĐỘ", "a", "độ")
    assert matches("", "gì cũng được")
    assert not matches("do nong", "Độ trễ")


@pytest.mark.parametrize(
    ("query", "text", "found"),
    [
        ("no", "Nợ nần và nó", ["Nợ", "nó"]),
        ("THE no", "trả nợ thẻ", ["nợ", "thẻ"]),
        ("a", "ba ba", ["a", "a"]),
        ("x", "Nợ", []),
        ("", "Nợ", []),
        # Một chữ có thể dài ra khi bỏ hoa thường, và chỗ sau nó vẫn phải đúng.
        ("ss s", "Straße sông", ["S", "ß", "s"]),
        # Hai từ chồng lên nhau, như khi gõ "tiền tiề".
        ("tien tie", "tiền", ["tiề", "tiền"]),
    ],
)
def test_places_of(query: str, text: str, found: list[str]) -> None:
    assert [text[start:end] for start, end in places_of(query, text)] == found


@given(st.text(), st.text(max_size=5))
def test_places_agree_with_matches(text: str, query: str) -> None:
    places = places_of(query, text)
    assert all(0 <= start < end <= len(text) for start, end in places)
    words = fold(query).split()
    assert {word for word in words if places_of(word, text)} == {
        w for w in words if w in fold(text)
    }
