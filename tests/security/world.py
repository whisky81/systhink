"""Một app đang chạy thật: An có đủ mọi loại dữ liệu, còn kẻ phá đóng ba vai còn lại.

Địa chỉ không liệt kê bằng tay. Chúng lấy từ chính app, nên trang thêm sau này tự nằm trong test.
"""

import shutil
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any, get_args

import httpx2
from fastapi.datastructures import UploadFile
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import Engine, select

from systhink.adapters.database import metadata
from systhink.domain.snapshot import Snapshot
from systhink.domain.system_map import SAMPLES as SYSTEMS
from tests.support import ENGINES, OWNER_EMAIL, Site, build_site

AN, BINH = "an@example.com", "binh@example.com"
# Có trong mọi thứ An viết. Thấy chữ này trong trang của người khác là đã lộ.
MARK = "bimatcuaan"
SAME_SITE = {"sec-fetch-site": "same-origin"}
# Đổi theo từng request, kể cả khi chỉ xem: lần cuối thấy một người, và khách đang mở app.
RESTLESS = {"seen_at"}

type Rows = dict[str, list[dict[str, Any]]]


@dataclass(frozen=True)
class Address:
    method: str
    path: str
    fields: Sequence[Any]

    @property
    def reads(self) -> bool:
        return self.method == "GET"

    @property
    def is_json(self) -> bool:
        return self.path.startswith("/api/")

    def __str__(self) -> str:
        return f"{self.method} {self.path}"


@dataclass
class World:
    db: Path
    site: Site
    engine: Engine
    people: dict[str, TestClient]
    # Tên tham số trong địa chỉ, rồi giá trị thật của An.
    ids: dict[str, str] = field(default_factory=dict)
    cookies: dict[str, dict[str, str]] = field(default_factory=dict)

    def __repr__(self) -> str:
        # Ca thử hỏng thì Hypothesis in mọi tham số ra. Cả một app thì dài tới mức che mất lỗi.
        return "World"

    def remember(self) -> None:
        self.cookies = {who: dict(client.cookies) for who, client in self.people.items()}
        if self.engine.dialect.name == "sqlite":
            self.engine.dispose()
            shutil.copy(self.db, self.db.with_suffix(".start"))

    def start_again(self) -> None:
        """Trả lại database và cookie như lúc đầu, để lần thử trước không che lỗi của lần sau."""
        self.engine.dispose()
        for leftover in ("wal", "shm"):
            self.db.with_name(f"{self.db.name}-{leftover}").unlink(missing_ok=True)
        shutil.copy(self.db.with_suffix(".start"), self.db)
        for who, client in self.people.items():
            client.cookies = self.cookies[who]

    def ask(
        self, who: str, address: Address, headers: dict[str, str] | None = None, **body: Any
    ) -> httpx2.Response:
        """Gửi đúng như trình duyệt gửi. body ghi đè lên từng ô của mẫu."""
        path = address.path.format_map(self.ids)
        sent = self._body(address, body)
        return self.people[who].request(
            address.method, path, headers=SAME_SITE if headers is None else headers, **sent
        )

    def _body(self, address: Address, body: dict[str, Any]) -> dict[str, Any]:
        if address.is_json:
            models = [_kind(one) for one in address.fields]
            if models == [Snapshot]:
                # Bản xuất của một người chưa có gì.
                return {"json": self.people["chủ app"].get("/api/export").json()}
            return {"json": self._model(models[0]) | body} if models else {}
        values = {one.name: self._value(one.name, _kind(one)) for one in address.fields} | body
        files = {name: value for name, value in values.items() if isinstance(value, tuple)}
        data = {name: value for name, value in values.items() if name not in files}
        return {"data": data, "files": files} if files else {"data": data}

    def _model(self, model: type[BaseModel]) -> dict[str, Any]:
        return {
            name: self._value(name, info.annotation)
            for name, info in model.model_fields.items()
            if info.is_required()
        }

    def _value(self, name: str, kind: Any) -> Any:  # noqa: PLR0911
        if name in self.ids:
            return self.ids[name]
        if isinstance(kind, type) and issubclass(kind, Enum):
            return next(iter(kind)).value
        if name in SAMPLES:
            return SAMPLES[name]
        if kind is UploadFile or UploadFile in get_args(kind):
            return SAMPLES["files"]
        if kind in {bool, int}:
            return kind(1)
        if kind in {date, datetime}:
            return "2026-01-01" if kind is date else "2026-01-01T00:00:00Z"
        return "chữ"


# Ô cần giá trị riêng mới hợp lệ.
SAMPLES: dict[str, Any] = {
    "email": BINH,
    "steps": "Rửa rau: 3",
    "key": next(iter(SYSTEMS)),
    "lesson": "5",
    "review_after_days": 14,
    "later_income": "",
    "files": ("a.md", b"# chao", "text/markdown"),
    "file": ("a.json", b"{}", "application/json"),
}


