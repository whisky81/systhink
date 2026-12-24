"""Đi qua mọi trạng thái của mọi trang, như người đã dùng app vài tuần. Tới đâu test soi ở đó."""

import re
from collections.abc import Callable, Iterator

from playwright.sync_api import Page

from tests.support import OWNER_EMAIL, Site

ACTION = "Sạc điện thoại ở phòng khách"
LONG = "Phần sau dài để xem có bị kéo mãi không. " * 12
NOTES = {
    "Độ trễ": "Cần thời gian, xem [[Tồn kho]]. #thói-quen #tiền\n\n- một\n\n|a|b|\n|-|-|\n|1|2|",
    "Tồn kho": "Tiền, sức, niềm tin đều tích từng chút. Xem [[Vòng lặp]]. #tiền",
    "Vòng lặp": "Cái này đẩy cái kia rồi quay về chính nó. [[Độ trễ]] và [[Chưa có]]",
}


class Walker:
    """Một người dùng. Những thứ không cần soi thì gửi thẳng form, cho nhanh."""

    def __init__(self, page: Page, site: Site) -> None:
        self.page, self.site = page, site

    def post(self, path: str, **fields: str) -> str:
        """Trả về địa chỉ trang hiện ra sau khi gửi."""
        answer = self.page.request.post(path, form=dict(fields))
        assert answer.ok, (path, answer.status, answer.text()[:300])
        return answer.url.partition("#")[0]

    def seen(self, path: str, pattern: str) -> str:
        """Tìm một mã trong HTML của trang."""
        found = re.search(pattern, self.page.request.get(path).text())
        assert found, (path, pattern)
        return found[1]

    def sign_in(self, email: str) -> Iterator[str]:
        page = self.page
        page.goto("/login")
        yield "đăng nhập"
        page.locator("#email").fill(email)
        page.locator("#email").press("Enter")
        page.locator("input.code").fill("99999999")
        yield "nhập mã"
        page.keyboard.press("Enter")
        page.get_by_role("alert").first.wait_for()
        yield "mã sai"
        page.locator("input.code").fill(self.site.mailer.sent[-1][1])
        page.keyboard.press("Enter")
        page.locator("a.round.admin").wait_for()

    def problem(self, title: str) -> str:
        self.post("/problems", title=title)
        return "/problems/" + self.seen("/", rf'href="/problems/([^"/]+)">{title}<')

    def looked(self, title: str) -> str:
        """Một vấn đề đã trả lời câu hỏi đầu tiên."""
        at = self.problem(title)
        event = self.seen(at, r"/events/([^\"/]+)")
        self.post(f"{at}/events/{event}", just_before="Vừa đi ăn với bạn về", what="")
        return at

    def changed(self, title: str, days: int = 1) -> str:
        """Một vấn đề đang thử một thay đổi."""
        at = self.looked(title)
        self.change(at, days)
        return at

    def change(self, at: str, days: int = 1) -> None:
        plan = {
            "when": "Lúc 10 giờ tối",
            "easier": "Để sẵn dây sạc",
            "slack": "Hôm nào về muộn thì thôi",
        }
        self.post(f"{at}/changes", action=ACTION, level="1", review_after_days=str(days), **plan)

    def judge(self, at: str, outcome: str) -> None:
        change = self.seen(at, r"/changes/([^\"/]+)/review")
        self.post(
            f"{at}/changes/{change}/review", outcome=outcome, learned="Xa điện thoại là ngủ được"
        )


def everything(visit: Callable[..., Page], site: Site) -> Iterator[tuple[str, Page]]:
    """visit mở một trình duyệt mới. Trang đang mở được trả ra cùng tên của trạng thái."""
    page = visit()
    walker = Walker(page, site)
    for part in (guest, empty, problems, maps, notes, boxes):
        for name in part(walker):
            yield name, page
    owner = Walker(visit(), site)
    for _ in owner.sign_in(OWNER_EMAIL):
        pass
    owner.page.goto("/admin")
    yield "trang admin", owner.page
    foreign = visit(foreign=True)
    foreign.goto("/")
    foreign.locator(".offer").wait_for()
    yield "mời đổi ngôn ngữ", foreign


def guest(walker: Walker) -> Iterator[str]:
    for path in ("/", "/khong-co", "/lessons", "/lessons/3", "/simulate"):
        walker.page.goto(path)
        yield f"khách ở {path}"
    yield from walker.sign_in("ban@example.com")


def empty(walker: Walker) -> Iterator[str]:
    for path in (
        "/",
        "/systems",
        "/notes",
        "/notes/graph",
        "/notes/new",
        "/data",
        "/account",
        "/contact",
    ):
        walker.page.goto(path)
        yield f"chưa có gì ở {path}"


