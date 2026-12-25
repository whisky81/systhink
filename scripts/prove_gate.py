"""Chứng minh gate bắt được lỗi: cấy từng lỗi vào một bản sao rồi đòi đúng lớp đó phải đỏ.

Một gate luôn xanh trông giống hệt một gate tốt. File này phân biệt hai trường hợp đó.
    python scripts/prove_gate.py              mọi lỗi
    python scripts/prove_gate.py --no-e2e     bỏ qua lỗi cần Docker
    python scripts/prove_gate.py --shard 1/3  một phần ba số lỗi, để CI chia ra nhiều máy
    python scripts/prove_gate.py --anchors    chỉ kiểm rằng vẫn còn đủ chỗ để cấy
"""

import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).parent.parent
SRC = "src/systhink"
IGNORED = shutil.ignore_patterns(".git", ".venv", "data", "mutants", "*_cache", "__pycache__")


@dataclass(frozen=True)
class Fault:
    name: str
    layer: str
    file: str
    old: str
    new: str
    # Chữ phải có trong kết quả, để chắc lớp đó đỏ vì đúng lý do.
    evidence: str


FAULTS = [
    Fault(
        "sai kiểu dữ liệu",
        "static",
        f"{SRC}/domain/text.py",
        "    return title\n",
        "    return len(title)\n",
        "Incompatible return value type",
    ),
    Fault(
        "lõi import database",
        "static",
        f"{SRC}/domain/problem.py",
        "from datetime import datetime\n",
        "from datetime import datetime\n\nimport sqlalchemy  # noqa: F401\n",
        "BROKEN",
    ),
    Fault(
        "lệch một ở giới hạn độ dài",
        "unit",
        f"{SRC}/domain/text.py",
        "len(title) > MAX",
        "len(title) >= MAX",
        "test_clean_title_length_boundary",
    ),
    Fault(
        "mô phỏng làm rơi tiền",
        "unit",
        f"{SRC}/domain/simulation.py",
        "spendable += income - transfer - spending - extra",
        "spendable += income - transfer - spending - extra - (month > 100)",
        "test_without_drift_or_interest_money_is_conserved",
    ),
    Fault(
        "xóa nhầm bản sao lưu mới nhất",
        "unit",
        f"{SRC}/domain/retention.py",
        "list(days.values())[:DAYS], *list(months.values())[:MONTHS]",
        "list(days.values())[1:DAYS], *list(months.values())[1:MONTHS]",
        "test_newest_survives_and_nothing_is_invented",
    ),
    Fault(
        "một trang mở được khi chưa đăng nhập",
        "integration",
        f"{SRC}/web/login.py",
        "or path.startswith(OPEN_FOLDER)",
        'or path.startswith((OPEN_FOLDER, "/data"))',
        "test_every_address_is_locked_unless_listed",
    ),
    Fault(
        "đọc được danh sách của người khác",
        "integration",
        f"{SRC}/adapters/database.py",
        'chosen.where(table.c.user_id == bindparam("user_id"))',
        "chosen",
        "test_nobody_can_reach_the_data_of_another",
    ),
    Fault(
        "mở được một mục của người khác khi biết mã",
        "integration",
        f"{SRC}/adapters/database.py",
        "return table.c.user_id == self._user(), table.c.id == entity_id",
        "return (table.c.id == entity_id,)",
        "test_nobody_can_reach_the_data_of_another",
    ),
    Fault(
        "người thường thêm được người",
        "integration",
        f"{SRC}/services/access.py",
        "    if not actor.is_owner:",
        "    if not actor.user_id:",
        "test_only_the_owner_manages_people",
    ),
    Fault(
        "đếm cả người đã đóng app",
        "integration",
        f"{SRC}/services/access.py",
        "if s.seen_at and now - s.seen_at < ONLINE]",
        "if s.seen_at]",
        "test_who_is_here_right_now",
    ),
    Fault(
        "để lộ địa chỉ của chủ app",
        "integration",
        f"{SRC}/web/templates/contact.html",
        '<h1>{{ _("Nhắn admin") }}</h1>',
        '<h1>{{ _("Nhắn admin") }}</h1>chu@example.com',
        "test_people_can_write_to_the_owner",
    ),
    Fault(
        "một người chiếm hết chỗ lưu",
        "integration",
        f"{SRC}/adapters/database.py",
        "mine.check_room()",
        "pass",
        "test_one_person_cannot_fill_the_disk",
    ),
    Fault(
        "xóa tài khoản mà xóa cả dữ liệu của người khác",
        "integration",
        f"{SRC}/adapters/database.py",
        "self._connection.execute(delete(table).where(table.c.user_id == self._user_id))",
        "self._connection.execute(delete(table))",
        "test_leaving_takes_everything_and_nothing_of_others",
    ),
    Fault(
        "trang quản trị không tự cập nhật",
        "e2e",
        f"{SRC}/web/static/presence.js",
        "setInterval(refresh, REFRESH);",
        "",
        "test_the_dashboard_follows_who_is_here",
    ),
    Fault(
        "khách được xem như chủ app",
        "integration",
        f"{SRC}/web/app.py",
        """and not back_home):
                    return await call_next(request)""",
        """and not back_home):
                    with acting_as(OWNER):
                        return await call_next(request)""",
        "test_a_visitor_sees_nothing_of_anyone",
    ),
    Fault(
        "khách giả làm đầy database",
        "integration",
        f"{SRC}/services/access.py",
        "len(here) < MAX_GUESTS",
        "len(here) >= 0",
        "test_fake_visitors_cannot_fill_the_database",
    ),
    Fault(
        "đăng nhập xong bị đưa sang trang khác",
        "integration",
        f"{SRC}/web/login.py",
        'return raw if raw in map(str, LESSONS) else ""',
        "return raw",
        "test_nobody_can_choose_where_a_sign_in_leads",
    ),
    Fault(
        "chạm vào đảo mà không xem được mục",
        "e2e",
        f"{SRC}/web/static/3d/map.js",
        "if (tapped >= 0 && links[tapped].href) links[tapped].click();",
        "",
        "test_tap_an_island_to_see_the_item",
    ),
    Fault(
        "chạm vào sao mà không đọc được ghi chú",
        "e2e",
        f"{SRC}/web/static/sky.js",
        "star?.name.click();",
        "",
        "test_tap_a_star_to_read_it",
    ),
    Fault(
        "bầu trời đông thì ghi chú vừa viết mất tên trước tiên",
        "e2e",
        f"{SRC}/web/static/sky.js",
        "|| b.seed - a.seed",
        "|| a.seed - b.seed",
        "test_in_a_crowded_sky_the_newest_note_keeps_its_name",
    ),
    Fault(
        "đảo ở trang đầu lớn lên thì bị cắt mất đáy",
        "e2e",
        f"{SRC}/web/static/3d/map.js",
        "? -2.7 : -2.1",
        "? -2.1 : -2.1",
        "test_the_growing_islands_stay_in_the_frame",
    ),
    Fault(
        "chữ trong hình co nhỏ tới mức khó đọc",
        "screens:vi",
        f"{SRC}/web/static/app.css",
        ".demo .box { font-size: 1.4rem; }",
        "",
        "chữ nhỏ quá",
    ),
    Fault(
        "nhãn số tiền âm cụt mất dấu trừ",
        "screens:vi",
        f"{SRC}/web/static/app.css",
        "margin-inline: -1.1rem; padding-inline: 1.1rem; }",
        "}",
        "pixel trong div.plot: −",
    ),
    Fault(
        "câu trả lời tới muộn đè lên trang vừa mở",
        "e2e",
        f"{SRC}/web/templates/base.html",
        '<body hx-boost="true" hx-sync="body:replace">',
        '<body hx-boost="true">',
        "test_a_late_answer_does_not_undo_the_next_click",
    ),
    Fault(
        "xóa vấn đề mất luôn ghi chú",
        "fuzz:sequences",
        f"{SRC}/services/journal.py",
        "tx.replace(replace(note, problem_id=None, intervention_id=None))",
        "tx.remove(note)",
        "xóa vấn đề mất ghi chú",
    ),
    Fault(
        "gõ lại tên cũ mà ra một mục mới",
        "integration",
        f"{SRC}/services/maps.py",
        "node = known.get(wanted.casefold())",
        "node = known.get(wanted)",
        "test_naming_an_item_again_closes_the_loop",
    ),
    Fault(
        "chữ trong hình bài học tràn ra ngoài",
        "e2e",
        f"{SRC}/web/templates/lessons/8.html",
        '<text data-p="total" x="180"',
        '<text data-p="total" x="60"',
        "test_words_stay_inside_their_pictures",
    ),
    Fault(
        "bỏ qua chế độ chờ duyệt",
        "integration",
        f"{SRC}/services/access.py",
        "standing = Standing.ACTIVE if mode is SignUp.OPEN else Standing.WAITING",
        "standing = Standing.ACTIVE",
        "test_a_newcomer_waits_for_the_owner",
    ),
    Fault(
        "trang quản trị kéo nội dung của người khác về",
        "integration",
        f"{SRC}/adapters/database.py",
        '_characters(table).label("size")',
        'func.max(table.c[-1]).label("size")',
        "test_the_dashboard_never_reads_what_people_wrote",
    ),
    Fault(
        "đổi tên mà bỏ quên liên kết",
        "integration",
        f"{SRC}/services/journal.py",
        "if other.id != note_id and moved != other.body:",
        "if other.id == note_id and moved != other.body:",
        "test_names_are_unique_and_renaming_moves_links",
    ),
    Fault(
        "liên kết trong mã nguồn cũng bị tính",
        "unit",
        f"{SRC}/domain/wiki.py",
        "LINK.finditer(without_code(body)))",
        "LINK.finditer(body))",
        "test_links",
    ),
    Fault(
        "tên thẻ lọt vào địa chỉ trang",
        "integration",
        f"{SRC}/web/markdown.py",
        "code_of(match[1].strip('/-'))",
        "match[1].strip('/-')",
        "test_what_people_write_never_reaches_an_address",
    ),
    Fault(
        "tin độ dài khách tự khai",
        "integration",
        f"{SRC}/web/limits.py",
        'if b"transfer-encoding" in headers:',
        'if b"transfer-encoding" in headers and declared == b"0":',
        "test_huge_requests_are_refused_before_anyone_reads_them",
    ),
    Fault(
        "tin kích thước ghi trong file zip",
        "integration",
        f"{SRC}/web/vault.py",
        "if size > MAX_UNPACKED or",
        "if size < 0 or",
        "test_bad_files_are_refused_whole",
    ),
    Fault(
        "bấm vào gợi ý mà không nối được",
        "e2e",
        f"{SRC}/web/static/writer.js",
        "if (title) connect(areaOf(title), title.dataset.title);",
        "if (title) title.blur();",
        "test_link_two_notes",
    ),
    Fault(
        "đăng xuất mà phiên vẫn sống",
        "integration",
        f"{SRC}/services/access.py",
        "if found is not None and found.person_id == person.user_id:",
        "if found is not None and found.person_id != person.user_id:",
        "test_signing_out_ends_the_session_itself",
    ),
    Fault(
        "người lạ dùng hết lượt gửi thư",
        "integration",
        f"{SRC}/services/access.py",
        "        or len(strangers) >= MAX_STRANGERS_A_DAY\n",
        "",
        "test_strangers_cannot_use_up_the_mail_of_members",
    ),
    Fault(
        "tin địa chỉ mạng do khách tự khai",
        "integration",
        f"{SRC}/web/login.py",
        'request.headers.get(ip_header, "") if ip_header else direct',
        'request.headers.get("x-real-ip", direct)',
        "test_who_is_asking",
    ),
    Fault(
        "cột số quá nhỏ trên Postgres",
        "postgres",
        "migrations/versions/0004_many_users.py",
        "sa.BigInteger()",
        "sa.Integer()",
        "NumericValueOutOfRange",
    ),
    Fault(
        "khôi phục cả bản sao lưu hỏng",
        "integration",
        f"{SRC}/adapters/backup.py",
        '    if problems != ["ok"] or broken_links or version is None:',
        "    if version is None:",
        "test_check_finds_broken_links",
    ),
    Fault(
        "máy chủ từ chối tên miền của chính nó",
        "e2e",
        "compose.cloud.yaml",
        "127.0.0.1,${SYSTHINK_DOMAIN:?chưa đặt trong .env}",
        "127.0.0.1",
        "test_restore_on_a_clean_machine",
    ),
    Fault(
        "quên đổi chữ đ",
        "unit",
        f"{SRC}/domain/text.py",
        'base.replace("đ", "d")',
        "base",
        "test_fold",
    ),
    Fault(
        # Hypothesis tự lấy hằng số trong code làm đầu vào, nên hằng số ở đây phải là chuỗi ghép.
        "nhánh không có test",
        "unit",
        f"{SRC}/domain/text.py",
        "    return title\n",
        '    if title == "a" + "bc" * 9:\n        return "y"\n    return title\n',
        "Required test coverage of 100% not reached",
    ),
    Fault(
        "sai thứ tự danh sách",
        "integration",
        f"{SRC}/adapters/database.py",
        "order_by(whole.c.place, whole.c.seq)",
        "order_by(whole.c.place, whole.c.seq.desc())",
        "test_list_is_newest_first",
    ),
    Fault(
        "sửa bảng mà quên migration",
        "integration",
        f"{SRC}/adapters/database.py",
        '        Column("title", String(200), nullable=False),\n',
        '        Column("title", String(200), nullable=False),\n'
        '        Column("extra", String(9)),\n',
        "test_models_match_migrations",
    ),
    Fault(
        "mã lỗi không có trong mô tả API",
        "fuzz:requests",
        f"{SRC}/web/api.py",
        '            404: {"description": "Không tìm thấy"},\n',
        "",
        "Undocumented status code",
    ),
    Fault(
        "hai yêu cầu cùng lúc lách được giới hạn",
        "integration",
        f"{SRC}/adapters/database.py",
        '"BEGIN IMMEDIATE"',
        '"BEGIN"',
        "test_the_second_request_waits_for_the_first",
    ),
    Fault(
        "một trang hỏi database nhiều lần",
        "integration",
        f"{SRC}/adapters/database.py",
        "        if seen is None:\n",
        "        if seen is None or seen is not None:\n",
        "test_every_page_asks_the_database_twice_at_most",
    ),
    Fault(
        "đọc xong rồi mới ghi mà vẫn hiện dữ liệu cũ",
        "integration",
        f"{SRC}/adapters/database.py",
        "(_seen.get() or {}).pop(user_id, None)",
        "pass",
        "test_a_page_never_shows_what_it_read_before_a_change",
    ),
    Fault(
        "database ngủ dậy thì trang đầu tiên hỏng",
        "integration",
        f"{SRC}/adapters/database.py",
        "        if not error.connection_invalidated:\n",
        "        if error is not None:\n",
        "test_a_connection_that_died_overnight_is_not_an_error",
    ),
    Fault(
        "mỗi câu đọc trên Postgres kèm một BEGIN và một COMMIT",
        "postgres",
        f"{SRC}/adapters/database.py",
        'engine.execution_options(isolation_level="AUTOCOMMIT")',
        "engine.execution_options()",
        "test_every_page_asks_the_database_twice_at_most",
    ),
    Fault(
        "nhập lại bị mất dữ liệu",
        "fuzz:sequences",
        f"{SRC}/services/journal.py",
        "                snapshot.quick_fix_uses,\n",
        "",
        "nhập lại không ra đúng dữ liệu cũ",
    ),
    Fault(
        "file nhập trỏ tới vấn đề không có",
        "fuzz:import",
        f"{SRC}/domain/snapshot.py",
        "        *snapshot.events,\n        *snapshot.interventions,\n",
        "        *snapshot.interventions,\n",
        "lọt sự kiện mồ côi",
    ),
    Fault(
        "ghi chú tạo được liên kết chạy script",
        "fuzz:markdown",
        f"{SRC}/web/markdown.py",
        'url_schemes={"http", "https", "mailto"},',
        'url_schemes={"http", "https", "mailto", "sms"},',
        "liên kết nguy hiểm",
    ),
    Fault(
        "tên còn thừa khoảng trắng",
        "fuzz:text",
        f"{SRC}/domain/text.py",
        '" ".join(visible.split())',
        "raw",
        "clean_title trả về tên không hợp lệ",
    ),
    Fault(
        "form trỏ sai chỗ trên trang",
        "e2e",
        f"{SRC}/web/templates/home.html",
        '<form class="card capture" method="post" action="/problems">',
        '<form class="card capture" method="post" action="/notes">',
        "test_record_a_problem",
    ),
    Fault(
        "nhầm loại vòng lặp",
        "unit",
        f"{SRC}/domain/causal.py",
        "if opposite % 2 else",
        "if opposite else",
        "test_two_opposites_reinforce",
    ),
    Fault(
        "tính dòng tiền chảy là tác động",
        "unit",
        f"{SRC}/domain/system_map.py",
        "Relation.LESS: Effect.OPPOSITE}",
        "Relation.LESS: Effect.OPPOSITE, Relation.FLOW: Effect.SAME}",
        "test_flow_is_not_an_influence",
    ),
    Fault(
        "các mục trên bản đồ đè lên nhau",
        "unit",
        f"{SRC}/domain/layout.py",
        "(2 * sin(pi / count))",
        "(3 * sin(pi / count))",
        "test_everything_is_drawn_and_nothing_overlaps",
    ),
    Fault(
        "xóa mục mà để lại mũi tên",
        "fuzz:sequences",
        f"{SRC}/services/maps.py",
        "if node_id in {link.source_id, link.target_id}:",
        "if node_id == link.source_id:",
        "TestDrawing",
    ),
    Fault(
        "bản 3D vẽ thiếu một hòn đảo",
        "e2e",
        f"{SRC}/web/static/3d/map.js",
        "const islands = data.nodes.map(",
        "const islands = data.nodes.slice(1).map(",
        "test_3d_shows_the_same_map",
    ),
    Fault(
        "chấm sớm một ngày",
        "unit",
        f"{SRC}/domain/intervention.py",
        "if today < intervention.review_on and",
        "if (intervention.review_on - today).days > 1 and",
        "test_review_waits_for_the_delay",
    ),
    Fault(
        "lách được luật lên cấp",
        "fuzz:sequences",
        f"{SRC}/domain/intervention.py",
        "if new.level < advice.minimum:",
        "if new.level < advice.minimum and new.level is not Level.RULE:",
        "luật để lọt một thay đổi không hợp lệ",
    ),
    Fault(
        "thiếu một câu dịch",
        "static",
        f"{SRC}/words/de.json",
        ' "Bài học": "Lektionen",\n',
        "",
        "de: thiếu “Bài học”",
    ),
    Fault(
        "chữ viết thẳng vào trang, không qua hàm dịch",
        "static",
        f"{SRC}/web/templates/systems.html",
        '<h1>{{ _("Hệ thống") }}</h1>',
        "<h1>Hệ thống</h1>",
        "chưa đi qua hàm dịch",
    ),
    Fault(
        "trình duyệt thắng vị trí",
        "unit",
        f"{SRC}/domain/language.py",
        "here = next((code for code in wanted if code in spoken), usual)",
        "here = wanted[0] if wanted else usual",
        "test_country_first_then_browser",
    ),
    Fault(
        "đổi ngôn ngữ rồi bị đưa sang trang khác",
        "integration",
        f"{SRC}/web/respond.py",
        'if OWN_PAGE.fullmatch(place) else ""',
        "",
        "test_changing_language_never_leads_to_another_site",
    ),
    Fault(
        "tin mã nước do khách tự ghi",
        "integration",
        f"{SRC}/web/language.py",
        'headers.get(self.country_header, "") if self.country_header else ""',
        'headers.get("x-vercel-ip-country", "")',
        "test_the_country_header_counts_only_where_it_can_be_trusted",
    ),
    Fault(
        "bản dịch dài đẩy trang rộng quá màn hình",
        "screens:de",
        f"{SRC}/web/static/app.css",
        "line-height: 1.4; text-align: center; text-wrap: balance;",
        "line-height: 1.4; text-align: center; white-space: nowrap;",
        "test_every_screen_looks_right",
    ),
    Fault(
        "xóa một ghi chú thì bị đưa đi chỗ khác",
        "integration",
        f"{SRC}/web/notebook.py",
        'go(here if here and note_id not in here else "/notes")',
        'go("/notes")',
        "test_deleting_leaves_you_where_you_were",
    ),
    Fault(
        "xóa ghi chú cuối cùng của một trang thì thấy trang trống",
        "integration",
        f"{SRC}/services/notebook.py",
        "whole.pages))",
        "whole.pages + 1))",
        "test_long_lists_are_split_into_pages",
    ),
    Fault(
        "trang nháy lên màu cũ trước khi hiện màu người dùng chọn",
        "e2e",
        f"{SRC}/web/templates/base.html",
        '<script src="{{ STATIC }}/theme.js"></script>',
        '<script src="{{ STATIC }}/theme.js" type="module"></script>',
        "test_colours_are_there_from_the_first_moment",
    ),
    Fault(
        "danh sách ghi chú để nối nằm lệch khỏi chỗ đang gõ",
        "e2e",
        f"{SRC}/web/static/writer.js",
        "const y = line + mark.offsetHeight + 4",
        "const y = 4",
        "test_the_list_opens_right_where_you_type",
    ),
    Fault(
        "chuyển database mà đánh rơi dữ liệu",
        "integration",
        f"{SRC}/adapters/moving.py",
        "if old != new:",
        "if new is not None and old != new:",
        "test_a_copy_that_differs_is_undone",
    ),
    Fault(
        "chuyển database xong thì không viết thêm được",
        "postgres",
        f"{SRC}/adapters/moving.py",
        "func.setval(last, *used.c)",
        "func.setval(last, 1, False)",
        "test_people_go_on_as_if_nothing_happened",
    ),
    Fault(
        "chữ khó đọc khi người dùng tự chọn màu",
        "screens:colours",
        f"{SRC}/web/static/theme.js",
        "[page, card], 4.6)",
        "[page, card], 3)",
        "test_every_screen_looks_right",
    ),
    Fault(
        "in nguyên văn chữ người dùng gõ",
        "security:rules",
        f"{SRC}/web/templates/problem.html",
        "<h1>{{ p.title }}</h1>",
        "<h1>{{ p.title | safe }}</h1>",
        "nói HTML nào là an toàn",
    ),
    Fault(
        "action không ghim theo mã commit",
        "security:rules",
        ".github/workflows/nightly.yml",
        "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1",
        "actions/checkout@v7",
        "Action phải ghim bằng mã commit",
    ),
    Fault(
        "người lạ đặt tên nhánh để chạy lệnh trên máy CI",
        "security:rules",
        ".github/workflows/gate.yml",
        'echo "layer=$LAYERS prove=$PROVE"',
        'echo "${{ github.head_ref }}: layer=$LAYERS prove=$PROVE"',
        "template-injection",
    ),
    Fault(
        "chép mật khẩu database vào hướng dẫn",
        "security:rules",
        "docs/vercel.md",
        "# Đưa lên Vercel\n",
        # Viết rời, để bản gốc của file này không bị chính quy tắc đó bắt.
        "# Đưa lên Vercel\n\npostgresql://chu:" + "h7Gk2pQ@ep-x.neon.tech/db\n",
        "Khóa và mật khẩu chỉ nằm trong biến môi trường",
    ),
    Fault(
        "trang báo lỗi thiếu header bảo vệ",
        "security:tests",
        f"{SRC}/web/shield.py",
        "headers.update(self.headers)",
        'headers.update(self.headers if message["status"] < 500 else {})',
        "test_a_broken_app_apologizes_and_tells_nothing",
    ),
    Fault(
        "tin một Origin không đọc được",
        "security:tests",
        f"{SRC}/web/app.py",
        "    except ValueError:\n        return True\n",
        "    except ValueError:\n        return False\n",
        "test_forms_on_other_sites_do_nothing",
    ),
    Fault(
        "đường tới database không mã hóa",
        "security:tests",
        f"{SRC}/adapters/database.py",
        "if address.host not in THIS_MACHINE and",
        "if address.host in THIS_MACHINE and",
        "test_the_road_to_the_database_is_encrypted",
    ),
    Fault(
        "có người dò mã mà không ai hay",
        "integration",
        f"{SRC}/services/access.py",
        "if wrong < MANY_WRONG_CODES or told:",
        "if wrong < MANY_WRONG_CODES * 99 or told:",
        "test_the_owner_hears_about_guessing_once_a_day",
    ),
    Fault(
        "chuyển người dùng tới địa chỉ do kẻ khác viết",
        "codeql",
        f"{SRC}/web/respond.py",
        'return RedirectResponse("/" + rest, status_code=303)',
        "return RedirectResponse(place, status_code=303)",
        "py/url-redirection",
    ),
    Fault(
        "chuyện đã quay lại mà vẫn báo là có tác dụng",
        "unit",
        f"{SRC}/domain/guide.py",
        "last_seen > last.review_on",
        "last_seen < last.started_on",
        "test_when_it_comes_back_the_search_goes_on",
    ),
    Fault(
        "đang gõ mà bấm Enter thì bị xóa",
        "integration",
        f"{SRC}/web/templates/_item.html",
        '<div class="row save">\n',
        '<div class="row save">\n      <button formaction="{{ at }}/delete">x</button>\n',
        "test_enter_never_deletes",
    ),
    Fault(
        "tải lại sau khi bị báo lỗi thì gặp trang cụt",
        "security:tests",
        f"{SRC}/web/app.py",
        "return go(_page_above(request))",
        "return await http_exception_handler(request, error)",
        "test_reloading_the_address_of_a_form_is_never_a_dead_end",
    ),
    Fault(
        "chuyển trang bằng tên miền lấy từ request",
        "security:tests",
        f"{SRC}/web/app.py",
        "redirect_slashes=False",
        "redirect_slashes=True",
        "test_strange_addresses_never_break_a_page",
    ),
    Fault(
        "bấm đúp thì ghi hai lần",
        "e2e",
        f"{SRC}/web/static/steady.js",
        "    event.preventDefault();\n    event.stopPropagation();\n",
        "",
        "test_a_double_click_writes_once",
    ),
    Fault(
        "tên trong cảnh 3D chạy được script",
        "e2e",
        f"{SRC}/web/static/3d/map.js",
        "  element.textContent = text;\n",
        "  element.innerHTML = text;\n",
        "test_harmful_text_is_only_text",
    ),
    Fault(
        "chuyện kể trước khi đăng nhập bị mất",
        "integration",
        f"{SRC}/web/login.py",
        "if story.strip() and (",
        "if not story.strip() and (",
        "test_the_story_is_already_there_after_signing_in",
    ),
    Fault(
        "chữ kể trước khi đăng nhập lọt vào địa chỉ trang",
        "e2e",
        f"{SRC}/web/templates/welcome.html",
        '<input id="chuyen" data-story',
        '<input id="chuyen" name="story" data-story',
        "test_a_story_told_before_signing_in_is_kept",
    ),
    Fault(
        "đang dùng đều mà vẫn bị đăng xuất",
        "integration",
        f"{SRC}/services/access.py",
        "idle = now - (session.seen_at or session.started_at)",
        "idle = now - session.started_at",
        "test_a_session_lasts_while_it_is_used_but_not_forever",
    ),
    Fault(
        "thẻ của tài khoản cũ ghi vào tài khoản mới",
        "integration",
        f"{SRC}/web/app.py",
        "and page_of != code_of(person.user_id)",
        'and page_of == ""',
        "test_an_old_tab_cannot_save_into_another_account",
    ),
    Fault(
        "bản sửa sau xóa mất bản sửa trước",
        "integration",
        f"{SRC}/services/journal.py",
        "if seen not in {None, note.updated_at}:",
        "if seen is not None and seen > note.updated_at:",
        "test_a_note_edited_elsewhere_is_never_erased",
    ),
    Fault(
        "ngày giờ theo nơi đặt máy chủ",
        "integration",
        f"{SRC}/web/hours.py",
        'told = find_zone(request.headers.get(TOLD, ""))',
        "told = find_zone()",
        "test_the_day_follows_the_person",
    ),
    Fault(
        "ngày bắt đầu thử bị tính vào quãng sau",
        "unit",
        f"{SRC}/domain/pattern.py",
        "sum(started_on < day <= today",
        "sum(started_on <= day <= today",
        "test_before_and_since_a_change",
    ),
    Fault(
        "tìm nhanh bỏ qua nội dung ghi chú",
        "integration",
        f"{SRC}/services/notebook.py",
        "return sorted(self.journal.notes(query), key=far)[:FOUND]",
        "return sorted((n for n in self.journal.notes(query) if far(n) < 2), key=far)[:FOUND]",
        "test_find_reads_the_notes_too_but_names_come_first",
    ),
    Fault(
        "chữ được tô khi tìm lọt thành HTML",
        "integration",
        f"{SRC}/web/markdown.py",
        "return Markup().join([*pieces, escape(text[end:])])",
        'return Markup("").join([*pieces, Markup(text[end:])])  # noqa: S704',
        "test_search_shows_where_it_matches",
    ),
    Fault(
        "lưu rồi mà chữ viết dở vẫn hiện lại",
        "e2e",
        f"{SRC}/web/static/drafts.js",
        'for (const field of form.elements) if (isDraft(field)) tab.set(place(field), "");',
        "",
        "test_words_wait_until_they_are_saved",
    ),
    Fault(
        "chữ của người này còn lại cho người dùng máy sau",
        "e2e",
        f"{SRC}/web/static/drafts.js",
        'if (key.startsWith(DRAFT) && !key.startsWith(mine)) tab.set(key, "");',
        "",
        "test_words_of_one_person_never_reach_the_next",
    ),
    Fault(
        "quay lại thì mất kết quả tìm kiếm",
        "e2e",
        f"{SRC}/web/static/steady.js",
        "location.pathname !== RESULTS || !form",
        "location.pathname === RESULTS || !form",
        "test_results_are_still_there_when_you_come_back",
    ),
    Fault(
        "trang thay đổi mà bàn phím rơi về đầu trang",
        "e2e",
        f"{SRC}/web/static/steady.js",
        "  place.focus({ preventScroll: true });\n",
        "",
        "test_the_keyboard_is_never_lost",
    ),
]


