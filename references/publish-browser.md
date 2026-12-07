# Đăng TikTok bằng trình duyệt

Cần Playwright: `uv sync --extra browser` rồi `uv run playwright install chromium`. Profile trình duyệt (cookie) nằm ngoài repo (xem `docs/TECHNICAL.md`).

1. **Đăng nhập một lần**: `uv run nlm-tiktok browser login`. Cửa sổ trình duyệt mở; người dùng tự đăng nhập, xử lý CAPTCHA hoặc 2FA. Bạn không nhập mật khẩu và không tìm cách vượt CAPTCHA. Mã thoát 5 = hết thời gian chờ, hỏi người dùng đã xong chưa rồi chạy lại.
2. **Điền sẵn**: `uv run nlm-tiktok browser publish --video V --caption-file C`. Tải video, điền caption, rồi dừng trước nút Đăng (mã 3) và giữ cửa sổ để người dùng kiểm tra; họ cũng có thể bấm Đăng thủ công. Chỉ headed, không chạy ngầm.
3. **Đăng**: chỉ khi người dùng đồng ý, chạy lại thêm `--confirm`. Lệnh bấm Đăng đúng một lần.

Kết quả: `posted: true` kèm `evidence` mới được báo là đã đăng. Mã 4 (`posted: null`) nghĩa là không có bằng chứng: bảo người dùng mở TikTok Studio kiểm tra, không chạy lại `--confirm`. Mã 5 với "thiếu control" nghĩa là giao diện TikTok đổi; báo tên control thiếu, đề nghị đường Buffer hoặc tự đăng. Selector chưa được kiểm trên TikTok thật.
