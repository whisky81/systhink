# systhink

Tháng nào cũng hết tiền, đêm nào cũng ngủ muộn? systhink giúp tìm ra thứ khiến chuyện cũ cứ quay lại, rồi thử một thay đổi nhỏ xem có đỡ không.

Một chuyện đi qua bốn chặng, và mỗi trang chỉ hỏi một câu:

1. **Ghi lại** từng lần nó xảy ra, và ngay trước đó có gì.
2. **Tìm nguyên nhân**: trả lời vài câu là app vẽ ra cái vòng làm nó lặp lại.
3. **Thử một thay đổi nhỏ** trong hai tuần. Mỗi ngày chỉ trả lời Có hay Không.
4. **Chấm kết quả**, có số lần trước và sau khi thử để nhìn, chứ không phải nhớ lại bằng cảm giác.

Khách gõ được chuyện của mình ngay ở trang đầu, rồi mới đăng nhập, và chuyện đó đã chờ sẵn ở trong. Chữ viết dở không mất khi tải lại trang, mất mạng hay hết phiên đăng nhập.

Ghi chú nối với nhau kiểu Obsidian: `[[liên kết]]`, liên kết ngược, `#thẻ`, bầu trời ghi chú, ghi chú hằng ngày, xuất và nhập file `.md`. Ctrl+K tìm trong mọi ghi chú và vấn đề, không cần gõ dấu.

Ghi chú và hệ thống là hai thứ khác nhau. Tia sáng giữa hai ghi chú chỉ nói "ghi chú này nhắc tới ghi chú kia". Mũi tên giữa hai mục nói "cái này tăng thì cái kia tăng hoặc giảm". Cầu nối giữa hai bên là gắn một ghi chú vào một mục.

Đang viết ghi chú mà gõ `[[` thì danh sách ghi chú hiện ra ngay tại con trỏ. Ghi chú nào vừa được nhắc tên mà chưa nối thì đứng đầu hàng gợi ý bên dưới ô viết. Trang Ghi chú chia trang, mỗi ghi chú chỉ hiện vài dòng đầu, bấm vào thì đọc được cả bài.

Trang Mô phỏng vẽ số tiền còn lại theo tháng, có và không có một thay đổi.

Trang Bài học có 17 bài đầy đủ, mỗi bài có hình tự vẽ và một hình kéo thử được. Ai cũng đọc được bài học và chạy mô phỏng mà không cần đăng nhập.

