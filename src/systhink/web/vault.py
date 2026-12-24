"""Chuyển ghi chú qua lại với Obsidian: một file .zip gồm các file Markdown."""

import re
import zipfile
import zlib
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC
from io import BytesIO
from pathlib import PurePosixPath

from systhink.domain.errors import RuleViolationError
from systhink.domain.note import LESSONS, Note
from systhink.domain.text import MAX_TITLE_LENGTH as MAX_TITLE
from systhink.domain.text import clean_text
from systhink.domain.wiki import LINK, RESERVED, clean_note_title, key, name_of, retarget
from systhink.services.journal import NoteDraft
from systhink.web.api import MAX_NOTE
from systhink.words import say

# Ký tự mà Windows, Android hoặc Obsidian không nhận trong tên file.
UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
MAX_FILE_NAME = 80
MAX_FILES = 2_000
# Tổng sau khi giải nén. Một file zip vài KB có thể nở ra hàng GB.
MAX_UNPACKED = 20_000_000
FRONT = re.compile(r"\A---\n(.*?)\n---(?:\n|\Z)", re.DOTALL)
OURS = re.compile(r"(created|updated|lesson): *(.*)")
SAME_TIME = (1980, 1, 1, 0, 0, 0)


@dataclass(frozen=True, slots=True)
class Upload:
    name: str
    content: bytes


def pack(notes: Sequence[Note]) -> bytes:
    names = _file_names(notes)
    # Tên file khác tên ghi chú thì nối tới tên file, và vẫn hiện ra tên cũ.
    renamed = {key(n.title): names[n.id] for n in notes if n.title and n.title != names[n.id]}
    result = BytesIO()
    with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as folder:
        for note in notes:
            front = [
                f"created: {note.created_at.astimezone(UTC).isoformat()}",
                f"updated: {note.updated_at.astimezone(UTC).isoformat()}",
                *([f"lesson: {note.lesson}"] if note.lesson else []),
            ]
            # Giờ cố định trong zip, để cùng dữ liệu thì ra đúng cùng một file.
            entry = zipfile.ZipInfo(f"{names[note.id]}.md", SAME_TIME)
            entry.compress_type = zipfile.ZIP_DEFLATED
            folder.writestr(
                entry, "\n".join(["---", *front, "---", "", retarget(note.body, renamed, str), ""])
            )
    return result.getvalue()


def _file_names(notes: Sequence[Note]) -> dict[str, str]:
    names: dict[str, str] = {}
    taken: set[str] = set()
    for note in notes:
        base = UNSAFE.sub("-", name_of(note))[:MAX_FILE_NAME].strip(" .") or say("Ghi chú")
        name, number = base, 1
        while key(name) in taken:
            number += 1
            name = f"{base} ({number})"
        taken.add(key(name))
        names[note.id] = name
    return names


def unpack(uploads: Iterable[Upload]) -> list[NoteDraft]:
    """Đọc file .md và .zip. Một file hỏng thì từ chối tất cả và nói rõ file nào."""
    drafts: list[NoteDraft] = []
    size = 0
    for file in _markdown_files(uploads):
        size += len(file.content)
        if size > MAX_UNPACKED or len(drafts) >= MAX_FILES:
            raise RuleViolationError("Tối đa {n} ghi chú và 20 MB mỗi lần nhập.", n=MAX_FILES)
        if draft := _draft(file):
            drafts.append(draft)
    if not drafts:
        raise RuleViolationError("Không thấy ghi chú .md nào có nội dung.")
    return drafts


def _markdown_files(uploads: Iterable[Upload]) -> Iterator[Upload]:
    for upload in uploads:
        if upload.name.lower().endswith(".zip"):
            yield from _unzip(upload)
        elif upload.name.lower().endswith(".md"):
            yield upload
        else:
            raise RuleViolationError("“{name}” không phải file .md hay .zip.", name=upload.name)


def _unzip(upload: Upload) -> Iterator[Upload]:
    try:
        with zipfile.ZipFile(BytesIO(upload.content)) as folder:
            for entry in folder.infolist():
                path = PurePosixPath(entry.filename)
                # .obsidian, .trash và __MACOSX là đồ nghề, không phải ghi chú.
                tool = any(part.startswith((".", "__MACOSX")) for part in path.parts)
                if path.suffix.lower() == ".md" and not tool:
                    with folder.open(entry) as file:
                        # Đọc có giới hạn, không tin kích thước ghi trong file zip.
                        yield Upload(entry.filename, file.read(MAX_UNPACKED + 1))
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, OSError) as error:
        raise RuleViolationError("Không đọc được file “{name}”.", name=upload.name) from error


def _draft(file: Upload) -> NoteDraft | None:
    try:
        text = clean_text(file.content.decode("utf-8-sig"))
    except UnicodeDecodeError as error:
        raise RuleViolationError("“{name}” không phải chữ UTF-8.", name=file.name) from error
    lesson = None
    if front := FRONT.match(text):
        others = []
        for line in front[1].split("\n"):
            ours = OURS.fullmatch(line)
            if ours is None:
                others.append(line)
            elif ours[1] == "lesson" and ours[2] in map(str, LESSONS):
                lesson = int(ours[2])
        text = text[front.end() :]
        if any(line.strip() for line in others):
            # Thuộc tính app chưa hiểu thì giữ lại nguyên văn, thay vì lặng lẽ bỏ đi.
            text = "\n".join(["```yaml", *others, "```", text])
    # App không có thư mục, nên [[thư mục/Tên]] trỏ thẳng tới Tên.
    paths = (match[1] for match in LINK.finditer(text) if "/" in match[1])
    names = {key(path): name for path in paths if (name := path.rpartition("/")[2].strip())}
    text = clean_text(retarget(text, names))
    if len(text) > MAX_NOTE:
        raise RuleViolationError("“{name}” dài hơn {n} ký tự.", name=file.name, n=MAX_NOTE)
    stem = file.name.replace("\\", "/").rpartition("/")[2][:-3]
    title = "".join("-" if c in RESERVED else c for c in stem)[:MAX_TITLE].strip()
    return NoteDraft(text, lesson, title=clean_note_title(title)) if text else None
