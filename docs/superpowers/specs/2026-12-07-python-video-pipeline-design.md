# Pipeline video Python: ba cách xuất bản

## Mục tiêu

Một agent skill `nlm-tiktok` có thể đóng gói và di chuyển, điều phối tạo video từ NotebookLM rồi đăng qua Buffer, đăng với trình duyệt, hoặc chuẩn bị gói để người dùng tự đăng. Script Python là công cụ cho skill và cũng có thể chạy trực tiếp trên Windows và macOS. Mặc định giữ video gốc; thay giọng và cắt là tùy chọn.

## Các lựa chọn và phạm vi

- Buffer: tải file lên Buffer, chọn kênh TikTok đã kết nối, cho xem caption và xác nhận trước khi đăng, theo dõi kết quả. Buffer hiện có API upload file trực tiếp; R2 không cần cho nhánh này nếu API và quyền tài khoản hỗ trợ.
- Trình duyệt: mở TikTok với phiên người dùng, tải video và nhập caption; cho người dùng kiểm tra, chỉ đăng theo xác nhận. Tạm dừng khi cần đăng nhập, CAPTCHA hoặc có lỗi giao diện; không tìm cách vượt bảo vệ. Không báo thành công nếu không có bằng chứng.
- Tự đăng: tạo thư mục chứa video, caption có hashtag và hướng dẫn ngắn, không đăng lên dịch vụ.
- Tạo video bằng NotebookLM hoặc dùng file có sẵn. Tùy chọn cắt và dùng TTS Việt khi người dùng yêu cầu. Giọng NamMinh và VieNeu là hai nguồn riêng; không giả định tách được nhạc nền khỏi lời.

## Thiết kế

Repo chứa `SKILL.md` làm entrypoint cho agent, các hướng dẫn bổ sung theo nhánh và script Python với các lệnh con rõ ràng. Skill lựa chọn các bước theo yêu cầu và gọi script, không yêu cầu người dùng tự ghép lệnh. Dùng `notebooklm-py`/CLI, FFmpeg và thư viện trình duyệt được chỉ định rõ. Buffer API dùng key riêng; không phụ thuộc phiên MCP của client. Phiên trình duyệt, token, key và video không được commit; cấu hình không chứa secret và có mẫu hướng dẫn cài đặt. Tên kênh, đường dẫn, host, tiếng nói và thư mục output không gắn cứng theo máy này. Có thể đóng gói plugin hoặc bổ sung adapter MCP sau khi skill và script ổn định; cấu hình MCP tham khảo đã tạo là tùy chọn, không phải một phiên xác thực hợp nhất.

Không hứa toàn bộ luồng luôn chạy 100% không cần người: Google/TikTok có thể yêu cầu đăng nhập hoặc CAPTCHA, API và mạng có thể lỗi. Tránh đăng trùng khi không rõ kết quả lần trước; mặc định không xuất bản cho đến khi có yêu cầu và xác nhận.

## Kiểm thử và bàn giao

Kiểm thử CLI bằng các dịch vụ giả lập, bao gồm thất bại upload, sai kênh, xác nhận, trạng thái chưa rõ và xuất package. Kiểm tra FFmpeg với video mẫu. Kiểm tra tích hợp thật khi có quyền, không tự tạo bài công khai để kiểm thử. Tài liệu hướng dẫn cài, đăng nhập, các lệnh và cách chạy trên Windows/macOS; báo chính xác phần chưa xác minh trên Windows hoặc dịch vụ thật.
