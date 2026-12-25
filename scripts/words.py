"""Chữ của app và các bản dịch của nó.

    python scripts/words.py check           mọi ngôn ngữ đủ câu, không thừa, đúng chỗ trống
    python scripts/words.py todo de         in những câu tiếng Đức còn thiếu, mỗi câu một số
    python scripts/words.py fill de FILE    ghi bản dịch vào: mỗi dòng là "số|câu dịch"

Câu gốc là tiếng Việt, viết ngay tại chỗ dùng: _("…") trong trang, say("…") trong Python, t("…")
trong JavaScript, và lời báo lỗi. Trong FILE, "một ¦ nhiều" là câu có số ít và số nhiều.
"""

import ast
import json
import re
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

from jinja2 import Environment, nodes

from systhink.content.lessons import HOOKS, PARTS
from systhink.domain.language import CODES, HOME
from systhink.domain.note import LESSONS
from systhink.domain.system_map import SAMPLES
from systhink.web.demo import ROUND
from systhink.web.names import LOOPS, OUTCOMES, RELATIONS

ROOT = Path(__file__).parent.parent
SRC = ROOT / "src/systhink"
STATIC = SRC / "web/static"
PLURAL = "¦"

# Hàm nhận câu gốc ở vị trí đầu tiên.
SPEAKERS = {"say", "RuleViolationError", "InvalidTitleError", "NotFoundError", "MailError"}
SPEAKERS |= {"_require"}
# Chỉ người vận hành đọc: lỗi lúc khởi động, dòng lệnh, và thư báo cho chủ app.
FOR_OPERATORS = {"ValueError", "RuntimeError", "BackupError", "print", "add_parser", "add_argument"}
FOR_OPERATORS |= {"_tell_owner"}
OPERATOR_FILES = {
    "tools.py",
    "adapters/moving.py",
    "web/main.py",
    "web/api.py",
    "words/__init__.py",
}

# Chữ cái chỉ tiếng Việt mới có. Các dấu khác trùng với tiếng Pháp hoặc tiếng Bồ Đào Nha.
VIETNAMESE = re.compile(r"[ăđơưĩũĂĐƠƯĨŨ\u1ea0-\u1ef9]")
HOLE = re.compile(r"\{\w+\}")
TAG = re.compile(r"</?[a-z][^>]*>")
# Tiếng Pháp đặt dấu cách trước các dấu này. Dấu cách thường sẽ để chúng rơi xuống đầu dòng.
LOOSE_FRENCH = re.compile(r" [:;?!»%]|« ")
SPOKEN_BY_SCRIPT = re.compile(r"""\bt\((["'])((?:(?!\1)[^\\]|\\.)*)\1""")


def in_templates() -> Iterator[tuple[str, str]]:
    environment = Environment(autoescape=True)
    for file in sorted((SRC / "web/templates").rglob("*.html")):
        tree = environment.parse(file.read_text("utf-8"))
        for call in tree.find_all(nodes.Call):
            if isinstance(call.node, nodes.Name) and call.node.name == "_":
                first = call.args[0]
                if isinstance(first, nodes.Const):
                    yield first.value, file.name


def in_python() -> Iterator[tuple[str, str]]:
    for file in sorted(SRC.rglob("*.py")):
        for spoken in _spoken_in(ast.parse(file.read_text("utf-8"))):
            yield spoken.value, file.name


def _spoken_in(tree: ast.AST) -> Iterator[ast.Constant]:
    for call in ast.walk(tree):
        if isinstance(call, ast.Call) and call.args and _name(call.func) in SPEAKERS | {"_"}:
            # _require(điều kiện, câu): câu đứng thứ hai.
            first = call.args[1] if _name(call.func) == "_require" else call.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                yield first


