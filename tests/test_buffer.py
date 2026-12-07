"""buffer.py tests against a local fake Buffer server. No real network, no real key."""
import argparse
import base64
import contextlib
import io
import json
import re
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from nlm_tiktok import buffer, common

KEY = "sk-test-SECRET-KEY-123"
ORGS = [{"id": "org1", "name": "Acme"}]
CHANNELS = [
    {"id": "ch_tt", "name": "My TikTok", "displayName": None, "service": "tiktok", "type": "profile"},
    {"id": "ch_ig", "name": "My TikTok", "displayName": None, "service": "instagram", "type": "profile"},
    {"id": "ch_tt2", "name": "Other", "displayName": None, "service": "tiktok", "type": "profile"},
    {"id": "ch_tt3", "name": "other", "displayName": None, "service": "tiktok", "type": "profile"},
]


class Fake(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.orgs, self.channels = ORGS, CHANNELS
        self.uploads, self.gqls = [], []
        self.upload_status = 201
        self.upload_asset_status = "ready"
        self.asset_polls = ["ready"]       # statuses returned by successive assets queries
        self.create = "ok"                 # ok | error | hang
        self.post = {"id": "p1", "status": "sent", "sentAt": "2030-01-01T00:00:00Z",
                     "dueAt": None, "externalLink": "https://tiktok.example/p1", "error": None}

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"

    def creates(self):
        return [g for g in self.gqls if "createPost(" in g["query"]]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj, raw=None):
        body = raw if raw is not None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        s = self.server
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/uploads":
            s.uploads.append({"headers": dict(self.headers), "body": body})
            if s.upload_status != 201:
                return self._send(s.upload_status, None, raw=f"boom {KEY}".encode())
            return self._send(201, {"id": "asset1", "type": "video", "status": s.upload_asset_status})
        req = json.loads(body)
        s.gqls.append({"query": req["query"], "variables": req["variables"], "headers": dict(self.headers)})
        q = req["query"]
        if "GetOrganizations" in q:
            data = {"account": {"organizations": s.orgs}}
        elif "GetChannels" in q:
            data = {"channels": s.channels}
        elif "GetAssets" in q:
            st = s.asset_polls.pop(0) if len(s.asset_polls) > 1 else s.asset_polls[0]
            data = {"assets": {"edges": [{"node": {"id": "asset1", "status": st, "type": "video"}}]}}
        elif "CreatePost" in q:
            if s.create == "hang":
                time.sleep(2)
                return
            data = {"createPost": {"message": "Text is required"} if s.create == "error"
                    else {"post": {"id": "p1", "status": "draft"}}}
        elif "GetPost" in q:
            data = {"post": s.post}
        else:
            return self._send(200, {"errors": [{"message": "?"}]})
        self._send(200, {"data": data})


class Base(unittest.TestCase):
    def setUp(self):
        self.srv = Fake()
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.tmp = Path(tempfile.mkdtemp())
        self.video = self.tmp / "vidéo.mp4"
        self.video.write_bytes(b"\x00video-bytes" * 10)
        self.cap = self.tmp / "cap.txt"
        self.cap.write_text("Hello TikTok #nlm", encoding="utf-8")
        self.ledger = self.tmp / "buffer.json"
        env = mock.patch.dict("os.environ", {"BUFFER_API_KEY": KEY, "BUFFER_API_URL": self.srv.url,
                                             "BUFFER_UPLOAD_URL": self.srv.url})
        env.start()
        self.addCleanup(env.stop)
        for name, val in (("_sleep", lambda s: None), ("POLL_FIRST", 0), ("HTTP_TIMEOUT", 5)):
            p = mock.patch.object(buffer, name, val)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def run_cli(self, *argv):
        top = argparse.ArgumentParser()
        buffer.register(top.add_subparsers(dest="cmd"))
        args = top.parse_args(["buffer", *argv])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = args.func(args) or 0
            except common.CliError as e:
                rc = e.code
                print(f"ERROR: {e}", file=err)
        self.seen = out.getvalue() + err.getvalue()
        return rc, out.getvalue(), err.getvalue()

    def pub(self, *extra, channel="My TikTok"):
        return self.run_cli("publish", "--video", str(self.video), "--caption-file", str(self.cap),
                            "--channel", channel, *extra)

    def led(self):
        return json.loads(self.ledger.read_text(encoding="utf-8"))

    def tearDown(self):
        # the key must never leak into anything we produced
        for text in (getattr(self, "seen", ""), self.ledger.read_text(encoding="utf-8")
                     if self.ledger.exists() else ""):
            self.assertNotIn(KEY, text)


