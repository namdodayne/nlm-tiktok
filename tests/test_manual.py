import argparse, os, tempfile, unittest, shutil
from pathlib import Path
from unittest import mock

from nlm_tiktok import common, manual


@unittest.skipUnless(shutil.which("ffprobe"), "needs ffprobe")
class ManualTest(unittest.TestCase):
    def test_flow(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            v, c = t / "in.mp4", t / "c.txt"
            v.write_bytes(b"not a real video")
            c.write_text("hi #x", encoding="utf-8")
            a = argparse.Namespace(video=str(v), caption_file=str(c), out_dir=str(t / "o"), name="n")
            with mock.patch("sys.stderr"), mock.patch("nlm_tiktok.common.emit"), \
                    mock.patch.object(manual, "_has_audio", return_value=False):
                manual._manual(a)
                manual._manual(a)  # collision -> new dir
            dirs = sorted(p.name for p in (t / "o").iterdir())
            self.assertEqual(len(dirs), 2)
            d = t / "o" / dirs[0]
            for f in ("video.mp4", "caption.txt", "HUONG-DAN.md"):
                self.assertTrue((d / f).is_file())
            self.assertEqual(v.read_bytes(), b"not a real video")
            self.assertEqual(c.read_text(encoding="utf-8"), "hi #x")

    def test_slug_from_video_stem(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            v, c = t / "my-clip.mp4", t / "c.txt"
            v.write_bytes(b"x")
            c.write_text("hi #x", encoding="utf-8")
            a = argparse.Namespace(video=str(v), caption_file=str(c), out_dir=str(t / "o"), name=None)
            with mock.patch("sys.stderr"), mock.patch("nlm_tiktok.common.emit"), \
                    mock.patch.object(manual, "_has_audio", return_value=False):
                manual._manual(a)
            self.assertTrue(next((t / "o").iterdir()).name.endswith("-my-clip"))

    def test_missing(self):
        a = argparse.Namespace(video="/nope.mp4", caption_file="/nope.txt", out_dir=None, name=None)
        with self.assertRaises(common.CliError):
            manual._manual(a)


if __name__ == "__main__":
    unittest.main()
