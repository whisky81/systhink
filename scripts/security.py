"""Những quy tắc bảo mật đọc được ngay trên chữ của code, không cần chạy app.

Mỗi quy tắc kèm một ví dụ xấu, và luôn tự thử với ví dụ đó trước. Một quy tắc hỏng trông giống hệt
một quy tắc không tìm thấy gì.
    python scripts/security.py
"""

import re
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from fnmatch import fnmatch
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).parent.parent
WEB = "src/systhink/web"
SKIPPED = {".git", ".venv", "data", "mutants", "node_modules", "__pycache__"}


@dataclass(frozen=True)
class Rule:
    why: str
    files: str
    bad: str
    example: str
    # Những file được làm việc này, vì đó là nơi đã kiểm kỹ.
    allowed: tuple[str, ...] = ()


RULES = [
    Rule(
        "Chỉ respond.py được chuyển trang, vì nó kiểm địa chỉ. Hãy gọi go(...).",
        "src/*.py",
        r"RedirectResponse|[\"']location[\"']",
        "return RedirectResponse(url)",
        (f"{WEB}/respond.py",),
    ),
    Rule(
        "Chỉ markdown.py (đã lọc bằng nh3) và pages.py (câu dịch) được nói HTML nào là an toàn.",
        "src/*",
        r"\bMarkup\b|\|\s*safe\b|autoescape",
        "{{ note.title | safe }}",
        (f"{WEB}/markdown.py", f"{WEB}/pages.py"),
    ),
    Rule(
        "SQL chỉ viết bằng SQLAlchemy trong lớp database của adapters, không ghép từ chữ.",
        "src/*.py",
        r"exec_driver_sql|\bsqlalchemy\b|\btext\(",
        'connection.execute(text(f"SELECT {name}"))',
        (
            "src/systhink/adapters/database.py",
            "src/systhink/adapters/backup.py",
            "src/systhink/adapters/moving.py",
            f"{WEB}/main.py",
        ),
    ),
    Rule(
        "App không gọi ra ngoài, nên không ai nhờ nó gọi hộ được. Chỉ mail.py nói với Gmail.",
        "src/*.py",
        r"(?m)^\s*(?:import|from) (?:urllib\.request|http\.client|requests|httpx2?|aiohttp|socket"
        r"|smtplib|ftplib)\b",
        "import httpx",
        ("src/systhink/adapters/mail.py",),
    ),
    Rule(
        "App không chạy lệnh, không dựng code từ chữ, không mở dữ liệu kiểu pickle.",
        "src/*.py",
        r"\b(?:subprocess|pickle|marshal|shelve|ctypes|importlib)\b|os\.(?:system|popen|exec)"
        r"|\b(?:eval|exec|compile|__import__)\((?<!re\.compile\()",
        "eval(request.query_params['q'])",
    ),
    Rule(
        "Trang không có script viết thẳng. CSP cũng chặn, và mở CSP ra là mất lớp chặn cuối.",
        "src/*.html",
        r"<script(?![^>]*(?:src=\"\{\{ STATIC \}\}/|type=\"application/json\"))",
        "<script>alert(1)</script>",
    ),
    Rule(
        "Trang không gắn script hay kiểu dáng vào từng thẻ.",
        "src/*.html",
        r"\s(?:on[a-z]+|style)\s*=|javascript:|hx-on|hx-vals=.js:",
        '<a onclick="go()">',
    ),
    Rule(
        "Trang không tải gì từ nơi khác. Nơi đó hỏng hoặc bị chiếm thì app cũng bị theo.",
        "src/*.html",
        r"(?:src|href|action)\s*=\s*[\"']?(?:https?:)?//",
        '<script src="//cdn.example/x.js">',
    ),
    Rule(
        "JavaScript đặt chữ bằng textContent. Chỉ notes.js nhận HTML, do chính máy chủ dựng.",
        "src/*.js",
        r"(?:inner|outer)HTML|insertAdjacentHTML|createContextualFragment|document\.write|DOMParser",
        "box.innerHTML = note.title",
        (f"{WEB}/static/notes.js",),
    ),
    Rule(
        "JavaScript không dựng code từ chữ, không đọc cookie, không nói chuyện với trang khác.",
        "src/*.js",
        r"\beval\(|new Function|\.cookie\b|postMessage|set(?:Timeout|Interval)\(\s*[\"'`]",
        "eval(answer)",
    ),
    Rule(
        "Repo này ai cũng đọc được. Khóa và mật khẩu chỉ nằm trong biến môi trường.",
        "*",
        r"-----BEGIN [A-Z ]*PRIVATE|\b(?:gh[pousr]_|github_pat_|AKIA|npg_|sk-ant-|xox[bp]-)\w{8}"
        r"|postgres(?:ql)?://\w+:(?!(?:p|gate|mat-?khau)@|\$)[^@\s:]+@",
        "postgresql://chu:h7Gk2pQ@ep-x.neon.tech/db",
    ),
    Rule(
        "Repo này ai cũng đọc được, nên không ghi email thật của ai.",
        "*",
        r"[\w.+-]+@(?!example\.|\w+\.example\b|anthropic\.com|gmail\.com\b(?<=EMAIL@gmail\.com))"
        r"(?:[a-z0-9-]+\.)+(?:com|vn|net|org|io|dev|me|edu)\b",
        "ai-do@cong-ty.vn",
    ),
    Rule(
        "Action phải ghim bằng mã commit. Nhãn như @v4 có thể bị trỏ sang code khác.",
        ".github/*.yml",
        r"uses:\s*(?!\S+@[0-9a-f]{40}\b)\S+",
        "- uses: actions/checkout@v4",
    ),
    Rule(
        "Image phải ghim bằng digest, trừ image app tự dựng.",
        "*",
        r"(?m)^\s*image:\s*(?!\S+@sha256:[0-9a-f]{64}|\$\{SYSTHINK_IMAGE)\S+"
        r"|^\w*IMAGE=(?!\S+@sha256:[0-9a-f]{64})\S+:\S+",
        "image: caddy:latest",
    ),
]

