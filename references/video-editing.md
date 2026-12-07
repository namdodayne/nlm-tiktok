# Chỉnh video (chỉ khi được yêu cầu)

Mỗi lệnh ghi file mới cạnh file vào (`video.trim.mp4`, ...) và từ chối ghi đè khi thiếu `--force`. File gốc không đổi. Chuyển file kết quả sang bước đăng bằng `--video`.

| Việc | Lệnh |
|---|---|
| Xem thông số | `edit probe VIDEO` |
| Cắt | `edit trim VIDEO --start 3.5 [--end 40]` |
| Tạo giọng | `edit tts --text-file loi.txt --engine vieneu\|edge --voice V --out loi.wav` |
| Thay giọng | `edit replace-audio VIDEO --audio loi.wav [--fit none\|pad\|trim]` |
| Thêm nhạc | `edit mix-music VIDEO --music nhac.mp3 [--volume 0.15] --credit "Tên - tác giả - giấy phép"` |

## Đổi giọng

1. Lấy lời cần đọc: kịch bản người dùng đưa, hoặc transcript NotebookLM. Không có lời đáng tin thì xin người dùng; không đoán.
2. Hỏi giọng nếu chưa chọn. Hai nguồn riêng:
   - `vieneu` (giọng như Trúc Ly, Thiện Minh, Xuân Vĩnh, Quốc Tuấn, Ngọc Linh): dịch vụ HTTPS tự dựng. Cần env `TTS_URL`, `TTS_API_KEY`, và `CF_ACCESS_CLIENT_ID` + `CF_ACCESS_CLIENT_SECRET` nếu có Cloudflare Access. Nạp env từ file `.env` của dịch vụ (trên máy chủ chứa nó, `source .env`), không dán giá trị vào lệnh hay chat.
   - `edge` (`vi-VN-NamMinhNeural`, Microsoft): văn bản gửi tới Microsoft. Cần `uv sync --extra voice`, hoặc Docker image trong `voice-tools/`.
3. `tts` → `replace-audio`. Lệnh cảnh báo khi thời lượng audio và video lệch >0.5s; lúc đó hỏi người dùng chọn `--fit`.
4. Không có tách nhạc nền khỏi lời: `replace-audio` thay toàn bộ âm thanh gốc. Nói rõ điều này nếu video gốc có nhạc.

Hoàn tất khi: `edit probe` trên file mới khớp kỳ vọng (thời lượng, có hình và tiếng) và bạn nêu những gì chưa nghe hay xem.
