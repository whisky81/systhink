"""Chọn ngôn ngữ cho người chưa tự chọn: nhìn nước họ đang ở trước, rồi mới nhìn trình duyệt."""

import re
from dataclasses import dataclass

# Ngôn ngữ của câu gốc trong code.
HOME = "vi"
CODES = ("vi", "en", "zh", "de", "es", "fr", "pt", "ja", "ko")
# Người ở nước không nói ngôn ngữ nào ở trên, và trình duyệt cũng không.
WORLD = "en"

# Nước nói nhiều ngôn ngữ thì nằm ở nhiều dòng, và trình duyệt chọn giữa chúng. Trình duyệt không
# giúp được thì lấy ngôn ngữ đứng trước, trừ những nước ở FIRST.
_COUNTRIES = {
    "vi": "VN",
    "en": "US GB IE AU NZ CA SG ZA NG GH KE UG ZM ZW JM TT BB BS BZ GY MT GI GG JE IM BM KY FJ GU",
    "zh": "CN TW HK MO SG",
    "de": "DE AT LI CH LU BE",
    "es": "ES MX AR CO PE VE CL EC GT CU BO DO HN PY SV NI CR PA UY PR GQ",
    "fr": "FR MC BE CH LU CA SN CI ML BF NE TG BJ GN CD CG GA CM MG HT DJ TD CF RE GP MQ GF NC PF",
    "pt": "PT BR AO MZ CV GW ST TL MO",
    "ja": "JP",
    "ko": "KR",
}
FIRST = {"BE": "fr", "LU": "fr"}
SPOKEN: dict[str, tuple[str, ...]] = {
    country: tuple(code for code, countries in _COUNTRIES.items() if country in countries.split())
    for country in " ".join(_COUNTRIES.values()).split()
}

_WISH = re.compile(r"([a-z]{1,8})(?:-[a-z0-9]{1,8})*(?:;q=([01](?:\.[0-9]{1,3})?))?", re.I | re.A)
# Trình duyệt thật gửi vài ngôn ngữ. Nhiều hơn thế này thì không phải để đọc trang.
MAX_WISHES = 20


@dataclass(frozen=True, slots=True)
class Choice:
    language: str
    # Ngôn ngữ mà trình duyệt thích hơn. Trang hiện một dòng hỏi, thay vì tự đoán.
    offer: str | None = None


def wishes(accepted: str) -> tuple[str, ...]:
    """Những ngôn ngữ app có, theo thứ tự trình duyệt muốn (header Accept-Language)."""
    found: dict[str, float] = {}
    for part in accepted.split(",")[:MAX_WISHES]:
        match = _WISH.fullmatch(part.replace(" ", ""))
        if match and (code := match[1].lower()) in CODES:
            found[code] = max(found.get(code, 0), float(match[2] or 1))
    return tuple(
        sorted((code for code, weight in found.items() if weight), key=lambda c: -found[c])
    )


def choose(saved: str, country: str, accepted: str) -> Choice:
    """country trống khi không biết, ví dụ lúc app chạy trên máy của bạn."""
    if saved in CODES:
        return Choice(saved)
    wanted, spoken = wishes(accepted), SPOKEN.get(country.upper(), ())
    if not spoken:
        return Choice(wanted[0] if wanted else WORLD if country else HOME)
    usual = FIRST.get(country.upper(), spoken[0])
    here = next((code for code in wanted if code in spoken), usual)
    return Choice(here, wanted[0] if wanted and wanted[0] != here else None)