class TestAuthAndChannels(Base):
    def test_missing_key(self):
        with mock.patch.dict("os.environ", {"BUFFER_API_KEY": ""}):
            rc, _, err = self.run_cli("channels")
        self.assertEqual(rc, 1)
        self.assertIn("BUFFER_API_KEY", err)
        self.assertEqual(self.srv.gqls, [])

    def test_channels_listing(self):
        rc, out, _ = self.run_cli("channels")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["organizations"][0]["channels"][0],
                         {"id": "ch_tt", "name": "My TikTok", "service": "tiktok", "type": "profile"})

    def test_bad_url_scheme(self):
        with mock.patch.dict("os.environ", {"BUFFER_API_URL": "http://evil.example"}):
            rc, _, err = self.run_cli("channels")
        self.assertEqual(rc, 1)
        self.assertIn("https", err)

    def test_channel_by_name_and_id_and_non_tiktok_excluded(self):
        self.assertEqual(self.pub()[0], 3)                      # name; instagram twin ignored
        self.assertEqual(self.pub(channel="ch_tt")[0], 3)       # id
        self.assertEqual(self.pub(channel="ch_ig")[0], 1)       # not tiktok
        self.assertEqual(self.pub(channel="MY TIKTOK")[0], 3)   # case-insensitive

    def test_zero_and_multiple_matches(self):
        rc, _, err = self.pub(channel="nope")
        self.assertEqual(rc, 1)
        self.assertIn("ch_tt", err)
        rc, _, err = self.pub(channel="Other")                  # Other / other
        self.assertEqual(rc, 1)
        self.assertIn("matched 2", err)

    def test_multiple_orgs_need_flag(self):
        self.srv.orgs = ORGS + [{"id": "org2", "name": "Beta"}]
        rc, _, err = self.pub()
        self.assertEqual(rc, 1)
        self.assertIn("--org", err)
        self.assertEqual(self.pub("--org", "beta")[0], 3)


