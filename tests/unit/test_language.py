"""Chọn ngôn ngữ: điều người dùng đã chọn, rồi nước họ đang ở, rồi trình duyệt."""

import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from systhink.domain.language import (
    CODES,
    FIRST,
    HOME,
    MAX_WISHES,
    SPOKEN,
    WORLD,
    Choice,
    choose,
    wishes,
)

# Giống header thật, nhưng ghép lung tung.
PIECES = st.sampled_from([*CODES, "de-AT", "zh-Hant-TW", "xx", "*", ";q=0", ";q=0.8", ";q=9", ","])
HEADERS = st.lists(PIECES, max_size=30).map("".join) | st.text(max_size=60)
COUNTRIES = st.sampled_from(["", "XX", *SPOKEN]) | st.text(max_size=4)


@pytest.mark.parametrize(
    ("country", "accepted", "language", "offer"),
    [
        # Nước quyết định, dù trình duyệt không nói gì.
        ("VN", "", "vi", None),
        ("US", "", "en", None),
        ("CN", "", "zh", None),
        ("TW", "", "zh", None),
        ("AT", "", "de", None),
        ("MX", "", "es", None),
        ("SN", "", "fr", None),
        ("BR", "", "pt", None),
        ("JP", "", "ja", None),
        ("KR", "", "ko", None),
        ("kr", "", "ko", None),
        # Trình duyệt thích ngôn ngữ khác: vẫn theo nước, và hỏi một câu.
        ("DE", "vi-VN,vi;q=0.9", "de", "vi"),
        ("VN", "en-US,en;q=0.9,vi;q=0.8", "vi", "en"),
        ("JP", "ja,en;q=0.8", "ja", None),
        # App không có ngôn ngữ mà trình duyệt muốn, nên không có gì để hỏi.
        ("DE", "tr-TR,tr;q=0.9", "de", None),
        # Nước nói nhiều ngôn ngữ thì trình duyệt chọn giữa chúng.
        ("CH", "fr-CH,fr;q=0.9,de;q=0.5", "fr", None),
        ("CH", "", "de", None),
        ("BE", "", "fr", None),
        ("BE", "nl-BE,nl;q=0.9,de;q=0.4", "de", None),
        ("CA", "fr-CA", "fr", None),
        ("CA", "vi,fr;q=0.7", "fr", "vi"),
        # Nước không nói ngôn ngữ nào của app, hoặc mã nước lạ (Tor gửi T1).
        ("TH", "", WORLD, None),
        ("TH", "ja", "ja", None),
        ("T1", "", WORLD, None),
        # Không biết nước, ví dụ chạy trên máy của bạn.
        ("", "ko-KR,ko;q=0.9", "ko", None),
        ("", "tr", HOME, None),
        ("", "", HOME, None),
    ],
)
def test_country_first_then_browser(
    country: str, accepted: str, language: str, offer: str | None
) -> None:
    assert choose("", country, accepted) == Choice(language, offer)


@given(st.sampled_from(CODES), COUNTRIES, HEADERS)
def test_a_choice_made_by_hand_always_wins(saved: str, country: str, accepted: str) -> None:
    assert choose(saved, country, accepted) == Choice(saved)


@given(st.text(max_size=5), COUNTRIES, HEADERS)
def test_any_header_gives_a_language_we_have(saved: str, country: str, accepted: str) -> None:
    choice = choose(saved, country, accepted)
    assert choice.language in CODES
    assert choice.offer is None or choice.offer in set(CODES) - {choice.language}
    # Nhận lời mời, hoặc từ chối nó, thì không bị hỏi lại nữa.
    for answer in (choice.language, choice.offer or HOME):
        assert choose(answer, country, accepted) == Choice(answer)


@pytest.mark.parametrize(
    ("accepted", "expected"),
    [
        ("en", ("en",)),
        ("EN-us", ("en",)),
        ("fr;q=0.2, de;q=0.9 ,ja", ("ja", "de", "fr")),
        ("de-AT;q=0.3,de;q=0.8,en;q=0.5", ("de", "en")),
        ("en;q=0,vi;q=0.1", ("vi",)),
        # Kelvin sign trông như chữ k, nhưng không phải.
        ("\u212ao", ()),
        ("english,*,en-,;q=1,en;q=2,en;q=0.1234", ()),
    ],
)
def test_reads_what_the_browser_wants(accepted: str, expected: tuple[str, ...]) -> None:
    assert wishes(accepted) == expected


def test_reads_only_the_start_of_a_huge_header() -> None:
    assert wishes("xx," * MAX_WISHES + "en") == ()
    assert wishes("xx," * (MAX_WISHES - 1) + "en") == ("en",)


def test_the_country_table_is_whole() -> None:
    assert all(re.fullmatch("[A-Z]{2}", country) for country in SPOKEN)
    assert {code for codes in SPOKEN.values() for code in codes} == set(CODES)
    assert all(language in SPOKEN[country] for country, language in FIRST.items())
