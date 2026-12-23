# systhink

Web app cá nhân để thực hành systems thinking trên vấn đề thật: ghi sự kiện, vẽ hệ thống, chọn một thay đổi, chờ hết độ trễ rồi mới đánh giá.

Hiện tại có khung app, gate và phần lõi gồm bảy quy tắc R1 đến R7 trong `src/systhink/domain`. Giao diện mới chỉ ghi được tên vấn đề, chưa nối với các quy tắc.

## Chạy

```sh
docker compose up --build
```

Mở http://127.0.0.1:8000. Dữ liệu nằm trong volume `systhink-data`, không nằm trong repo. App chưa có đăng nhập, nên đừng mở cổng ra ngoài máy của bạn.

## Gate

```sh
scripts/gate.sh            # cả năm lớp, giống hệt CI
scripts/gate.sh unit       # một lớp: static, unit, integration, fuzz, e2e
```

Cần [uv](https://docs.astral.sh/uv/) và Docker. Lớp fuzz cần Linux x86_64 hoặc WSL. Trước lần chạy e2e đầu tiên: `uv run --group e2e playwright install chromium`.

| Lớp | Chặn cái gì |
| --- | --- |
| static | Sai kiểu, sai định dạng, `domain` import thứ không được phép |
| unit | Sai luật trong `domain`, nhánh không có test |
| integration | Sai SQL, migration lệch với code, route sai |
| fuzz | Request lạ làm app lỗi 500 hoặc trả về thứ không có trong mô tả API |
| e2e | Image không chạy được, trang hỏng trên trình duyệt thật |

Quy tắc của gate: cùng một commit thì luôn cùng kết quả. Vì vậy không có retry, và fuzz dừng theo số ca chứ không theo thời gian. Việc phụ thuộc vào ngày hoặc may rủi (seed mới, mutation test, quét lỗ hổng) nằm ở `scripts/nightly.sh`.

- `scripts/prove_gate.py` cấy từng lỗi vào một bản sao và đòi đúng lớp phải đỏ.
- `scripts/check_repeatable.sh` chạy fuzz hai lần cùng lúc và so dấu vân tay bộ ca thử.

Khi luồng ban đêm tìm ra lỗi: viết ca đó thành test cố định trước, rồi mới sửa code.

## Cấu trúc

`domain` là luật thuần. `services` ghép luật thành thao tác. `adapters` và `web` là vỏ. Phụ thuộc chỉ đi từ vỏ vào lõi, và `import-linter` kiểm tra điều này.
