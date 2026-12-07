# nlm-tiktok: tài liệu kỹ thuật

[← Về README](../README.md)

Agent skill (`SKILL.md`) + CLI Python: tạo video TikTok bằng NotebookLM, rồi đăng theo một trong ba cách:

| Đường | Lệnh | Ghi chú |
|---|---|---|
| Buffer | `buffer publish` | Tải file trực tiếp lên Buffer qua API, tạo draft/đăng sau `--confirm`. Cần `BUFFER_API_KEY`. |
| Trình duyệt | `browser publish` | Playwright, profile đã đăng nhập. Người dùng tự xử lý đăng nhập/CAPTCHA. |
| Tự đăng | `manual` | Gói video + caption + hướng dẫn, không dùng mạng. |

Mặc định dùng video NotebookLM nguyên bản. Cắt, đổi giọng, thêm nhạc là lệnh `edit` riêng, chỉ chạy khi cần. Không có bước nào đăng nếu chưa có `--confirm`.

## Cài đặt

Cần: [uv](https://docs.astral.sh/uv/), FFmpeg (có `ffprobe`), Python ≥3.10 (uv tự lo).

| | macOS | Windows (PowerShell) |
|---|---|---|
| uv | `brew install uv` | `winget install astral-sh.uv` |
| FFmpeg | `brew install ffmpeg` | `winget install Gyan.FFmpeg` |

```
uv sync                                  # lõi, không phụ thuộc ngoài
uv sync --extra browser                  # thêm Playwright (đường trình duyệt)
uv run playwright install chromium       # hoặc dùng Chrome có sẵn
uv sync --extra voice                    # thêm edge-tts (giọng NamMinh)
uv tool install notebooklm-py            # NotebookLM CLI (cần cho `create`)
notebooklm login                         # người dùng tự đăng nhập Google
uv run nlm-tiktok doctor --for all       # kiểm tra, in đúng lệnh còn thiếu
```

## Cấu hình và bí mật

Sao `.env.example` thành `.env` rồi chạy `uv run --env-file .env nlm-tiktok ...` (hoặc đặt biến môi trường theo cách của hệ điều hành). Khóa chỉ đọc từ môi trường: không có tham số dòng lệnh nhận khóa, không ghi khóa vào log hay file kết quả. Cookie TikTok nằm trong profile trình duyệt ngoài repo (macOS `~/Library/Application Support/nlm-tiktok`, Windows `%LOCALAPPDATA%\nlm-tiktok`, Linux `~/.local/share/nlm-tiktok`; đổi bằng `NLM_TIKTOK_PROFILE`). `.gitignore` chặn `.env`, video, âm thanh và `posts/`.

## Dùng nhanh

```
uv run nlm-tiktok create "quy tắc 20-20-20 cho mắt"        # -> posts/<ngày>-<slug>/
uv run nlm-tiktok buffer channels
uv run nlm-tiktok buffer publish --video posts/X/video.mp4 --caption-file posts/X/caption.txt --channel "tên kênh"
uv run nlm-tiktok buffer publish ... --confirm             # sau khi xem bản xem trước
uv run nlm-tiktok buffer status --video posts/X/video.mp4
```

Mã thoát: 0 xong · 1 lỗi · 3 chờ `--confirm` · 4 không rõ kết quả (không chạy lại mù) · 5 cần người (đăng nhập/CAPTCHA/giao diện đổi). Chi tiết từng đường: thư mục [`references/`](../references).

## Dùng như agent skill

Trỏ agent tới thư mục này (Claude: copy hoặc symlink vào `~/.claude/skills/nlm-tiktok`, hoặc `~/.agents/skills/`). Agent đọc `SKILL.md`, chọn đường và gọi CLI.

Buffer MCP là đường phụ: công cụ `create_post` chỉ nhận URL công khai, không nhận file; xem [`references/publish-buffer.md`](../references/publish-buffer.md).

## Kiểm thử

```
uv run python -m unittest discover -s tests
```

Test dùng server HTTP giả (Buffer, TTS), lệnh `notebooklm` giả và trang HTML cục bộ (trình duyệt). Chưa kiểm: Windows, Buffer thật (upload + đăng), TikTok thật, NotebookLM đầu–cuối. Không test nào đăng bài công khai.

## Giới hạn

- Google/TikTok có thể đòi đăng nhập hoặc CAPTCHA bất cứ lúc nào; luồng không đảm bảo chạy hoàn toàn không cần người.
- Selector TikTok Studio là phỏng đoán chưa kiểm trực tiếp; khi giao diện đổi, lệnh dừng trước khi bấm Đăng.
- Buffer: video ≤100 MB (một request). Kênh TikTok có thể chỉ cho phép chế độ nhắc (notification) tùy cấu hình Buffer.
- Đổi giọng thay toàn bộ âm thanh; không tách nhạc nền.

## Cấu trúc mã

| Module | Việc |
|---|---|
| `nlm_tiktok/__main__.py` | CLI, gom các lệnh con, đổi lỗi thành mã thoát |
| `common.py` | Mã thoát, chạy lệnh con không qua shell, thư mục bài đăng `posts/<ngày>-<slug>` |
| `notebook.py` | `create`, `caption`: bọc CLI `notebooklm` |
| `edit.py` | `edit probe/trim/replace-audio/mix-music/tts` (FFmpeg, VieNeu, edge-tts) |
| `buffer.py` | `buffer channels/publish/status`: tải file (tus, một request) rồi GraphQL `createPost`, có sổ ghi `buffer.json` chống đăng trùng |
| `browser.py` | `browser login/publish`: Playwright, profile cố định, selector gom ở `SELECTORS` |
| `manual.py` | `manual`: gói video + caption + hướng dẫn |
| `doctor.py` | `doctor`: kiểm tra môi trường |

Thiết kế gốc: [`docs/superpowers/specs/2026-12-07-python-video-pipeline-design.md`](superpowers/specs/2026-12-07-python-video-pipeline-design.md). Hướng dẫn dành cho agent: [`SKILL.md`](../SKILL.md).
