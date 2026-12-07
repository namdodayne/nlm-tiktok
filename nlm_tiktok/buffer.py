"""Buffer publishing: channels, two-phase publish (preview -> --confirm), post status.

API key comes ONLY from env BUFFER_API_KEY and is never printed, logged or stored.
Docs: https://developers.buffer.com (hosting-media, error-handling, reference).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import common
from .common import CliError, emit

API_URL = "https://api.buffer.com"
UPLOAD_URL = "https://uploads.buffer.com"
UPLOAD_LIMIT = 100 * 1024 * 1024        # single-request tus limit; no chunked client
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".webm"}
CAPTION_LIMIT = 2200                    # TikTok with video, UTF-16 code units
HTTP_TIMEOUT = 60
UPLOAD_TIMEOUT = 900
POLL_FIRST, POLL_MAX, POLL_TOTAL = 5, 60, 900   # seconds
_sleep = time.sleep                     # tests replace this
MODES = ("draft", "queue", "now", "schedule")
ACTIVE_STATES = ("creating", "unknown")

# ---- GraphQL documents (single place) -------------------------------------
Q_ORGS = "query GetOrganizations { account { organizations { id name } } }"
Q_CHANNELS = ("query GetChannels($o: OrganizationId!) { channels(input: {organizationId: $o}) "
              "{ id name displayName service type } }")
Q_ASSETS = ("query GetAssets($o: OrganizationId!, $ids: [AssetId!]!) { assets(input: "
            "{organizationId: $o, ids: $ids}) { edges { node { id status type } } } }")
M_CREATE_POST = ("mutation CreatePost($input: CreatePostInput!) { createPost(input: $input) { "
                 "... on PostActionSuccess { post { id status } } "
                 "... on MutationError { message } } }")
Q_POST = ("query GetPost($id: PostId!) { post(input: {id: $id}) { id status sentAt dueAt "
          "externalLink error { message } } }")


class NetError(Exception):
    """Transport failure (timeout, reset, DNS...). Request may or may not have arrived."""


class Indeterminate(Exception):
    """A mutation was sent but its outcome is unknown."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # never forward the bearer token elsewhere
        return None


_opener = urllib.request.build_opener(_NoRedirect)


# ---- low-level HTTP --------------------------------------------------------
def _key() -> str:
    key = os.environ.get("BUFFER_API_KEY", "").strip()
    if not key:
        raise CliError("BUFFER_API_KEY is not set. Create a key in Buffer: Settings > API. "
                       "Scopes must include assets:write, assets:read and post read/write. "
                       "Put it in the environment (never on the command line).")
    return key


def _redact(text: str) -> str:
    key = os.environ.get("BUFFER_API_KEY", "").strip()
    return text.replace(key, "[REDACTED]") if key else text


def _base(env: str, default: str) -> str:
    url = os.environ.get(env, default).rstrip("/")
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" and not (u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost")):
        raise CliError(f"{env} must be https (http allowed only for localhost).")
    return url


