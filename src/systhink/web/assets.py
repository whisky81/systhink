"""File tĩnh: CSS, JavaScript, font và chữ đã dịch."""

from hashlib import sha256
from pathlib import Path

from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

FOLDER = Path(__file__).parent / "static"


def _signature() -> str:
    """Đổi một byte trong bất kỳ file nào thì chữ ký đổi theo."""
    total = sha256()
    for file in sorted(path for path in FOLDER.rglob("*") if path.is_file()):
        total.update(f"{file.relative_to(FOLDER).as_posix()}\0".encode())
        total.update(sha256(file.read_bytes()).digest())
    return total.hexdigest()[:12]


# Địa chỉ chứa chữ ký, nên trình duyệt giữ file mãi mà không sợ cũ: có bản mới là có địa chỉ mới.
VERSION = _signature()
STATIC = f"/static/{VERSION}"
FOREVER = "public, max-age=31536000, s-maxage=31536000, immutable"


class Assets(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        # Trang mở từ trước lần cập nhật vẫn hỏi địa chỉ cũ. Nó nhận bản mới, nhưng không được giữ.
        current = scope["path_params"]["version"] == VERSION
        response.headers["cache-control"] = FOREVER if current else "no-cache"
        return response