def _kind(one: Any) -> Any:
    """Kiểu thật của một ô: bỏ phần "| None" và những điều kiện kèm theo."""
    kind = one.field_info.annotation
    while options := [option for option in get_args(kind) if option is not type(None)]:
        if UploadFile in options:
            break
        kind = options[0]
    return kind


def addresses(site: Site) -> list[Address]:
    """Mọi địa chỉ mà app trả lời, đọc thẳng từ bảng định tuyến của nó."""
    return [
        Address(method, route.path, route.dependant.body_params)
        for route in _routes(site.app.routes)
        for method in sorted(route.methods)
    ]


def _routes(routes: Sequence[Any]) -> Iterator[APIRoute]:
    for route in routes:
        if inner := getattr(route, "original_router", None):
            yield from _routes(inner.routes)
        elif isinstance(route, APIRoute):
            yield route


def rows(engine: Engine) -> Rows:
    """Toàn bộ database, trừ những cột đổi ngay cả khi chỉ xem."""
    found: Rows = {}
    with engine.connect() as connection:
        for table in metadata.sorted_tables:
            columns = [column for column in table.c if column.name not in RESTLESS]
            if table.name != "guest":
                query = select(*columns).order_by(table.c.seq)
                found[table.name] = [dict(row) for row in connection.execute(query).mappings()]
    return found


def browser(site: Site) -> TestClient:
    return TestClient(
        site.app,
        base_url="https://testserver",
        follow_redirects=False,
        # Lỗi 500 phải hiện ra như người dùng thấy, không phải như một exception trong test.
        raise_server_exceptions=False,
    )


def sign_in(site: Site, email: str) -> TestClient:
    client = browser(site)
    client.post("/login", data={"email": email})
    client.post("/login/code", data={"code": site.mailer.sent[-1][1]})
    return client


def build_world(db: Path) -> World:
    site = build_site(db)
    engine = ENGINES[-1]
    people = {
        "chủ app": sign_in(site, OWNER_EMAIL),
        "An": sign_in(site, AN),
        "Bình": sign_in(site, BINH),
        "khách": browser(site),
    }
    world = World(db, site, engine, people)
    _fill(world, people["An"])
    # Bình cũng có một vấn đề, để những trang cần dữ liệu của chính mình cũng chạy tới cùng.
    people["Bình"].post("/api/problems", json={"title": "Chuyện của Bình"})
    world.remember()
    return world


def _fill(world: World, an: TestClient) -> None:
    def make(path: str, **body: Any) -> str:
        answer = an.post(f"/api{path}", json=body)
        assert answer.status_code == 201, (path, answer.text)
        return str(answer.json()["id"])

    problem = make("/problems", title=f"Hết tiền {MARK}")
    event = make(f"/problems/{problem}/events", what=f"Cháy túi {MARK}", just_before=MARK)
    change = make(
        f"/problems/{problem}/changes",
        action=f"Cất riêng {MARK}",
        level=1,
        review_after_days=14,
    )
    an.put(f"/api/changes/{change}/check-ins/2026-01-01", json={"done": True})
    use = make(f"/problems/{problem}/quick-fixes", used_on="2026-01-01", amount=5)
    first = make(f"/problems/{problem}/map/nodes", name=f"Tiền {MARK}", stock=True)
    second = make(f"/problems/{problem}/map/nodes", name=f"Nợ {MARK}")
    link = make(
        f"/problems/{problem}/map/links", source_id=first, target_id=second, relation="more"
    )
    note = make("/notes", body=f"Chuyện riêng {MARK} #{MARK}", title=f"Nhật ký {MARK}")
    pin = make(f"/map/nodes/{first}/pins", note_id=note)
    seen = str(an.get(f"/api/notes/{note}").json()["updated_at"])
    with world.engine.connect() as connection:
        tables = metadata.tables
        [member] = connection.execute(
            select(tables["member"].c.id).where(tables["member"].c.email == AN)
        ).scalars()
        [session] = connection.execute(
            select(tables["login_session"].c.id).where(tables["login_session"].c.email == AN)
        ).scalars()
    world.ids |= {
        "problem_id": problem,
        "event_id": event,
        "change_id": change,
        "intervention_id": change,
        "use_id": use,
        "node_id": first,
        "source_id": second,
        "target_id": first,
        "other_id": first,
        "link_id": link,
        "note_id": note,
        # Trang sửa ghi chú gửi kèm lần sửa cuối mà nó đã thấy.
        "seen": seen,
        "pin_id": pin,
        "member_id": member,
        "session_id": session,
        "day": "2026-01-01",
        "number": "5",
    }
