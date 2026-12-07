# Công cụ giọng nói

Build một lần: `docker build -t nlm-voice-tools voice-tools`

Chạy `edge-tts` với thư mục làm việc gắn vào `/work`; gắn một thư mục cache vào `/cache/huggingface` khi dùng faster-whisper để giữ mô hình giữa các lần chạy. Cả hai bước tải giọng/mô hình đều cần mạng; văn bản gửi tới dịch vụ Microsoft khi dùng edge-tts.
