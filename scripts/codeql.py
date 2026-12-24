"""Quét code bằng CodeQL, công cụ GitHub dùng để tìm lỗ hổng. Có một phát hiện là đỏ.

CodeQL lần theo dữ liệu từ ô người dùng gõ, qua nhiều hàm và nhiều file, tới chỗ dữ liệu được dùng.
Bộ quét ghim theo phiên bản và mã băm, nên cùng một commit thì luôn cùng kết quả. Nó miễn phí cho
repo công khai như repo này: https://github.com/github/codeql-cli-binaries/blob/main/LICENSE.md
    python scripts/codeql.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).parent.parent
VERSION = "2.27.7"
SHA256 = "929faa2683c903257ba137f4433611ba7780993fa323286173211949cf6cf29e"
BUNDLE = (
    "https://github.com/github/codeql-action/releases/download/"
    f"codeql-bundle-v{VERSION}/codeql-bundle-linux64.tar.zst"
)
CACHE = Path(os.environ.get("SYSTHINK_CACHE", Path.home() / ".cache/systhink")) / VERSION
# Những thứ CodeQL phải đọc được. Đọc thiếu một file thì kết quả "không có lỗi" không đáng tin.
CODE = {
    "python": ("src/**/*.py", "scripts/*.py", "tests/**/*.py", "migrations/**/*.py", "app.py"),
    "javascript": ("src/**/*.js", "tests/**/*.js"),
    "actions": (".github/workflows/*.yml",),
}


def install() -> Path:
    """Tải một lần rồi giữ lại. Khoảng 560 MB."""
    tool = CACHE / "codeql/codeql"
    if tool.exists():
        return tool
    CACHE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE) as folder:
        bundle = Path(folder) / "bundle.tar.zst"
        retry = ("--retry", "5", "--retry-all-errors")
        subprocess.run(["curl", "-fsSL", *retry, "-o", bundle, BUNDLE], check=True)
        with bundle.open("rb") as content:
            if (found := file_digest(content, "sha256").hexdigest()) != SHA256:
                raise SystemExit(f"Bộ CodeQL tải về không đúng bản đã ghim: {found}")
        subprocess.run(["tar", "--zstd", "-xf", bundle, "-C", folder], check=True)
        # Đổi tên là bước cuối, nên lần tải dở dang không bao giờ bị nhầm là đã xong.
        Path(folder, "codeql").rename(CACHE / "codeql")
    return tool


def sources(language: str) -> list[Path]:
    return sorted(
        path.relative_to(ROOT)
        for pattern in CODE[language]
        for path in ROOT.glob(pattern)
        # File đóng gói sẵn không phải code của ta, và có mã băm riêng canh.
        if ".min." not in path.name
    )


def scan(tool: Path, language: str, work: Path) -> Iterator[str]:
    code, database, report = work / "code", work / "database", work / "report.sarif"
    wanted = sources(language)
    for path in wanted:
        (code / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / path, code / path)

    def run(*command: str | Path) -> None:
        done = subprocess.run([tool, *command], check=False, capture_output=True, text=True)
        if done.returncode:
            raise SystemExit(f"CodeQL hỏng khi quét {language}:\n{done.stdout}{done.stderr}")

    run("database", "create", database, f"--language={language}", f"--source-root={code}")
    queries = f"{language}-security-extended.qls"
    run("database", "analyze", database, queries, "--format=sarif-latest", f"--output={report}")
    with ZipFile(database / "src.zip") as archive:
        seen = archive.namelist()
    for path in wanted:
        if not any(name.endswith(f"/code/{path.as_posix()}") for name in seen):
            yield f"{path}: CodeQL không đọc file này."
    for finding in json.loads(report.read_text(encoding="utf-8"))["runs"][0]["results"]:
        [place, *_] = finding["locations"]
        where = place["physicalLocation"]
        line = where.get("region", {}).get("startLine", 1)
        name = where["artifactLocation"]["uri"]
        yield f"{name}:{line}: {finding['ruleId']}: {finding['message']['text']}"


def main() -> int:
    tool = install()
    with (
        tempfile.TemporaryDirectory(prefix="systhink-codeql-") as folder,
        ThreadPoolExecutor(max_workers=len(CODE)) as pool,
    ):

        def look(language: str) -> list[str]:
            work = Path(folder, language)
            work.mkdir()
            return list(scan(tool, language, work))

        found = dict(zip(CODE, pool.map(look, CODE), strict=True))
    for language, problems in found.items():
        print(f"{language}: {len(sources(language))} file, {len(problems)} phát hiện")
        print("\n".join(f"  {problem}" for problem in problems), end="\n" if problems else "")
    return int(any(found.values()))


if __name__ == "__main__":
    sys.exit(main())