def in_tables() -> Iterator[tuple[str, str]]:
    from systhink.domain.snapshot import NOWHERE, UNCLEAN  # noqa: PLC0415

    tables: list[Iterable[str]] = [
        *LOOPS.values(),
        OUTCOMES.values(),
        RELATIONS.values(),
        LESSONS.values(),
        HOOKS.values(),
        (title for title, _ in PARTS),
        (sample.title for sample in SAMPLES.values()),
        (name for sample in SAMPLES.values() for name in sample.nodes),
        (name for name, _, _ in ROUND),
        (NOWHERE, UNCLEAN),
    ]
    for table in tables:
        for text in table:
            yield text, "bảng"


def in_scripts() -> Iterator[tuple[str, str]]:
    for file in sorted(STATIC.rglob("*.js")):
        if "min.js" not in file.name:
            for match in SPOKEN_BY_SCRIPT.finditer(file.read_text("utf-8")):
                yield match[2], file.name


def _name(node: ast.expr) -> str:
    return getattr(node, "id", getattr(node, "attr", ""))


def books() -> dict[str, dict[str, str]]:
    """Hai cuốn, vì trình duyệt chỉ cần tải phần của JavaScript. Mỗi câu kèm nơi dùng nó."""
    pages = dict([*in_templates(), *in_python(), *in_tables()])
    return {"pages": pages, "scripts": dict(in_scripts())}


def file_of(book: str, code: str) -> Path:
    folder = SRC / "words" if book == "pages" else STATIC / "words"
    return folder / f"{code}.json"


def load(book: str, code: str) -> dict[str, str | list[str]]:
    file = file_of(book, code)
    found: dict[str, str | list[str]] = json.loads(file.read_text("utf-8")) if file.exists() else {}
    return found


def unspoken() -> Iterator[str]:
    """Chữ hiện ra mà không đi qua hàm dịch."""
    for file in sorted((SRC / "web/templates").rglob("*.html")):
        yield from (f"{file.name}: {text}" for text in _unspoken_template(file.read_text("utf-8")))
    tables = {text for text, _ in in_tables()}
    for file in sorted(SRC.rglob("*.py")):
        if file.relative_to(SRC).as_posix() not in OPERATOR_FILES:
            found = _unspoken_python(file.read_text("utf-8"), tables)
            yield from (f"{file.name}:{text}" for text in found)
    for file in sorted(STATIC.rglob("*.js")):
        if "min.js" not in file.name:
            yield from (
                f"{file.name}: {text}" for text in _unspoken_script(file.read_text("utf-8"))
            )


def _unspoken_template(source: str) -> Iterator[str]:
    tree = Environment(autoescape=True).parse(source)
    for data in tree.find_all(nodes.TemplateData):
        visible = re.sub(r"<[^>]*>|<[^>]*$|^[^<>]*>", " ", data.data)
        written = re.findall(r'(?:alt|title|placeholder|aria-label)="([^"]+)"', data.data)
        yield from (" ".join(text.split()) for text in (visible, *written) if _vietnamese(text))
    spoken = {
        id(call.args[0])
        for call in tree.find_all(nodes.Call)
        if isinstance(call.node, nodes.Name) and call.node.name == "_"
    }
    for constant in tree.find_all(nodes.Const):
        if id(constant) not in spoken and _vietnamese(constant.value):
            yield constant.value


