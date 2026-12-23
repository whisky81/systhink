# Đưa lên máy chủ

Một máy ảo Linux nhỏ là đủ: app, Caddy và job sao lưu chạy bằng Docker Compose.

```
trình duyệt ──HTTPS──> Caddy (web) ──HTTP nội bộ──> app ──> systhink-data
                                                    backup ─┘──> systhink-backups
```

Caddy giống một middleware đứng trước cả app: lo chứng chỉ, nén, giới hạn kích thước request, rồi mới chuyển tiếp.

## Cần có

- Một máy ảo có Docker và Docker Compose 2.24.4 trở lên, tường lửa chỉ mở cổng 22, 80 và 443.
- Một tên miền có bản ghi A trỏ tới IP của máy đó.

## Các bước

```sh
git clone https://github.com/whisky81/systhink && cd systhink
cp .env.example .env
docker build -t systhink:local .
docker run --rm -it systhink:local python -m systhink.tools password
nano .env                      # điền SYSTHINK_DOMAIN và dòng vừa in ra
docker compose up -d --wait    # xong khi cả ba service đều healthy hoặc running
```

Mở `https://tên-miền`. Lần đầu, Caddy cần khoảng nửa phút để xin chứng chỉ.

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

Gate chạy đúng quy trình này ở mỗi PR, trong `tests/e2e/test_cloud.py`. Dù vậy, hãy tự tập một lần: bản sao lưu chưa từng khôi phục thử thì mới chỉ là hy vọng.

## Theo dõi

- `docker compose ps`: `app` unhealthy là không đọc được database, `backup` unhealthy là đã hơn 26 giờ chưa có bản mới.
- `docker compose logs -f web`: log truy cập dạng JSON. Mỗi service giữ tối đa 30 MB log.
- `https://tên-miền/healthz` trả 200 khi app đọc được dữ liệu. Trỏ một dịch vụ uptime bên ngoài vào đây, vì máy chủ chết thì không tự báo được.

## Đánh đổi đã chọn

| Chọn | Được | Mất |
| --- | --- | --- |
| SQLite trên một máy | Không phải nuôi server database, sao lưu là một file | Không chạy được hai bản app song song, cập nhật có vài giây gián đoạn |
| Phiên đăng nhập có chữ ký, server không lưu | Khởi động lại không ai bị đăng xuất | Không hủy riêng được một phiên. Mất thiết bị thì phải đổi mật khẩu |
| Giới hạn đoán mật khẩu theo địa chỉ, nhớ trong RAM | Không cần Redis | Khởi động lại là đếm lại từ đầu, kẻ có nhiều địa chỉ thử được nhiều hơn |
