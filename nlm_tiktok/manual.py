"""manual: package video + caption for hand upload. No network."""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

from . import common
from .common import CliError

GUIDE = """# Hướng dẫn đăng thủ công lên TikTok

1. Mở TikTok Studio (web: tiktok.com/tiktokstudio/upload, hoặc ứng dụng TikTok trên điện thoại).
2. Tải lên `video.mp4`.
3. Dán nội dung trong `caption.txt` vào ô mô tả.
4. Bật công tắc nhãn "Nội dung do AI tạo" (AI-generated content).
5. Kiểm tra lại, rồi bấm Đăng.
"""


def _manual(a) -> int:
    video = common.require_file(a.video, "video")
    cap_src = common.require_file(a.caption_file, "caption file")
    caption = common.read_caption(cap_src)
    root = Path(a.out_dir) if a.out_dir else None
    d = common.new_post_dir(a.name or (video.parent.name if video.stem == "video" else video.stem) or "manual", root)
    shutil.copyfile(video, d / "video.mp4")
    (d / "caption.txt").write_text(caption + "\n", encoding="utf-8")
    (d / "HUONG-DAN.md").write_text(GUIDE, encoding="utf-8")
    warnings = []
    if len(caption) > 2200:
        warnings.append(f"caption is {len(caption)} chars (> 2200)")
    if not _has_audio(d / "video.mp4"):
        warnings.append("video has no audio track")
    for w in warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    common.emit({"post_dir": str(d), "video": str(d / "video.mp4"),
                 "caption": str(d / "caption.txt"), "guide": str(d / "HUONG-DAN.md"),
                 "caption_length": len(caption),
                 "hashtags": len(re.findall(r"#\w+", caption, flags=re.UNICODE)),
                 "warnings": warnings})
    return common.OK


def _has_audio(p: Path) -> bool:
    common.need_tool("ffprobe")
    out = common.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                      "stream=codec_type", "-of", "json", str(p)]).stdout
    return bool(json.loads(out or "{}").get("streams"))


def register(sub) -> None:
    p = sub.add_parser("manual", help="Package video + caption + Vietnamese upload guide (no network)")
    p.add_argument("--video", required=True)
    p.add_argument("--caption-file", required=True)
    p.add_argument("--out-dir")
    p.add_argument("--name")
    p.set_defaults(func=_manual)