def problems(walker: Walker) -> Iterator[str]:
    page, clock = walker.page, walker.site.clock
    page.goto("/")
    page.locator("#title").fill("   ")
    page.locator(".capture button").click()
    page.get_by_role("alert").first.wait_for()
    yield "gửi ô trống"
    walker.problem("Hết tiền trước kỳ lương")
    page.goto("/")
    yield "một vấn đề"
    walker.looked("Tối nào cũng ngủ muộn")
    walker.changed("Hay cáu với em", days=14)
    worked, failed = walker.changed("Bỏ tập giữa chừng"), walker.changed("Trả lời thư quá muộn")
    clock.skip(1)
    walker.judge(worked, "worked")
    walker.judge(failed, "failed")
    walker.change(failed)
    clock.skip(1)
    walker.judge(failed, "failed")
    walker.changed("Cuối tuần nào cũng mệt")
    for amount in ("100", "200", "300", "400"):
        today = walker.seen(failed, r'name="used_on" value="([^"]+)"')
        walker.post(f"{failed}/quick-fixes", used_on=today, amount=amount)
    walker.post(walker.problem("Quên uống nước") + "/close")
    clock.skip(1)
    walker.post("/example")
    page.goto("/")
    yield "nhiều vấn đề"
    for link in page.locator(".problem h3 a").evaluate_all(
        "(all) => all.map((one) => [one.textContent, one.pathname])"
    ):
        page.goto(link[1])
        yield f"vấn đề “{link[0]}”"
    page.goto(f"{failed}?change=now")
    yield "chọn thay đổi ngay"


def maps(walker: Walker) -> Iterator[str]:
    page = walker.page
    at = walker.looked("Cãi nhau vì chuyện nhỏ")
    page.goto(f"{at}/map")
    yield "bản đồ trống"
    walker.post(f"{at}/map/nodes", name="Giờ đi ngủ", stock="true")
    page.goto(f"{at}/map")
    yield "bản đồ một mục"
    at = walker.looked("Nhà lúc nào cũng bừa")
    page.goto(f"{at}/map")
    walker.post(f"{at}/map/sample", key=page.locator("select[name=key]").input_value())
    for place in ("map", "map?loop=0"):
        page.goto(f"{at}/{place}")
        yield f"bản đồ mẫu, {place}"
    node = walker.seen(f"{at}/map", r"\?node=([^\"&#]+)")
    walker.post(f"{at}/map/nodes/{node}/notes", body="Tuần nào về muộn cũng ăn ngoài")
    page.goto(f"{at}/map?node={node}")
    yield "một mục của bản đồ"
    page.goto(f"{at}/map")
    page.locator(".node").first.click()
    page.locator("#xem-nhanh[open] h2").wait_for()
    yield "xem nhanh một mục"
    page.goto("/systems")
    yield "mọi hệ thống"


def notes(walker: Walker) -> Iterator[str]:
    page = walker.page
    for number in range(24):
        title = "" if number % 3 else f"Ghi chú số {number} về thói quen và tiền bạc của cả nhà"
        lesson = str(number % 17 + 1)
        walker.post("/notes", title=title, body=f"Dòng {number}, [[Độ trễ]]. {LONG}", lesson=lesson)
    for title, body in NOTES.items():
        walker.post("/notes", title=title, body=body)
    for path in ("/notes", "/notes?page=2", "/notes/graph", "/lessons/5", "/data"):
        page.goto(path)
        yield f"nhiều ghi chú ở {path}"
    page.goto("/notes")
    page.locator(".note h3 a", has_text="Độ trễ").first.click()
    page.locator("#xem-nhanh[open] h2").wait_for()
    yield "xem nhanh một ghi chú"
    page.locator("#xem-nhanh a.button").first.click()
    page.locator("h1").wait_for()
    yield "trang của một ghi chú"
    page.goto(page.url.rstrip("/") + "/edit")
    yield "sửa ghi chú"
    page.goto("/notes")
    page.locator(".tags a").first.click()
    page.locator(".tags a[aria-current]").first.wait_for()
    yield "lọc theo thẻ"
    page.goto("/notes")
    page.locator("main input[type=search]").fill("zzz")
    page.keyboard.press("Enter")
    page.wait_for_url("**/notes/search")
    yield "tìm không thấy"


def boxes(walker: Walker) -> Iterator[str]:
    """Những hộp chỉ hiện ra khi bấm hoặc gõ."""
    page = walker.page
    page.goto("/notes")
    page.locator("textarea[data-wiki]").click()
    page.keyboard.type("Hôm nay lại thấy độ trễ ở [[")
    page.locator(".names button").first.wait_for()
    yield "gợi ý ghi chú để nối"
    page.goto("/notes")
    page.locator(".note .acts button").first.click()
    page.locator(".ask:popover-open").wait_for()
    yield "hỏi lại trước khi xóa"
    page.goto("/")
    page.locator("[data-find]").first.click()
    page.locator("#tim-nhanh input").fill("vòng")
    page.locator("#tim-nhanh .found li").first.wait_for()
    yield "tìm nhanh"
    for box in ("ngon-ngu", "mau-sac"):
        page.goto("/")
        page.locator(f"[popovertarget={box}]").click()
        page.locator(f"#{box}:popover-open").wait_for()
        yield f"hộp {box}"