# Các chuỗi này là chính những quy tắc ở trên và ví dụ của chúng.
SELF = "scripts/security.py"


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return ""


def files() -> Iterator[tuple[str, str]]:
    for folder, folders, names in ROOT.walk():
        folders[:] = sorted(
            name for name in folders if name not in SKIPPED and not name.endswith("_cache")
        )
        for name in sorted(names):
            path = folder / name
            if path.suffix not in {".woff2", ".pyc", ".db"} and ".min." not in name:
                yield path.relative_to(ROOT).as_posix(), read(path)


def broken_rules() -> Iterator[str]:
    for rule in RULES:
        if not re.search(rule.bad, rule.example):
            yield f"Quy tắc hỏng, không bắt được cả ví dụ của nó: {rule.why}"


def breaches(found: list[tuple[str, str]]) -> Iterator[str]:
    for rule in RULES:
        matching = [(name, text) for name, text in found if fnmatch(name, rule.files)]
        if not matching:
            yield f"Không còn file nào khớp {rule.files}: {rule.why}"
        for name, text in matching:
            if name in rule.allowed or name == SELF:
                continue
            for hit in re.finditer(rule.bad, text):
                line = text.count("\n", 0, hit.start()) + 1
                yield f"{name}:{line}: {hit.group().strip()[:80]!r}. {rule.why}"


def packages() -> Iterator[str]:
    """Mọi gói Python đến từ PyPI và có mã băm, nên không ai tráo được file."""
    lock = tomllib.loads(read(ROOT / "uv.lock"))
    for package in lock["package"]:
        name, source = package["name"], package["source"]
        if source == {"editable": "."}:
            continue
        if source != {"registry": "https://pypi.org/simple"}:
            yield f"uv.lock: {name} không đến từ PyPI mà từ {source}."
        parts = [*package.get("wheels", []), *filter(None, [package.get("sdist")])]
        if not parts or not all(part.get("hash", "").startswith("sha256:") for part in parts):
            yield f"uv.lock: {name} thiếu mã băm."


def vendored() -> Iterator[str]:
    """Thư viện JavaScript và font nằm sẵn trong repo. Sửa một chữ trong đó thì không ai đọc ra."""
    known = dict(
        reversed(line.split("  ")) for line in read(ROOT / "scripts/vendored.sha256").splitlines()
    )
    present = {
        path.relative_to(ROOT).as_posix(): sha256(path.read_bytes()).hexdigest()
        for path in sorted((ROOT / WEB / "static").rglob("*"))
        if ".min." in path.name or path.suffix == ".woff2"
    }
    for name in sorted(present.keys() | known.keys()):
        if present.get(name) != known.get(name):
            yield f"{name}: khác bản đã kiểm. Mã băm bây giờ là {present.get(name)}."


def containers() -> Iterator[str]:
    """App chạy bằng người dùng thường, trên ổ đĩa chỉ đọc, không có quyền nào thêm."""
    final = read(ROOT / "Dockerfile").rsplit("\nFROM ", 1)[-1]
    if "\nUSER app\n" not in final:
        yield "Dockerfile: app đang chạy bằng root."
    own = re.split(r"\n  (?=\w+:\n)", read(ROOT / "compose.yaml").split("\nvolumes:")[0])[1:]
    for service in own:
        name = service.split(":")[0]
        for need in ("read_only: true", "cap_drop: [ALL]", '"no-new-privileges:true"'):
            if need not in service:
                yield f"compose.yaml: {name} thiếu {need}"


def promises() -> Iterator[str]:
    """docs/security.md nói test nào chặn chuyện gì, nên test đó phải có thật."""
    tests = "\n".join(read(path) for path in sorted((ROOT / "tests").rglob("*.py")))
    real = set(re.findall(r"def (test_\w+)\(", tests))
    page = read(ROOT / "docs/security.md")
    for number in range(1, 11):
        section = page.partition(f"\n## A{number:02}")[2].split("\n## ")[0]
        named = set(re.findall(r"`(test_\w+)`", section))
        if not named and "`scripts/security.py`" not in section:
            yield f"docs/security.md: mục A{number:02} chưa nêu cách kiểm nào."
        for name in sorted(named - real):
            yield f"docs/security.md: mục A{number:02} nêu {name}, nhưng không có test đó."


def main() -> int:
    problems = [
        *broken_rules(),
        *breaches(list(files())),
        *packages(),
        *vendored(),
        *containers(),
        *promises(),
    ]
    print("\n".join(problems) or f"{len(RULES)} quy tắc bảo mật đều được giữ.")
    return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(main())