def _unspoken_python(source: str, tables: set[str]) -> Iterator[str]:
    tree = ast.parse(source)
    aside = {id(spoken) for spoken in _spoken_in(tree)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            aside.add(id(node.value))
        if isinstance(node, ast.Call) and _name(node.func) in FOR_OPERATORS:
            aside |= {id(inner) for inner in ast.walk(node)}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or id(node) in aside or node.value in tables:
            continue
        # Một chữ cái đứng riêng là phép xử lý chữ, không phải câu.
        if _vietnamese(node.value) and len(node.value) > 1:
            yield f"{node.lineno}: {node.value}"


def _unspoken_script(source: str) -> Iterator[str]:
    for line in SPOKEN_BY_SCRIPT.sub("", source).splitlines():
        code = re.sub(r"^\s*(//|/?\*).*|\s//\s.*", "", line)
        # Dòng chỉ ghi ra console thì người dùng không thấy.
        if "console" not in code and "new Error" not in code:
            written = re.findall(r"""(["'`])((?:(?!\1)[^\\]|\\.)*)\1""", code)
            yield from (text for _, text in written if _vietnamese(text))


def _vietnamese(text: object) -> bool:
    return isinstance(text, str) and VIETNAMESE.search(text) is not None


def wrong(code: str, source: str, target: str | list[str]) -> Iterator[str]:
    """Câu dịch phải điền được đúng những giá trị đó, và giữ đúng những thẻ HTML đó."""
    forms = [target] if isinstance(target, str) else target
    if len(forms) != 1 and (len(forms) != 2 or "{n}" not in source):  # noqa: PLR2004
        yield "số ít, số nhiều chỉ dùng cho câu có {n}"
    for form in forms:
        if not form.strip():
            yield "câu dịch trống"
        if VIETNAMESE.search(form):
            yield "còn chữ tiếng Việt"
        if code == "fr" and LOOSE_FRENCH.search(form):
            yield "cần dấu cách không ngắt dòng trước : ; ? !"
        missing = set(HOLE.findall(source)) ^ set(HOLE.findall(form))
        # "một ngày" có thể bỏ {n}, vì số đã nằm trong chữ.
        if missing - ({"{n}"} if len(forms) > 1 and form is forms[0] else set()):
            yield f"lệch chỗ trống {' '.join(sorted(missing))}"
        if sorted(TAG.findall(source)) != sorted(TAG.findall(form)):
            yield "lệch thẻ HTML"
        if ("<" in form) != ("<" in source) or ('"' in form and '"' not in source):
            yield 'có dấu < hoặc " mà câu gốc không có'


def check() -> list[str]:
    problems = [f"chưa đi qua hàm dịch: {place}" for place in dict.fromkeys(unspoken())]
    for name, sources in books().items():
        for code in CODES:
            if code == HOME:
                continue
            known = load(name, code)
            problems += [f"{code}: thiếu “{text}”" for text in sources if text not in known]
            problems += [f"{code}: thừa “{text}”" for text in known if text not in sources]
            for text, target in known.items():
                problems += [
                    f"{code}: {fault}: “{text}” → {target}" for fault in wrong(code, text, target)
                ]
    return problems


def todo(code: str) -> list[str]:
    """Câu có ở cả trang lẫn JavaScript thì chỉ phải dịch một lần."""
    missing = (
        text
        for name, sources in books().items()
        for text in sources.keys() - load(name, code).keys()
    )
    order = {
        text: at for at, text in enumerate(dict.fromkeys(t for b in books().values() for t in b))
    }
    return sorted(set(missing), key=order.__getitem__)


def fill(code: str, lines: Iterable[str]) -> int:
    waiting = todo(code)
    fresh: dict[str, str | list[str]] = {}
    for line in lines:
        number, _, target = line.partition("|")
        if number.isdigit() and target.strip():
            forms = [form.strip() for form in target.split(PLURAL)]
            fresh[waiting[int(number) - 1]] = forms if len(forms) > 1 else forms[0]
    for name, sources in books().items():
        # Giữ thứ tự của câu gốc, để xem lại bản dịch thì đọc được theo từng trang.
        known = fresh | load(name, code)
        ordered = {text: known[text] for text in sources if text in known}
        text = json.dumps(ordered, ensure_ascii=False, indent=1)
        file_of(name, code).write_text(f"{text}\n", "utf-8")
    return len(fresh)


def main(arguments: list[str]) -> int:
    match arguments:
        case ["check"]:
            problems = check()
            for problem in problems[:60]:
                print(problem)
            print(f"{len(problems)} chỗ cần sửa." if problems else "Mọi câu đã dịch đủ.")
            return 1 if problems else 0
        case ["todo", code]:
            for number, text in enumerate(todo(code), 1):
                print(f"{number}|{text}")
        case ["fill", code, file]:
            print(f"{fill(code, Path(file).read_text('utf-8').splitlines())} câu.")
        case _:
            print(__doc__)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
