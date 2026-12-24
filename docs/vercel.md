# Đưa lên Vercel

Vercel chạy app như một hàm: có request thì bật, xong thì ngủ, và **không giữ file nào**. Vì vậy trên Vercel, dữ liệu nằm trong Postgres thay vì file SQLite. App tự chọn theo biến `DATABASE_URL`, và từ chối khởi động trên Vercel nếu thiếu nó.

```
trình duyệt ──HTTPS──> Vercel (app.py) ──> Neon Postgres
                             └──> Gmail ──> hộp thư của bạn (mã 8 số)
```

Mọi bước dưới đây làm được trên trình duyệt.

## 1. Tạo mật khẩu ứng dụng Gmail

App gửi mã đăng nhập bằng chính Gmail của bạn.

1. Bật [xác minh 2 bước](https://myaccount.google.com/signinoptions/twosv) cho tài khoản Google dùng để gửi.
2. Mở [Mật khẩu ứng dụng](https://myaccount.google.com/apppasswords), tạo một cái tên `systhink`, chép 16 ký tự.

Đổi mật khẩu Google thì mật khẩu ứng dụng mất hiệu lực, và phải tạo lại.

## 2. Nhập repo vào Vercel

1. Mở [vercel.com/new](https://vercel.com/new), đăng nhập bằng GitHub, chọn repo `systhink`.
2. Mở phần **Environment Variables** và thêm bốn biến cho môi trường **Production**:

| Tên | Giá trị |
| --- | --- |
| `SYSTHINK_OWNER_EMAIL` | Email của chủ app (admin). Chỉ người này duyệt, thêm và khóa được người khác |
| `SYSTHINK_SECRET` | Chuỗi ngẫu nhiên từ 32 ký tự, ví dụ kết quả của `openssl rand -hex 32` |
| `SYSTHINK_GMAIL` | Địa chỉ Gmail ở bước 1 |
| `SYSTHINK_GMAIL_APP_PASSWORD` | 16 ký tự ở bước 1 |

3. Bấm **Deploy**. Lần đầu sẽ **đỏ**, với dòng "Trên Vercel phải nối một database Postgres". Đúng như dự kiến, vì database chỉ nối được sau khi project đã có.

Repo này công khai, nên đừng ghi email hay mật khẩu vào file nào trong repo.

## 3. Nối database

1. Trong project, mở **Storage**, tạo một database **Neon**, chọn vùng **Singapore** cho gần với vùng chạy app (`sin1` trong `vercel.json`).
2. Khi nối vào project, chỉ chọn môi trường **Production** và để trống phần tiền tố tên biến. Neon tự thêm `DATABASE_URL` và `DATABASE_URL_UNPOOLED`.
3. Mở **Deployments**, chọn lần deploy đỏ, bấm **Redeploy**.

Mỗi lần build, Vercel chạy migration rồi thử khởi động app. Một trong hai bước hỏng thì bản đang chạy vẫn giữ nguyên.

## 4. Đăng nhập và thêm người

1. Mở tên miền `….vercel.app`, nhập email chủ app, lấy mã trong hộp thư. Lần đầu hãy xem cả mục Spam.
2. Vào **Quản trị** để chọn cách nhận người mới:

| Chế độ | Người lạ nhập email thì |
| --- | --- |
| **Chờ tôi duyệt** (mặc định) | Nhận mã, nhập đúng mã rồi nằm trong danh sách chờ. Bạn nhận một email báo, và họ nhận một email khi được duyệt |
| **Cho vào luôn** | Nhập đúng mã là dùng được ngay |
| **Không nhận** | Không nhận được gì. Chỉ email bạn tự thêm mới vào được |

Trang Quản trị cho thấy ai đang dùng, lần dùng gần nhất, số thiết bị, số mục và số ký tự họ lưu. Nó **chỉ đếm**: câu truy vấn không kéo về cột nào có nội dung, và gate có test cho điều đó.

Mỗi người có dữ liệu riêng. Khóa một người thì họ bị đăng xuất ngay, còn dữ liệu được giữ lại. Muốn mang ghi chú từ máy cá nhân lên: tải JSON ở trang Dữ liệu, rồi nhập vào tài khoản còn trống.

## Khi có lỗi

| Thấy | Nguyên nhân thường gặp |
| --- | --- |
| Build đỏ, "còn thiếu: …" | Chưa đặt đủ bốn biến ở bước 2, hoặc đặt sai môi trường |
| Trang báo "Invalid host header" | Tên miền riêng chưa được khai. Thêm biến `SYSTHINK_HOSTS` bằng tên miền đó rồi redeploy |
| "Không gửi được thư" | Mật khẩu ứng dụng sai hoặc đã bị thu hồi |
| Không báo lỗi nhưng không có thư | Đã xin quá 5 mã trong một giờ, email bị khóa, hoặc hôm đó đã quá nhiều người lạ xin mã. App cố ý không nói rõ, để người lạ không dò được ai có tài khoản |

## Đăng nhập kiểu này an toàn đến đâu

Mã 8 số gửi qua Gmail, không phải nút "Đăng nhập với Google". App tin rằng **ai đọc được hộp thư thì đúng là chủ của nó**, nên an toàn ngang với hộp thư. Hãy bật xác minh 2 bước cho email của chủ app.

| Kẻ tấn công thử | App làm gì |
| --- | --- |
| Đoán mã | 8 chữ số, sai 5 lần là mã chết, sống 10 phút, dùng một lần |
| Lấy trộm mã | Mã chỉ dùng được trên trình duyệt đã xin nó. Nhưng trang giả vẫn có thể xin mã thay bạn rồi lừa bạn đọc mã, nên đừng nhập mã ở tên miền khác |
| Lấy trộm cookie | JavaScript không đọc được cookie, và nó chỉ đi qua HTTPS. Trang Tài khoản cho đăng xuất từng thiết bị |
| Dò xem ai có tài khoản | Mọi email nhận cùng một câu trả lời |
| Bắt app gửi thư rác | Mỗi giờ 5 mã cho một email từ một mạng, 15 mã cho một email, 20 mã từ một mạng. Người lạ có tổng 60 mã mỗi ngày, nên không dùng hết hạn mức Gmail của người đã có tài khoản |
| Đọc trộm database | Mã và phiên chỉ có ở dạng chữ ký. **Nhưng ghi chú thì đọc được**, vì app không mã hóa nội dung |
| Đọc log máy chủ | Chữ đang tìm, tên thẻ, thu nhập không nằm trên địa chỉ trang, và lỗi database không in giá trị ra log |

Những gì app không chặn được: người biết email của chủ app có thể xin mã liên tục từ nhiều mạng để bạn tạm không nhận được mã mới (thiết bị đang đăng nhập vẫn dùng bình thường), Gmail của bạn bị chiếm, mật khẩu database bị lộ, tài khoản Vercel hay GitHub bị chiếm. Hãy bật xác minh 2 bước ở cả bốn nơi.

## Sao lưu

Service `backup` của Docker không chạy ở đây. Bạn có hai lớp khác: Neon cho lùi database về một thời điểm trước đó (thời gian giữ tùy gói), và nút **Tải JSON** để mỗi người tự giữ bản của mình ở ngoài.

## Đánh đổi

| Chọn | Được | Mất |
| --- | --- | --- |
| Vercel thay vì máy ảo | Không phải vá hệ điều hành, HTTPS có sẵn | Request đầu tiên sau lúc ngủ chậm hơn, và dữ liệu nằm ở một dịch vụ thứ hai |
| Mã qua email thay vì mật khẩu | Không có mật khẩu để lộ hay quên | Gmail hỏng thì không ai đăng nhập mới được. Ai đọc được hộp thư của bạn thì vào được app |
| Khóa theo từng người trong Postgres | Không cần Redis, luật "tối đa 3 thay đổi" vẫn đúng khi bấm hai lần cùng lúc | Các request của cùng một người phải xếp hàng |
| Merge vào `main` là deploy | Không có bước tay | Gate phải thật sự chặn được merge. Hãy đặt ruleset đòi check `gate` cho nhánh `main` |
