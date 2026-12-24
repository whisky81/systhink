"""App và database đang nằm ở đâu. Hai nơi xa nhau thì mỗi trang chậm đi vài lần."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

# Mã vùng của Vercel, mã vùng AWS ở cùng chỗ, và tên cho người đọc.
# https://vercel.com/docs/regions
REGIONS = (
    ("sin1", "ap-southeast-1", "Singapore"),
    ("iad1", "us-east-1", "Washington"),
    ("cle1", "us-east-2", "Cleveland"),
    ("sfo1", "us-west-1", "San Francisco"),
    ("pdx1", "us-west-2", "Portland"),
    ("hnd1", "ap-northeast-1", "Tokyo"),
    ("kix1", "ap-northeast-3", "Osaka"),
    ("icn1", "ap-northeast-2", "Seoul"),
    ("hkg1", "ap-east-1", "Hong Kong"),
    ("bom1", "ap-south-1", "Mumbai"),
    ("syd1", "ap-southeast-2", "Sydney"),
    ("fra1", "eu-central-1", "Frankfurt"),
    ("lhr1", "eu-west-2", "London"),
    ("dub1", "eu-west-1", "Dublin"),
    ("cdg1", "eu-west-3", "Paris"),
    ("arn1", "eu-north-1", "Stockholm"),
    ("gru1", "sa-east-1", "São Paulo"),
)
NAMES = {code: name for vercel, aws, name in REGIONS for code in (vercel, aws)}
NEON = re.compile(r"\.([a-z0-9-]+)\.(?:aws|azure)\.neon\.tech$")


@dataclass(frozen=True, slots=True)
class Place:
    """Mã vùng. Trống nghĩa là không biết, ví dụ khi chạy trên máy của bạn."""

    app: str = ""
    database: str = ""

    @property
    def apart(self) -> bool:
        """Biết chắc là hai nơi khác nhau."""
        known = NAMES.get(self.app), NAMES.get(self.database)
        return None not in known and known[0] != known[1]

    @property
    def app_name(self) -> str:
        return _named(self.app)

    @property
    def database_name(self) -> str:
        return _named(self.database)


HERE = Place()
# Đang chuyển sang database khác thì Vercel có hai bộ biến. Bộ mới có thêm chữ này ở đầu.
NEW = "NEW_"


def _named(code: str) -> str:
    return f"{NAMES[code]} ({code})" if code in NAMES else code


def address_of(
    settings: Mapping[str, str], prefix: str | None = None, *, direct: bool = False
) -> str:
    """Địa chỉ Postgres, rỗng nếu không có. Không nói prefix thì ưu tiên database mới.

    direct: đi thẳng, không qua PgBouncer. Đổi bảng và chép dữ liệu thì cần như vậy.
    """
    if prefix is None:
        prefix = NEW if settings.get(f"{NEW}DATABASE_URL") else ""
    address = settings.get(f"{prefix}DATABASE_URL", "")
    return (direct and settings.get(f"{prefix}DATABASE_URL_UNPOOLED")) or address


def place_of(settings: Mapping[str, str]) -> Place:
    """Chỉ lấy mã vùng trong địa chỉ database, không giữ phần nào khác của địa chỉ đó."""
    host = urlsplit(address_of(settings)).hostname or ""
    found = NEON.search(host)
    return Place(settings.get("VERCEL_REGION", ""), found[1] if found else "")