App nói 9 thứ tiếng: Việt, Anh, Trung (chữ giản thể), Đức, Tây Ban Nha, Pháp, Bồ Đào Nha, Nhật và Hàn. Nút hình quả địa cầu đổi tiếng bất cứ lúc nào. Người mở lần đầu thấy tiếng của nước họ đang ở, hoặc tiếng của trình duyệt khi không biết nước ([cách chọn](docs/vercel.md#app-chọn-ngôn-ngữ-nào)).

Nút hình bảng màu đổi màu cả trang: sáu bộ màu có sẵn, sáng hoặc tối, hoặc tự chọn màu nền và màu nút. App tự chỉnh màu chữ cho đủ rõ. Lựa chọn nằm trong trình duyệt của mỗi người.

## Chạy

```sh
docker compose up --build
```

Mở http://127.0.0.1:8000. Dữ liệu nằm trong volume `systhink-data`, không nằm trong repo. Trang Dữ liệu cho tải bản JSON để sao lưu, và nhập lại vào một app đang trống. Ngày và giờ tính theo múi giờ của trình duyệt. Lần mở đầu tiên app chưa biết múi giờ đó, nên dùng `SYSTHINK_TZ`, mặc định `Asia/Ho_Chi_Minh`.

Trên máy của bạn, app không đòi đăng nhập và chỉ nghe ở 127.0.0.1. Muốn mở từ điện thoại hoặc nơi khác thì làm theo [docs/vercel.md](docs/vercel.md) (không phải nuôi máy chủ) hoặc [docs/deploy.md](docs/deploy.md) (máy ảo của bạn). Ở đó, mọi người đăng nhập bằng mã gửi qua email, mỗi người có dữ liệu riêng. Ai có email cũng tự đăng ký được, trừ khi chủ app đổi sang duyệt từng người. Chủ app thấy ai đang mở app và họ lưu bao nhiêu, nhưng không thấy nội dung. App từ chối khởi động nếu mở ra ngoài mà chưa đặt đủ phần đăng nhập.

## Sao lưu và khôi phục

Service `backup` tự sao lưu mỗi 24 giờ vào volume `systhink-backups`, tự kiểm tra bản vừa ghi, và giữ 14 bản theo ngày cùng 12 bản theo tháng.

```sh
docker compose exec backup python -m systhink.tools backup              # sao lưu ngay, in ra tên file
docker compose cp backup:/backups ./backups                             # chép ra ngoài
docker compose exec backup python -m systhink.tools restore /backups/TÊN_FILE --replace
```

Khôi phục được khi app đang chạy. Dữ liệu ngay trước đó được giữ lại thành file `before-restore-…` trong cùng thư mục.

## Gate

```sh
scripts/gate.sh            # cả chín lớp, giống hệt CI
scripts/gate.sh unit       # một lớp: static, security, codeql, unit, integration, postgres, fuzz, screens, e2e
```

Cần [uv](https://docs.astral.sh/uv/) và Docker. Lớp fuzz và codeql cần Linux x86_64 hoặc WSL, và lớp codeql tải khoảng 560 MB ở lần chạy đầu. Trước lần chạy e2e đầu tiên: `uv run --group e2e playwright install chromium`.

| Lớp | Chặn cái gì |
| --- | --- |
| static | Sai kiểu, sai định dạng, `domain` import thứ không được phép, câu chưa dịch đủ 8 thứ tiếng |
| security | Lỗ hổng theo OWASP Top 10: đóng vai kẻ phá để thử mọi địa chỉ, đổ dữ liệu độc vào mọi ô, tìm khóa bí mật và cấu hình hở ([chi tiết](docs/security.md)) |
| codeql | Dữ liệu người dùng gõ đi qua nhiều hàm rồi tới chỗ nguy hiểm |
| unit | Sai luật trong `domain`, nhánh không có test |
| integration | Sai SQL, migration lệch với code, route sai |
| postgres | Chạy đúng trên SQLite nhưng hỏng trên Postgres |
| fuzz | Request lạ làm app lỗi 500 hoặc trả về thứ không có trong mô tả API, chuỗi thao tác lách luật, file nhập hỏng, ghi chú chèn được script |
| screens | Chữ tràn, cụt, bị bẻ giữa từ, đè lên nhau, nút quá nhỏ, chữ khó đọc: mọi trạng thái của mọi trang, 9 thứ tiếng, 5 cỡ màn hình, 17 bộ màu |
| e2e | Image không chạy được, trang hỏng trên trình duyệt thật, chữ trong hình bài học tràn hoặc đè lên nhau, bấm đúp thành ghi hai lần, mất mạng mà app im lặng, chữ viết dở bị mất hoặc lộ sang người khác, bàn phím bị lạc chỗ, bản máy chủ (Caddy, HTTPS, đăng nhập) hỏng, không khôi phục được trên máy sạch |

Quy tắc của gate: cùng một commit thì luôn cùng kết quả. Vì vậy không có retry, và fuzz dừng theo số ca chứ không theo thời gian. Việc phụ thuộc vào ngày hoặc may rủi (seed mới, mutation test, quét lỗ hổng) nằm ở `scripts/nightly.sh`.

- `scripts/prove_gate.py` cấy từng lỗi vào một bản sao và đòi đúng lớp phải đỏ.
- `scripts/check_repeatable.sh` chạy fuzz hai lần cùng lúc và so dấu vân tay bộ ca thử.

Hệ thống và cảnh mở đầu có bản 3D bằng Three.js, nằm chồng lên bản phẳng. Python tính mọi vị trí, JavaScript chỉ vẽ lại. Bầu trời ghi chú vẽ bằng canvas (`static/sky.js`), và mỗi ngôi sao là một liên kết thật nên bàn phím và trình đọc màn hình vẫn dùng được. Máy không có WebGL hoặc bật giảm chuyển động thì dùng bản phẳng. File Three.js đã đóng gói sẵn trong repo (`scripts/vendor_three.sh`), nên Docker và CI không cần Node.

Khi luồng ban đêm tìm ra lỗi: viết ca đó thành test cố định trước, rồi mới sửa code.

## Bảo mật

[docs/security.md](docs/security.md) đi qua từng mục của OWASP Top 10: kẻ phá làm gì, app chặn ra sao, test nào canh, và điều gì vẫn còn.

## Chữ và bản dịch

Câu gốc viết bằng tiếng Việt, ngay tại chỗ dùng: `_("…")` trong trang, `say("…")` trong Python, `t("…")` trong JavaScript. Bản dịch nằm ở `src/systhink/words/` và `src/systhink/web/static/words/`, mỗi thứ tiếng một file JSON. Thêm hoặc sửa một câu mà quên dịch thì lớp static đỏ.

```sh
uv run python scripts/words.py check           # câu nào thiếu, câu nào thừa
uv run python scripts/words.py todo de         # những câu tiếng Đức còn thiếu, mỗi câu một số
uv run python scripts/words.py fill de FILE    # ghi vào, mỗi dòng là "số|câu dịch"
```

Các bản dịch do AI viết và chưa có người bản ngữ rà lại.

## Cấu trúc

`domain` là luật thuần. `services` ghép luật thành thao tác. `adapters` và `web` là vỏ. Phụ thuộc chỉ đi từ vỏ vào lõi, và `import-linter` kiểm tra điều này.
