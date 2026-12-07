"""doctor: check prerequisites per workflow."""
from __future__ import annotations

import importlib.util
import os
import shutil
import sys

from . import common

FFMPEG_HINT = "macOS: brew install ffmpeg | Windows: winget install Gyan.FFmpeg (or choco install ffmpeg)"
# (name, required-for set, hint)
CHECKS = ["ffmpeg", "ffprobe", "notebooklm", "notebooklm-auth", "BUFFER_API_KEY", "TTS_URL",
          "TTS_API_KEY", "playwright", "edge_tts"]
NEEDS = {
    "create": {"ffprobe", "notebooklm", "notebooklm-auth"},
    "edit": {"ffmpeg", "ffprobe"},
    "buffer": {"BUFFER_API_KEY"},
    "browser": {"playwright"},
    "manual": {"ffprobe"},
}
HINTS = {
    "ffmpeg": FFMPEG_HINT, "ffprobe": FFMPEG_HINT,
    "notebooklm": "uv tool install notebooklm-py",
    "notebooklm-auth": "notebooklm login && notebooklm auth check",
    "BUFFER_API_KEY": "set env BUFFER_API_KEY (Buffer > Settings > API)",
    "TTS_URL": "set env TTS_URL=https://... (only for --engine vieneu)",
    "TTS_API_KEY": "set env TTS_API_KEY (only if the TTS server needs it)",
    "playwright": "uv sync --extra browser && uv run playwright install chromium",
    "edge_tts": "uv sync --extra voice",
}


def _have(name: str, auth: bool) -> bool:
    if name in ("ffmpeg", "ffprobe", "notebooklm"):
        return shutil.which(name) is not None
    if name == "notebooklm-auth":
        if not auth or not shutil.which("notebooklm"):
            return False
        try:
            return common.run(["notebooklm", "auth", "check"], timeout=60, check=False).returncode == 0
        except common.CliError:
            return False
    if name in ("playwright", "edge_tts"):
        return importlib.util.find_spec(name) is not None
    return bool(os.environ.get(name))


def _doctor(a) -> int:
    scope = set(NEEDS) if a.for_ == "all" else {a.for_}
    required = set().union(*(NEEDS[s] for s in scope))
    auth = bool(required & {"notebooklm-auth"})
    rows = []
    for n in CHECKS:
        ok = _have(n, auth)
        rows.append({"item": n, "ok": ok, "required": n in required,
                     "fix": None if ok else HINTS[n]})  # values of env vars are never read out
    missing = [r for r in rows if r["required"] and not r["ok"]]
    if a.json:
        common.emit({"ok": not missing, "checks": rows})
    else:
        for r in rows:
            tag = "ok " if r["ok"] else ("MISSING" if r["required"] else "optional-missing")
            print(f"{r['item']:<16} {tag}" + (f"  -> {r['fix']}" if not r["ok"] and r["required"] else ""))
        if "notebooklm-auth" not in required:
            print("(notebooklm-auth not checked: only run for --for create/all)", file=sys.stderr)
    return common.OK if not missing else common.ERROR


def register(sub) -> None:
    p = sub.add_parser("doctor", help="Check tools, login and env for a workflow")
    p.add_argument("--for", dest="for_", choices=[*NEEDS, "all"], default="all")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_doctor)
