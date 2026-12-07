import argparse
import json
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from pathlib import Path
from unittest import mock

from nlm_tiktok import browser, common

FIX = Path(__file__).parent / "fixtures"


class Unit(unittest.TestCase):
    def test_profile_dir_per_platform(self):
        with mock.patch.dict("os.environ", {"LOCALAPPDATA": r"C:\L", "XDG_DATA_HOME": "/x"}, clear=False):
            with mock.patch.dict("os.environ"):
                import os
                os.environ.pop("NLM_TIKTOK_PROFILE", None)
                with mock.patch.object(sys, "platform", "darwin"):
                    self.assertIn("Application Support", str(browser.default_profile_dir()))
                with mock.patch.object(sys, "platform", "win32"):
                    self.assertEqual(browser.default_profile_dir().parts[-2:], ("nlm-tiktok", "browser-profile"))
                    self.assertIn(r"C:\L", str(browser.default_profile_dir()))
                with mock.patch.object(sys, "platform", "linux"):
                    self.assertEqual(browser.default_profile_dir(), Path("/x/nlm-tiktok/browser-profile"))
                os.environ["NLM_TIKTOK_PROFILE"] = "/custom"
                self.assertEqual(browser.default_profile_dir(), Path("/custom"))

    def test_selectors_complete(self):
        for k in ("upload_input", "login_form", "challenge", "caption_editor", "upload_done", "ai_show_more",
                  "ai_switch", "post_button", "success", "login_url_parts", "success_url_parts"):
            self.assertTrue(browser.SELECTORS.get(k), k)

    def test_norm(self):
        self.assertEqual(browser._norm(" a \n #b\t c "), "a #b c")


class _H(SimpleHTTPRequestHandler):
    clicks = 0

    def do_POST(self):
        type(self).clicks += 1
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


def _can_launch():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch(headless=True).close()
        return True
    except Exception:
        return False


@unittest.skipUnless(_can_launch(), "playwright + chromium not available")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(_H, directory=str(FIX)))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        _H.clicks = 0
        self.tmp = Path(tempfile.mkdtemp())
        self.video = self.tmp / "v.mp4"
        self.video.write_bytes(b"\0" * 100)
        self.cap = self.tmp / "c.txt"
        self.cap.write_text("Hello world #nlm #tiktok\nsecond line", encoding="utf-8")

    def run_pub(self, mode, confirm=False, force=False, timeout=6):
        a = argparse.Namespace(
            video=str(self.video), caption_file=str(self.cap), profile_dir=str(self.tmp / "prof"),
            url=f"http://127.0.0.1:{self.srv.server_port}/page.html?mode={mode}", timeout=timeout,
            channel="chromium", confirm=confirm, force=force, screenshot=None, hold=0)
        out = StringIO()
        try:
            with redirect_stdout(out), redirect_stderr(StringIO()):
                rc = browser.publish(a, _headless=True)
        except common.CliError as e:
            rc = e.code
        return rc, out.getvalue()

    def state(self):
        return json.loads((self.tmp / "browser.json").read_text())["state"]

    def test_preview_no_click(self):
        rc, out = self.run_pub("ready")
        self.assertEqual(rc, common.NEEDS_CONFIRM)
        self.assertEqual(_H.clicks, 0)
        d = json.loads(out)
        self.assertFalse(d["posted"])
        self.assertEqual(d["ai_disclosure"], "set")
        self.assertEqual(self.state(), "filled")

    def test_confirm_clicks_once(self):
        rc, out = self.run_pub("ready", confirm=True)
        self.assertEqual(rc, common.OK)
        self.assertEqual(_H.clicks, 1)
        self.assertTrue(json.loads(out)["posted"])
        self.assertEqual(self.state(), "confirmed")
        self.assertEqual(self.run_pub("ready", confirm=True)[0], common.UNKNOWN_STATE)
        self.assertEqual(_H.clicks, 1)

    def test_login_then_ready(self):
        self.assertEqual(self.run_pub("login")[0], common.NEEDS_CONFIRM)

    def test_challenge(self):
        self.assertEqual(self.run_pub("challenge", timeout=2)[0], common.NEEDS_HUMAN)
        self.assertEqual(_H.clicks, 0)

    def test_missing_post_button(self):
        self.assertEqual(self.run_pub("nopost", confirm=True)[0], common.NEEDS_HUMAN)
        self.assertEqual(_H.clicks, 0)

    def test_no_success_evidence(self):
        rc, out = self.run_pub("nosuccess", confirm=True, timeout=3)
        self.assertEqual(rc, common.UNKNOWN_STATE)
        self.assertIsNone(json.loads(out)["posted"])
        self.assertEqual(self.state(), "unknown")
        self.assertEqual(self.run_pub("nosuccess", confirm=True, timeout=3)[0], common.UNKNOWN_STATE)
        self.assertEqual(_H.clicks, 1)  # refused: no second click
        self.assertEqual(self.run_pub("ready", confirm=True, force=True)[0], common.OK)
        self.assertEqual(_H.clicks, 2)

    def test_caption_mismatch(self):
        self.assertEqual(self.run_pub("mangle", confirm=True)[0], common.NEEDS_HUMAN)
        self.assertEqual(_H.clicks, 0)

    def test_ledger_has_no_cookies(self):
        self.run_pub("ready")
        text = (self.tmp / "browser.json").read_text().lower()
        self.assertNotIn("cookie", text)
        self.assertEqual(set(json.loads(text)), {"video", "state", "history"})


if __name__ == "__main__":
    unittest.main()
