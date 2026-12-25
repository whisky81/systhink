"""Đi qua mọi trạng thái của mọi trang, như người đã dùng app vài tuần. Tới đâu test soi ở đó."""

import re
from collections.abc import Callable, Iterator
from datetime import timedelta

from playwright.sync_api import Page

from tests.support import OWNER_EMAIL, Site

ACTION = "Sạc điện thoại ở phòng khách"
OPEN = "(folded) => { folded.open = true; }"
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
        page.locator("input.code").fill("9999999")
        yield "nhập mã"
        # Đủ tám số là trang tự gửi.
        page.locator("input.code").fill("99999999")
        page.get_by_role("alert").first.wait_for()
        yield "mã sai"
        page.locator("input.code").fill(self.site.mailer.sent[-1][1])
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
        self.post(f"{at}/changes", action=ACTION, review_after_days=str(days), **plan)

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
    page = walker.page
    asked = ("/login?lost=1", "/login?away=1")
    for path in ("/khong-co", "/lessons", "/lessons/3", "/simulate", *asked, "/"):
        page.goto(path)
        yield f"khách ở {path}"
    page.goto("/simulate")
    page.locator("[name=spending]").fill("350000000")
    page.locator(".tick", has_text="−").first.wait_for()
    yield "mô phỏng, chi quá tay nên nợ tiền tỷ"
    page.goto("/")
    demo = page.locator("loop-demo button")
    for name in ("uống một ly", "uống hai ly", "thôi uống"):
        demo.first.click()
        yield f"vòng lặp chơi thử, {name}"
    # Gõ chuyện của mình rồi mới đăng nhập: trang đăng nhập nói là đang giữ nó.
    page.locator("#chuyen").fill("Tối nào cũng lướt điện thoại tới khuya rồi sáng dậy không nổi")
    page.locator("#chuyen").press("Enter")
    page.locator("[data-told]").wait_for()
    yield "đăng nhập, đang giữ một chuyện"
    page.evaluate("sessionStorage.clear()")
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
    # Ghi thêm một lần mà chưa nói ngay trước đó có gì.
    walker.post(f"{failed}/again")
    walker.changed("Cuối tuần nào cũng mệt")
    for amount in ("100", "200", "300", "400"):
        today = walker.seen(failed, r'name="used_on" value="([^"]+)"')
        walker.post(f"{failed}/quick-fixes", used_on=today, amount=amount)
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
    # Những lúc chỉ gặp một lần trong đời một vấn đề.
    page.goto(walker.post(f"{failed}/again").partition("#")[0])
    yield "vừa bấm lại xảy ra"
    walker.post(f"{worked}/again")
    page.goto(worked)
    yield "có tác dụng rồi mà nó quay lại"
    walker.post(f"{worked}/changes", action=ACTION, review_after_days="5", one_time="true")
    page.goto(worked)
    yield "việc chỉ làm một lần"
    page.goto(walker.problem("Quên uống nước"))
    walker.post(page.url + "/close")
    page.reload()
    yield "vấn đề đã đóng"
    # Lần soi trước đã mở hết những phần đang gập, nên không bấm để mở nữa.
    page.locator("main details").last.evaluate(OPEN)
    page.locator("[popovertarget=xoa-van-de]").first.click()
    page.locator("#xoa-van-de:popover-open").wait_for()
    yield "hỏi lại trước khi xóa vấn đề"


def maps(walker: Walker) -> Iterator[str]:
    page = walker.page
    at = walker.looked("Cãi nhau vì chuyện nhỏ")
    page.goto(f"{at}/map")
    yield "bản đồ trống"
    walker.post(f"{at}/map/nodes", name="Giờ đi ngủ", stock="true")
    page.goto(f"{at}/map")
    yield "bản đồ một mục"
    node = walker.seen(f"{at}/map", r'name="other_id" value="([^"]+)"')
    tie = {"name": "Lướt điện thoại trên giường", "relation": "less", "other_id": node}
    page.goto(walker.post(f"{at}/map/ties", **tie))
    yield "hỏi chiều ngược lại"
    page.goto(walker.post(f"{at}/map/ties", **tie, outward="true"))
    yield "vừa khép một vòng"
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
    page.locator("#xem-nhanh details").last.evaluate(OPEN)
    page.locator("#xem-nhanh [popovertarget^=xoa-nhanh]").first.click()
    page.locator(".ask:popover-open").wait_for()
    yield "hỏi lại trước khi xóa một mục"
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
    note = page.url.rstrip("/")
    page.goto(f"{note}/edit")
    yield "sửa ghi chú"
    # Cùng ghi chú đó được sửa ở một máy khác trong lúc trang này còn mở.
    walker.site.clock.current += timedelta(minutes=1)
    walker.post(note, title="Độ trễ", body="Sửa ở máy khác")
    page.locator("textarea").fill("Bản sửa ở đây dài hơn một chút")
    page.locator(".bar button").click()
    page.get_by_role("alert").first.wait_for()
    yield "ghi chú vừa được sửa ở nơi khác"
    page.goto("/notes")
    page.locator(".tags a").first.click()
    page.locator(".tags a[aria-current]").first.wait_for()
    yield "lọc theo thẻ"
    page.goto("/notes")
    page.locator("main input[type=search]").fill("zzz")
    page.keyboard.press("Enter")
    page.wait_for_url("**/notes/search")
    yield "tìm không thấy"
    page.locator("main input[type=search]").fill("thoi quen")
    page.keyboard.press("Enter")
    page.locator("mark").first.wait_for()
    yield "tìm thấy, chữ khớp được tô"


def boxes(walker: Walker) -> Iterator[str]:
    """Những thứ chỉ hiện ra khi bấm hoặc gõ."""
    page = walker.page
    page.goto("/notes/new")
    page.locator("textarea").fill("Viết được nửa câu thì tải lại trang")
    page.reload()
    page.locator(".draft").wait_for()
    yield "chữ viết dở"
    page.locator(".draft button").click()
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
    page.locator("#tim-nhanh .found li").first.wait_for()
    yield "tìm nhanh, chưa gõ gì"
    page.locator("#tim-nhanh input").fill("vòng")
    page.locator("#tim-nhanh .found li").first.wait_for()
    yield "tìm nhanh"
    for box in ("ngon-ngu", "mau-sac"):
        page.goto("/")
        page.locator(f"[popovertarget={box}]").click()
        page.locator(f"#{box}:popover-open").wait_for()
        yield f"hộp {box}"
