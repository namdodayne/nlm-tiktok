# Tạo video bằng NotebookLM

```
uv run nlm-tiktok create "chủ đề" --instructions "hướng dẫn thêm cho video" [--slug ten] [--no-research] [--source URL|FILE ...]
```

Lệnh tạo notebook, tìm và nhập nguồn web, tạo video dọc ngắn tiếng Việt, tải về và viết caption (≤150 ký tự + tối đa 5 hashtag). Kết quả JSON có `post_dir`, `video`, `caption`, `notebook`, `warnings`. Mất vài phút tới hàng chục phút; chờ lệnh kết thúc.

Hoàn tất khi: `posts/<ngày>-<slug>/video.mp4` và `caption.txt` tồn tại, `probe` báo video dọc, và mọi `warnings` đã được nêu với người dùng (video không dọc hoặc >60s).

- Chưa đăng nhập NotebookLM hoặc cookie hết hạn: người dùng chạy `notebooklm login` (mở trình duyệt, họ tự đăng nhập Google), rồi `notebooklm auth check`.
- Lệnh thất bại giữa chừng in id notebook đã tạo. Báo id đó; dùng lại notebook thay vì tạo mới khi người dùng muốn thử lại.
- Viết lại caption cho notebook có sẵn: `uv run nlm-tiktok caption --notebook ID --post-dir DIR`.
- NotebookLM tự mở rộng nội dung từ nguồn. Báo rõ bạn chưa xem hay nghe video, trừ khi đã kiểm tra.
