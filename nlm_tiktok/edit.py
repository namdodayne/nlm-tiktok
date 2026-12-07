"""edit: opt-in ffmpeg/TTS helpers. Inputs are never modified; outputs are new files."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path

from . import common
from .common import CliError

DESC = ("All edits are OPT-IN. By default the original NotebookLM video is used as-is; only run "
        "these when the user asked for an edit. Input files are never modified: output is a new "
        "file next to the input (refused if it exists unless --force).")
BACKOFF = (1, 2, 4)  # seconds before each retry on HTTP 429
CHUNK = 1800
LOCAL = {"127.0.0.1", "localhost"}


def probe(path: Path) -> dict:
    common.need_tool("ffprobe")
    p = common.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)])
    d = json.loads(p.stdout or "{}")
    st = d.get("streams", [])
    v = next((s for s in st if s.get("codec_type") == "video"), None)
    au = next((s for s in st if s.get("codec_type") == "audio"), None)
    dur = (d.get("format") or {}).get("duration")
    return {"width": v and v.get("width"), "height": v and v.get("height"),
            "duration": float(dur) if dur else None, "has_video": v is not None,
            "has_audio": au is not None,
            "codecs": {"video": v and v.get("codec_name"), "audio": au and au.get("codec_name")}}


def _out(video: Path, suffix: str, force: bool, ext: str | None = None) -> Path:
    o = video.with_name(f"{video.stem}.{suffix}{ext or video.suffix}")
    if o.exists() and not force:
        raise CliError(f"Output exists, not overwriting: {o} (use --force)")
    return o


def _ffmpeg(args: list[str], out: Path, force: bool) -> None:
    common.need_tool("ffmpeg")
    common.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y" if force else "-n", *args, str(out)])


def _enc() -> list[str]:
    return ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart"]


def _trim(a) -> int:
    v = common.require_file(a.video, "video")
    info = probe(v)
    dur = info["duration"] or 0
    end = a.end if a.end is not None else dur
    if a.start < 0 or a.start >= end:
        raise CliError("--start must be >= 0 and less than --end")
    if end > dur + 0.05 or a.start >= dur:
        raise CliError(f"range beyond video duration ({dur:.2f}s)")
    out = _out(v, "trim", a.force)
    _ffmpeg(["-ss", str(a.start), "-i", str(v), "-t", str(end - a.start), *_enc()], out, a.force)
    chk = probe(out)
    if not (chk["has_video"] and chk["has_audio"]) or abs((chk["duration"] or 0) - (end - a.start)) > 0.5:
        raise CliError(f"trim output failed verification: {chk}")
    common.emit({"output": str(out), "probe": chk})
    return common.OK


def _replace_audio(a) -> int:
    v = common.require_file(a.video, "video")
    au = common.require_file(a.audio, "audio")
    vd, ad = probe(v)["duration"] or 0, probe(au)["duration"] or 0
    if abs(vd - ad) > 0.5:
        print(f"WARNING: audio {ad:.2f}s vs video {vd:.2f}s differ by >0.5s (--fit {a.fit})",
              file=sys.stderr)
    out = _out(v, "audio", a.force)
    fit = {"pad": ["-af", "apad", "-t", f"{vd}"], "trim": ["-t", f"{vd}"], "none": []}[a.fit]
    _ffmpeg(["-i", str(v), "-i", str(au), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
             "-c:a", "aac", *fit, "-movflags", "+faststart"], out, a.force)
    common.emit({"output": str(out), "probe": probe(out)})
    return common.OK


def _mix_music(a) -> int:
    v = common.require_file(a.video, "video")
    m = common.require_file(a.music, "music")
    info = probe(v)
    d, f = info["duration"] or 0, min(a.fade, (info["duration"] or 0) / 2)
    out = _out(v, "music", a.force)
    music = (f"[1:a]atrim=0:{d},asetpts=PTS-STARTPTS,volume={a.volume},"
             f"afade=t=in:d={f},afade=t=out:st={max(d - f, 0)}:d={f}")
    if info["has_audio"]:
        fc = f"{music}[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]"
    else:
        fc = f"{music}[a]"
    # music loops forever, then is cut to video length by atrim
    _ffmpeg(["-i", str(v), "-stream_loop", "-1", "-i", str(m), "-filter_complex", fc,
             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-t", str(d),
             "-movflags", "+faststart"], out, a.force)
    res = {"output": str(out), "probe": probe(out)}
    if a.credit:
        c = Path(str(out) + ".credit.txt")
        c.write_text(a.credit + "\n", encoding="utf-8")
        res["credit_file"] = str(c)
    common.emit(res)
    return common.OK


# ---- TTS ----

def split_text(text: str, limit: int = CHUNK) -> list[str]:
    parts = re.split(r"(?<=[.!?…。])\s+|\n+", text.strip())
    chunks, cur = [], ""
    for s in (p.strip() for p in parts if p.strip()):
        while len(s) > limit:  # one sentence longer than limit: hard split on a space
            cut = s.rfind(" ", 0, limit) or limit
            cut = cut if cut > 0 else limit
            if cur:
                chunks.append(cur); cur = ""
            chunks.append(s[:cut].strip()); s = s[cut:].strip()
        if cur and len(cur) + 1 + len(s) > limit:
            chunks.append(cur); cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def _secrets() -> list[str]:
    return [v for k in ("TTS_API_KEY", "CF_ACCESS_CLIENT_ID", "CF_ACCESS_CLIENT_SECRET")
            if (v := os.environ.get(k))]


def _redact(s: str) -> str:
    for sec in _secrets():
        s = s.replace(sec, "***")
    return s


def _headers() -> dict:
    h = {"Content-Type": "application/json"}
    if os.environ.get("TTS_API_KEY"):
        h["Authorization"] = "Bearer " + os.environ["TTS_API_KEY"]
    if os.environ.get("CF_ACCESS_CLIENT_ID") and os.environ.get("CF_ACCESS_CLIENT_SECRET"):
        h["CF-Access-Client-Id"] = os.environ["CF_ACCESS_CLIENT_ID"]
        h["CF-Access-Client-Secret"] = os.environ["CF_ACCESS_CLIENT_SECRET"]
    return h


def _check_url(url: str) -> None:
    u = urllib.parse.urlparse(url)
    if u.scheme == "https" or (u.scheme == "http" and u.hostname in LOCAL):
        return
    raise CliError("TTS_URL must be https (http only for 127.0.0.1/localhost)")


def _synth(url: str, text: str, voice: str) -> bytes:
    body = json.dumps({"text": text, "voice": voice}, ensure_ascii=False).encode("utf-8")
    for attempt in range(len(BACKOFF) + 1):
        req = urllib.request.Request(url, data=body, headers=_headers(), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                data, ctype = r.read(), r.headers.get("Content-Type", "")
            if not ctype.lower().startswith(("audio/wav", "audio/x-wav", "audio/wave")) \
                    or data[:4] != b"RIFF":
                raise CliError("TTS server did not return a WAV (Content-Type/RIFF check failed)")
            return data
        except urllib.error.HTTPError as e:
            code = e.code
            if code == 429 and attempt < len(BACKOFF):
                time.sleep(BACKOFF[attempt])
                continue
            detail = _redact(e.read(300).decode("utf-8", "replace"))
            msg = {401: "TTS auth failed (check TTS_API_KEY / CF_ACCESS_* env)",
                   403: "TTS auth failed (check TTS_API_KEY / CF_ACCESS_* env)",
                   422: "TTS rejected text or voice (422)",
                   429: "TTS server busy (429) after 3 retries"}.get(code, f"TTS HTTP error {code}")
            raise CliError(f"{msg}: {detail}" if code not in (401, 403) else msg)
        except urllib.error.URLError as e:
            raise CliError(_redact(f"TTS connection failed: {e.reason}"))
    raise CliError("TTS failed")  # pragma: no cover


def _concat_wavs(parts: list[Path], out: Path) -> None:
    def params(p):
        with wave.open(str(p)) as w:
            return w.getparams()[:4]
    if len(parts) == 1:
        shutil.copyfile(parts[0], out)
    elif len({params(p) for p in parts}) == 1:
        with wave.open(str(out), "wb") as o:
            for i, p in enumerate(parts):
                with wave.open(str(p)) as w:
                    if i == 0:
                        o.setparams(w.getparams())
                    o.writeframes(w.readframes(w.getnframes()))
    else:
        lst = out.with_suffix(".txt")
        lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
        try:
            common.need_tool("ffmpeg")
            common.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat",
                        "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])
        finally:
            lst.unlink(missing_ok=True)


def _tts_vieneu(text: str, voice: str, out: Path) -> None:
    url = os.environ.get("TTS_URL")
    if not url:
        raise CliError("TTS_URL env is required for --engine vieneu (https URL of the TTS server)")
    _check_url(url)
    with tempfile.TemporaryDirectory() as td:
        parts = []
        for i, c in enumerate(split_text(text)):
            p = Path(td) / f"{i:03d}.wav"
            p.write_bytes(_synth(url, c, voice))
            parts.append(p)
        if not parts:
            raise CliError("empty text")
        _concat_wavs(parts, out)


def _tts_edge(text: str, voice: str, out: Path) -> None:
    if importlib.util.find_spec("edge_tts"):
        base = [sys.executable, "-m", "edge_tts"]
    elif shutil.which("edge-tts"):
        base = ["edge-tts"]
    else:
        raise CliError("edge-tts not found. Install: `uv sync --extra voice`, or use the Docker "
                       "image in voice-tools/.")
    print("NOTICE: text is sent to Microsoft's online TTS service.", file=sys.stderr)
    with tempfile.TemporaryDirectory() as td:
        tf, mp3 = Path(td, "t.txt"), Path(td, "o.mp3")
        tf.write_text(text, encoding="utf-8")
        common.run([*base, "--voice", voice, "--file", str(tf), "--write-media", str(mp3)])
        if out.suffix.lower() == ".wav":
            common.need_tool("ffmpeg")
            common.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(mp3), str(out)])
        else:
            shutil.copyfile(mp3, out)


def _tts(a) -> int:
    text = a.text if a.text is not None else common.require_file(a.text_file, "text file").read_text(
        encoding="utf-8")
    if not text.strip():
        raise CliError("empty text")
    out = Path(a.out)
    if out.exists() and not a.force:
        raise CliError(f"Output exists, not overwriting: {out} (use --force)")
    if a.engine == "vieneu":
        _tts_vieneu(text, a.voice or "Trúc Ly", out)
    else:
        _tts_edge(text, a.voice or "vi-VN-NamMinhNeural", out)
    common.emit({"output": str(out), "engine": a.engine})
    return common.OK


def _probe(a) -> int:
    common.emit(probe(common.require_file(a.video, "video")))
    return common.OK


def register(sub) -> None:
    e = sub.add_parser("edit", help="Opt-in video/audio edits (never touches the input)",
                       description=DESC, epilog=DESC)
    s = e.add_subparsers(dest="edit_cmd", required=True, metavar="<edit-command>")

    def add(name, h, fn, force=True):
        p = s.add_parser(name, help=h, description=DESC)
        if force:
            p.add_argument("--force", action="store_true", help="overwrite existing output")
        p.set_defaults(func=fn)
        return p
    p = add("probe", "Show width/height/duration/audio/codecs as JSON", _probe, False)
    p.add_argument("video")
    p = add("trim", "Re-encode a time range to VIDEO.trim.mp4", _trim)
    p.add_argument("video"); p.add_argument("--start", type=float, required=True)
    p.add_argument("--end", type=float)
    p = add("replace-audio", "Swap the audio track to VIDEO.audio.mp4 (no silent stretch/trim)", _replace_audio)
    p.add_argument("video"); p.add_argument("--audio", required=True)
    p.add_argument("--fit", choices=["pad", "trim", "none"], default="none")
    p = add("mix-music", "Mix looped music under existing audio to VIDEO.music.mp4 "
            "(no source separation)", _mix_music)
    p.add_argument("video"); p.add_argument("--music", required=True)
    p.add_argument("--volume", type=float, default=0.15)
    p.add_argument("--fade", type=float, default=1.5)
    p.add_argument("--credit", help="written to <output>.credit.txt")
    p = add("tts", "Text to speech WAV (vieneu via TTS_URL, or edge)", _tts)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--text-file"); g.add_argument("--text")
    p.add_argument("--engine", choices=["vieneu", "edge"], default="vieneu")
    p.add_argument("--voice", help="default: 'Trúc Ly' (vieneu) / vi-VN-NamMinhNeural (edge)")
    p.add_argument("--out", required=True)
