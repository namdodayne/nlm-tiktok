# Đăng qua Buffer

Buffer nhận file video trực tiếp qua API khi dùng key riêng; không cần lưu trữ ngoài hay URL công khai. Đã kiểm với Buffer thật: tải lên + tạo draft thành công.

## Đường chính: script + API key

Cần `BUFFER_API_KEY` trong môi trường (Buffer → Settings → API; scope gồm `assets:write` và `assets:read`). Phiên OAuth của Buffer MCP trong client không dùng chung với key này. Kiểm tra: `doctor --for buffer`. Không có key: nói người dùng tạo và đặt vào môi trường, không xin họ dán vào chat.

```
uv run nlm-tiktok buffer channels
uv run nlm-tiktok buffer publish --video V --caption-file C --channel "tên kênh" [--org ORG] [--mode draft|queue|now|schedule --due 2026-12-08T09:00:00+07:00]
uv run nlm-tiktok buffer status --video V
```

1. `channels` để lấy tên kênh TikTok và tổ chức; nói tên tổ chức và kênh với người dùng. Không đoán.
2. `publish` không `--confirm` in bản xem trước (mã 3), chưa tải lên. Cho người dùng xem, rồi chạy lại kèm `--confirm` sau khi họ đồng ý. Mặc định `draft`.
3. Video tạo bằng AI có cờ `--ai-generated` (mặc định bật).
4. `status`: `published: true` chỉ khi Buffer báo `sent` kèm `sentAt`. `sending` thì không tạo bài trùng. Trả `externalLink` nếu có.
5. Mã 4 (`unknown`): Buffer có thể đã nhận bài. Chạy `status`, hoặc nhờ người dùng xem Buffer; chỉ dùng `--force` khi họ đã kiểm và muốn tạo lại. Sổ ghi `buffer.json` cạnh video chặn đăng trùng.
6. Giới hạn: video ≤100 MB (tải một lần). Lớn hơn: nén lại bằng `edit` hoặc dùng đường tự đăng.

## Đường phụ: Buffer MCP (không có API key)

Công cụ MCP `create_post` chỉ nhận URL video công khai, không nhận file. Đường này cần người dùng tự có URL tải trực tiếp được (ví dụ bucket của họ); repo không gồm dịch vụ lưu trữ. Với URL đó: `get_account`, `list_channels`, chọn đúng kênh TikTok, xin xác nhận ngay trước mỗi `create_post`/`edit_post`/`delete_post` (mỗi lần xác nhận chỉ áp một lần), tạo draft trước (`saveToDraft=true`), `metadata.tiktok.isAiGenerated=true`, rồi theo dõi bằng `get_post`. Sau khi xong, tắt quyền public của URL tạm.
