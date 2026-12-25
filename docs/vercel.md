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

1. Mở [vercel.com/new](https://vercel.com/new), đăng nhập bằng GitHub, chọn repo `systhink`. Vercel tự nhận ra FastAPI, nên giữ nguyên mọi ô về build.
2. Mở phần **Environment Variables** và thêm bốn biến. Ở ô chọn môi trường, **chỉ chọn Production**, bỏ Preview và Development:

| Tên | Giá trị |
| --- | --- |
| `SYSTHINK_OWNER_EMAIL` | Email của chủ app (admin). Chỉ người này mở được trang Quản trị |
| `SYSTHINK_SECRET` | Chuỗi ngẫu nhiên từ 32 ký tự, ví dụ kết quả của `openssl rand -hex 32`. Trên điện thoại thì dùng trình tạo mật khẩu của trình duyệt hoặc ứng dụng quản lý mật khẩu |
| `SYSTHINK_GMAIL` | Địa chỉ Gmail ở bước 1 |
| `SYSTHINK_GMAIL_APP_PASSWORD` | 16 ký tự ở bước 1 |

3. Bấm **Deploy**. Lần đầu sẽ **đỏ**, với dòng "Trên Vercel phải nối một database Postgres". Đúng như dự kiến, vì database chỉ nối được sau khi project đã có.

Repo này công khai, nên đừng ghi email hay mật khẩu vào file nào trong repo.

## 3. Nối database

1. Trong project, mở **Storage**, tạo một database **Neon** với gói **Free**, vùng **Singapore** cho gần với nơi chạy app (`sin1` trong `vercel.json`). Tắt **Auth**, vì app tự lo phần đăng nhập.
2. Ở trang xác nhận, nếu có mục **Credential Types** thì **bỏ chọn OIDC tokens**. Với lựa chọn đó, địa chỉ database không kèm mật khẩu, và app này không nối được. Build sẽ báo rõ nếu bạn lỡ chọn: xóa database đó rồi tạo lại.
3. Khi nối vào project, ở **Environments** **chỉ chọn Production**, bỏ Preview và Development. Không bật mục tạo nhánh database cho mỗi lần deploy, và để trống **Connection Name** (phần tiền tố tên biến).
4. Mở **Settings → Environment Variables** và kiểm tra: `DATABASE_URL`, `DATABASE_URL_UNPOOLED` cùng bốn biến `SYSTHINK_…` đều có nhãn Production.
5. Mở **Deployments**, chọn lần deploy đỏ mới nhất, bấm **Redeploy**. Biến mới chỉ có tác dụng với lần build sau.

Vì sao không chọn Preview? Preview là bản chạy thử của từng nhánh. Dùng chung database với Production thì một nhánh làm dở có thể đổi bảng của người dùng thật trước khi được merge. `vercel.json` cũng chỉ cho nhánh `main` tự deploy, nên các nhánh khác không build và không báo đỏ. Cái mất là không xem thử được một nhánh trên Vercel, nên hãy chạy nó bằng Docker trên máy.

Mỗi lần build, Vercel chạy migration rồi thử khởi động app. Một trong hai bước hỏng thì bản đang chạy vẫn giữ nguyên.

## 4. Kiểm tra sau khi lên

1. Mở `https://TÊN-MIỀN.vercel.app/healthz`. Thấy `{"status":"ok"}` là app đã đọc được database.
2. Mở tên miền, nhập email chủ app, lấy mã trong hộp thư. Lần đầu hãy xem cả mục Spam.
3. Có nút hình cái khiên (**Quản trị**) ở góc trên là bạn đã vào đúng vai chủ app.
4. Mở một cửa sổ ẩn danh. Bài học đọc được ngay, và ô **khách chưa đăng nhập** ở trang Quản trị lên 1 trong khoảng 10 giây. Đăng ký bằng một email khác thì ô **người dùng** lên 2.

Nếu người khác mở link mà bị đòi đăng nhập Vercel: vào **Settings → Deployment Protection**, chọn **Standard Protection**, và gửi họ tên miền chính chứ không phải link của một lần deploy.

### App chạy ở nước nào

Có ba nơi, và chỉ hai nơi sau quyết định app nhanh hay chậm:

| Nơi | Ở đâu | Xem ở |
| --- | --- | --- |
| Máy build | `iad1`, Washington. Dòng `Running build in Washington, D.C.` trong log là nói máy này. Nó chỉ đóng gói code rồi tắt | Log build |
| Máy chạy app | `sin1`, Singapore, theo dòng `regions` trong `vercel.json`. Đổi ở đó rồi merge, vì [gói Hobby chỉ chạy được ở một vùng](https://vercel.com/docs/functions/configuring-functions/region) | Trang Quản trị, dòng **App chạy ở …** |
| Database | Vùng bạn đã chọn khi tạo Neon. Không đổi được sau đó | Cũng ở dòng đó |

Mỗi trang hỏi database hai lượt. App ở Singapore mà database ở Mỹ thì mỗi lượt mất khoảng 0,2 giây trên đường đi, ở cùng Singapore thì gần như không mất gì. Trang Quản trị báo khi hai nơi xa nhau.

### Chuyển database về Singapore

Neon không đổi vùng của một database đã có được, nên phải tạo cái mới. App tự chép dữ liệu sang, và bạn không phải chạy lệnh nào:

1. Trong **Storage**, tạo một **Neon** mới như bước 3: gói Free, vùng **Singapore**, tắt Auth, bỏ chọn OIDC tokens. Database cũ để yên đó.
2. Khi nối vào project, chỉ chọn **Production**, và điền **Connection Name** là `NEW`. Vercel thêm `NEW_DATABASE_URL` bên cạnh `DATABASE_URL` cũ.
3. Mở **Deployments**, chọn lần mới nhất, bấm **Redeploy**. Lần build đó tạo bảng, chép dữ liệu của mọi người, rồi đọc lại và so từng dòng. Log ghi `Đã chép … dòng sang database mới. Đọc lại thấy khớp từng dòng.`
4. Mở trang Quản trị. Dòng **App chạy ở …** giờ phải ghi Singapore ở cả hai nơi. Không ai phải đăng nhập lại.
5. Dùng vài ngày thấy đủ dữ liệu rồi hãy xóa database cũ. Biến `NEW_DATABASE_URL` thì giữ nguyên.

Có một dòng không khớp thì build đỏ, database mới trở lại trống, và bản đang chạy vẫn dùng database cũ. App chỉ đọc database cũ, không sửa gì ở đó.

Cái mất: thứ ai đó viết trong một hai phút build có thể nằm lại ở database cũ. Hãy làm lúc vắng người.

### App chọn ngôn ngữ nào

Vercel ghi mã nước của người mở trang vào header [`x-vercel-ip-country`](https://vercel.com/docs/headers/request-headers). App đọc nó để chọn tiếng rồi bỏ đi, không lưu và không ghi vào log.

| Người mở trang | Thấy |
| --- | --- |
| Ở Việt Nam, Đức, Nhật… | Tiếng của nước đó |
| Ở nước nói nhiều thứ tiếng (Thụy Sĩ, Bỉ, Canada…) | Trình duyệt chọn giữa các tiếng của nước đó |
| Ở Đức mà trình duyệt đặt tiếng Việt | Tiếng Đức, kèm một dòng tiếng Việt mời đổi |
| Ở nước không nói thứ tiếng nào app có | Tiếng trình duyệt muốn, không có thì tiếng Anh |
| Đã tự chọn bằng nút quả địa cầu | Tiếng đã chọn, nhớ trong một năm |

Cái mất khi nhìn vị trí trước: người đang đi du lịch hoặc dùng VPN sẽ gặp tiếng của nơi đó ở lần đầu. Dòng mời đổi và nút quả địa cầu là để bù lại chỗ này.

Ngày và giờ cũng theo nơi người dùng ở. Lần mở đầu tiên app đoán theo header `x-vercel-ip-timezone`, từ lần bấm đầu tiên thì theo đúng múi giờ mà trình duyệt báo.

Thư chứa mã đăng nhập viết bằng thứ tiếng người đó đang xem. Thư báo cho chủ app luôn bằng tiếng Việt.

## 5. Người dùng và trang Quản trị

Ai cũng đọc được 17 bài học và chạy mô phỏng mà không cần tài khoản. Chỉ khi muốn lưu thứ gì đó mới phải đăng nhập.

Ai có email cũng tự đăng ký được: nhập đúng mã là vào luôn, không cần duyệt. Ở cuối trang Quản trị, bạn đổi được bất cứ lúc nào:

| Chế độ | Người lạ nhập email thì |
| --- | --- |
| **Cho vào luôn** (mặc định) | Nhập đúng mã là dùng được ngay |
| **Chờ tôi duyệt** | Nhập đúng mã rồi nằm trong danh sách chờ. Bạn nhận một email báo, và họ nhận một email khi được duyệt |
| **Không nhận** | Không nhận được gì. Chỉ email bạn tự thêm mới vào được |

Trang Quản trị cho thấy ai đang mở app ngay lúc này, lần dùng gần nhất, số thiết bị, số mục và số ký tự họ lưu. Nó **chỉ đếm**: câu truy vấn không kéo về cột nào có nội dung, và gate có test cho điều đó.

Số người đang mở app tự cập nhật mỗi 10 giây, tách riêng người dùng và khách chưa đăng nhập. Trình duyệt của mỗi người báo lại mỗi 30 giây khi tab đang hiện, và ngừng khi tab bị ẩn hoặc không ai chạm vào trong 10 phút. Người vừa đóng app còn được tính thêm khoảng một phút.

Khách được đếm bằng một chữ ký làm từ địa chỉ mạng và loại trình duyệt, đổi mỗi ngày, không dùng cookie. App không lưu địa chỉ mạng, nên không ai lần ra khách là ai. Cái mất là độ chính xác: hai người dùng cùng loại trình duyệt trong một nhà được đếm là một, và mỗi mạng chỉ được đếm tối đa 10 khách để không ai bơm số lên được.

Mỗi người có dữ liệu riêng. Khóa một người thì họ bị đăng xuất ngay, còn dữ liệu được giữ lại. Người dùng tự xóa được tài khoản cùng mọi dữ liệu ở trang Tài khoản, và nhắn bạn bằng nút **Nhắn admin** mà không thấy địa chỉ của bạn. Bạn trả lời thư đó thì họ sẽ thấy.

Muốn mang ghi chú từ máy cá nhân lên: tải JSON ở trang Dữ liệu, rồi nhập vào tài khoản còn trống.

## Giới hạn của gói miễn phí

Số liệu xem ngày 24/12/2026, có thể đổi: [Vercel Hobby](https://vercel.com/docs/plans/hobby), [Neon Free](https://neon.com/docs/introduction/plans).

| Hạn mức | Hết thì sao |
| --- | --- |
| Neon: 100 CU-giờ mỗi tháng, tức khoảng 400 giờ database thức | Database ngừng tới kỳ sau. Nó ngủ sau 5 phút không ai dùng, nên app cố ý không hỏi khi tab bị bỏ quên |
| Neon: 1 GB dữ liệu | Không ghi thêm được. Mỗi người bị chặn ở 5.000 mục và 5 triệu ký tự cho mỗi loại dữ liệu |
| Vercel: 1 triệu lượt gọi và 4 giờ CPU mỗi tháng | App tạm dừng. Một tab đang mở tốn khoảng 120 lượt mỗi giờ, trang Quản trị tốn thêm 360 |
| Gmail: khoảng 500 thư mỗi ngày | Không ai xin được mã. Người mới chỉ được dùng 60 thư mỗi ngày, nên tối đa khoảng 60 người đăng ký một ngày |

Gói Hobby của Vercel dành cho việc cá nhân, không dành cho kiếm tiền.

## Khi có lỗi

| Thấy | Nguyên nhân thường gặp |
| --- | --- |
| Build đỏ, "DATABASE_URL không có mật khẩu" | Database được tạo với OIDC tokens. Xóa đi, tạo lại và bỏ chọn mục đó |
| Build đỏ, "phải nối một database Postgres" | Chưa tạo Neon, chưa nối vào project, nối cho Preview thay vì Production, đã điền Connection Name, hoặc chưa bấm Redeploy sau khi nối |
| Build đỏ, "App không đọc …_DATABASE_URL" | Đang chuyển sang database mới mà Connection Name không phải `NEW`. Gỡ database đó khỏi project rồi nối lại |
| Build đỏ, "còn thiếu: …" | Chưa đặt đủ bốn biến ở bước 2, hoặc không đặt cho Production |
| Trang báo "Invalid host header" | Tên miền riêng chưa được khai. Thêm biến `SYSTHINK_HOSTS` bằng tên miền đó rồi redeploy |
| "Không gửi được thư" | Mật khẩu ứng dụng sai hoặc đã bị thu hồi |
| Không báo lỗi nhưng không có thư | Đã xin quá 5 mã trong một giờ, email bị khóa, hoặc hôm đó đã quá nhiều người lạ xin mã. App cố ý không nói rõ, để người lạ không dò được ai có tài khoản |

## Đăng nhập kiểu này an toàn đến đâu

Mã 8 số gửi qua Gmail, không phải nút "Đăng nhập với Google". App tin rằng **ai đọc được hộp thư thì đúng là chủ của nó**, nên an toàn ngang với hộp thư. Hãy bật xác minh 2 bước cho email của chủ app.

| Kẻ tấn công thử | App làm gì |
| --- | --- |
| Đoán mã | 8 chữ số, sai 5 lần là mã chết, sống 10 phút, dùng một lần. Có quá nhiều lần gõ sai trong ngày thì app gửi thư báo chủ app |
| Lấy trộm mã | Mã chỉ dùng được trên trình duyệt đã xin nó. Nhưng trang giả vẫn có thể xin mã thay bạn rồi lừa bạn đọc mã, nên đừng nhập mã ở tên miền khác |
| Lấy trộm cookie | JavaScript không đọc được cookie, và nó chỉ đi qua HTTPS. Trang Tài khoản cho đăng xuất từng thiết bị |
| Dò xem ai có tài khoản | Mọi email nhận cùng một câu trả lời |
| Bắt app gửi thư rác | Mỗi giờ 5 mã cho một email từ một mạng, 15 mã cho một email, 20 mã từ một mạng. Người lạ có tổng 60 mã mỗi ngày, nên không dùng hết hạn mức Gmail của người đã có tài khoản |
| Đăng ký hàng loạt để phá | Người lạ từ một mạng chỉ xin được 10 mã mỗi ngày, và mỗi tài khoản có giới hạn chỗ lưu |
| Dùng nút Nhắn admin để dội thư | 3 lời nhắn mỗi người mỗi ngày, 30 lời nhắn cho cả app |
| Đọc trộm database | Mã và phiên chỉ có ở dạng chữ ký. **Nhưng ghi chú thì đọc được**, vì app không mã hóa nội dung |
| Đọc log máy chủ | Chữ đang tìm, tên thẻ, thu nhập không nằm trên địa chỉ trang, và lỗi database không in giá trị ra log |

Những gì app không chặn được: kẻ xấu có nhiều mạng dùng hết 60 lượt đăng ký trong ngày (người đã có tài khoản vẫn vào được), người biết email của chủ app có thể xin mã liên tục từ nhiều mạng để bạn tạm không nhận được mã mới (thiết bị đang đăng nhập vẫn dùng bình thường), Gmail của bạn bị chiếm, mật khẩu database bị lộ, tài khoản Vercel hay GitHub bị chiếm. Hãy bật xác minh 2 bước ở cả bốn nơi.

Bản đầy đủ theo OWASP Top 10, kèm test canh từng mục, nằm ở [security.md](security.md).

## Sao lưu

Service `backup` của Docker không chạy ở đây. Bạn có hai lớp khác: Neon cho lùi database về một thời điểm trước đó (gói Free giữ 6 giờ, nên dữ liệu của người vừa xóa tài khoản cũng còn ở đó chừng ấy lâu), và nút **Tải JSON** để mỗi người tự giữ bản của mình ở ngoài.

## Đánh đổi

| Chọn | Được | Mất |
| --- | --- | --- |
| Vercel thay vì máy ảo | Không phải vá hệ điều hành, HTTPS có sẵn | Request đầu tiên sau lúc ngủ chậm hơn, và dữ liệu nằm ở một dịch vụ thứ hai |
| Mã qua email thay vì mật khẩu | Không có mật khẩu để lộ hay quên | Gmail hỏng thì không ai đăng nhập mới được. Ai đọc được hộp thư của bạn thì vào được app |
| Khóa theo từng người trong Postgres | Không cần Redis, luật "tối đa 3 thay đổi" vẫn đúng khi bấm hai lần cùng lúc | Các request của cùng một người phải xếp hàng |
| Merge vào `main` là deploy | Không có bước tay | Gate phải thật sự chặn được merge. Hãy đặt ruleset đòi check `gate` cho nhánh `main` |
