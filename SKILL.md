---
name: nlm-tiktok
description: Tạo video TikTok bằng NotebookLM rồi đăng qua Buffer, đăng bằng trình duyệt, hoặc chuẩn bị gói để người dùng tự đăng; cũng dùng khi chỉ cần một chặng (tạo, chỉnh, caption, đăng, xem trạng thái).
---

# nlm-tiktok

Trả lời bằng tiếng Việt. Mọi lệnh chạy từ thư mục chứa file này: `uv run nlm-tiktok <lệnh>` (Windows và macOS giống nhau). Chưa cài: đọc `docs/TECHNICAL.md`. Kiểm tra môi trường trước: `uv run nlm-tiktok doctor --for <create|edit|buffer|browser|manual>`.

## Chọn đường

1. **Tạo video** (không có file sẵn): [references/create-video.md](references/create-video.md). Ra `posts/<ngày>-<slug>/{video.mp4,caption.txt}`.
2. **Chỉnh video** (chỉ khi người dùng yêu cầu cắt, đổi giọng, thêm nhạc): [references/video-editing.md](references/video-editing.md).
3. **Đăng**, chọn đúng một đường theo ý người dùng; mơ hồ thì hỏi:
   - Buffer (tự động sau xác nhận, hẹn giờ, draft, xem trạng thái): [references/publish-buffer.md](references/publish-buffer.md)
   - Trình duyệt (người dùng đăng nhập, tự xử lý CAPTCHA): [references/publish-browser.md](references/publish-browser.md)
   - Tự đăng (gói video + caption + hướng dẫn): [references/manual-export.md](references/manual-export.md)

"Toàn bộ quy trình" = 1 → 3, chuyển đúng `video.mp4` và `caption.txt` của bước trước sang bước sau. Đã có video: bắt đầu ở bước 3.

## Quy tắc cứng

- **Nguyên bản**: dùng video NotebookLM gốc. Cắt, đổi giọng, thêm nhạc chỉ khi được yêu cầu; mỗi bước ghi ra file mới, file gốc giữ nguyên.
- **Xác nhận**: lệnh đăng không có `--confirm` chỉ in bản xem trước (mã thoát 3) và không thay đổi gì. Cho người dùng xem bản xem trước (kênh, caption, video, chế độ), chỉ thêm `--confirm` sau khi họ đồng ý cho lần đăng đó. Mặc định Buffer là draft; `--mode now` chỉ khi họ nói rõ "đăng ngay".
- **Mã thoát** (agent rẽ nhánh theo mã): `0` xong · `1` lỗi, sửa rồi chạy lại được · `3` chờ xác nhận · `4` không rõ đã đăng hay chưa: kiểm tra bằng `buffer status` hoặc TikTok Studio, không chạy lại · `5` cần người: đăng nhập, CAPTCHA, giao diện đổi.
- **Bí mật**: khóa và cookie chỉ nằm trong biến môi trường hoặc profile trình duyệt ngoài repo. Không in, không ghi vào file, không yêu cầu dán vào chat.
- **Trung thực**: chỉ báo "đã đăng" khi lệnh trả bằng chứng (`published: true` hoặc `posted: true`). Nói rõ phần chưa kiểm: chưa nghe/xem video, chưa chạy trên Windows, giao diện TikTok chưa kiểm trực tiếp.
- Nhạc có giấy phép bắt buộc ghi credit: đưa credit vào caption (`--credit`).
