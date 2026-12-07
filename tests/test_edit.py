import argparse, contextlib, hashlib, http.server, io, json, os, shutil, subprocess, tempfile
import threading, unittest, wave
from pathlib import Path
from unittest import mock

from nlm_tiktok import common, edit

HAVE = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
SECRET = "TOPSECRETKEY123"


def ns(**kw):
    d = dict(force=False)
    d.update(kw)
    return argparse.Namespace(**d)


def quiet(fn, *a):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = fn(*a)
    return rc, out.getvalue() + err.getvalue()


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


@unittest.skipUnless(HAVE, "needs ffmpeg")
class FfmpegEdits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory()
        t = Path(cls.td.name)
        cls.v, cls.tone, cls.music = t / "v.mp4", t / "tone.wav", t / "m.wav"
        def ff(*a):
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *a], check=True)
        ff("-f", "lavfi", "-i", "testsrc=s=180x320:d=3:r=15", "-f", "lavfi",
           "-i", "sine=f=440:d=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(cls.v))
        ff("-f", "lavfi", "-i", "sine=f=880:d=3", str(cls.tone))
        ff("-f", "lavfi", "-i", "sine=f=220:d=1", str(cls.music))

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def setUp(self):
        for p in self.v.parent.glob("v.*.mp4*"):
            p.unlink()

    def test_trim_and_refuse(self):
        before = sha(self.v)
        quiet(edit._trim, ns(video=str(self.v), start=1.0, end=2.5))
        out = self.v.with_name("v.trim.mp4")
        info = edit.probe(out)
        self.assertAlmostEqual(info["duration"], 1.5, delta=0.5)
        self.assertTrue(info["has_audio"] and info["has_video"])
        with self.assertRaises(common.CliError):
            edit._trim(ns(video=str(self.v), start=1.0, end=2.5))
        with self.assertRaises(common.CliError):
            edit._trim(ns(video=str(self.v), start=2.0, end=1.0, force=True))
        with self.assertRaises(common.CliError):
            edit._trim(ns(video=str(self.v), start=1.0, end=99, force=True))
        self.assertEqual(sha(self.v), before)

    def test_replace_audio(self):
        before = sha(self.v)
        quiet(edit._replace_audio, ns(video=str(self.v), audio=str(self.tone), fit="none"))
        self.assertTrue(edit.probe(self.v.with_name("v.audio.mp4"))["has_audio"])
        self.assertEqual(sha(self.v), before)

    def test_mix_music(self):
        before = sha(self.v)
        quiet(edit._mix_music, ns(video=str(self.v), music=str(self.music), volume=0.15,
                                  fade=0.5, credit="Music: Foo"))
        out = self.v.with_name("v.music.mp4")
        self.assertAlmostEqual(edit.probe(out)["duration"], 3.0, delta=0.5)
        self.assertEqual(Path(str(out) + ".credit.txt").read_text().strip(), "Music: Foo")
        self.assertEqual(sha(self.v), before)


class Handler(http.server.BaseHTTPRequestHandler):
    log: list = []
    plan: list = []  # status codes consumed in order; empty -> 200

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Handler.log.append((body, dict(self.headers)))
        code = Handler.plan.pop(0) if Handler.plan else 200
        if code != 200:
            self.send_response(code)
            self.end_headers()
            self.wfile.write(f"err {SECRET}".encode())
            return
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
            w.writeframes(b"\0\0" * 800)
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.end_headers()
        self.wfile.write(buf.getvalue())


class TTS(unittest.TestCase):
    def setUp(self):
        Handler.log, Handler.plan = [], []
        self.srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.td = tempfile.TemporaryDirectory()
        env = {"TTS_URL": f"http://127.0.0.1:{self.srv.server_port}/tts", "TTS_API_KEY": SECRET}
        p = mock.patch.dict(os.environ, env); p.start(); self.addCleanup(p.stop)
        p = mock.patch.object(edit, "BACKOFF", (0, 0, 0)); p.start(); self.addCleanup(p.stop)
        self.addCleanup(self.srv.server_close); self.addCleanup(self.srv.shutdown)
        self.addCleanup(self.td.cleanup)
        self.out = Path(self.td.name) / "o.wav"

    def tts(self, text="Xin chào."):
        return quiet(edit._tts, ns(text=text, text_file=None, engine="vieneu", voice=None,
                                   out=str(self.out)))

    def test_ok(self):
        _, out = self.tts()
        self.assertEqual(self.out.read_bytes()[:4], b"RIFF")
        body, hdrs = Handler.log[0]
        self.assertEqual(body["voice"], "Trúc Ly")
        self.assertEqual(hdrs["Authorization"], "Bearer " + SECRET)
        self.assertNotIn(SECRET, out)

    def test_errors_redacted(self):
        for code in (401, 403, 422, 500):
            Handler.plan = [code]
            with self.assertRaises(common.CliError) as cm:
                self.tts()
            self.assertNotIn(SECRET, str(cm.exception))

    def test_429_then_200(self):
        Handler.plan = [429, 200]
        self.tts()
        self.assertEqual(len(Handler.log), 2)
        self.assertTrue(self.out.is_file())

    def test_chunks(self):
        text = " ".join(["Câu số một hai ba bốn năm sáu bảy tám chín mười."] * 120)
        self.tts(text)
        self.assertGreater(len(Handler.log), 1)
        self.assertTrue(all(len(b["text"]) <= 1800 for b, _ in Handler.log))

    def test_url_rules(self):
        with mock.patch.dict(os.environ, {"TTS_URL": "http://example.com/x"}):
            with self.assertRaises(common.CliError):
                self.tts()

    def test_refuse_overwrite(self):
        self.out.write_bytes(b"x")
        with self.assertRaises(common.CliError):
            self.tts()


if __name__ == "__main__":
    unittest.main()