class TestPublish(Base):
    def test_preview_has_no_side_effects(self):
        rc, out, _ = self.pub()
        self.assertEqual(rc, 3)
        p = json.loads(out)
        self.assertEqual((p["organization"], p["channel"]["id"], p["mode"], p["ai_generated"]),
                         ("Acme", "ch_tt", "draft", True))
        self.assertEqual(p["caption"], "Hello TikTok #nlm")
        self.assertEqual(self.srv.uploads, [])
        self.assertEqual(self.srv.creates(), [])
        self.assertFalse(self.ledger.exists())

    def test_confirm_draft(self):
        rc, out, _ = self.pub("--confirm")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.srv.uploads), 1)
        inp = self.srv.creates()[0]["variables"]["input"]
        self.assertEqual(inp["mode"], "addToQueue")
        self.assertTrue(inp["saveToDraft"])
        self.assertEqual(inp["assets"], [{"video": {"id": "asset1"}}])
        self.assertEqual(inp["metadata"], {"tiktok": {"isAiGenerated": True}})
        self.assertEqual(inp["schedulingType"], "automatic")
        led = self.led()
        self.assertEqual((led["state"], led["post_id"], led["asset_id"]), ("created", "p1", "asset1"))
        self.assertEqual(len(led["video_sha256"]), 64)

    def test_confirm_now_no_ai(self):
        self.assertEqual(self.pub("--confirm", "--mode", "now", "--no-ai-generated")[0], 0)
        inp = self.srv.creates()[0]["variables"]["input"]
        self.assertEqual(inp["mode"], "shareNow")
        self.assertNotIn("saveToDraft", inp)
        self.assertFalse(inp["metadata"]["tiktok"]["isAiGenerated"])

    def test_schedule_needs_future_due(self):
        self.assertEqual(self.pub("--mode", "schedule")[0], 1)
        past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        self.assertEqual(self.pub("--mode", "schedule", "--due", past)[0], 1)
        self.assertEqual(self.pub("--mode", "schedule", "--due", "2099-01-01T10:00:00")[0], 1)  # no offset
        self.assertEqual(self.pub("--confirm", "--mode", "schedule", "--due", "2099-01-01T10:00:00+07:00")[0], 0)
        self.assertEqual(self.srv.creates()[0]["variables"]["input"]["dueAt"], "2099-01-01T03:00:00.000Z")

    def test_upload_headers(self):
        self.pub("--confirm")
        h = self.srv.uploads[0]["headers"]
        self.assertEqual(h["Authorization"], f"Bearer {KEY}")
        self.assertEqual(h["Tus-Resumable"], "1.0.0")
        self.assertEqual(h["Content-Type"], "application/offset+octet-stream")
        self.assertEqual(h["Upload-Length"], str(self.video.stat().st_size))
        meta = dict(kv.split(" ") for kv in h["Upload-Metadata"].split(","))
        self.assertEqual(base64.b64decode(meta["filename"]).decode("utf-8"), "vidéo.mp4")
        self.assertEqual(base64.b64decode(meta["organizationId"]).decode(), "org1")
        self.assertEqual(self.srv.uploads[0]["body"], self.video.read_bytes())

    def test_upload_failure_no_create(self):
        self.srv.upload_status = 500
        rc, _, err = self.pub("--confirm")
        self.assertEqual(rc, 1)
        self.assertEqual(self.srv.creates(), [])
        self.assertIn("HTTP 500", err)
        self.assertNotIn(KEY, err)

    def test_asset_processing_then_ready(self):
        self.srv.upload_asset_status = "processing"
        self.srv.asset_polls = ["processing", "processing", "ready"]
        self.assertEqual(self.pub("--confirm")[0], 0)
        self.assertEqual(sum("GetAssets" in g["query"] for g in self.srv.gqls), 3)

    def test_asset_failed(self):
        self.srv.upload_asset_status = "processing"
        self.srv.asset_polls = ["failed"]
        self.assertEqual(self.pub("--confirm")[0], 1)
        self.assertEqual(self.srv.creates(), [])

    def test_mutation_error_marks_failed_and_allows_retry(self):
        self.srv.create = "error"
        rc, _, err = self.pub("--confirm")
        self.assertEqual(rc, 1)
        self.assertIn("Text is required", err)
        self.assertEqual(self.led()["state"], "failed")
        self.srv.create = "ok"
        self.assertEqual(self.pub("--confirm")[0], 0)
        self.assertEqual(len(self.srv.uploads), 1)              # asset reused, verified via assets query
        self.assertEqual(self.led()["state"], "created")

    def test_timeout_after_send_is_unknown_and_blocks_rerun(self):
        self.srv.create = "hang"
        with mock.patch.object(buffer, "HTTP_TIMEOUT", 0.3):
            rc, _, err = self.pub("--confirm")
        self.assertEqual(rc, 4)
        self.assertIn("buffer status", err)
        self.assertEqual(self.led()["state"], "unknown")
        self.assertEqual(len(self.srv.creates()), 1)
        self.srv.create = "ok"
        self.assertEqual(self.pub("--confirm")[0], 4)           # refused
        self.assertEqual(len(self.srv.creates()), 1)
        self.assertEqual(self.pub("--confirm", "--force")[0], 0)
        self.assertEqual(len(self.srv.creates()), 2)

    def test_created_blocks_rerun(self):
        self.assertEqual(self.pub("--confirm")[0], 0)
        self.assertEqual(self.pub("--confirm")[0], 1)
        self.assertEqual(len(self.srv.creates()), 1)

    def test_creating_state_blocks(self):
        self.ledger.write_text(json.dumps({"state": "creating"}), encoding="utf-8")
        self.assertEqual(self.pub("--confirm")[0], 4)
        self.assertEqual(self.srv.uploads, [])

    def test_validation(self):
        self.cap.write_text("  \n", encoding="utf-8")
        self.assertEqual(self.pub()[0], 1)
        self.cap.write_text("x" * 2201, encoding="utf-8")
        self.assertEqual(self.pub()[0], 1)
        self.cap.write_text("ok", encoding="utf-8")
        bad = self.tmp / "v.txt"
        bad.write_bytes(b"x")
        rc, *_ = self.run_cli("publish", "--video", str(bad), "--caption-file", str(self.cap), "--channel", "x")
        self.assertEqual(rc, 1)
        empty = self.tmp / "e.mp4"
        empty.write_bytes(b"")
        rc, *_ = self.run_cli("publish", "--video", str(empty), "--caption-file", str(self.cap), "--channel", "x")
        self.assertEqual(rc, 1)

    def test_too_big_refused(self):
        with mock.patch.object(buffer, "UPLOAD_LIMIT", 5):
            rc, _, err = self.pub("--confirm")
        self.assertEqual(rc, 1)
        self.assertIn("limit", err)
        self.assertEqual(self.srv.uploads, [])


class TestStatus(Base):
    def status(self, **post):
        self.srv.post = {"id": "p1", "status": "sent", "sentAt": None, "dueAt": None,
                         "externalLink": None, "error": None, **post}
        rc, out, _ = self.run_cli("status", "--post-id", "p1")
        self.assertEqual(rc, 0)
        return json.loads(out)

    def test_sent_with_sentat(self):
        self.assertTrue(self.status(sentAt="2030-01-01T00:00:00Z")["published"])

    def test_sent_without_sentat_not_published(self):
        self.assertFalse(self.status()["published"])

    def test_sending_warns(self):
        o = self.status(status="sending")
        self.assertFalse(o["published"])
        self.assertIn("do not create a duplicate", o["message"])

    def test_error_verbatim(self):
        o = self.status(status="error", error={"message": "channel disconnected"})
        self.assertEqual((o["status"], o["error"]), ("error", "channel disconnected"))

    def test_status_via_ledger_resolves_unknown(self):
        self.ledger.write_text(json.dumps({"state": "unknown", "post_id": "p1"}), encoding="utf-8")
        rc, out, _ = self.run_cli("status", "--ledger", str(self.ledger))
        self.assertEqual(rc, 0)
        led = self.led()
        self.assertEqual((led["state"], led["status"]), ("created", "sent"))

    def test_status_needs_id(self):
        self.assertEqual(self.run_cli("status", "--ledger", str(self.ledger))[0], 1)


if __name__ == "__main__":
    unittest.main()
