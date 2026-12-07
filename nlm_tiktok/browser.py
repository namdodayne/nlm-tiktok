"""Publish a video through TikTok Studio in a HEADED persistent Playwright browser.

Why headed only: login, CAPTCHA and 2FA need a human, and headless sessions are the first thing
TikTok challenges. The code never types credentials, never solves or bypasses challenges and adds
no stealth tricks. Cookies live only in the profile directory and are never read or printed.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import common
from .common import CliError

UPLOAD_URL = "https://www.tiktok.com/tiktokstudio/upload"

# All CSS (Playwright dialect). Every entry is UNVERIFIED against the live site: TikTok's DOM
# changes often. Comma-separated = fallbacks; prefer data-e2e / role / aria / text over classes.
SELECTORS = {
    "upload_input": 'input[type="file"]',                      # also = "page is ready"
    "login_form": 'input[type="password"], [data-e2e="login-modal"], [data-e2e="login-container"]',
    "challenge": '[id*="captcha" i], [class*="captcha" i], iframe[src*="captcha"], [class*="verify-bar" i]',
    "caption_editor": '.public-DraftEditor-content[contenteditable="true"], div[contenteditable="true"]',
    "upload_done": '[data-e2e="upload_status_success"], :text("Uploaded")',  # upload/processing finished
    "ai_show_more": ':text-is("Show more")',                   # expands advanced settings
    "ai_switch": '[data-e2e="aigc"] [role="switch"], [data-e2e="aigc_container"] [role="switch"]',
    "post_button": 'button[data-e2e="post_video_button"], button:text-is("Post")',
    "success": '[data-e2e="post-success"], [role="dialog"]:has-text("Your video is being uploaded"), '
               '[role="dialog"]:has-text("Video published")',
    "login_url_parts": ["/login"],
    "success_url_parts": ["/tiktokstudio/content"],
}
BLOCKING_STATES = {"clicked", "unknown", "confirmed"}
INSTALL_HINT = ("Playwright is not installed. Run: uv sync --extra browser && uv run playwright install chromium"
                "  (pip/Windows: pip install \"playwright>=1.45\" && python -m playwright install chromium)")


# ---------- helpers ----------

def default_profile_dir() -> Path:
    env = os.environ.get("NLM_TIKTOK_PROFILE")
    if env:
        return Path(env)
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "nlm-tiktok" / "browser-profile"
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "nlm-tiktok" / "browser-profile"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "nlm-tiktok" / "browser-profile"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _import_playwright():
    try:
        import playwright.sync_api as api
    except ImportError:
        raise CliError(INSTALL_HINT)
    return api


def _launch(p, profile: Path, channel: str | None, headless: bool):
    profile.mkdir(parents=True, exist_ok=True)
    if not sys.platform.startswith("win"):
        os.chmod(profile, 0o700)
    # Default: system Chrome, falling back to bundled chromium. An explicit --channel is not retried.
    for ch in ([channel] if channel else ["chrome", "chromium"]):
        try:
            kw = {} if ch == "chromium" else {"channel": ch}
            return p.chromium.launch_persistent_context(str(profile), headless=headless, **kw)
        except Exception as e:  # noqa: BLE001 - playwright raises a plain Error
            last = e
    raise CliError(f"Could not launch a browser ({str(last).splitlines()[0]}). {INSTALL_HINT}")


def _poll(page, fn, timeout: float, interval_ms: int = 300):
    """Return the first truthy fn() within timeout seconds, else None. Errors count as 'not yet'."""
    end = time.monotonic() + timeout
    while True:
        try:
            v = fn()
            if v:
                return v
        except Exception:  # noqa: BLE001 - e.g. page navigating
            pass
        if time.monotonic() >= end:
            return None
        page.wait_for_timeout(interval_ms)


def _visible(page, key: str) -> bool:
    return page.locator(SELECTORS[key]).first.is_visible()


def classify(page) -> str:
    """ready | login | challenge | unknown"""
    if _visible(page, "challenge"):
        return "challenge"
    if any(m in page.url.lower() for m in SELECTORS["login_url_parts"]) or _visible(page, "login_form"):
        return "login"
    if page.locator(SELECTORS["upload_input"]).count() > 0:
        return "ready"
    return "unknown"


def _wait_ready(page, timeout: int) -> None:
    seen = {"state": None}

    def check():
        s = seen["state"] = classify(page)
        if s in ("login", "challenge") and not seen.get("told"):
            seen["told"] = True
            print(f"TikTok shows a {s} step. Complete it in the open window; waiting up to {timeout} s.",
                  file=sys.stderr)
        return s == "ready"

    if not _poll(page, check, timeout):
        raise CliError(f"Upload page not ready after {timeout} s (state: {seen['state']}). "
                       "Nothing was submitted. Log in / solve the challenge, or check that the UI changed.",
                       common.NEEDS_HUMAN)


def _need(page, key: str, name: str, timeout: float = 5):
    loc = page.locator(SELECTORS[key]).first
    if not _poll(page, lambda: loc.count() > 0, timeout):
        raise CliError(f"TikTok UI changed? Control '{name}' not found ({key}). Nothing was clicked.",
                       common.NEEDS_HUMAN)
    return loc


# ---------- ledger ----------

def _ledger_load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _ledger_set(path: Path, state: str, video: Path) -> None:
    data = _ledger_load(path)
    if data.get("state") in BLOCKING_STATES and state == "filled":
        return  # a preview run never downgrades a post-click state
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    data.update(video=video.name, state=state)
    data.setdefault("history", []).append({"state": state, "at": now})
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


# ---------- steps ----------

def _fill_caption(page, caption: str) -> None:
    ed = _need(page, "caption_editor", "caption editor")
    ed.click()
    page.keyboard.press("ControlOrMeta+a")
    page.keyboard.press("Delete")
    page.keyboard.insert_text(caption)
    got = ed.inner_text()
    if _norm(got) != _norm(caption):
        raise CliError("Caption in the editor does not match the caption file; failing closed "
                       f"(editor has {len(_norm(got))} chars, expected {len(_norm(caption))}). Nothing was clicked.",
                       common.NEEDS_HUMAN)


def _ai_disclosure(page) -> str:
    """Best effort: only touches the two known controls. Returns set | already_on | not_found | unverified."""
    more = page.locator(SELECTORS["ai_show_more"]).first
    if more.count() and more.is_visible():
        more.click()
    sw = page.locator(SELECTORS["ai_switch"]).first
    if not _poll(page, lambda: sw.count() > 0, 2):
        return "not_found"
    if sw.get_attribute("aria-checked") == "true":
        return "already_on"
    sw.click()
    return "set" if sw.get_attribute("aria-checked") == "true" else "unverified"


def _success_evidence(page) -> str | None:
    url = page.url
    for part in SELECTORS["success_url_parts"]:
        if part in url:
            return f"url contains {part}"
    return "success element visible" if _visible(page, "success") else None


# ---------- commands ----------

def cmd_login(args) -> int:
    api = _import_playwright()
    with api.sync_playwright() as p:
        ctx = _launch(p, Path(args.profile_dir), args.channel, headless=False)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(args.url)
            print("Log in in the open window (including CAPTCHA/2FA). Waiting for the upload page...",
                  file=sys.stderr)
            _wait_ready(page, args.timeout)
        finally:
            _close(ctx)
    common.emit({"logged_in": True, "profile_dir": str(args.profile_dir)})
    return common.OK


def _close(ctx) -> None:
    try:
        ctx.close()
    except Exception:  # noqa: BLE001 - user may have closed it already
        pass


def publish(args, _headless: bool = False) -> int:
    """_headless is a test hook only; it is not reachable from the CLI."""
    api = _import_playwright()
    video = common.require_file(args.video, "video").resolve()
    caption = common.read_caption(Path(args.caption_file))
    ledger = video.parent / "browser.json"
    if args.confirm and not args.force and _ledger_load(ledger).get("state") in BLOCKING_STATES:
        raise CliError(f"{ledger} says state={_ledger_load(ledger)['state']}: the post may already exist. "
                       "Check TikTok Studio; use --force only if you are sure.", common.UNKNOWN_STATE)
    steps: list[str] = []
    with api.sync_playwright() as p:
        ctx = _launch(p, Path(args.profile_dir), args.channel, headless=_headless)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(args.url)
            _wait_ready(page, args.timeout)
            steps.append("page ready")
            _need(page, "upload_input", "upload input").set_input_files(str(video))
            steps.append("video attached")
            if not _poll(page, lambda: _visible(page, "upload_done"), args.timeout):
                raise CliError(f"Upload did not finish within {args.timeout} s. Nothing was clicked.",
                               common.NEEDS_HUMAN)
            steps.append("upload finished")
            _fill_caption(page, caption)
            steps.append("caption filled")
            ai = _ai_disclosure(page)
            steps.append(f"ai disclosure: {ai}")
            post = _need(page, "post_button", "post button")
            if args.screenshot:
                page.screenshot(path=args.screenshot)
            _ledger_set(ledger, "filled", video)
            if not args.confirm:
                common.emit({"video": str(video), "caption": caption, "steps": steps,
                             "ai_disclosure": ai, "posted": False})
                print(f"Preview only. Review in the open window and post manually, or re-run with --confirm "
                      f"(window stays open up to {args.hold} s).", file=sys.stderr)
                _poll(page, lambda: not ctx.pages, args.hold, 500)
                return common.NEEDS_CONFIRM
            return _click_and_verify(page, post, args, ledger, video, steps)
        finally:
            _close(ctx)


def _click_and_verify(page, post, args, ledger: Path, video: Path, steps: list[str]) -> int:
    if not _poll(page, post.is_enabled, args.timeout):
        raise CliError("Post button stayed disabled. Nothing was clicked.", common.NEEDS_HUMAN)
    _ledger_set(ledger, "clicked", video)  # written before the click: a crash must not look unposted
    try:
        post.click()  # exactly once, never retried
        evidence = _poll(page, lambda: _success_evidence(page), args.timeout)
    except Exception as e:  # noqa: BLE001
        evidence = None
        print(f"Error after clicking Post: {e}", file=sys.stderr)
    if evidence:
        _ledger_set(ledger, "confirmed", video)
        common.emit({"posted": True, "evidence": evidence, "steps": steps})
        return common.OK
    _ledger_set(ledger, "unknown", video)
    common.emit({"posted": None, "steps": steps})
    raise CliError("Post clicked but status unverified; check TikTok Studio before retrying.",
                   common.UNKNOWN_STATE)


# ---------- CLI ----------

def register(sub) -> None:
    p = sub.add_parser("browser", help="Publish via TikTok Studio in a headed browser (login, publish)")
    bsub = p.add_subparsers(dest="browser_cmd", required=True, metavar="<action>")

    def common_args(sp, timeout: int):
        sp.add_argument("--profile-dir", default=str(default_profile_dir()), help="persistent browser profile")
        sp.add_argument("--url", default=os.environ.get("NLM_TIKTOK_UPLOAD_URL", UPLOAD_URL))
        sp.add_argument("--timeout", type=int, default=timeout, help="seconds for each wait (default %(default)s)")
        sp.add_argument("--channel", choices=["chrome", "chromium", "msedge"],
                        help="default: system chrome, falling back to chromium")

    lg = bsub.add_parser("login", help="open a headed browser; you log in; profile is kept")
    common_args(lg, 600)
    lg.set_defaults(func=cmd_login)

    pb = bsub.add_parser("publish", help="fill the TikTok Studio upload form; posts only with --confirm")
    common_args(pb, 900)
    pb.add_argument("--video", required=True)
    pb.add_argument("--caption-file", required=True)
    pb.add_argument("--confirm", action="store_true", help="click Post (once)")
    pb.add_argument("--force", action="store_true", help="allow --confirm although browser.json says a post was attempted")
    pb.add_argument("--screenshot", help="save a screenshot of the filled form")
    pb.add_argument("--hold", type=int, default=600, help="preview: seconds to keep the window open")
    pb.set_defaults(func=publish)
