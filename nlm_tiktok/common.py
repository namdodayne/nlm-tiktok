"""Shared helpers: errors, exit codes, UTF-8 I/O, subprocess, post-directory layout."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

# Exit codes (agents branch on these).
OK = 0
ERROR = 1
USAGE = 2
NEEDS_CONFIRM = 3   # preview printed; re-run with --confirm after the user agrees
UNKNOWN_STATE = 4   # a mutation may or may not have happened; do NOT blindly retry
NEEDS_HUMAN = 5     # login / CAPTCHA / UI change: a person must act


class CliError(Exception):
    def __init__(self, message: str, code: int = ERROR):
        super().__init__(message)
        self.code = code


def setup_io() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def emit(obj) -> None:
    """Print machine-readable JSON (UTF-8) to stdout."""
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def need_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise CliError(f"Missing required tool '{name}' on PATH. See docs/TECHNICAL.md > Cài đặt.")
    return path


def run(cmd: list[str], *, input_text: str | None = None, timeout: int | None = None,
        check: bool = True) -> subprocess.CompletedProcess:
    """Run a command without a shell; UTF-8; never echoes env."""
    try:
        proc = subprocess.run(cmd, input=input_text, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
    except FileNotFoundError:
        raise CliError(f"Command not found: {cmd[0]}")
    except subprocess.TimeoutExpired:
        raise CliError(f"Timed out after {timeout}s: {' '.join(cmd[:3])} ...")
    if check and proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()[-600:]
        raise CliError(f"{' '.join(cmd[:3])} ... failed (exit {proc.returncode}): {tail}")
    return proc


def slugify(text: str, limit: int = 40) -> str:
    s = re.sub(r"[^\w]+", "-", text.casefold(), flags=re.UNICODE).strip("-")
    return (s or "video")[:limit].strip("-") or "video"


def posts_root() -> Path:
    return Path(os.environ.get("NLM_TIKTOK_HOME", ".")) / "posts"


def new_post_dir(slug: str, root: Path | None = None) -> Path:
    """posts/<yyyymmdd>-<slug>[-N]; never reuses an existing directory."""
    base = (root or posts_root()) / f"{date.today():%Y%m%d}-{slugify(slug)}"
    d, n = base, 1
    while d.exists():
        n += 1
        d = base.with_name(f"{base.name}-{n}")
    d.mkdir(parents=True)
    return d


def read_caption(path: Path) -> str:
    if not path.is_file():
        raise CliError(f"Caption file not found: {path}")
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise CliError(f"Caption file is empty: {path}")
    return text


def require_file(path: str | Path, what: str = "file") -> Path:
    p = Path(path)
    if not p.is_file():
        raise CliError(f"{what} not found: {p}")
    return p
