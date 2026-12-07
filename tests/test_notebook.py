import argparse, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

from nlm_tiktok import common, notebook
from tests.fakes import make_fakes


@unittest.skipIf(sys.platform == "win32", "fake executables are POSIX scripts")
class NotebookTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        t = Path(self.td.name)
        (t / "bin").mkdir()
        make_fakes(t / "bin")
        self.log = t / "log"
        env = {"PATH": f"{t / 'bin'}{os.pathsep}{os.environ['PATH']}", "FAKE_LOG": str(self.log),
               "NLM_TIKTOK_HOME": str(t), "FAKE_ANSWER": "Hook hay\n#a #b #c #d #e #f #a"}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.td.cleanup)

    def calls(self):
        return [json.loads(l) for l in self.log.read_text().splitlines()]

    def args(self, **kw):
        d = dict(topic="Chủ đề", instructions=None, slug=None, no_research=False, source=None,
                 timeout=60, out_dir=None)
        d.update(kw)
        return argparse.Namespace(**d)

    def test_success(self):
        with mock.patch("builtins.print"), mock.patch("nlm_tiktok.common.emit") as emit:
            self.assertEqual(notebook._create(self.args()), 0)
        s = emit.call_args[0][0]
        post = Path(s["post_dir"])
        self.assertEqual((post / "video.mp4").read_bytes(), b"VIDEO")
        self.assertTrue((post / "caption.txt").read_text(encoding="utf-8").strip())
        self.assertEqual(json.loads((post / "notebook.json").read_text())["notebook_id"], "nb1")
        self.assertEqual(s["probe"]["width"], 1080)
        self.assertEqual(s["warnings"], [])
        for c in self.calls():
            if c[0] == "ask":
                self.assertNotIn("--new", c)

    def test_generate_failure_surfaces_notebook(self):
        err = []
        with mock.patch.dict(os.environ, {"FAKE_FAIL": "generate"}), \
                mock.patch("sys.stderr.write", side_effect=err.append), \
                mock.patch("builtins.print", side_effect=lambda *a, **k: err.append(str(a))):
            with self.assertRaises(common.CliError) as cm:
                notebook._create(self.args())
        self.assertIn("generate", str(cm.exception))
        self.assertTrue(any("nb1" in e for e in err))

    def test_normalize(self):
        out = notebook.normalize_caption("Hook\n#a #b #A #c #d #e #f", credit="Music: X")
        lines = out.split("\n")
        self.assertEqual(lines[0], "Hook")
        self.assertEqual(lines[1], "#a #b #c #d #e")
        self.assertTrue(out.endswith("Music: X"))
        long = notebook.normalize_caption("x" * 400 + " #t")
        self.assertLessEqual(len(long.split("\n")[0]), 150)
        with self.assertRaises(common.CliError):
            notebook.normalize_caption("   \n #only")

    def test_caption_empty_answer(self):
        with mock.patch.dict(os.environ, {"FAKE_ANSWER": ""}):
            with self.assertRaises(common.CliError):
                notebook._ask_caption("nb1", None, None)


if __name__ == "__main__":
    unittest.main()
