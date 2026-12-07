<div align="center">

<img src="assets/logo.svg" alt="nlm-tiktok" width="520">

**Chủ đề → AI → NotebookLM → video → TikTok**

Nói chủ đề, nhận video. Bạn duyệt rồi mới đăng.

[![License: MIT](https://img.shields.io/badge/license-MIT-7c5cff.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-ff4d8d.svg)
![macOS | Windows](https://img.shields.io/badge/macOS%20%7C%20Windows-chưa%20thử%20Windows-lightgrey.svg)

<img src="assets/demo.gif" alt="Video ví dụ" width="220">

*Ví dụ do tool tạo từ chủ đề "kỹ thuật đầu bút chì khi thi TOEIC": [xem video đầy đủ](assets/demo.mp4) · [bài đã đăng trên TikTok](https://www.tiktok.com/@mac_stidio/video/7716418183367789844)*

</div>

Biến một chủ đề thành video TikTok, rồi đăng lên TikTok, gần như không cần tự tay làm các bước. Bạn chỉ cần nói với trợ lý AI (ví dụ Antigravity, Claude Code) bạn muốn video về gì.

## Nó làm được gì?

1. **Tạo video.** Bạn đưa chủ đề, ví dụ "mẹo đầu bút chì khi thi TOEIC". [NotebookLM](https://notebooklm.google.com) của Google tìm tài liệu, rồi làm một video dọc ngắn bằng tiếng Việt, kèm sẵn caption và hashtag.
2. **Chỉnh sửa (không bắt buộc).** Cắt bớt, đổi giọng đọc, thêm nhạc nền. Chỉ làm khi bạn yêu cầu. Mặc định video giữ nguyên như NotebookLM tạo.
3. **Đăng.** Chọn một trong ba cách:

| Cách | Hợp với ai | Cần gì |
|---|---|---|
| **Buffer** | Muốn đăng tự động, hẹn giờ, hoặc để bản nháp xem trước | Tài khoản [Buffer](https://buffer.com) đã nối TikTok, và một "API key" |
| **Trình duyệt** | Không dùng Buffer | Tự đăng nhập TikTok trên cửa sổ trình duyệt hiện ra |
| **Tự đăng** | Muốn tự bấm đăng trên điện thoại | Không cần gì thêm; tool gói sẵn video, caption và hướng dẫn |

## Luôn hỏi bạn trước khi đăng

Tool **không bao giờ tự đăng**. Nó cho bạn xem trước (kênh nào, caption gì, video nào), và chỉ đăng khi bạn đồng ý. Với Buffer, mặc định chỉ tạo **bản nháp**; muốn đăng thật bạn phải nói rõ "đăng ngay".

Khi TikTok hoặc Google đòi đăng nhập hay CAPTCHA, tool dừng lại và chờ bạn tự làm. Nó không cố vượt qua.

## Cách nhanh: để trợ lý tự cài

Mở trợ lý AI (Antigravity, Claude Code...) và dán đoạn sau:

```text
Cài giúp tôi skill nlm-tiktok từ https://github.com/namdodayne/nlm-tiktok

1. Clone repo về một thư mục cố định, rồi đọc SKILL.md và docs/TECHNICAL.md (mục cài đặt).
2. Kiểm tra máy đã có uv và ffmpeg chưa. Thiếu thì cài (Mac: brew; Windows: winget), báo tôi trước khi cài.
3. Trong thư mục repo, chạy `uv sync`, rồi `uv tool install notebooklm-py`.
4. Đặt thư mục repo thành skill của bạn: chép hoặc tạo liên kết vào thư mục skills của trợ lý này, tên `nlm-tiktok`. Không biết thư mục đó ở đâu thì hỏi tôi.
5. Chạy `uv run nlm-tiktok doctor --for all`, rồi báo tôi mục nào còn thiếu kèm lệnh sửa.
6. Việc cần tôi tự làm: chạy `notebooklm login` (đăng nhập Google), và nếu dùng Buffer thì tự dán API key vào file .env (chép từ .env.example). Hướng dẫn tôi từng bước, đừng bảo tôi dán key vào chat và đừng đọc giá trị trong .env.
7. Không tạo video, không đăng bài và không tạo bản nháp khi tôi chưa yêu cầu. Cuối cùng tóm tắt những gì đã cài và những gì chưa kiểm được.
```

## Bắt đầu (làm tay)

Bạn cần máy Mac hoặc Windows và một trợ lý AI chạy được lệnh (ví dụ Antigravity, [Claude Code](https://claude.com/claude-code)).

1. Cài hai công cụ nền: `uv` và `ffmpeg`.
   - Mac: `brew install uv ffmpeg`
   - Windows (PowerShell): `winget install astral-sh.uv` rồi `winget install Gyan.FFmpeg`
2. Tải thư mục này về, mở terminal trong đó và gõ `uv sync`.
3. Đăng nhập NotebookLM một lần: `uv tool install notebooklm-py`, rồi `notebooklm login` (một cửa sổ mở ra để bạn đăng nhập Google).
4. Cho trợ lý AI biết thư mục này là một "skill". Chép hoặc tạo liên kết thư mục này vào thư mục skills của trợ lý: `~/.claude/skills/nlm-tiktok` (Claude Code) hoặc `~/.agents/skills/nlm-tiktok`. Với Antigravity và trợ lý khác, đặt vào thư mục skills theo hướng dẫn của chính trợ lý đó.
5. Gõ `uv run nlm-tiktok doctor --for all`. Tool kiểm tra máy bạn và in đúng lệnh còn thiếu.

**Chỉ cần Buffer:** vào Buffer → Settings → API, tạo key (tick quyền đọc tài khoản, đọc/ghi file, đọc/ghi bài). Chép `.env.example` thành `.env` và dán key vào sau `BUFFER_API_KEY=`. File `.env` không bao giờ được đưa lên GitHub.

## Cách dùng

Chỉ cần nói với trợ lý AI, ví dụ:

- "Làm video TikTok về quy tắc 20-20-20 cho mắt."
- "Cắt 3 giây đầu rồi tạo bản nháp trên Buffer."
- "Đóng gói video này để tôi tự đăng."
- "Bài hôm qua đã đăng chưa?"

Trợ lý sẽ chọn bước phù hợp, đưa bạn xem trước và hỏi trước khi đăng.

## Cần biết

- Việc tạo video mất vài phút đến vài chục phút.
- Tool không cam kết chạy trơn tru 100%: đăng nhập, CAPTCHA, hoặc TikTok đổi giao diện đều có thể bắt bạn can thiệp.
- Chưa thử trên Windows. Đường đăng bằng trình duyệt chưa thử trên TikTok thật; đường Buffer đã thử với Buffer thật (tải lên, nháp, đăng).
- Video do AI tạo nên được gắn nhãn "nội dung do AI tạo". Tool tự bật nhãn này khi đăng qua Buffer.
- Nhạc có giấy phép (như CC BY) phải ghi credit trong caption.

## Dành cho người làm kỹ thuật

Chi tiết lệnh, cấu hình, mã thoát, cấu trúc mã và cách chạy test: [docs/TECHNICAL.md](docs/TECHNICAL.md). Hướng dẫn cho agent: [SKILL.md](SKILL.md).

## Giấy phép

[MIT](LICENSE).
