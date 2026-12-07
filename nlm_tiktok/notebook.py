"""create / caption: drive the `notebooklm` CLI to make a video + caption."""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

from . import common
from .common import CliError

AUTH_HINT = "Run `notebooklm login` then `notebooklm auth check`."
CAPTION_PROMPT = (
    "Viết caption TikTok tiếng Việt cho video về chủ đề này: một câu hook tối đa 150 ký tự, "
    "rồi một dòng tối đa 5 hashtag. Chỉ trả về caption, không giải thích.")


def _nlm(step: str, args: list[str], timeout: int | None = None):
    """Run notebooklm; return parsed JSON (or raw text when not JSON)."""
    p = common.run(["notebooklm", *args], timeout=timeout, check=False)
    out = (p.stdout or "").strip()
    if p.returncode != 0:
        msg = (p.stderr or out).strip()[-500:]
        low = msg.lower()
        hint = f" {AUTH_HINT}" if any(k in low for k in ("auth", "login", "cookie", "expired")) else ""
        raise CliError(f"step '{step}' failed (exit {p.returncode}): {msg}{hint}")
    try:
        return json.loads(out)
    except ValueError:
        return out


def _find(data, *keys):
    """First non-empty value for any key, at top level or one dict level down."""
    if isinstance(data, dict):
        for k in keys:
            if data.get(k):
                return data[k]
        for v in data.values():
            if isinstance(v, dict):
                r = _find(v, *keys)
                if r:
                    return r
    return None


def _need_id(step: str, data, *keys) -> str:
    v = _find(data, *keys)
    if not v:
        raise CliError(f"step '{step}': no {'/'.join(keys)} in notebooklm output")
    return str(v)


def normalize_caption(raw: str, credit: str | None = None) -> str:
    lines = [l.strip() for l in raw.replace("\r", "").split("\n") if l.strip()]
    tags: list[str] = []
    for t in re.findall(r"#\w+", raw, flags=re.UNICODE):
        if t.lower() not in [x.lower() for x in tags]:
            tags.append(t)
    hook = ""
    for l in lines:
        text = re.sub(r"#\w+", "", l, flags=re.UNICODE).strip()
        if text:
            hook = text
            break
    if not hook:
        raise CliError("empty caption from notebooklm ask")
    if len(hook) > 150:
        hook = hook[:149].rstrip() + "…"
    out = hook + ("\n" + " ".join(tags[:5]) if tags else "")
    return out + ("\n\n" + credit if credit else "")


def _ask_caption(nb: str, topic: str | None, credit: str | None) -> str:
    prompt = CAPTION_PROMPT + (f" Chủ đề: {topic}." if topic else "")
    # never --new: it deletes the server-side conversation
    data = _nlm("caption", ["ask", "-n", nb, "--json", prompt], timeout=300)
    ans = data if isinstance(data, str) else _find(data, "answer", "text", "response")
    if not ans:
        raise CliError("empty caption from notebooklm ask")
    return normalize_caption(str(ans), credit)


def probe(video: Path) -> dict:
    common.need_tool("ffprobe")
    p = common.run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                    "-of", "json", str(video)])
    d = json.loads(p.stdout or "{}")
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    dur = (d.get("format") or {}).get("duration") or v.get("duration")
    return {"width": v.get("width"), "height": v.get("height"),
            "duration": float(dur) if dur else None}


def _create(a) -> int:
    topic = a.topic
    created: dict = {}
    try:
        return _create_inner(a, topic, created)
    except CliError as e:
        if created:
            print(f"Created so far (resume with these ids): {json.dumps(created)}", file=sys.stderr)
        raise CliError(str(e), e.code)