def plant_and_run(fault: Fault) -> str | None:
    """Trả về None nếu gate bắt được, ngược lại trả về lý do."""
    with tempfile.TemporaryDirectory(prefix="systhink-prove-") as folder:
        copy = Path(folder) / "repo"
        shutil.copytree(ROOT, copy, ignore=IGNORED)
        target = copy / fault.file
        source = target.read_text(encoding="utf-8")
        if source.count(fault.old) != 1:
            return "không còn đúng một chỗ để cấy lỗi, cần cập nhật prove_gate.py"
        target.write_text(source.replace(fault.old, fault.new), encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
        # Tên riêng cho từng lỗi, vì các lỗi e2e chạy cùng lúc.
        env["SYSTHINK_IMAGE"] = f"systhink:prove-{FAULTS.index(fault)}"
        if fault.evidence.startswith(("test_", "Test")):
            # Lớp đầy đủ cũng chạy bài test này, nên nó đỏ là lớp đỏ. Khỏi chạy lại mọi bài khác.
            env["PYTEST_ADDOPTS"] = f"-k {fault.evidence}"
        result = subprocess.run(
            ["scripts/gate.sh", fault.layer],
            cwd=copy,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    if result.returncode == 0:
        return "gate vẫn xanh"
    output = result.stdout + result.stderr
    if fault.evidence not in output:
        return f"đỏ nhưng không vì lỗi đã cấy:\n{output[-3000:]}"
    return None


def lost_anchors() -> list[str]:
    lost = []
    for fault in FAULTS:
        source = (ROOT / fault.file).read_text(encoding="utf-8")
        if source.count(fault.old) != 1:
            lost.append(f"{fault.name}: không còn đúng một chỗ để cấy trong {fault.file}")
        elif fault.file.endswith(".py"):
            # Lỗi cấy vào mà file không còn đọc được thì gate đỏ, nhưng chẳng chứng minh điều gì.
            try:
                compile(source.replace(fault.old, fault.new), fault.file, "exec")
            except SyntaxError:
                lost.append(f"{fault.name}: cấy xong thì {fault.file} không còn là Python")
    return lost


def chosen() -> list[Fault]:
    faults = [f for f in FAULTS if f.layer not in {"e2e", "postgres"} or "--no-e2e" not in sys.argv]
    if "--shard" not in sys.argv:
        return faults
    part, parts = map(int, sys.argv[sys.argv.index("--shard") + 1].split("/"))
    # Xếp theo lớp trước khi chia, nên máy nào cũng nhận phần lỗi chậm bằng nhau.
    return sorted(faults, key=lambda fault: fault.layer)[part - 1 :: parts]


def main() -> int:
    if "--anchors" in sys.argv:
        print("\n".join(lost := lost_anchors()))
        return int(bool(lost))
    faults, missed = chosen(), 0
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        for fault, problem in zip(faults, pool.map(plant_and_run, faults), strict=True):
            missed += problem is not None
            print(f"{'BẮT ĐƯỢC' if problem is None else 'LỌT'}  {fault.layer:<16}{fault.name}")
            if problem:
                print(f"    {problem}")
    print(f"{len(faults) - missed}/{len(faults)} lỗi bị chặn")
    return int(missed > 0)


if __name__ == "__main__":
    raise SystemExit(main())
