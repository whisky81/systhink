"""Bản chạy trên máy chủ: Caddy, HTTPS, đăng nhập, sao lưu, rồi khôi phục trên máy sạch.

Mỗi "máy" là một Docker Compose project riêng, với volume riêng còn trống.
"""

import os
import ssl
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx2

from systhink.services.access import MAX_FAILURES, hash_password

ROOT = Path(__file__).parents[2]
PASSWORD = "nước chảy đá mòn"
SETTINGS = {
    "COMPOSE_FILE": "compose.yaml:compose.cloud.yaml",
    # Với tên localhost, Caddy tự ký chứng chỉ thay vì xin Let's Encrypt.
    "SYSTHINK_DOMAIN": "localhost",
    "SYSTHINK_PASSWORD_HASH": hash_password(PASSWORD, b"e2e"),
    # Cổng 0: Docker tự chọn cổng trống.
    "HTTP_PORT": "127.0.0.1:0",
    "HTTPS_PORT": "127.0.0.1:0",
}


class Machine:
    def __init__(self, name: str) -> None:
        self.name = name

    def compose(self, *arguments: str) -> str:
        result = subprocess.run(  # noqa: S603
            ["docker", "compose", "-p", self.name, *arguments],  # noqa: S607
            cwd=ROOT,
            env=os.environ | SETTINGS,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        return result.stdout.strip()

    def tool(self, *arguments: str) -> str:
        return self.compose("exec", "-T", "backup", "python", "-m", "systhink.tools", *arguments)

    def port(self, inside: int) -> str:
        return self.compose("port", "web", str(inside)).rpartition(":")[2]

    def visitor(self) -> httpx2.Client:
        certificate = self.compose(
            "exec", "-T", "web", "cat", "/data/caddy/pki/authorities/local/root.crt"
        )
        return httpx2.Client(
            base_url=f"https://localhost:{self.port(443)}",
            verify=ssl.create_default_context(cadata=certificate),
            trust_env=False,
        )


@contextmanager
def machine(name: str) -> Iterator[Machine]:
    box = Machine(f"systhink-{name}-{os.getpid()}")
    try:
        # --wait đợi mọi healthcheck xanh, kể cả "đã có bản sao lưu mới".
        box.compose("up", "-d", "--no-build", "--wait", "--wait-timeout", "90")
        yield box
    finally:
        box.compose("down", "-v", "-t", "2")


def test_restore_on_a_clean_machine(tmp_path: Path) -> None:
    with machine("cu") as old:
        plain = httpx2.get(f"http://localhost:{old.port(80)}/", trust_env=False)
        assert plain.status_code == 308
        assert plain.headers["location"].startswith("https://")
        # App chỉ nhận khách qua Caddy, không mở cổng riêng nào ra ngoài.
        inspect = ["docker", "inspect", "-f", "{{json .HostConfig.PortBindings}}"]
        bindings = subprocess.check_output([*inspect, old.compose("ps", "-q", "app")], text=True)  # noqa: S603
        assert bindings.strip() == "{}"

        with old.visitor() as visitor:
            assert visitor.get("/").headers["location"] == "/login"
            assert visitor.post("/login", data={"password": PASSWORD}).status_code == 303
            assert visitor.post("/problems", data={"title": "Mang sang máy mới"}).status_code == 303
            exported = visitor.get("/data/systhink.json").text
        backup = old.tool("backup")
        old.compose("cp", f"backup:{backup}", str(tmp_path / "backup.db"))

    with machine("moi") as new, new.visitor() as visitor:
        new.compose("cp", str(tmp_path / "backup.db"), "backup:/backups/backup.db")
        new.tool("restore", "/backups/backup.db")
        visitor.post("/login", data={"password": PASSWORD})
        assert "Mang sang máy mới" in visitor.get("/").text
        assert visitor.get("/data/systhink.json").text == exported

        # Tự khai địa chỉ khác nhau cũng không thoát được giới hạn số lần đoán.
        guesses = [
            visitor.post(
                "/login", data={"password": "sai"}, headers={"x-forwarded-for": f"10.0.0.{n}"}
            ).status_code
            for n in range(MAX_FAILURES + 1)
        ]
        assert guesses == [401] * MAX_FAILURES + [429]