def _create_inner(a, topic: str, created: dict) -> int:
    common.need_tool("notebooklm")
    common.need_tool("ffprobe")
    t = str(a.timeout)
    nb = _need_id("create", _nlm("create", ["create", f"TikTok: {topic}", "--json"]), "id")
    created["notebook"] = nb
    if not a.no_research:
        r = _nlm("research-start", ["source", "add-research", topic, "-n", nb, "--mode", "fast",
                                    "--no-wait", "--json"])
        run_id = _find(r, "poll_task_id", "task_id", "run_id")
        w = ["research", "wait", "-n", nb, "--import-all", "--timeout", t, "--json"]
        if run_id:
            w += ["--run-id", str(run_id)]
        res = _nlm("research-wait", w, timeout=a.timeout * 2 + 60)
        srcs = (res.get("imported_sources") or res.get("sources") or res.get("imported") or []) \
            if isinstance(res, dict) else []
        for s in srcs:
            sid = s.get("id") or s.get("source_id") if isinstance(s, dict) else s
            if sid:
                _nlm("source-wait", ["source", "wait", str(sid), "-n", nb, "--timeout", "300"],
                     timeout=360)
    for s in a.source or []:
        added = _nlm("source-add", ["source", "add", s, "-n", nb, "--json"], timeout=300)
        sid = _find(added, "source_id", "id")
        if sid:
            _nlm("source-wait", ["source", "wait", str(sid), "-n", nb, "--timeout", "300"], timeout=360)
    prompt = (f"Video TikTok ngắn, mở đầu bằng hook gây chú ý, về chủ đề: {topic}."
              + (f" {a.instructions}" if a.instructions else ""))
    g = _nlm("generate", ["generate", "video", prompt, "-n", nb, "--format", "short",
                          "--language", "vi", "--wait", "--timeout", t, "--json"],
             timeout=a.timeout + 120)
    art = _need_id("generate", g, "artifact_id", "task_id", "id")
    created["artifact"] = art
    post = common.new_post_dir(a.slug or topic, Path(a.out_dir) if a.out_dir else None)
    created["post_dir"] = str(post)
    video = post / "video.mp4"
    _nlm("download", ["download", "video", str(video), "-a", art, "-n", nb, "--no-clobber"], timeout=600)
    if not video.is_file():
        raise CliError("step 'download': video.mp4 not created")
    caption = _ask_caption(nb, topic, None)
    (post / "caption.txt").write_text(caption + "\n", encoding="utf-8")
    meta = {"notebook_id": nb, "artifact_id": art, "topic": topic, "created": date.today().isoformat()}
    (post / "notebook.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    pr = probe(video)
    warnings = []
    if pr["width"] and pr["height"] and pr["width"] >= pr["height"]:
        warnings.append(f"video not vertical ({pr['width']}x{pr['height']})")
    if pr["duration"] and pr["duration"] > 60:
        warnings.append(f"video longer than 60s ({pr['duration']:.1f}s)")
    for w in warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    common.emit({"post_dir": str(post), "video": str(video), "caption": caption,
                 "notebook": nb, "artifact": art, "probe": pr, "warnings": warnings})
    return common.OK


def _caption(a) -> int:
    common.need_tool("notebooklm")
    cap = _ask_caption(a.notebook, None, a.credit)
    if a.out:
        Path(a.out).write_text(cap + "\n", encoding="utf-8")
    elif a.post_dir:
        Path(a.post_dir, "caption.txt").write_text(cap + "\n", encoding="utf-8")
    common.emit({"caption": cap, "notebook": a.notebook})
    return common.OK


def register(sub) -> None:
    c = sub.add_parser("create", help="Create notebook, research, generate video + caption",
                       description="Makes a NEW post dir with video.mp4 (original NotebookLM output), "
                                   "caption.txt, notebook.json.")
    c.add_argument("topic")
    c.add_argument("--instructions")
    c.add_argument("--slug")
    c.add_argument("--no-research", action="store_true")
    c.add_argument("--source", action="append", help="URL or file; repeatable")
    c.add_argument("--timeout", type=int, default=1800)
    c.add_argument("--out-dir")
    c.set_defaults(func=_create)
    k = sub.add_parser("caption", help="Regenerate caption for an existing notebook")
    k.add_argument("--notebook", required=True)
    g = k.add_mutually_exclusive_group()
    g.add_argument("--post-dir")
    g.add_argument("--out")
    k.add_argument("--credit", help="Music credit block appended verbatim after hashtags")
    k.set_defaults(func=_caption)
