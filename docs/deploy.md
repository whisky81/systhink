# Đưa lên máy chủ

Cách nhận người mới và mức an toàn của đăng nhập nằm ở [vercel.md](vercel.md#5-người-dùng-và-trang-quản-trị). Muốn dùng Vercel thì xem [vercel.md](vercel.md). Trang này dành cho máy ảo của riêng bạn.

Một máy ảo Linux nhỏ là đủ: app, Caddy và job sao lưu chạy bằng Docker Compose.

```
trình duyệt ──HTTPS──> Caddy (web) ──HTTP nội bộ──> app ──> systhink-data
                                                    backup ─┘──> systhink-backups
```

Caddy giống một middleware đứng trước cả app: lo chứng chỉ, nén, giới hạn kích thước request, rồi mới chuyển tiếp.

## Cần có

- Một máy ảo có Docker và Docker Compose 2.24.4 trở lên, tường lửa chỉ mở cổng 22, 80 và 443.
- Một tên miền có bản ghi A trỏ tới IP của máy đó.
- Một [mật khẩu ứng dụng Gmail](vercel.md#1-tạo-mật-khẩu-ứng-dụng-gmail) để gửi mã đăng nhập.

## Các bước

```sh
git clone https://github.com/whisky81/systhink && cd systhink
cp .env.example .env
nano .env                      # điền tên miền, email chủ app, khóa bí mật và Gmail
docker compose up -d --build --wait    # xong khi cả ba service đều healthy hoặc running
```

Mở `https://tên-miền`. Lần đầu, Caddy cần khoảng nửa phút để xin chứng chỉ.

App ở đây chọn tiếng theo trình duyệt, vì máy ảo không biết khách ở nước nào. Ai cũng đổi được bằng nút quả địa cầu.

Mang dữ liệu từ máy cá nhân lên: ở trang Dữ liệu của máy cá nhân, tải JSON, rồi nhập vào app trên máy chủ khi nó còn trống.

Cập nhật: `git pull && docker compose up -d --build --wait`. Migration chạy lúc app khởi động. Hãy sao lưu trước.

## Sao lưu ra ngoài máy chủ

Volume `systhink-backups` nằm cùng ổ đĩa với dữ liệu. Nó cứu bạn khi xóa nhầm, không cứu được khi mất máy. Hãy để máy cá nhân **kéo** bản sao về mỗi ngày bằng cron:

```sh
ssh may-chu 'cd systhink && docker compose exec -T backup sh -c "cat \$(ls -1 /backups/systhink-*.db | tail -1)"' > ~/systhink-backup-$(date +%F).db
```

Kéo về thay vì để máy chủ đẩy đi: nếu máy chủ bị chiếm, kẻ đó không có quyền xóa bản sao của bạn. Đổi lại, máy cá nhân tắt thì hôm đó không có bản mới.

## Khôi phục trên máy sạch

Làm các bước cài đặt ở trên, rồi:

```sh
docker compose cp ~/systhink-backup-2026-12-23.db backup:/backups/kéo-về.db
docker compose exec backup python -m systhink.tools restore /backups/kéo-về.db
```

Bản sao lưu làm từ phiên bản app cũ hơn thì chạy thêm `docker compose restart app`, để app nâng cấp bảng lúc khởi động.

Gate chạy đúng quy trình này ở mỗi PR, trong `tests/e2e/test_cloud.py`. Dù vậy, hãy tự tập một lần: bản sao lưu chưa từng khôi phục thử thì mới chỉ là hy vọng.

## Theo dõi

- `docker compose ps`: `app` unhealthy là không đọc được database, `backup` unhealthy là đã hơn 26 giờ chưa có bản mới.
- `docker compose logs -f web`: log truy cập dạng JSON. Mỗi service giữ tối đa 30 MB log.
- `https://tên-miền/healthz` trả 200 khi app đọc được dữ liệu. Trỏ một dịch vụ uptime bên ngoài vào đây, vì máy chủ chết thì không tự báo được.

## Đánh đổi đã chọn

| Chọn | Được | Mất |
| --- | --- | --- |
| SQLite trên một máy | Không phải nuôi server database, sao lưu là một file | Không chạy được hai bản app song song, cập nhật có vài giây gián đoạn |
| Phiên đăng nhập nằm trong database | Đăng xuất được từng thiết bị, khóa một người có tác dụng ngay | Mỗi request đọc thêm hai dòng. Khôi phục bản sao lưu cũ cũng làm sống lại phiên cũ và người đã khóa sau đó: hãy xem lại danh sách, và đổi `SYSTHINK_SECRET` nếu cần đăng xuất tất cả |