def _http(url: str, data: bytes, headers: dict, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        try:
            with _opener.open(req, timeout=timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    except (OSError, http.client.HTTPException) as e:
        raise NetError(type(e).__name__) from None


def _snippet(body: bytes) -> str:
    return _redact(body.decode("utf-8", "replace")[:200])


def gql(query: str, variables: dict, *, mutating: bool = False) -> dict:
    """POST a GraphQL doc; return `data`. For mutations, ambiguous outcomes raise Indeterminate."""
    hdr = {"Authorization": f"Bearer {_key()}", "Content-Type": "application/json"}
    body = json.dumps({"query": query, "variables": variables}).encode()
    try:
        status, raw = _http(_base("BUFFER_API_URL", API_URL), body, hdr, HTTP_TIMEOUT)
    except NetError as e:
        if mutating:
            raise Indeterminate(f"network error: {e}") from None
        raise CliError(f"Buffer API unreachable ({e}).") from None
    try:
        doc = json.loads(raw)
        if not isinstance(doc, dict):
            raise ValueError
    except ValueError:
        if mutating and status not in (401, 403, 429):
            raise Indeterminate(f"non-JSON response (HTTP {status})") from None
        raise CliError(f"Buffer API returned HTTP {status} non-JSON: {_snippet(raw)}") from None
    errors = doc.get("errors") or []
    if errors:
        codes = {(e.get("extensions") or {}).get("code") for e in errors}
        msg = _redact("; ".join(str(e.get("message")) for e in errors))
        if mutating and "UNEXPECTED" in codes:
            raise Indeterminate(f"server error: {msg}")
        raise CliError(f"Buffer API error {sorted(c for c in codes if c)}: {msg}")
    if status != 200:
        if mutating and status >= 500:
            raise Indeterminate(f"HTTP {status}")
        raise CliError(f"Buffer API returned HTTP {status}.")
    return doc.get("data") or {}


# ---- orgs / channels -------------------------------------------------------
def _orgs() -> list[dict]:
    return gql(Q_ORGS, {})["account"]["organizations"]


def _channels(org_id: str) -> list[dict]:
    return gql(Q_CHANNELS, {"o": org_id})["channels"]


def _pick_org(orgs: list[dict], want: str | None) -> dict:
    if want:
        hit = [o for o in orgs if o["id"] == want or o["name"].casefold() == want.casefold()]
        if len(hit) != 1:
            raise CliError(f"Organization '{want}' matched {len(hit)}. Available: "
                           + ", ".join(f"{o['name']} ({o['id']})" for o in orgs))
        return hit[0]
    if len(orgs) == 1:
        return orgs[0]
    raise CliError("Several organizations; pass --org. Available: "
                   + ", ".join(f"{o['name']} ({o['id']})" for o in orgs))


def _pick_channel(channels: list[dict], want: str) -> dict:
    tt = [c for c in channels if c.get("service") == "tiktok"]
    hit = [c for c in tt if c["id"] == want] or [c for c in tt if c["name"].casefold() == want.casefold()]
    if len(hit) != 1:
        raise CliError(f"TikTok channel '{want}' matched {len(hit)}. TikTok channels: "
                       + (", ".join(f"{c['name']} ({c['id']})" for c in tt) or "none"))
    return hit[0]


# ---- upload ----------------------------------------------------------------
def _b64(s: str) -> str:
    return base64.b64encode(s.encode("utf-8")).decode("ascii")


def _asset_status(org_id: str, asset_id: str) -> str | None:
    edges = gql(Q_ASSETS, {"o": org_id, "ids": [asset_id]})["assets"]["edges"]
    return edges[0]["node"]["status"] if edges else None


def _wait_ready(org_id: str, asset_id: str) -> None:
    delay, deadline = POLL_FIRST, time.monotonic() + POLL_TOTAL
    while time.monotonic() < deadline:
        _sleep(delay)
        st = _asset_status(org_id, asset_id)
        if st == "ready":
            return
        if st in (None, "failed"):
            raise CliError(f"Buffer asset {asset_id} {st or 'disappeared'}; upload again.")
        delay = min(max(delay * 2, 0), POLL_MAX)
    raise CliError(f"Asset {asset_id} not ready after {POLL_TOTAL}s.")


def upload(video: Path, org_id: str) -> str:
    """Single-request tus upload; returns asset id once ready."""
    data = video.read_bytes()
    hdr = {"Authorization": f"Bearer {_key()}", "Tus-Resumable": "1.0.0",
           "Content-Type": "application/offset+octet-stream", "Upload-Length": str(len(data)),
           "Upload-Metadata": f"filename {_b64(video.name)},organizationId {_b64(org_id)}"}
    try:
        status, raw = _http(_base("BUFFER_UPLOAD_URL", UPLOAD_URL) + "/uploads", data, hdr, UPLOAD_TIMEOUT)
    except NetError as e:
        raise CliError(f"Upload failed ({e}); nothing was posted.") from None
    if status not in (200, 201):
        raise CliError(f"Upload failed: HTTP {status}: {_snippet(raw)}. Nothing was posted.")
    try:
        asset = json.loads(raw)
        asset_id = asset["id"]
    except (ValueError, KeyError, TypeError):
        raise CliError("Upload reply was not a valid asset.") from None
    if asset.get("status") != "ready":
        _wait_ready(org_id, asset_id)
    return asset_id


# ---- ledger ----------------------------------------------------------------
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_ledger(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except ValueError:
        raise CliError(f"Ledger {path} is not valid JSON; fix or move it.") from None


def _write_ledger(path: Path, led: dict) -> None:
    led["updated_at"] = _now()
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(led, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---- validation ------------------------------------------------------------
def _parse_due(s: str) -> datetime:
    try:
        d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    except ValueError:
        raise CliError(f"--due is not ISO 8601: {s}") from None
    if d.tzinfo is None:
        raise CliError("--due needs a UTC offset, e.g. 2030-01-31T18:00:00+07:00")
    if d <= datetime.now(timezone.utc):
        raise CliError("--due must be in the future.")
    return d.astimezone(timezone.utc)


def _validate(args) -> tuple[Path, str, datetime | None]:
    video = common.require_file(args.video, "Video").resolve()
    size = video.stat().st_size
    if size == 0:
        raise CliError(f"Video is empty: {video}")
    if video.suffix.lower() not in VIDEO_EXTS:
        raise CliError(f"Unsupported video type '{video.suffix}'. Use: {', '.join(sorted(VIDEO_EXTS))}")
    if size > UPLOAD_LIMIT:
        raise CliError(f"Video is {size} bytes; single-request upload limit is {UPLOAD_LIMIT} bytes. "
                       "Compress it or publish manually.")
    caption = common.read_caption(Path(args.caption_file))
    units = len(caption.encode("utf-16-le")) // 2
    if units > CAPTION_LIMIT:
        raise CliError(f"Caption is {units} UTF-16 units; TikTok video limit is {CAPTION_LIMIT}.")
    due = _parse_due(args.due) if args.mode == "schedule" and args.due else None
    if args.mode == "schedule" and not due:
        raise CliError("--mode schedule requires --due.")
    return video, caption, due


# ---- commands --------------------------------------------------------------
def cmd_channels(args) -> int:
    out = []
    for o in _orgs():
        if args.org and args.org not in (o["id"], o["name"]) and args.org.casefold() != o["name"].casefold():
            continue
        chans = [{k: c.get(k) for k in ("id", "name", "service", "type")} for c in _channels(o["id"])]
        out.append({"id": o["id"], "name": o["name"], "channels": chans})
    emit({"organizations": out})
    return common.OK


def _post_input(args, channel_id, caption, asset_id, due) -> dict:
    inp = {"text": caption, "channelId": channel_id, "schedulingType": "automatic",
           "mode": {"draft": "addToQueue", "queue": "addToQueue",
                    "now": "shareNow", "schedule": "customScheduled"}[args.mode],
           "assets": [{"video": {"id": asset_id}}],
           "metadata": {"tiktok": {"isAiGenerated": bool(args.ai_generated)}}}
    if args.mode == "draft":
        inp["saveToDraft"] = True
    if due:
        inp["dueAt"] = due.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return inp


def _guard(led: dict, sha: str, force: bool, path: Path) -> None:
    st = led.get("state")
    if force or not st:
        return
    same = led.get("video_sha256") == sha
    if st in ACTIVE_STATES or (st == "created" and same):
        raise CliError(
            f"Ledger {path} says state '{st}' for this {'video' if same else 'directory'}"
            f"{' (post ' + led['post_id'] + ')' if led.get('post_id') else ''}. A post may already exist: "
            "run `buffer status` (add --post-id ID if known) and check the Buffer dashboard. "
            "Use --force only if you are sure no post exists.",
            code=common.UNKNOWN_STATE if st in ACTIVE_STATES else common.ERROR)


def cmd_publish(args) -> int:
    video, caption, due = _validate(args)
    ledger_path = Path(args.ledger) if args.ledger else video.with_name("buffer.json")
    _key()
    org = _pick_org(_orgs(), args.org)
    chan = _pick_channel(_channels(org["id"]), args.channel)
    led = _read_ledger(ledger_path)
    sha, size = _sha256(video), video.stat().st_size
    if not args.confirm:
        emit({"preview": True, "organization": org["name"], "channel": {"name": chan["name"], "id": chan["id"]},
              "mode": args.mode, "due": due.isoformat() if due else None, "caption": caption,
              "video": {"path": str(video), "bytes": size}, "ai_generated": bool(args.ai_generated),
              "ledger": str(ledger_path), "ledger_state": led.get("state"),
              "next": "Re-run with --confirm after the user approves."})
        return common.NEEDS_CONFIRM
    _guard(led, sha, args.force, ledger_path)

    asset_id = led.get("asset_id") if led.get("video_sha256") == sha and led.get("org_id") == org["id"] else None
    if asset_id and _asset_status(org["id"], asset_id) != "ready":
        asset_id = None
    if not asset_id:
        asset_id = upload(video, org["id"])
    led = {"state": "creating", "video": str(video), "video_sha256": sha, "video_bytes": size,
           "org_id": org["id"], "channel_id": chan["id"], "asset_id": asset_id, "post_id": None,
           "mode": args.mode, "due": due.isoformat() if due else None, "created_at": _now()}
    _write_ledger(ledger_path, led)   # before the mutation, so a crash leaves a trace

    try:
        data = gql(M_CREATE_POST, {"input": _post_input(args, chan["id"], caption, asset_id, due)},
                   mutating=True)
    except Indeterminate as e:
        led.update(state="unknown", message=str(e))
        _write_ledger(ledger_path, led)
        raise CliError(f"Outcome unknown ({e}). A post may or may not exist. Do NOT re-run publish. "
                       "Check `buffer status --ledger ...` (add --post-id if known) and the Buffer dashboard.",
                       code=common.UNKNOWN_STATE) from None
    except CliError as e:
        led.update(state="failed", message=str(e))
        _write_ledger(ledger_path, led)
        raise
    res = data.get("createPost") or {}
    post = res.get("post")
    if not post:
        led.update(state="failed", message=_redact(str(res.get("message") or "createPost returned no post")))
        _write_ledger(ledger_path, led)
        raise CliError(f"Buffer rejected the post: {led['message']}. Nothing was created; retry allowed.")
    led.update(state="created", post_id=post["id"], status=post.get("status"))
    _write_ledger(ledger_path, led)
    emit({"result": "created", "mode": args.mode, "post_id": post["id"], "status": post.get("status"),
          "ledger": str(ledger_path),
          "note": "Drafts are promoted in the Buffer UI." if args.mode == "draft" else None})
    return common.OK


def cmd_status(args) -> int:
    ledger_path = None
    if args.ledger:
        ledger_path = Path(args.ledger)
    elif args.video:
        ledger_path = Path(args.video).resolve().with_name("buffer.json")
    led = _read_ledger(ledger_path) if ledger_path else {}
    post_id = args.post_id or led.get("post_id")
    if not post_id:
        raise CliError("No post id: pass --post-id, or a --ledger/--video whose ledger has one.")
    post = gql(Q_POST, {"id": post_id}).get("post")
    if not post:
        raise CliError(f"Post {post_id} not found.")
    status = post.get("status")
    out = {"post_id": post_id, "status": status, "sentAt": post.get("sentAt"), "dueAt": post.get("dueAt"),
           "error": (post.get("error") or {}).get("message"), "externalLink": post.get("externalLink"),
           "published": status == "sent" and bool(post.get("sentAt"))}
    if status == "sending":
        out["message"] = "Post is still sending; do not create a duplicate."
    if ledger_path and led:
        led.update(post_id=post_id, status=status, published=out["published"])
        if led.get("state") in ACTIVE_STATES:
            led["state"] = "created"
        _write_ledger(ledger_path, led)
    emit(out)
    return common.OK


def register(sub) -> None:
    p = sub.add_parser("buffer", help="Buffer: list channels, publish a video (draft by default), check status")
    bs = p.add_subparsers(dest="buffer_cmd", required=True, metavar="<action>")

    c = bs.add_parser("channels", help="List organizations and channels (read-only)")
    c.add_argument("--org", help="Organization id or name")
    c.set_defaults(func=cmd_channels)

    u = bs.add_parser("publish", help="Upload video + create Buffer post (preview first; --confirm to act)")
    u.add_argument("--video", required=True)
    u.add_argument("--caption-file", required=True)
    u.add_argument("--channel", required=True, help="TikTok channel id or exact name")
    u.add_argument("--org", help="Organization id or name (required if several)")
    u.add_argument("--mode", choices=MODES, default="draft")
    u.add_argument("--due", help="ISO 8601 with offset; required for --mode schedule")
    u.add_argument("--ai-generated", action=argparse.BooleanOptionalAction, default=True)
    u.add_argument("--confirm", action="store_true", help="Actually upload and create the post")
    u.add_argument("--force", action="store_true", help="Ignore an existing ledger state")
    u.add_argument("--ledger", help="Ledger path (default: buffer.json next to the video)")
    u.set_defaults(func=cmd_publish)

    s = bs.add_parser("status", help="Fetch a post's status")
    s.add_argument("--post-id")
    s.add_argument("--ledger")
    s.add_argument("--video")
    s.add_argument("--org", help="Accepted for symmetry; the post query needs only the post id")
    s.set_defaults(func=cmd_status)
