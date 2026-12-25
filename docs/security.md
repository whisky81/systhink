# Bảo mật

App này chạy trên Internet và giữ chuyện riêng của người khác, nên mỗi lần sửa code, gate tự kiểm lại phần bảo mật. Trang này đi theo [OWASP Top 10 bản 2025](https://owasp.org/Top10/2025/0x00_2025-Introduction/), danh sách mười nhóm lỗ hổng phổ biến nhất của web. Mỗi mục nói kẻ phá làm gì, app chặn ra sao, test nào canh, và điều gì vẫn còn.

Tên test trong trang này là tên thật. Đổi tên hoặc xóa một test mà quên sửa ở đây thì gate đỏ.

## Bốn cách kiểm tra, vì mỗi cách mù một kiểu

| Cách | Nhìn thấy | Không nhìn thấy | Chạy riêng |
| --- | --- | --- | --- |
| Quy tắc tĩnh (`scripts/security.py`, ruff, zizmor) | Code viết sai luật: script viết thẳng trong trang, khóa bí mật bị chép vào repo, action không ghim | Code đúng luật nhưng sai ý | `scripts/gate.sh security:rules` |
| CodeQL | Dữ liệu người dùng gõ đi qua nhiều hàm rồi tới chỗ nguy hiểm | Quyền hạn: nó không biết ghi chú nào của ai | `scripts/gate.sh codeql` |
| Đóng vai kẻ phá (`tests/security/`) | Quyền hạn: mọi địa chỉ, mọi vai, với mã thật của người khác | Nhánh mà không request nào chạm tới | `scripts/gate.sh security:tests` |
| Fuzz (`tests/fuzz/`) | Đầu vào mà không ai nghĩ ra | Lỗi không làm app hỏng | `scripts/gate.sh fuzz` |

Địa chỉ trong test không liệt kê bằng tay mà lấy từ chính bảng định tuyến của app. Thêm một trang mới là trang đó tự nằm trong mọi test ở đây.

## A01 Truy cập trái phép

**Kẻ phá:** đổi mã trên địa chỉ để mở ghi chú của người khác, mở trang Quản trị, dụ bạn bấm vào một trang lạ để nó gửi form thay bạn, hoặc nhờ máy chủ gọi hộ vào mạng nội bộ.

**App:** khóa mọi trang, trừ danh sách ghi rõ từng địa chỉ. Quyền không nằm ở từng trang mà nằm ở `SqlTransaction`: mọi câu SQL đều kèm `user_id`, nên một trang quên kiểm quyền cũng chỉ thấy dữ liệu của chính người đang mở. Khóa ngoại của database cũng gồm `user_id`. Form gửi từ trang khác bị từ chối. Một thẻ còn mở từ tài khoản trước không ghi nhầm được vào tài khoản mới, vì mỗi lần lưu trình duyệt nói rõ trang đó mở cho ai (header `X-Who`, một mã không đọc ngược ra người được). App không gọi ra ngoài, trừ gửi thư.

**Test:** `test_nobody_else_sees_a_word_of_it`, `test_nobody_else_changes_a_thing`, `test_a_visitor_only_reaches_the_public_part`, `test_forms_on_other_sites_do_nothing`, `test_every_address_is_locked_unless_listed`, `test_nobody_can_reach_the_data_of_another`, `test_an_old_tab_cannot_save_into_another_account`.

**Còn lại:** người giữ mật khẩu database đọc được mọi thứ. Trang Quản trị nói thẳng điều này.

## A02 Cấu hình sai

**Kẻ phá:** tìm trang tài liệu API để ngỏ, trang lỗi in ra chi tiết, thiếu header bảo vệ, hay một app quên bật đăng nhập.

**App:** thiếu một biến môi trường của phần đăng nhập là app không khởi động, thay vì chạy mà không khóa. Mọi câu trả lời, kể cả lỗi 400 hay 500, đều đi qua `Shield` (giống `helmet` của Express) để nhận CSP, HSTS và các header khác. Container chạy bằng người dùng thường, trên ổ đĩa chỉ đọc.

**Test:** `test_every_answer_carries_the_armour`, `test_refusals_are_armoured_too`, `test_refuses_to_start_half_configured`, `test_the_api_description_is_not_public`, `test_static_files_never_lead_out_of_their_folder`, `test_an_app_without_sign_in_only_answers_this_machine`.

**Còn lại:** cấu hình trên trang của Vercel, Neon và Google nằm ngoài repo, nên gate không thấy. Bật xác minh hai bước cho cả ba tài khoản đó.

## A03 Chuỗi cung ứng

**Kẻ phá:** không đánh vào app mà đánh vào thư viện, action hoặc image mà app dùng.

**App:** `uv.lock` ghi mã băm của từng gói. Action ghim bằng mã commit, image ghim bằng digest. Thư viện JavaScript và font nằm sẵn trong repo và có mã băm trong `scripts/vendored.sha256`. Trang không tải gì từ nơi khác. zizmor đọc workflow để tìm quyền thừa và lệnh ghép từ chữ của người lạ.

**Kiểm bằng:** `scripts/security.py` và zizmor, không cần chạy app.

**Còn lại:** lỗ hổng mới công bố trong một gói đang dùng. Chuyện đó đổi theo ngày chứ không theo commit, nên `pip-audit` chạy ban đêm trong `scripts/nightly.sh audit` thay vì trong gate.

## A04 Mã hóa

**Kẻ phá:** đọc trộm trên đường truyền, hoặc lấy được một bản database rồi dùng nó để đăng nhập.

**App:** chỉ chạy qua HTTPS. Cookie có tiền tố `__Host-`, JavaScript không đọc được, và chỉ đi trên HTTPS. Database chỉ giữ chữ ký HMAC-SHA256 của mã và của phiên. Đường tới Postgres ở máy khác bắt buộc mã hóa. Gửi thư qua TLS có kiểm chứng chỉ.

**Test:** `test_cookies_are_protected`, `test_the_database_alone_does_not_open_the_app`, `test_the_road_to_the_database_is_encrypted`, `test_refuses_weak_settings`.

**Còn lại:** ghi chú trong database không được app mã hóa riêng. Mã hóa bằng khóa nằm trong app thì người chiếm được máy chủ vẫn đọc được, còn mã hóa bằng khóa của người dùng thì mất khóa là mất ghi chú.

## A05 Chèn mã

**Kẻ phá:** viết `<script>` vào tên ghi chú, viết SQL vào ô tìm, viết `{{ 7*7 }}` để mẫu trang chạy nó, viết xuống dòng để chèn header.

**App:** SQL luôn dùng tham số. Tên múi giờ mà trình duyệt gửi lên chỉ dùng để tra trong danh sách có sẵn, không bao giờ thành đường dẫn file. Jinja2 thoát mọi ký tự. Markdown đi qua `nh3`, chỉ giữ lại một số thẻ. JavaScript đặt chữ bằng `textContent`. Nếu vẫn có một đoạn script lọt vào trang thì CSP không cho trình duyệt chạy nó.

**Test:** `test_poison_never_runs_and_never_breaks_a_page` đổ hơn 50 kiểu dữ liệu độc vào mọi ô viết chữ của mọi form rồi mở lại mọi trang. `test_harmful_text_is_only_text` làm lại bằng trình duyệt thật, có cả cảnh 3D và bầu trời ghi chú. Thêm `test_poison_in_a_choice_never_breaks_a_page`, `test_strange_addresses_never_break_a_page`, `test_strange_headers_never_break_a_page`, và CodeQL.

**Còn lại:** ghi chú được phép chứa liên kết ra ngoài. App không bảo đảm trang ở đầu kia tử tế.

## A06 Thiết kế thiếu an toàn

**Kẻ phá:** không cần lỗ hổng, chỉ dùng app đúng cách nhưng thật nhiều: xin mã để dội bom hộp thư người khác, đăng ký hàng loạt, nhét đầy database.

**App:** đếm số thư theo từng email, từng mạng và cho cả nhóm người lạ, nên người lạ không dùng hết hạn mức của người đã có tài khoản. Mỗi người có giới hạn số mục và số chữ. Request quá lớn bị từ chối trước khi app đọc nó.

**Test:** `test_only_a_few_mails_an_hour_to_one_address`, `test_strangers_cannot_use_up_the_mail_of_members`, `test_one_network_cannot_ask_for_many_members`, `test_one_person_cannot_fill_the_disk`, `test_huge_requests_are_refused_before_anyone_reads_them`.

**Còn lại:** ai cũng có thể gọi app liên tục để tiêu hết hạn mức miễn phí của Vercel hay Neon trong tháng. Hết hạn mức thì app tạm dừng, không mất dữ liệu và không phát sinh tiền, nhưng bạn phải [tự mở lại](https://vercel.com/docs/errors/deployment_paused).

## A07 Đăng nhập

**Kẻ phá:** dò mã, dùng lại mã cũ, bịa phiên, giữ phiên sau khi bị khóa, hoặc thử xem email nào có tài khoản.

**App:** không có mật khẩu nào để lộ. Mã có 8 chữ số, dùng một lần, hết hạn sau 10 phút, hỏng sau 5 lần sai, và chỉ dùng được trên trình duyệt đã xin nó. Phiên nằm trong database, nên đăng xuất hay khóa một người có tác dụng ngay ở request kế tiếp. Phiên hết hạn sau 30 ngày không dùng tới, và sau 180 ngày dù ngày nào cũng dùng. Trang Tài khoản liệt kê các thiết bị đang đăng nhập.

**Trình duyệt giữ gì:** chữ viết dở, chuyện gõ trước khi đăng nhập, chữ đang tìm và trang mở gần nhất, để hết phiên hay tải lại trang thì không mất. Tất cả nằm trong thẻ đang mở, đóng thẻ là hết. Chữ viết dở gắn với đúng người viết. Bấm đăng xuất thì xóa ngay.

**Test:** `test_guessing_runs_out`, `test_a_code_works_once_and_only_for_ten_minutes`, `test_a_code_only_works_in_the_browser_that_asked`, `test_made_up_sessions_never_open`, `test_changing_one_character_breaks_a_session`, `test_a_session_lasts_while_it_is_used_but_not_forever`, `test_signing_out_leaves_nothing_behind`, `test_words_of_one_person_never_reach_the_next`, `test_removing_someone_locks_them_out_at_once_but_keeps_their_data`, `test_a_refused_person_gets_no_more_mail_and_is_not_told`.

**Còn lại:** ai vào được hộp thư của bạn thì vào được app. Phiên kéo dài theo lần dùng cuối thì đỡ phải đăng nhập lại, đổi lại máy bị lấy mất vẫn vào được cho tới khi bạn bấm "Đăng xuất mọi thiết bị" từ máy khác. Khi chủ app không nhận người lạ, app trả lời cùng một câu cho mọi email, nhưng trả lời nhanh hơn vì không gửi thư. Người đo thời gian có thể đoán ra email nào được phép.

## A08 Tính toàn vẹn

**Kẻ phá:** đưa cho bạn một file sao lưu đã sửa để bạn nhập vào, hoặc tráo code trong lúc phát hành.

**App:** file nhập là JSON có mô tả chặt từng ô, không phải thứ chạy được, và phải qua đúng những luật như khi gõ tay. Chỉ code ở nhánh `main` lên bản thật, và chỉ sau khi gate xanh. Bản sao lưu được đọc thử ngay sau khi ghi. Hai máy cùng sửa một ghi chú thì bản lưu sau không ghi đè bản lưu trước, mà được giữ thành ghi chú riêng.

**Test:** `test_json_as_deep_as_a_well`, `test_numbers_and_words_that_no_form_can_send`, `test_two_people_can_import_the_same_file`, `test_a_note_edited_elsewhere_is_never_erased`, và fuzz `scripts/gate.sh fuzz:import`.

**Còn lại:** GitHub chỉ chặn việc gộp khi gate đỏ nếu bạn đã bật ruleset đòi check tên `gate`.

## A09 Nhật ký và báo động

**Kẻ phá:** trông vào việc không ai đọc nhật ký.

**App:** gõ sai mã nhiều bất thường trong 24 giờ thì app gửi thư cho chủ app, mỗi ngày tối đa một thư, và trang Quản trị hiện con số. Mỗi kiểu từ chối có mã trạng thái riêng, nên nhật ký truy cập đọc được ngay: 401 là mã sai hoặc chưa đăng nhập, 403 là sai quyền hoặc form từ trang khác, 413 là quá lớn. Chữ người dùng gõ không bao giờ nằm trên địa chỉ trang hay trong lỗi SQL, nên không lọt vào nhật ký.

**Test:** `test_the_owner_hears_about_guessing_once_a_day`, `test_the_dashboard_never_reads_what_people_wrote`.

**Còn lại:** gói Hobby của Vercel chỉ giữ nhật ký [một giờ](https://vercel.com/docs/logs/runtime). Muốn tra lại chuyện hôm qua thì không có, nên con số và lá thư ở trên mới là thứ còn lại.

## A10 Xử lý tình huống bất thường

**Kẻ phá:** cố làm app lỗi, vì lúc lỗi app hay lộ chi tiết hoặc bỏ qua bước kiểm quyền.

**App:** hỏng thì khóa, không hỏng thì mở: quên nói ai đang dùng là một lỗi, không phải là quyền xem tất cả. Người dùng thấy một câu xin lỗi, còn chi tiết chỉ nằm trong nhật ký máy chủ. Mỗi thao tác nằm trọn trong một transaction, nên lỗi giữa chừng không để lại dữ liệu dở dang.

**Test:** `test_a_broken_app_apologizes_and_tells_nothing`, `test_a_broken_api_answers_in_json`, `test_nothing_breaks`, `test_unusual_methods_do_nothing`, `test_forgetting_to_say_who_is_an_error`.

## Chứng minh gate bắt được

`scripts/prove_gate.py` cấy từng lỗ hổng vào một bản sao của code rồi đòi đúng lớp phải đỏ, trong mỗi lần chạy CI. Nhờ vậy, "xanh" nghĩa là đã tìm và không thấy, không phải là quên tìm.

Đừng chạy các bài thử này vào bản trên Vercel. Vercel [cấm thử tải và thử tấn công](https://vercel.com/docs/limits/fair-use-guidelines), và gate đã thử trên máy của bạn rồi.

Thấy một lỗ hổng thì nhắn bằng nút "Nhắn admin" trong app, đừng mở issue công khai.
